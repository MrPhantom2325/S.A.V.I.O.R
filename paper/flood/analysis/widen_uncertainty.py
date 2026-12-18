"""Widen flood probability where the radar can miss water (limitation 5: missed flood).

Sentinel-1 (C-band) cannot see water under tree canopy, so a pixel our map calls dry under trees is
"dry as far as we can tell", not dry. Routing trusts the probabilities, so such pixels should carry
some chance of water. Two rules, applied to dry-looking pixels (p < 0.5, not permanent water):
  - L-band says water (ALOS-2 pass near this one; lband_check.py call raster): under trees the
    signal brightens (double bounce), on open land it darkens -> p raised to at least 0.5;
  - under tree cover (ESA WorldCover 10) and no L-band call -> p raised to at least --tree-floor.
Everything else is unchanged. Output: uint8 (p x 250, 255 = no data), the read_prob() format.

Usage: python widen_uncertainty.py --prob P.tif --map M.tif [--call C.tif] --out OUT.tif [--tree-floor 0.2]
"""
import argparse
import os
import sys

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject

sys.path.insert(0, os.path.dirname(__file__))
import urban_flood as uf  # noqa: E402

TREE = 10


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prob", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--call", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tree-floor", type=float, default=0.2)
    a = ap.parse_args()
    with rasterio.open(a.prob) as s:
        u, prof, tr, crs, b = s.read(1), s.profile, s.transform, s.crs, s.bounds
    p = np.where(u == 255, np.nan, u / 250.0)
    m = rasterio.open(a.map).read(1)
    wc = np.full(u.shape, np.nan, np.float32)
    for h in uf.worldcover_hrefs((b.left, b.bottom, b.right, b.top)):
        wc = np.where(np.isnan(wc), uf.on_grid(h, u.shape, tr, crs, Resampling.mode), wc)
    tree = wc == TREE
    call = np.full(u.shape, 255, np.uint8)
    if a.call:
        with rasterio.open(a.call) as c:
            reproject(rasterio.band(c, 1), call, dst_transform=tr, dst_crs=crs, resampling=Resampling.nearest,
                      src_nodata=None)
    dry = np.isfinite(p) & (p < 0.5) & (m != 2)
    lwet = dry & ((tree & (call == 1)) | (~tree & (call == 2)))
    tfloor = dry & tree & ~lwet & (call == 255)
    q = p.copy()
    q[lwet] = np.maximum(q[lwet], 0.5)
    q[tfloor] = np.maximum(q[tfloor], a.tree_floor)
    out = np.where(np.isnan(q), 255, np.round(q * 250)).astype(np.uint8)
    prof.update(dtype="uint8", nodata=255, compress="deflate")
    with rasterio.open(a.out, "w", **prof) as d:
        d.write(out, 1)
    n = np.isfinite(p).sum()
    print(f"{os.path.basename(a.out)}: L-band water on dry-looking pixels {lwet.sum() / n:.2%}, "
          f"tree floor {tfloor.sum() / n:.2%}, L-band coverage {(call != 255).mean():.0%}")


if __name__ == "__main__":
    main()
