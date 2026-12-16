#!/usr/bin/env python3
"""Where to send relief first: rank flood zones by people who may be stranded.

For each flood zone of a scene (the zones the routing uses, Clustering/app.run_flood):
  people    = population living on flooded ground inside the zone polygon: Meta/CIESIN High
              Resolution Settlement Layer (30 m, CC BY 4.0, read over the network for the
              scene's box only) times the flooded share of each 30 m cell (our flood map,
              plus the town layer from urban_flood.py when given). Zone polygons can overlap;
              each cell counts once, for the zone drawn last.
  p_strand  = 1 if the router finds no safe route (cut off), else the share of held-out
              flood scenarios in which its route fails (uncertain_routing_eval.py zones CSV)
  priority  = people x p_strand  (expected people without a safe way out)

Zones are ranked by priority. The sensitivity check ranks by people alone and by p_strand
alone and reports how many of the top five survive each, and compares with the app's own
severity tiers (depth and area, no people, no access).

Usage:
  python relief_priority.py --key sar_silchar_2022_ne \
      --zones-csv results/flood/phase1d/fabdem/uncertain_routing_sar_silchar_2022_ne_fabdem_zones.csv \
      --router risk_aware --out results/flood/phase1d/relief/relief_silchar2022.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Clustering"))

HRSL = "/vsicurl/https://dataforgood-fb-data.s3.amazonaws.com/hrsl-cogs/hrsl_general/hrsl_general-latest.vrt"


def wet_fraction(paths_and_classes, shape, tr, crs="EPSG:4326"):
    """Share of each population cell covered by water: (path, wet class values) pairs, OR-ed."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import reproject

    frac = np.zeros(shape, np.float32)
    for path, wet_vals in paths_and_classes:
        with rasterio.open(path) as src:
            a = src.read(1)
            wet = np.isin(a, wet_vals).astype(np.float32)
            part = np.zeros(shape, np.float32)
            reproject(wet, part, src_transform=src.transform, src_crs=src.crs, dst_transform=tr,
                      dst_crs=crs, resampling=Resampling.average)
        frac = np.maximum(frac, part)
    return np.clip(frac, 0.0, 1.0)


def zone_population(features, bbox, pop_path=HRSL, wet=(), cant_judge=()):
    """People on flooded ground in each zone polygon; also total people in the box, people on
    flooded ground in the box, and people on flood the radar cannot judge (canopy_check.py)."""
    import rasterio
    from rasterio.features import rasterize
    from rasterio.windows import from_bounds, transform as wtransform

    with rasterio.open(pop_path) as src:
        win = from_bounds(*bbox, src.transform).round_offsets().round_lengths()
        pop = src.read(1, window=win, boundless=True, fill_value=0).astype(np.float64)
        tr, crs = wtransform(win, src.transform), src.crs
    pop = np.where(np.isfinite(pop) & (pop > 0), pop, 0.0)
    exposed = pop * wet_fraction(wet, pop.shape, tr, crs) if wet else pop
    ids = rasterize([(f["geometry"], i + 1) for i, f in enumerate(features)], out_shape=pop.shape,
                    transform=tr, fill=0, dtype="int32")
    out = [float(exposed[ids == i + 1].sum()) for i in range(len(features))]
    unsure = float((pop * wet_fraction(cant_judge, pop.shape, tr, crs)).sum()) if cant_judge else None
    return out, float(pop.sum()), float(exposed.sum()), unsure


def rank(values):
    order = np.argsort(-np.asarray(values, float), kind="stable")
    r = np.empty(len(values), int)
    r[order] = np.arange(1, len(values) + 1)
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--key", required=True)
    ap.add_argument("--zones-csv", required=True, help="uncertain_routing_<key>_zones.csv")
    ap.add_argument("--router", default="risk_aware")
    ap.add_argument("--pop", default=HRSL)
    ap.add_argument("--flood-map", default=None, help="*_disaster_map_geo.tif (1 flood, 2 permanent water)")
    ap.add_argument("--urban", default=None, help="urban_flood_<tag>.tif from urban_flood.py")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    import app
    import sar_scenes
    meta = sar_scenes._load(args.key)[1]
    res = app.run_flood(args.key, 0.0, 42, 400.0, 8, 0.65)
    feats = [f for f in res["zones"]["features"] if f["properties"].get("hazard", "flood") == "flood"]
    wet = ([(args.flood_map, (1,))] if args.flood_map else []) + ([(args.urban, (1,))] if args.urban else [])
    cj = [(args.flood_map, (3,))] if args.flood_map else []
    people, box_people, box_exposed, box_unsure = zone_population(feats, tuple(meta["bbox"]), args.pop, wet, cj)

    rows = {int(r["zone"]): r for r in csv.DictReader(open(args.zones_csv)) if r["router"] == args.router}
    out = []
    for i, (f, n) in enumerate(zip(feats, people)):
        p = f["properties"]
        r = rows.get(int(p["zone"]), rows.get(i))
        cut = r is None or r["status"] != "routed"
        ps = 1.0 if cut else float(r["fail_share"] or 0.0)
        out.append({"zone": p["zone"], "name": p["name"], "tier": p.get("tier"),
                    "severity_score": p.get("severity_score"), "area_km2": round(p["area_km2"], 2),
                    "mean_depth_cm": p.get("mean_depth"), "lon": p["centroid_lon"], "lat": p["centroid_lat"],
                    "people": round(n), "status": "cut_off" if cut else "routed",
                    "route_km": None if cut else r["route_km"], "p_strand": round(ps, 3),
                    "priority": round(n * ps, 1)})
    pri = rank([o["priority"] for o in out])
    by_people = rank([o["people"] for o in out])
    by_access = rank([o["p_strand"] + 1e-9 * o["people"] for o in out])
    by_sev = rank([o["severity_score"] or 0 for o in out])
    for o, a, b, c, d in zip(out, pri, by_people, by_access, by_sev):
        o.update(rank=int(a), rank_people_only=int(b), rank_access_only=int(c), rank_app_severity=int(d))
    out.sort(key=lambda o: o["rank"])

    top = {o["zone"] for o in out if o["rank"] <= args.top}
    overlap = {k: len(top & {o["zone"] for o in out if o[k] <= args.top})
               for k in ("rank_people_only", "rank_access_only", "rank_app_severity")}
    summary = {"key": args.key, "router": args.router, "zones_csv": os.path.relpath(args.zones_csv, ROOT),
               "population": "Meta/CIESIN HRSL (hrsl_general-latest), 30 m", "people_in_box": round(box_people),
               "people_on_flooded_ground_in_box": round(box_exposed) if wet else None,
               "wet_layers": [os.path.basename(p) for p, _ in wet],
               "people_on_flood_radar_cannot_judge_in_box": round(box_unsure) if box_unsure is not None else None,
               "people_in_zones": round(sum(people)),
               "expected_people_without_safe_route": round(sum(o["priority"] for o in out)),
               "people_in_cut_off_zones": round(sum(o["people"] for o in out if o["status"] == "cut_off")),
               f"top{args.top}_kept_by": overlap}
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    with open(os.path.splitext(args.out)[0] + ".json", "w") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=1))
    for o in out[:10]:
        print(f"{o['rank']:>2} {o['name'][:24]:24s} {o['people']:>7} people  {o['status']:8s} "
              f"p={o['p_strand']:.2f}  -> {o['priority']:>8.0f}   (app tier {o['tier']}, severity rank {o['rank_app_severity']})")


if __name__ == "__main__":
    sys.exit(main())
