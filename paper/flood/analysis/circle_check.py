"""Check our people-on-flooded-ground against ASDMA's affected population per revenue circle.

ASDMA's daily reports give "population affected" per revenue circle. Our map covers only part of
each circle, so we compare RATES: our share of people on flooded ground within the mapped part of
the circle, against ASDMA's affected count over the circle's whole population (both from HRSL).
Circles are census sub-districts from geoBoundaries (IND ADM3, ODbL); in Assam these are the
revenue circles. Only circles with at least --min-cover of their people inside the map are ranked.

Usage: python circle_check.py --map M.tif [--urban U.tif] --circles C.geojson --asdma A.json
       --bbox W,S,E,N --out out.json
"""
import argparse
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds, transform as wtransform
from scipy.stats import spearmanr
from shapely.geometry import box, mapping, shape

sys.path.insert(0, os.path.dirname(__file__))
from relief_priority import HRSL, wet_fraction  # noqa: E402


def read_pop(bounds):
    with rasterio.open(HRSL) as src:
        win = from_bounds(*bounds, src.transform).round_offsets().round_lengths()
        pop = src.read(1, window=win, boundless=True, fill_value=0).astype(np.float64)
        tr, crs = wtransform(win, src.transform), src.crs
    return np.where(np.isfinite(pop) & (pop > 0), pop, 0.0), tr, crs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument("--urban", default=None)
    ap.add_argument("--circles", required=True)
    ap.add_argument("--asdma", required=True, help='JSON {"circle name": affected people}')
    ap.add_argument("--bbox", required=True)
    ap.add_argument("--min-cover", type=float, default=0.2)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    bb = box(*map(float, a.bbox.split(",")))
    asdma = json.load(open(a.asdma))
    wet_src = [(a.map, [1])] + ([(a.urban, [1])] if a.urban else [])
    rows = []
    for f in json.load(open(a.circles))["features"]:
        name = f["properties"]["shapeName"]
        g = shape(f["geometry"])
        if name not in asdma or not g.intersects(bb):
            continue
        pop, tr, crs = read_pop(g.bounds)
        inside_c = ~geometry_mask([mapping(g)], pop.shape, tr)
        inside_m = ~geometry_mask([mapping(g.intersection(bb))], pop.shape, tr)
        frac = wet_fraction(wet_src, pop.shape, tr, crs) * inside_m
        circle_pop, mapped_pop = pop[inside_c].sum(), pop[inside_m].sum()
        ours = float((pop * frac)[inside_m].sum())
        rows.append({"circle": name, "circle_people_hrsl": round(float(circle_pop)),
                     "mapped_people": round(float(mapped_pop)), "cover": float(mapped_pop / circle_pop),
                     "ours_on_flood_mapped": round(ours), "ours_rate": ours / mapped_pop if mapped_pop else None,
                     "asdma_affected": asdma[name], "asdma_rate": asdma[name] / circle_pop})
        r = rows[-1]
        print(f"{name:12s} cover {r['cover']:.2f}  ours {r['ours_rate']:.3f}  ASDMA {r['asdma_rate']:.3f}  "
              f"(ASDMA {asdma[name]:,}, HRSL circle {r['circle_people_hrsl']:,})")
    use = [r for r in rows if r["cover"] >= a.min_cover]
    res = {"circles": rows, "min_cover": a.min_cover, "n_ranked": len(use)}
    if len(use) >= 3:
        rho, p = spearmanr([r["ours_rate"] for r in use], [r["asdma_rate"] for r in use])
        res.update(spearman=float(rho), p=float(p))
        print(f"Spearman over {len(use)} circles (cover >= {a.min_cover}): {rho:.2f} (p {p:.3f})")
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
