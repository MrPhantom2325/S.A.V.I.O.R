"""Our water depth on Silchar roads vs the depth PWRD reported for each road (ASDMA, 30 June 2022).

ASDMA's daily report of 30 June 2022 lists Silchar roads under water "as on 29.06.2022", from the
PWRD Silchar & Udharbond Territorial Road Division, each with length affected (km) and depth of
submergence (m). We find each road in OpenStreetMap (as of 28 June 2022, Overpass), sample our
depth along it every ~5 m (Sentinel-1 map of 28 June, FABDEM, town streets at the gauge level),
and compare: is the road wet in our map, and how deep.

Usage: python road_depth_check.py --map M.tif --urban U.tif --dem FABDEM.tif --level 20.39
       --out out.json [--osm cache.json]
"""
import argparse
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy.stats import spearmanr

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "Clustering"))
import sar_scenes  # noqa: E402

# name in the report: (length affected km, depth m, OSM name pattern)
ASDMA_ROADS = {
    "Public School Road": (0.80, 1.50, r"public school"),
    "Old Lakhipur Road": (4.70, 2.00, r"old lakhipur"),
    "Jail Road": (0.40, 0.80, r"\bjail\b"),
    "Pachaia Mia Road": (0.48, 1.00, r"pach[ae]i?y?a"),
    "Shiv Colony Road": (0.90, 0.50, r"shi[vb]\s*colony"),
    "Silchar Kalain Road": (1.00, 0.60, r"kalain"),
    "Bilpar Road": (0.90, 1.50, r"bilpar"),
    "Graveyard Road": (0.30, 1.50, r"graveyard|kabarsthan|cemetery"),
    "Water Works Road": (0.30, 1.50, r"water\s*works"),
    "U K Sarani": (0.40, 1.50, r"u\.?\s*k\.?\s*sarani"),
    "Sasan Road": (0.40, 1.00, r"sasan|shashan|smashan|shamshan"),
    "Radhamadhab Road": (1.30, 1.00, r"radha\s*madh?a[bv]"),
    "Ice-cream Factory Road": (0.15, 1.50, r"ice.?cream"),
}
BBOX = (24.76, 92.74, 24.86, 92.85)   # s, w, n, e around Silchar town
OVERPASS = "https://overpass-api.de/api/interpreter"


def fetch_osm(cache):
    if cache and os.path.exists(cache):
        return json.load(open(cache))
    q = (f'[out:json][timeout:120][date:"2022-06-28T00:00:00Z"];'
         f'way["highway"]["name"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});out geom;')
    for k in range(5):
        try:
            req = urllib.request.Request(OVERPASS, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "flood-research-script"})
            d = json.load(urllib.request.urlopen(req, timeout=180))
            if cache:
                json.dump(d, open(cache, "w"))
            return d
        except Exception as e:  # Overpass is often busy: back off and retry
            print("overpass retry", k, e)
            time.sleep(20 * (k + 1))
    raise SystemExit("Overpass unavailable")


def densify(coords, step_m=5.0):
    out = []
    for (x0, y0), (x1, y1) in zip(coords, coords[1:]):
        d = math.hypot((x1 - x0) * 111320 * math.cos(math.radians(y0)), (y1 - y0) * 110540)
        n = max(1, int(d / step_m))
        out += [(x0 + (x1 - x0) * t / n, y0 + (y1 - y0) * t / n) for t in range(n)]
    return out + [coords[-1]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument("--urban", required=True)
    ap.add_argument("--dem", required=True)
    ap.add_argument("--level", type=float, default=20.39, help="town water level, m (gauge at the pass)")
    ap.add_argument("--osm", default=None, help="cache file for the Overpass result")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with rasterio.open(a.map) as s:
        m, tr, crs = s.read(1), s.transform, s.crs
    dem = np.full(m.shape, np.nan, np.float32)
    with rasterio.open(a.dem) as d:
        reproject(rasterio.band(d, 1), dem, dst_transform=tr, dst_crs=crs, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
    urb = np.zeros(m.shape, np.uint8)
    with rasterio.open(a.urban) as u:
        reproject(rasterio.band(u, 1), urb, dst_transform=tr, dst_crs=crs, resampling=Resampling.nearest)
    flood, perm, urban = (m == 1) | (urb == 1), m == 2, urb == 1
    px_m = abs(tr.a) * 111320 * math.cos(math.radians(24.8))
    res = {"level_m": a.level, "roads": []}
    for lvl_name, lvl in (("gauge", a.level), ("low", 20.0), ("high", 21.5)):
        depth, _ = sar_scenes._depth_cm(flood, perm, dem, px_m, urban=urban, urban_level_m=lvl)
        depth = np.where(flood, depth, 0.0) / 100.0
        res[f"depth_{lvl_name}"] = depth
    osm = fetch_osm(a.osm)
    ways = [w for w in osm["elements"] if w.get("type") == "way" and "geometry" in w]
    inv = ~tr
    for name, (km, d_rep, pat) in ASDMA_ROADS.items():
        hit = [w for w in ways if re.search(pat, w["tags"].get("name", ""), re.I)]
        pts = [p for w in hit for p in densify([(g["lon"], g["lat"]) for g in w["geometry"]])]
        row = {"road": name, "asdma_km": km, "asdma_depth_m": d_rep, "osm_ways": len(hit),
               "osm_names": sorted({w["tags"]["name"] for w in hit}), "osm_km": None}
        if pts:
            cols, rows = zip(*[inv * p for p in pts])
            r = np.clip(np.array(rows, int), 0, m.shape[0] - 1)
            c = np.clip(np.array(cols, int), 0, m.shape[1] - 1)
            row["osm_km"] = round(len(pts) * 5 / 1000, 2)
            g_ = dem[r, c]
            row["fabdem_ground_median_m"] = round(float(np.nanmedian(g_)), 2)
            # the water level the reported depth implies on this terrain model
            row["implied_level_m"] = round(row["fabdem_ground_median_m"] + d_rep, 2)
            for k in ("gauge", "low", "high"):
                dd = res[f"depth_{k}"][r, c]
                row[f"wet_share_{k}"] = round(float((dd > 0).mean()), 3)
                row[f"ours_median_wet_m_{k}"] = round(float(np.median(dd[dd > 0])), 2) if (dd > 0).any() else 0.0
        res["roads"].append(row)
        print(f"{name:24s} ASDMA {d_rep:.1f} m  OSM ways {len(hit):2d}  "
              + (f"wet {row['wet_share_gauge']:.0%}  ours {row['ours_median_wet_m_gauge']:.2f} m  ground "
                  f"{row['fabdem_ground_median_m']:.2f} m  implied level {row['implied_level_m']:.2f} m"
                  if pts else "not found"))
    for k in ("gauge", "low", "high"):
        del res[f"depth_{k}"]
    found = [r for r in res["roads"] if r["osm_km"]]
    res["n_found"] = len(found)
    if len(found) >= 4:
        x = [r["asdma_depth_m"] for r in found]
        y = [r["ours_median_wet_m_gauge"] for r in found]
        rho, p = spearmanr(x, y)
        res.update(spearman=float(rho), p=float(p),
                   mean_abs_err_m=round(float(np.mean(np.abs(np.array(x) - np.array(y)))), 2),
                   length_weighted_wet_share=round(float(sum(r["wet_share_gauge"] * r["osm_km"] for r in found)
                                                         / sum(r["osm_km"] for r in found)), 3))
        print(f"{len(found)} roads found; wet share (length-weighted) {res['length_weighted_wet_share']:.0%}; "
              f"depth Spearman {rho:.2f} (p {p:.3f}), mean abs error {res['mean_abs_err_m']} m")
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
