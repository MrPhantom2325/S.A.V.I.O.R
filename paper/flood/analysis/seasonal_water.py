"""Normal-monsoon ("seasonal") water layer, and how much of our over-marking it explains (plan L3.1).

Copernicus GFM does not count water that is normally there in that month (its reference water),
while our map calls everything that is wet now and dry in the pre-monsoon reference "flood". Much of
our extra flood is monsoon paddy and channels (landcover/). This script builds the same kind of
reference from Sentinel-1 itself, fixed before scoring:

  - every Sentinel-1 RTC scene (Planetary Computer "sentinel-1-rtc") over the event box in
    June-July of the other years 2017-2025 (the event's own year left out), any orbit, footprint
    covering >= 95% of the box;
  - per scene, water = VH gamma0 < T dB (T = -23 fixed beforehand; -21 / -25 as sensitivity);
  - frequency = wet scenes / valid scenes per pixel; "seasonal water" = frequency >= 0.5
    (0.3 / 0.7 as sensitivity): wet in at least half of all June-July looks over eight years.

Then every Phase 1e pass's GFM agreement raster (1 both, 2 ours only, 3 GFM only, 0 neither,
255 not compared) is re-scored with our flood on seasonal water relabelled as seasonal (not flood),
alone and together with the WorldCover-water relabel already adopted.

Usage: python seasonal_water.py --passes DIR --event silchar2022 --out-dir D
"""
import argparse
import glob
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.enums import Resampling
from shapely.geometry import box, shape

sys.path.insert(0, os.path.dirname(__file__))
import landcover_filter as lf  # noqa: E402
import urban_flood as uf  # noqa: E402

T_DB = (-21.0, -23.0, -25.0)
FREQ = (0.3, 0.5, 0.7)
YEARS = range(2017, 2026)


def scenes(bbox, year_out):
    out = []
    for y in YEARS:
        if y == year_out:
            continue
        body = json.dumps({"collections": ["sentinel-1-rtc"], "bbox": list(bbox),
                           "datetime": f"{y}-06-01/{y}-07-31", "limit": 200}).encode()
        for f in uf._get(f"{uf.STAC}/search", body)["features"]:
            cover = shape(f["geometry"]).intersection(box(*bbox)).area / box(*bbox).area
            if cover >= 0.95 and "vh" in f["assets"]:
                out.append((y, f["id"], f["assets"]["vh"]["href"]))
    return out


def build(like, year_out, out_dir, tag):
    with rasterio.open(like) as s:
        shp, tr, crs, b, prof = s.shape, s.transform, s.crs, s.bounds, s.profile
    bbox = (b.left, b.bottom, b.right, b.top)
    sc = scenes(bbox, year_out)
    print(f"{tag}: {len(sc)} June-July scenes in {min(s[0] for s in sc)}-{max(s[0] for s in sc)} "
          f"(event year {year_out} left out)", flush=True)
    wet = {t: np.zeros(shp, np.uint16) for t in T_DB}
    valid = np.zeros(shp, np.uint16)
    per_year = {}
    for i, (y, sid, href) in enumerate(sc):
        try:
            vh = uf.on_grid(uf._signed(href), shp, tr, crs, Resampling.average)
        except Exception as e:  # a missing or unreadable asset: skip the scene, say so
            print(f"  skip {sid}: {e}", flush=True)
            continue
        ok = np.isfinite(vh) & (vh > 0)
        db = np.where(ok, 10 * np.log10(np.where(ok, vh, 1)), np.nan)
        valid += ok
        for t in T_DB:
            wet[t] += ok & (db < t)
        per_year[y] = per_year.get(y, 0) + 1
        if (i + 1) % 10 == 0:
            print(f"  {i + 1}/{len(sc)} scenes read", flush=True)
    freq = {t: np.where(valid > 0, wet[t] / np.maximum(valid, 1), np.nan) for t in T_DB}
    prof.update(dtype="uint8", nodata=255, compress="deflate", count=1)
    for t in T_DB:
        with rasterio.open(os.path.join(out_dir, f"seasonal_freq_{tag}_T{int(-t)}.tif"), "w", **prof) as d:
            d.write(np.where(np.isfinite(freq[t]), np.round(freq[t] * 250), 255).astype(np.uint8), 1)
    meta = {"event": tag, "year_left_out": year_out, "n_scenes": int(sum(per_year.values())),
            "scenes_per_year": per_year, "min_valid_looks": int(valid[valid > 0].min()) if (valid > 0).any() else 0,
            "median_valid_looks": float(np.median(valid[valid > 0])) if (valid > 0).any() else 0}
    return freq, meta


def score_passes(root, ev, freq, wc_cache):
    rows = {}
    for ag in sorted(glob.glob(os.path.join(root, ev, "2*", "gfm_agreement_*.tif"))):
        date = ag.split(os.sep)[-2]
        with rasterio.open(ag) as s:
            a, tr, crs, b = s.read(1), s.transform, s.crs, s.bounds
        if a.shape != next(iter(freq.values())).shape:
            print(f"  {date}: grid differs from the seasonal layer, skipped")
            continue
        if "wc" not in wc_cache:
            wc_cache["wc"] = lf.worldcover(a.shape, tr, crs, b)
        wc = wc_cache["wc"]
        v, g, o = a != 255, np.isin(a, (1, 3)), np.isin(a, (1, 2))
        row = {"base": lf.score(o, g, v), "minus_wc_water": lf.score(o & (wc != lf.WATER), g, v)}
        only = (a == 2) & v
        for t in T_DB:
            for fq in FREQ:
                sea = np.nan_to_num(freq[t]) >= fq
                k = f"T{int(-t)}_f{fq:g}"
                row[f"minus_seasonal_{k}"] = lf.score(o & ~sea, g, v)
                row[f"minus_seasonal_and_wc_water_{k}"] = lf.score(o & ~sea & (wc != lf.WATER), g, v)
                row[f"ours_only_on_seasonal_{k}"] = float((only & sea).sum() / max(only.sum(), 1))
                row[f"both_on_seasonal_{k}"] = float((a == 1)[sea].sum() / max((a == 1).sum(), 1))
        m = row["minus_seasonal_and_wc_water_T23_f0.5"]
        print(f"  {ev} {date}: IoU {row['base']['iou']:.3f} -> {row['minus_wc_water']['iou']:.3f} (WC water) -> "
              f"{m['iou']:.3f} (+ seasonal), area x{row['base']['area_ratio']:.2f} -> x{m['area_ratio']:.2f}, "
              f"recall {row['base']['recall']:.3f} -> {m['recall']:.3f}; "
              f"ours-only on seasonal {row['ours_only_on_seasonal_T23_f0.5']:.0%}", flush=True)
        rows[date] = row
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--passes", required=True, help="Phase 1e results folder (<event>/<date>/gfm_agreement_*.tif)")
    ap.add_argument("--event", required=True, help="e.g. silchar2022 (the year is read from the name)")
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    like = sorted(glob.glob(os.path.join(a.passes, a.event, "2*", "gfm_agreement_*.tif")))[0]
    year = int("".join(ch for ch in a.event if ch.isdigit())[:4])
    freq, meta = build(like, year, a.out_dir, a.event)
    rows = score_passes(a.passes, a.event, freq, {})
    json.dump({"meta": meta, "passes": rows}, open(os.path.join(a.out_dir, f"seasonal_{a.event}.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
