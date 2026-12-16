#!/usr/bin/env python3
"""Check a flood map against L-band radar (ALOS-2 PALSAR-2 ScanSAR), which sees through leaves.

At L-band (24 cm wavelength) the signal passes through most canopies. Water under trees
then gives a strong double bounce (water surface -> trunk -> sensor), so flooded forest
gets much BRIGHTER than in the dry season, while open water gets much DARKER. Rule, fixed
before looking and the same 3 dB as the town layer (urban_flood.py):

  dHH = HH(flood date) - median HH(dry-season reference dates, same path), dB, 3x3 mean
  dHH >= +3 dB  -> "brighter": flooded vegetation (or flooded buildings)
  dHH <= -3 dB  -> "darker":   open water
  otherwise     -> "no change": most likely dry

Input images: JAXA L2.2 ScanSAR from Earth Engine (notebooks/phase1f_alos2_gee.ipynb),
bands HH, HV, MSK, LIN as uint16 DN; sigma0 = 10 log10(DN^2) - 83 dB (JAXA calibration).

For each class of our map (after canopy_check.py: 0 dry, 1 flood, 2 permanent, 3 flood
under trees the radar cannot judge), and on each bank of the main river, reports the share
of pixels the L-band change calls brighter / darker / no change, and the same for dry
tree-covered pixels as a control. With --pop also people (HRSL) per class and L-band call.

Usage:
  python lband_check.py --map results/flood/phase1d/canopy/canopy_assam2024.tif \
      --flood <alos2_2024-07-08.tif> --ref <alos2_2024-02-05.tif> <...> --out <json>
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canopy_check as cc  # noqa: E402

CF_DB = -83.0
T_DB = 3.0


def hh_linear(path):
    with rasterio.open(path) as src:
        dn = src.read(1).astype(np.float64)
        msk = src.read(3) if src.count >= 3 else np.ones_like(dn)
        tr, crs = src.transform, src.crs
    lin = np.where((dn > 0) & (msk == 1), dn ** 2 * 10 ** (CF_DB / 10), np.nan)
    return lin, tr, crs


def change_db(flood, refs):
    f, tr, crs = hh_linear(flood)
    rs = []
    for r in refs:
        a, rtr, _ = hh_linear(r)
        if a.shape != f.shape or rtr != tr:
            b = np.full(f.shape, np.nan)
            reproject(a, b, src_transform=rtr, src_crs=crs, dst_transform=tr, dst_crs=crs,
                      src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.nearest)
            a = b
        rs.append(a)
    ref = np.nanmedian(np.stack(rs), axis=0)

    def smooth(x):
        ok = np.isfinite(x)
        num = ndimage.uniform_filter(np.where(ok, x, 0.0), 3)
        den = ndimage.uniform_filter(ok.astype(float), 3)
        return np.where(den > 0.5, num / np.maximum(den, 1e-9), np.nan)
    with np.errstate(all="ignore"):
        return 10 * np.log10(smooth(f)) - 10 * np.log10(smooth(ref)), tr, crs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--map", required=True, help="canopy_check.py output (0, 1, 2, 3)")
    ap.add_argument("--flood", required=True, help="ALOS-2 image on the flood date")
    ap.add_argument("--ref", nargs="+", required=True, help="dry-season ALOS-2 images, same path")
    ap.add_argument("--pop", action="store_true", help="also count people (HRSL)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    with rasterio.open(args.map) as src:
        cls, mtr, mcrs, b = src.read(1), src.transform, src.crs, src.bounds
    d, tr, crs = change_db(args.flood, args.ref)
    dd = np.full(cls.shape, np.nan, np.float32)
    reproject(d.astype(np.float32), dd, src_transform=tr, src_crs=crs, dst_transform=mtr, dst_crs=mcrs,
              src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.nearest)
    call = np.full(cls.shape, 255, np.uint8)               # 0 no change, 1 brighter, 2 darker
    ok = np.isfinite(dd)
    call[ok] = 0
    call[ok & (dd >= T_DB)] = 1
    call[ok & (dd <= -T_DB)] = 2
    bbox = (b.left, b.bottom, b.right, b.top)
    tree = np.isin(cc.landcover(cls.shape, mtr, mcrs, bbox), cc.TREE_CLASSES)
    south = cc.bank_split(cls)
    groups = {"our flood (1)": cls == 1, "flood under trees, cannot judge (3)": cls == 3,
              "our dry, under trees (control)": (cls == 0) & tree,
              "our dry, open land (control)": (cls == 0) & ~tree}
    names = {0: "no_change", 1: "brighter", 2: "darker"}
    rec = {"flood": os.path.basename(args.flood), "refs": [os.path.basename(r) for r in args.ref],
           "rule": f"dHH >= +{T_DB} dB brighter, <= -{T_DB} dB darker", "parts": {}}
    pop = None
    if args.pop:
        import relief_priority as rp
        from rasterio.windows import from_bounds, transform as wt
        with rasterio.open(rp.HRSL) as s:
            w = from_bounds(*bbox, s.transform).round_offsets().round_lengths()
            p = s.read(1, window=w, boundless=True, fill_value=0).astype(np.float64)
            ptr = wt(w, s.transform)
        p = np.where(np.isfinite(p) & (p > 0), p, 0.0)
        # spread each 30 m cell's people evenly over the map pixels it covers
        pop = np.zeros(cls.shape, np.float32)
        reproject(p.astype(np.float32), pop, src_transform=ptr, src_crs="EPSG:4326", dst_transform=mtr,
                  dst_crs=mcrs, resampling=Resampling.nearest)
        pop *= (abs(mtr.a * mtr.e) / abs(ptr.a * ptr.e))
    for part, m in (("all", np.ones_like(south)), ("north", ~south), ("south", south)):
        rec["parts"][part] = {}
        for g, gm in groups.items():
            sel = m & gm & (call != 255)
            n = int(sel.sum())
            row = {"pixels": n, **{names[k]: float((call[sel] == k).mean()) if n else None for k in names}}
            if pop is not None:
                row["people"] = {names[k]: float(pop[sel & (call == k)].sum()) for k in names}
            rec["parts"][part][g] = row
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(rec, f, indent=2)
    prof = dict(driver="GTiff", dtype="uint8", count=1, width=cls.shape[1], height=cls.shape[0], crs=mcrs,
                transform=mtr, nodata=255, compress="deflate")
    with rasterio.open(os.path.splitext(args.out)[0] + "_call.tif", "w", **prof) as dst:
        dst.write(call, 1)
    for part, groups_ in rec["parts"].items():
        print(part)
        for g, r in groups_.items():
            if r["pixels"]:
                ppl = "" if "people" not in r else "  people " + ", ".join(f"{k} {v:.0f}" for k, v in r["people"].items())
                print(f"  {g:38s} brighter {r['brighter']:.0%}  darker {r['darker']:.0%}  no change {r['no_change']:.0%}{ppl}")


if __name__ == "__main__":
    sys.exit(main())
