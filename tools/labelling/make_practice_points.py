"""Candidates for the labelling guide and practice page. Picked from Sentinel-2 alone (water and plant indices on the flood date and in the dry season).
No flood map, ours or Copernicus, is opened. Every candidate is at least 2 km from all real points (600 + 147). A person or Claude then keeps the clear ones by eye.
Usage: make_practice_points.py --out-dir datasets_used/03_flood_maps/labelling_practice   then make_pictures.py --dir (same)
"""
import argparse
import csv
import os

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from rasterio.warp import transform
from scipy import ndimage

ap = argparse.ArgumentParser(); ap.add_argument("--out-dir", required=True); ap.add_argument("--each", type=int, default=3); a = ap.parse_args(); os.makedirs(a.out_dir, exist_ok=True)
REAL = [(float(r["lon"]), float(r["lat"]), r["s2_id"], r["dry_id"], r["s2_date"], r["event"]) for f in ("results/flood/labels/points_key.csv", "datasets_used/03_flood_maps/labelling_roads/points_key.csv") for r in csv.DictReader(open(f))]
tile = lambda i: i.split("_")[4]  # noqa: E731
pairs = sorted({(r[2], r[3], r[4], r[5]) for r in REAL if tile(r[2]) == tile(r[3])}); n = {p: sum(r[2] == p[0] for r in REAL) for p in pairs}
best = {}
for p in sorted(pairs, key=lambda p: -n[p]):   # the busiest scene of each flood date, one dry partner
    best.setdefault(p[0], p)
use, seen = [], {}
for p in sorted(best.values(), key=lambda p: -n[p]):
    if seen.get((p[3], p[2]), 0) < 1:
        use.append(p); seen[(p[3], p[2])] = 1
print("scene pairs", len(use), [(p[3], p[2], tile(p[0])) for p in use], flush=True)
cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1"); items = {i.id: i for i in cat.search(collections=["sentinel-2-l2a"], ids=sorted({x for p in use for x in p[:2]})).items()}
S = 1830   # 60 m grid of the 110 km tile


def bands(it):
    off = 1000 if float(it.properties.get("s2:processing_baseline", 0)) >= 4 else 0; out = {}
    for b in ("B03", "B04", "B08", "B11", "SCL"):
        with rasterio.open(pc.sign(it.assets[b].href)) as s:
            x = s.read(1, out_shape=(S, S)); T, crs = s.transform * s.transform.scale(s.width / S, s.height / S), s.crs
        out[b] = x if b == "SCL" else np.where(x == 0, np.nan, np.maximum(x.astype(np.float32) - off, 1) / 1e4)
    out["mndwi"] = (out["B03"] - out["B11"]) / (out["B03"] + out["B11"]); out["ndvi"] = (out["B08"] - out["B04"]) / (out["B08"] + out["B04"]); return out, T, crs


rng, rows = np.random.default_rng(5), []
for fid, did, date, ev in use:
    f, T, crs = bands(items[fid]); d, _, _ = bands(items[did]); ok = np.isin(f["SCL"], (4, 5, 6, 7)) & np.isin(d["SCL"], (4, 5, 6, 7))
    near = lambda m, k=3: ndimage.minimum_filter(m.astype(np.uint8), k) > 0  # noqa: E731   whole 180 m patch
    clear = ndimage.uniform_filter(ok.astype(np.float32), 17) > .85
    C = {"flood": near((f["mndwi"] > .25) & (f["ndvi"] < .1) & (d["mndwi"] < -.2) & ok), "always": near((f["mndwi"] > .25) & (d["mndwi"] > .25) & ok),
         "wet_veg": near((f["ndvi"] > .3) & (f["B11"] < .11) & (f["mndwi"] > -.25) & (d["mndwi"] < -.3) & (d["B11"] > .18) & ok),
         "dry": near((f["mndwi"] < -.35) & (f["B11"] > .17) & (d["mndwi"] < -.3) & ok), "unsure": near(np.isin(f["SCL"], (8, 9))) & (ndimage.uniform_filter(np.isin(f["SCL"], (8, 9)).astype(np.float32), 9) > .7)}
    px = [~T * xy for xy in zip(*transform("EPSG:4326", crs, [r[0] for r in REAL], [r[1] for r in REAL]))]; far = np.ones((S, S), bool)
    for x, y in px:
        if -40 < x < S + 40 and -40 < y < S + 40:
            r0, c0 = int(y), int(x); far[max(r0 - 34, 0):max(r0 + 35, 0), max(c0 - 34, 0):max(c0 + 35, 0)] = False
    far[:30] = far[-30:] = False; far[:, :30] = far[:, -30:] = False
    for k, m in C.items():
        m = m & far & (clear if k != "unsure" else True); q = np.argwhere(m); got = []
        for r, c in q[rng.permutation(len(q))]:
            if len(got) == (a.each if k != "unsure" else 1):
                break
            if all(np.hypot(r - u, c - v) > 50 for u, v in got):
                got.append((r, c)); (lo,), (la,) = transform(crs, "EPSG:4326", [(T * (c + .5, r + .5))[0]], [(T * (c + .5, r + .5))[1]])
                rows.append(dict(id="", expected=k, event=ev, s2_date=date, lon=round(lo, 6), lat=round(la, 6), s2_id=fid, dry_id=did))
        print(ev, date, k, len(q), len(got), flush=True)
rows = [rows[i] for i in rng.permutation(len(rows))]
with open(a.out_dir + "/points_key.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, list(rows[0])); w.writeheader(); w.writerows(r | dict(id=f"C{i + 1:03d}") for i, r in enumerate(rows))
print("candidates", len(rows))
