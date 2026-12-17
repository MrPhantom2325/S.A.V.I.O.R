"""Where does our extra flood sit, and does a land-cover rule remove it? (limitations 1 and 2)

A height-above-river filter was tried first (FABDEM minus the height of the nearest permanent
water, thresholds 2-10 m) and did nothing: Copernicus GFM already excludes high ground, and our
extra flood is on the same low floodplain as GFM's (results in landcover/terrain_filter.txt).
So this script looks at land cover instead (ESA WorldCover 2021). Rule, applied to flood pixels:
  - on WorldCover permanent water (80): relabel as permanent water (still wet for routing);
  - under tree cover (10), only with --drop-trees: tried and rejected. It removes 28% of the
    Silchar flood, mostly villages under homestead trees, and halves the people on flood
    against ASDMA (landcover/circles_*_lcfilter.json). The L-band check handles canopy instead.
For every Phase 1e pass the GFM agreement raster is re-scored with and without the rule.

Usage: python landcover_filter.py --passes DIR --out out.json
       python landcover_filter.py --map M_disaster_map.tif --write OUT.tif   (filter one map)
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.enums import Resampling

sys.path.insert(0, os.path.dirname(__file__))
import urban_flood as uf  # noqa: E402

WATER, TREE = 80, 10
NAMES = {10: "tree", 20: "shrub", 30: "grass", 40: "crop", 50: "built", 60: "bare", 80: "water", 90: "wetland"}


def worldcover(shape, tr, crs, b):
    wc = np.full(shape, np.nan, np.float32)
    for h in uf.worldcover_hrefs((b.left, b.bottom, b.right, b.top)):
        wc = np.where(np.isnan(wc), uf.on_grid(h, shape, tr, crs, Resampling.mode), wc)
    return wc


def score(o, g, v):
    tp = float((o & g & v).sum())
    return {"iou": tp / float(((o | g) & v).sum()), "area_ratio": float((o & v).sum()) / float((g & v).sum()),
            "recall": tp / float((g & v).sum())}


def passes(root, out):
    res, cache = {}, {}
    for ag_path in sorted(glob.glob(os.path.join(root, "*", "2*", "gfm_agreement_*.tif"))):
        ev, date = ag_path.split(os.sep)[-3], ag_path.split(os.sep)[-2]
        with rasterio.open(ag_path) as s:
            a, tr, crs, b = s.read(1), s.transform, s.crs, s.bounds
        if (ev, a.shape) not in cache:
            cache[(ev, a.shape)] = worldcover(a.shape, tr, crs, b)
        wc = cache[(ev, a.shape)]
        v, g, o = a != 255, np.isin(a, (1, 3)), np.isin(a, (1, 2))
        only = (a == 2) & v
        row = {"ours_only_landcover": {NAMES[k]: float(((wc == k) & only).sum() / only.sum()) for k in NAMES},
               "base": score(o, g, v), "minus_water": score(o & (wc != WATER), g, v),
               "minus_water_and_tree": score(o & (wc != WATER) & (wc != TREE), g, v)}
        res[f"{ev}_{date}"] = row
        print(f"{ev} {date}: IoU {row['base']['iou']:.2f} -> {row['minus_water_and_tree']['iou']:.2f}, "
              f"area x{row['base']['area_ratio']:.1f} -> x{row['minus_water_and_tree']['area_ratio']:.1f}, "
              f"recall {row['base']['recall']:.2f} -> {row['minus_water_and_tree']['recall']:.2f}", flush=True)
    json.dump(res, open(out, "w"), indent=1)


def filter_map(path, out, drop_trees=False):
    with rasterio.open(path) as s:
        m, prof, tr, crs, b = s.read(1), s.profile, s.transform, s.crs, s.bounds
    wc = worldcover(m.shape, tr, crs, b)
    f = m.copy()
    f[(m == 1) & (wc == WATER)] = 2
    if drop_trees:
        f[(m == 1) & (wc == TREE)] = 0
    with rasterio.open(out, "w", **prof) as d:
        d.write(f, 1)
    print(f"{os.path.basename(path)}: flood px {int((m == 1).sum())} -> {int((f == 1).sum())} "
          f"({int(((m == 1) & (wc == WATER)).sum())} to permanent water, {int(((m == 1) & (wc == TREE)).sum())} under trees)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--passes")
    ap.add_argument("--out")
    ap.add_argument("--map")
    ap.add_argument("--write")
    ap.add_argument("--drop-trees", action="store_true")
    a = ap.parse_args()
    if a.passes:
        passes(a.passes, a.out)
    if a.map:
        filter_map(a.map, a.write, a.drop_trees)


if __name__ == "__main__":
    main()
