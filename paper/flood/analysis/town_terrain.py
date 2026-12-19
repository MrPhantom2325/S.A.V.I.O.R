"""Is Silchar's street level too high in FABDEM because of leftover buildings? (plan L4)

FABDEM puts Silchar's town streets at 21-24 m, above the river gauge (20.4 m at the 28 June 2022 pass)
and the flood edge outside town (20.3 m), and the ASDMA-reported street depths imply water levels that
disagree by 3 m (road_depth/). FABDEM removes buildings with a model trained mostly outside South Asia,
so dense towns may keep part of the building height.

Test, with Google Open Buildings 2.5D Temporal (2022, 4 m: building presence and height; Phase 1g):
  1. Per FABDEM cell (~30 m): built fraction (share of 4 m pixels with presence >= 0.5) and mean
     building height. Open-ground reference = the p-th percentile of FABDEM over cells with built
     fraction < 0.15 within R m (p = 25, R = 400 fixed beforehand; p 10/50, R 250/800 as sensitivity).
     Excess = FABDEM - reference. If buildings were left in, excess rises with built fraction / height.
  2. Corrected town terrain: in built cells (fraction >= 0.15), ground = min(FABDEM, reference).
  3. Check on the 5 ASDMA roads found in OpenStreetMap: ground along each road, level implied by the
     reported depth (ground + depth). A right terrain should bring the implied levels together and
     near the gauge (20.39 m); also the depth at the gauge level vs the reported depth.
No parameter is fitted to the reported depths, so nothing has to be held out.

Usage: python town_terrain.py --buildings DIR --dem FABDEM.tif --osm cache.json --out-dir D
"""
import argparse
import glob
import json
import math
import os
import re
import sys

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.warp import Resampling, reproject
from rasterio.windows import from_bounds
from scipy import ndimage
from scipy.stats import spearmanr

sys.path.insert(0, os.path.dirname(__file__))
import road_depth_check as rd  # noqa: E402

GAUGE = 20.39
W, S, E, N = 92.74, 24.76, 92.85, 24.86
OPEN_FRAC = 0.15


def load(dem_path, bdir):
    with rasterio.open(dem_path) as d:
        win = from_bounds(W, S, E, N, d.transform).round_offsets().round_lengths()
        dem = d.read(1, window=win).astype(np.float32)
        tr, crs = d.window_transform(win), d.crs
        if d.nodata is not None:
            dem[dem == d.nodata] = np.nan
    srcs = [rasterio.open(f) for f in sorted(glob.glob(os.path.join(bdir, "buildings_*.tif")))]
    arr, btr = merge(srcs, nodata=np.nan)
    h, p = np.nan_to_num(arr[0], nan=0, neginf=0, posinf=0), np.nan_to_num(arr[1], nan=0, neginf=0, posinf=0)
    frac = np.full(dem.shape, np.nan, np.float32)
    hgt = np.full(dem.shape, np.nan, np.float32)
    reproject((p >= 0.5).astype(np.float32), frac, src_transform=btr, src_crs=srcs[0].crs, dst_transform=tr,
              dst_crs=crs, resampling=Resampling.average)
    reproject(np.where(p >= 0.5, h, 0).astype(np.float32), hgt, src_transform=btr, src_crs=srcs[0].crs,
              dst_transform=tr, dst_crs=crs, resampling=Resampling.average)
    return dem, frac, hgt, tr, crs


def reference(dem, frac, px_m, radius_m, pct):
    """p-th percentile of FABDEM over open cells within radius_m of every cell."""
    r = max(1, int(round(radius_m / px_m)))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    fp = (xx ** 2 + yy ** 2) <= r * r
    open_dem = np.where((frac < OPEN_FRAC) & np.isfinite(dem), dem, np.nan)
    return ndimage.generic_filter(open_dem, lambda v: np.nanpercentile(v, pct) if np.isfinite(v).sum() >= 5 else np.nan,
                                  footprint=fp, mode="constant", cval=np.nan)


def road_points(osm, tr, shape):
    ways = [w for w in osm["elements"] if w.get("type") == "way" and "geometry" in w]
    inv, out = ~tr, {}
    for name, (km, d_rep, pat) in rd.ASDMA_ROADS.items():
        hit = [w for w in ways if re.search(pat, w["tags"].get("name", ""), re.I)]
        pts = [p for w in hit for p in rd.densify([(g["lon"], g["lat"]) for g in w["geometry"]])]
        pts = [p for p in pts if W <= p[0] <= E and S <= p[1] <= N]
        if not pts:
            continue
        cols, rows = zip(*[inv * p for p in pts])
        out[name] = (d_rep, np.clip(np.array(rows, int), 0, shape[0] - 1), np.clip(np.array(cols, int), 0, shape[1] - 1))
    return out


def road_table(ground, roads):
    rows = []
    for name, (d_rep, r, c) in roads.items():
        g = float(np.nanmedian(ground[r, c]))
        rows.append({"road": name, "asdma_depth_m": d_rep, "ground_m": round(g, 2), "implied_level_m": round(g + d_rep, 2),
                     "depth_at_gauge_m": round(max(0.0, GAUGE - g), 2)})
    lv = np.array([x["implied_level_m"] for x in rows])
    err = np.array([x["depth_at_gauge_m"] - x["asdma_depth_m"] for x in rows])
    return {"roads": rows, "implied_level_median_m": round(float(np.median(lv)), 2),
            "implied_level_spread_m": round(float(lv.max() - lv.min()), 2), "implied_level_sd_m": round(float(lv.std()), 2),
            "median_minus_gauge_m": round(float(np.median(lv)) - GAUGE, 2),
            "depth_mae_at_gauge_m": round(float(np.mean(np.abs(err))), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", required=True)
    ap.add_argument("--dem", required=True)
    ap.add_argument("--osm", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    dem, frac, hgt, tr, crs = load(a.dem, a.buildings)
    px_m = abs(tr.a) * 111320 * math.cos(math.radians(24.81))
    roads = road_points(json.load(open(a.osm)), tr, dem.shape)
    built = frac >= OPEN_FRAC
    res = {"cells": int(np.isfinite(dem).sum()), "built_cells": int(built.sum()), "px_m": round(px_m, 1),
           "fabdem": road_table(dem, roads), "settings": {}}
    road_frac = {n: float(np.mean(frac[r, c])) for n, (_, r, c) in roads.items()}
    road_hgt = {n: float(np.mean(hgt[r, c])) for n, (_, r, c) in roads.items()}
    res["road_built_fraction"] = {k: round(v, 2) for k, v in road_frac.items()}
    res["road_mean_building_height_m"] = {k: round(v, 2) for k, v in road_hgt.items()}
    print(f"{res['built_cells']} of {res['cells']} cells built (>= {OPEN_FRAC:.0%}); px {px_m:.0f} m")
    print("FABDEM as is:", {k: res["fabdem"][k] for k in res["fabdem"] if k != "roads"})
    for pct in (10, 25, 50):
        for rad in (250, 400, 800):
            ref = reference(dem, frac, px_m, rad, pct)
            exc = dem - ref
            ok = np.isfinite(exc)
            rho_f = spearmanr(frac[ok], exc[ok])[0]
            rho_h = spearmanr(hgt[ok], exc[ok])[0]
            bins = {}
            for lo, hi in ((0, .15), (.15, .3), (.3, .5), (.5, 1.01)):
                m = ok & (frac >= lo) & (frac < hi)
                bins[f"{lo:g}-{hi:g}"] = round(float(np.median(exc[m])), 2) if m.any() else None
            ground = np.where(built & np.isfinite(ref), np.minimum(dem, ref), dem)
            k = f"p{pct}_r{rad}"
            res["settings"][k] = {"spearman_excess_vs_built_fraction": round(float(rho_f), 3),
                                  "spearman_excess_vs_building_height": round(float(rho_h), 3),
                                  "median_excess_by_built_fraction_m": bins, "corrected": road_table(ground, roads)}
            c = res["settings"][k]["corrected"]
            print(f"{k}: rho(excess, built frac) {rho_f:+.2f}, rho(excess, height) {rho_h:+.2f}, excess by frac {bins}; "
                  f"roads: implied level median {c['implied_level_median_m']} spread {c['implied_level_spread_m']} m, "
                  f"depth MAE at gauge {c['depth_mae_at_gauge_m']} m", flush=True)
            if k == "p25_r400":
                prof = {"driver": "GTiff", "height": dem.shape[0], "width": dem.shape[1], "count": 1, "dtype": "float32",
                        "crs": crs, "transform": tr, "nodata": np.nan, "compress": "deflate"}
                with rasterio.open(os.path.join(a.out_dir, "silchar_town_ground_p25_r400.tif"), "w", **prof) as d:
                    d.write(ground.astype(np.float32), 1)
    json.dump(res, open(os.path.join(a.out_dir, "town_terrain_silchar2022.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
