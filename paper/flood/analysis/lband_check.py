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

Pipeline use (--index, --s1-date): picks the ALOS-2 pass closest to the Sentinel-1 date
within +-3 days and, as reference, all passes on the same path in the dry months (Jan-Apr),
from the index.json the Earth Engine notebook writes. Writes a confidence layer for every
flood pixel of the map (classes 1 and 3):
  1 confirmed (L-band darker or brighter), 2 unconfirmed (no change), 3 unchecked (no data).
L-band labels, it never deletes: it catches only about half of real flood.
With --gfm-time the share of each tier that Copernicus GFM also calls flood is reported.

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


def _mosaic(paths):
    """HH (linear) of one pass that may come as several frames: first valid value wins."""
    out, tr, crs = hh_linear(paths[0])
    for p in paths[1:]:
        a, atr, _ = hh_linear(p)
        if a.shape != out.shape or atr != tr:
            b = np.full(out.shape, np.nan)
            reproject(a, b, src_transform=atr, src_crs=crs, dst_transform=tr, dst_crs=crs,
                      src_nodata=np.nan, dst_nodata=np.nan, resampling=Resampling.nearest)
            a = b
        out = np.where(np.isnan(out), a, out)
    return out, tr, crs


def change_db(flood, refs):
    """flood: list of frame files of the flood pass; refs: list of such lists (or single files)."""
    flood = [flood] if isinstance(flood, str) else flood
    f, tr, crs = _mosaic(flood)
    rs = []
    for r in refs:
        a, rtr, _ = _mosaic([r] if isinstance(r, str) else r)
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


def pick_passes(index_json, area, s1_date, folder, max_days=3, dry_months=(1, 2, 3, 4)):
    """Flood pass nearest the Sentinel-1 date (within max_days) and same-path dry references."""
    from datetime import date
    items = json.load(open(index_json))[area]
    s1 = date.fromisoformat(s1_date)
    def d(x):
        return date.fromisoformat(x["date"][:10])
    near = [x for x in items if abs((d(x) - s1).days) <= max_days
            and os.path.exists(os.path.join(folder, f"alos2_{x['date']}.tif"))]   # images actually saved
    if not near:
        return None, []
    best = min(near, key=lambda x: (abs((d(x) - s1).days), x["date"]))
    path = best["props"].get("RSP_Path_Number")
    def frames(day):           # every saved frame of this path on that day
        return sorted({os.path.join(folder, f"alos2_{x['date']}.tif") for x in items
                       if x["date"][:10] == day and x["props"].get("RSP_Path_Number") == path
                       and os.path.exists(os.path.join(folder, f"alos2_{x['date']}.tif"))})
    ref_days = sorted({x["date"][:10] for x in items if x["props"].get("RSP_Path_Number") == path
                       and d(x).month in dry_months and d(x).year == s1.year})
    return frames(best["date"][:10]), [f for f in (frames(day) for day in ref_days) if f]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--map", required=True, help="canopy_check.py output (0, 1, 2, 3)")
    ap.add_argument("--flood", default=None, help="ALOS-2 image on the flood date")
    ap.add_argument("--ref", nargs="+", default=None, help="dry-season ALOS-2 images, same path")
    ap.add_argument("--index", default=None, help="index.json from the Earth Engine notebook (pipeline use)")
    ap.add_argument("--area", default=None, help="area key in index.json, e.g. assam2024")
    ap.add_argument("--s1-date", default=None, help="Sentinel-1 date YYYY-MM-DD (pipeline use)")
    ap.add_argument("--gfm-time", default=None, help="score each confidence tier against Copernicus GFM")
    ap.add_argument("--pop", action="store_true", help="also count people (HRSL)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    if args.index:
        args.flood, args.ref = pick_passes(args.index, args.area, args.s1_date, os.path.dirname(args.index) + "/" + args.area)
        if not args.flood or not args.ref:
            print("no ALOS-2 pass within 3 days (or no dry reference): every pixel unchecked")
            return 0
        print("picked", [os.path.basename(x) for x in args.flood], "refs", [[os.path.basename(x) for x in r] for r in args.ref])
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
    base = lambda x: [os.path.basename(y) for y in x] if isinstance(x, list) else os.path.basename(x)
    rec = {"flood": base(args.flood), "refs": [base(r) for r in args.ref],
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
    flood = np.isin(cls, (1, 3))
    conf = np.zeros(cls.shape, np.uint8)
    conf[flood & np.isin(call, (1, 2))] = 1
    conf[flood & (call == 0)] = 2
    conf[flood & (call == 255)] = 3
    with rasterio.open(os.path.splitext(args.out)[0] + "_confidence.tif", "w", **dict(prof, nodata=0)) as dst:
        dst.write(conf, 1)
    rec["confidence"] = {k: float((conf == v).sum() / max(flood.sum(), 1)) for k, v in
                         (("confirmed", 1), ("unconfirmed", 2), ("unchecked", 3))}
    if pop is not None:
        rec["confidence_people"] = {k: float(pop[conf == v].sum()) for k, v in
                                    (("confirmed", 1), ("unconfirmed", 2), ("unchecked", 3))}
    if args.gfm_time:
        import compare_gfm as cg
        it = cg.find_items(bbox, args.gfm_time)
        gf = cg.gfm_on_grid(it, "ensemble_flood_extent", cls.shape, mtr, mcrs)
        ex = cg.gfm_on_grid(it, "exclusion_mask", cls.shape, mtr, mcrs)
        v = (gf != 255) & (ex != 1)
        rec["gfm_agreement_by_tier"] = {}
        for part, m in (("all", np.ones_like(south)), ("north", ~south), ("south", south)):
            rec["gfm_agreement_by_tier"][part] = {
                k: float((gf[(conf == t) & v & m] == 1).mean()) if ((conf == t) & v & m).any() else None
                for k, t in (("confirmed", 1), ("unconfirmed", 2))}
        print("share of each tier Copernicus also calls flood:", rec["gfm_agreement_by_tier"])
    with open(args.out, "w") as f:
        json.dump(rec, f, indent=2)
    print("confidence:", {k: round(x, 3) for k, x in rec["confidence"].items()},
          rec.get("confidence_people", ""))
    for part, groups_ in rec["parts"].items():
        print(part)
        for g, r in groups_.items():
            if r["pixels"]:
                ppl = "" if "people" not in r else "  people " + ", ".join(f"{k} {v:.0f}" for k, v in r["people"].items())
                print(f"  {g:38s} brighter {r['brighter']:.0%}  darker {r['darker']:.0%}  no change {r['no_change']:.0%}{ppl}")


if __name__ == "__main__":
    sys.exit(main())
