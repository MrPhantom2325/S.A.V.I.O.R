#!/usr/bin/env python3
"""Tree-cover check on a flood map: flood the radar cannot judge under canopy.

C-band SAR sees open water as dark and smooth. Under a tree canopy it mostly sees the
leaves, so flooded forest and village groves are missed or misread, and the model's
"flood" there is a guess. Copernicus GFM handles this with an exclusion mask; this does
the same with one fixed rule, applied after the model and before anything downstream
(zoning, routing, people counts):

  flood pixel (class 1) on ESA WorldCover 2021 tree cover (10) or mangroves (95)
      -> class 3, "flood the radar cannot judge"

Nothing is set to dry: class 3 is reported separately. Permanent water (2) is untouched.

Optional --gfm-time scores the map against Copernicus GFM before and after the check,
in total and on each bank of the main river (north / south of the permanent-water centre
line), using compare_gfm.py.

Usage:
  python canopy_check.py --map <..._disaster_map_geo.tif> --out <..._canopy.tif> \
      [--gfm-time 2024-07-06T11:49:08Z --tag assam2024]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.warp import Resampling

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import urban_flood as uf  # noqa: E402  (WorldCover helpers)

TREE_CLASSES = (10, 95)
CANT_JUDGE = 3


def landcover(shape, tr, crs, bbox) -> np.ndarray:
    lc = np.full(shape, np.nan, np.float32)
    for h in uf.worldcover_hrefs(bbox):
        a = uf.on_grid(h, shape, tr, crs, Resampling.nearest)
        lc = np.where(np.isnan(lc), a, lc)
    return lc


def apply(cls: np.ndarray, lc: np.ndarray) -> np.ndarray:
    out = cls.copy()
    out[(cls == 1) & np.isin(lc, TREE_CLASSES)] = CANT_JUDGE
    return out


def bank_split(cls: np.ndarray) -> np.ndarray:
    """True south of the main river: per column, below the mean row of permanent water."""
    perm = cls == 2
    rows = np.arange(cls.shape[0])[:, None]
    cnt = perm.sum(0)
    centre = np.where(cnt > 0, (perm * rows).sum(0) / np.maximum(cnt, 1), np.nan)
    centre = np.where(np.isnan(centre), np.nanmedian(centre), centre)
    return rows > centre[None, :]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--map", required=True, help="*_disaster_map_geo.tif (0 dry, 1 flood, 2 permanent)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--gfm-time", default=None, help="post-flood acquisition time (ISO UTC) for the GFM check")
    ap.add_argument("--tag", default="scene")
    args = ap.parse_args(argv)

    with rasterio.open(args.map) as src:
        cls, prof, tr, crs = src.read(1), src.profile, src.transform, src.crs
        b = src.bounds
    bbox = (b.left, b.bottom, b.right, b.top)
    lc = landcover(cls.shape, tr, crs, bbox)
    new = apply(cls, lc)
    prof.update(compress="deflate", nodata=255)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with rasterio.open(args.out, "w", **prof) as dst:
        dst.write(new, 1)

    px_km2 = abs(tr.a * tr.e) * (111.32 ** 2) * np.cos(np.radians((b.bottom + b.top) / 2))
    rec = {"map": os.path.basename(args.map), "rule": "flood on WorldCover 2021 classes 10, 95 -> 3",
           "flood_km2_before": float((cls == 1).sum() * px_km2),
           "flood_km2_after": float((new == 1).sum() * px_km2),
           "cant_judge_km2": float((new == CANT_JUDGE).sum() * px_km2)}
    if args.gfm_time:
        import compare_gfm as cg
        g = {l: cg.gfm_on_grid(cg.find_items(bbox, args.gfm_time), l, cls.shape, tr, crs) for l in cg.LAYERS}
        valid = (cls != 255) & (g["ensemble_flood_extent"] != 255) & (g["exclusion_mask"] != 1)
        gf = g["ensemble_flood_extent"] == 1
        south = bank_split(cls)
        rec["gfm"] = {}
        for part, m in (("all", np.ones_like(valid)), ("north", ~south), ("south", south)):
            v = valid & m
            rec["gfm"][part] = {
                "before": cg.scores((cls == 1)[v], gf[v], px_km2),
                "after": cg.scores((new == 1)[v], gf[v], px_km2),
                # the strictest reading: score "cannot judge" pixels as not compared at all
                "after_cant_judge_not_scored": cg.scores((new == 1)[v & (new != CANT_JUDGE)],
                                                         gf[v & (new != CANT_JUDGE)], px_km2)}
    with open(os.path.splitext(args.out)[0] + ".json", "w") as f:
        json.dump(rec, f, indent=2)
    print(json.dumps({k: v for k, v in rec.items() if k != "gfm"}, indent=1))
    for part, r in rec.get("gfm", {}).items():
        print(f"  {part:5s} flood IoU vs GFM: before {r['before']['iou']:.3f}  after {r['after']['iou']:.3f}  "
              f"(cant-judge unscored {r['after_cant_judge_not_scored']['iou']:.3f}); precision "
              f"{r['before']['precision_vs_gfm']:.3f} -> {r['after']['precision_vs_gfm']:.3f}, recall "
              f"{r['before']['recall_vs_gfm']:.3f} -> {r['after']['recall_vs_gfm']:.3f}")


if __name__ == "__main__":
    sys.exit(main())
