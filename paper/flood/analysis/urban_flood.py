#!/usr/bin/env python3
"""Flooded streets in built-up areas: a backscatter-increase layer (resubmission plan, option 4).

Radar water maps, ours and Copernicus GFM alike, miss floods between buildings: the pulse
bounces off the water and then a wall ("double bounce"), so a flooded street turns
brighter, not darker. This script flags built-up pixels whose VV backscatter rises
sharply from the dry scene to the flood scene, on the grid of our flood map.

Inputs, all public and read over the network (no account):
  - Sentinel-1 RTC gamma0 (Planetary Computer "sentinel-1-rtc"), pre and post, same orbit
  - ESA WorldCover 2021 (Planetary Computer "esa-worldcover"), class 50 = built-up
  - our *_disaster_map_geo.tif, used only for its grid and to skip pixels already mapped wet

Rule (fixed before looking at the validation roads; THRESHOLDS gives the sensitivity check):
  urban flood = built-up  AND  VV_post - VV_pre >= T dB  (both 5x5 mean-filtered in linear power)
                AND  not already flood or permanent water on our map

Output (--out-dir):
  urban_flood_<tag>.tif     uint8: 0 not flagged, 1 flagged at the default T, 255 outside the scene
  dvv_<tag>.tif             float32 VV change in dB on built-up pixels (NaN elsewhere)
  urban_flood_<tag>.json    flagged area per threshold, built-up area

Usage (Silchar, 28 June 2022, dry reference 12 March 2022):
  python urban_flood.py --post S1A_IW_GRDH_1SDV_20220628T115646_20220628T115711_043863_053C7E \
      --pre S1A_IW_GRDH_1SDV_20220312T115640_20220312T115705_042288_050A65 \
      --grid <...>_disaster_map_geo.tif --tag silchar2022 --out-dir results/flood/phase1d
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject
from scipy import ndimage

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
SAS = "https://planetarycomputer.microsoft.com/api/sas/v1/token/{account}/{container}"
_UA = {"User-Agent": "flood-zones-routing/1.0"}
BUILT = 50
DEFAULT_T = 3.0
THRESHOLDS = (2.0, 3.0, 4.0, 5.0)
_tokens: dict[str, str] = {}


def _get(url: str, data: bytes | None = None) -> dict:
    headers = dict(_UA, **({"Content-Type": "application/json"} if data else {}))
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=60) as r:
        return json.load(r)


def _signed(href: str) -> str:
    host, path = href.split("://", 1)[1].split("/", 1)
    key = host.split(".")[0] + "/" + path.split("/", 1)[0]
    if key not in _tokens:
        acc, cont = key.split("/")
        _tokens[key] = _get(SAS.format(account=acc, container=cont))["token"]
    return f"{href}?{_tokens[key]}"


def rtc_assets(grd_id: str) -> dict:
    item = _get(f"{STAC}/collections/sentinel-1-rtc/items/{grd_id}_rtc")
    return {p: _signed(item["assets"][p]["href"]) for p in ("vv", "vh") if p in item["assets"]}


def worldcover_hrefs(bbox) -> list[str]:
    body = json.dumps({"collections": ["esa-worldcover"], "bbox": list(bbox),
                       "query": {"esa_worldcover:product_version": {"eq": "2.0.0"}}, "limit": 10}).encode()
    return [_signed(f["assets"]["map"]["href"]) for f in _get(f"{STAC}/search", body)["features"]]


def on_grid(href: str, shape, tr, crs, resampling) -> np.ndarray:
    out = np.full(shape, np.nan, np.float32)
    with rasterio.open(href) as src:
        reproject(rasterio.band(src, 1), out, dst_transform=tr, dst_crs=crs,
                  src_nodata=src.nodata, dst_nodata=np.nan, resampling=resampling)
    return out


def flag(dvv: np.ndarray, built: np.ndarray, wet: np.ndarray, t: float) -> np.ndarray:
    return built & ~wet & np.isfinite(dvv) & (dvv >= t)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--post", required=True, help="GRD product id of the flood scene")
    ap.add_argument("--pre", required=True, help="GRD product id of the dry scene, same orbit")
    ap.add_argument("--grid", required=True, help="our *_disaster_map_geo.tif")
    ap.add_argument("--tag", required=True)
    ap.add_argument("--threshold", type=float, default=DEFAULT_T)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args(argv)

    with rasterio.open(args.grid) as g:
        cls, tr, crs, shape, prof, b = g.read(1), g.transform, g.crs, g.shape, g.profile, g.bounds
    bbox = (b.left, b.bottom, b.right, b.top)
    lin = {}
    for name, gid in (("pre", args.pre), ("post", args.post)):
        vv = on_grid(rtc_assets(gid)["vv"], shape, tr, crs, Resampling.average)
        vv = np.where(vv > 0, vv, np.nan)
        ok = np.isfinite(vv)
        num = ndimage.uniform_filter(np.where(ok, vv, 0.0), 5)          # 5x5 mean, linear power
        den = ndimage.uniform_filter(ok.astype(np.float32), 5)
        lin[name] = np.where(den > 0.5, num / np.maximum(den, 1e-6), np.nan)
        print(f"{name}: {gid}  VV valid {ok.mean():.2f}", flush=True)
    dvv = 10 * np.log10(lin["post"]) - 10 * np.log10(lin["pre"])

    wc = np.full(shape, np.nan, np.float32)
    for h in worldcover_hrefs(bbox):
        part = on_grid(h, shape, tr, crs, Resampling.mode)
        wc = np.where(np.isnan(wc), part, wc)
    built = wc == BUILT
    wet = np.isin(cls, (1, 2))
    scene = (cls != 255) & np.isfinite(dvv)

    lat_c = (b.bottom + b.top) / 2
    px_km2 = (abs(tr.a) * 111.32 * np.cos(np.radians(lat_c))) * (abs(tr.e) * 110.57)
    rec = {"tag": args.tag, "post": args.post, "pre": args.pre, "grid": os.path.basename(args.grid),
           "rule": "built-up (WorldCover 2021 class 50) & VV_post - VV_pre >= T dB & not already wet",
           "threshold_db": args.threshold,
           "built_km2": float((built & scene).sum() * px_km2),
           "built_wet_on_our_map_km2": float((built & wet & scene).sum() * px_km2),
           "dvv_built_median_db": float(np.nanmedian(dvv[built & scene & ~wet])),
           "flagged_km2": {}, "flagged_share_of_built": {}}
    for t in THRESHOLDS:
        f = flag(dvv, built, wet, t) & scene
        rec["flagged_km2"][str(t)] = float(f.sum() * px_km2)
        rec["flagged_share_of_built"][str(t)] = float(f.sum() / max((built & scene).sum(), 1))
    os.makedirs(args.out_dir, exist_ok=True)
    out = np.where(scene, flag(dvv, built, wet, args.threshold).astype(np.uint8), 255).astype(np.uint8)
    p = dict(prof, dtype="uint8", count=1, nodata=255, compress="deflate")
    with rasterio.open(os.path.join(args.out_dir, f"urban_flood_{args.tag}.tif"), "w", **p) as dst:
        dst.write(out, 1)
    p = dict(prof, dtype="float32", count=1, nodata=np.nan, compress="deflate", predictor=3)
    with rasterio.open(os.path.join(args.out_dir, f"dvv_{args.tag}.tif"), "w", **p) as dst:
        dst.write(np.where(built & scene, dvv, np.nan).astype(np.float32), 1)
    with open(os.path.join(args.out_dir, f"urban_flood_{args.tag}.json"), "w") as f:
        json.dump(rec, f, indent=2)
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    sys.exit(main())
