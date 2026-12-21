"""Water level inside Silchar town from the flood edge, and the street depths it implies (plan L4, 21 Dec).

The reported street depths imply a level ~3 m above the river gauge, and the lidar check showed the terrain
is not the cause. Is the water in town really higher than outside (ponding behind the Bethukandi breach)?

  1. Edge height = FABDEM (lowered by the lidar bias in built cells, icesat_ground.py) on wet cells that
     touch a dry cell, in the town window; built (>= 15%) vs open (< 5%).
  2. Control for an artefact: towns stand on higher ground, so any wet edge there is higher, whatever the
     water does. The built-minus-open gap must therefore be larger at the 28/30 June peak than on the other
     passes, and larger than the same gap over ALL cells (terrain only).
  3. Street depth = level - ground on the 5 ASDMA roads, for the gauge level, one town level (median built
     edge) and a local level (median edge within 1 km of the road). Nothing is fitted to the reported
     depths, so none are held out.

Usage: python town_water_level.py --passes DIR --buildings DIR --dem FABDEM.tif --osm cache.json --lidar J --out J
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy import ndimage

sys.path.insert(0, os.path.dirname(__file__))
import town_terrain as tt  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    for x in ("passes", "buildings", "dem", "osm", "lidar", "out"):
        ap.add_argument("--" + x, required=True)
    a = ap.parse_args()
    dem, frac, _, tr, crs = tt.load(a.dem, a.buildings)
    ground = dem.copy()
    for k, v in json.load(open(a.lidar))["bias_by_built_fraction_m"].items():
        lo, hi = map(float, k.split("-"))
        if lo >= 0.15:
            ground[(frac >= lo) & (frac < hi)] += v["lidar_minus_fabdem"]
    built, opn = frac >= .15, frac < .05
    med = lambda m: float(np.median(ground[m & np.isfinite(ground)])) if m.any() else np.nan  # noqa: E731
    res = {"all_cells": {"built": round(med(built), 2), "open": round(med(opn), 2), "gap": round(med(built) - med(opn), 2)},
           "passes": {}}
    print("terrain only:", res["all_cells"])
    roads = tt.road_points(json.load(open(a.osm)), tr, dem.shape)
    px = abs(tr.e) * 111320
    for d in sorted(glob.glob(os.path.join(a.passes, "2*"))):
        with rasterio.open(glob.glob(d + "/*disaster_map_geo.tif")[0]) as s:
            c = np.full(dem.shape, 255, np.uint8)
            reproject(rasterio.band(s, 1), c, dst_transform=tr, dst_crs=crs, resampling=Resampling.mode, dst_nodata=255)
        wet, dry = (c == 1) | (c == 2), c == 0
        edge = wet & ndimage.binary_dilation(dry) & np.isfinite(ground)
        date = os.path.basename(d)
        r = {"wet_built": round(float(wet[built].mean()), 3), "wet_open": round(float(wet[opn].mean()), 3),
             "edge_built_n": int((edge & built).sum()), "edge_built": round(med(edge & built), 2),
             "edge_open": round(med(edge & opn), 2)}
        r["gap"] = round(r["edge_built"] - r["edge_open"], 2)
        if date == "20220628":
            yy, xx = np.mgrid[:dem.shape[0], :dem.shape[1]]
            rows = []
            for n, (rep, rr, cc) in roads.items():
                g = float(np.nanmedian(ground[rr, cc]))
                near = np.hypot(yy - np.median(rr), xx - np.median(cc)) * px <= 1000
                loc = med(edge & near)
                rows.append({"road": n, "reported": rep, "ground": round(g, 2), "edges_near": int((edge & near).sum()),
                             "wet_share_1km": round(float(wet[np.hypot(yy - np.median(rr), xx - np.median(cc)) * px <= 1000].mean()), 3),
                             **{k: round(max(0., lv - g), 2) if np.isfinite(lv) else None for k, lv in
                                (("gauge", tt.GAUGE), ("town_edge", r["edge_built"]), ("local_edge", loc))}})
                print("  ", rows[-1])
            r["roads"] = rows
            r["mae"] = {k: round(float(np.mean([abs(x[k] - x["reported"]) for x in rows if x[k] is not None])), 2)
                        for k in ("gauge", "town_edge", "local_edge") if any(x[k] is not None for x in rows)}
            r["mae"]["always_zero"] = round(float(np.mean([x["reported"] for x in rows])), 2)
        res["passes"][date] = r
        print(date, {k: v for k, v in r.items() if k != "roads"})
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
