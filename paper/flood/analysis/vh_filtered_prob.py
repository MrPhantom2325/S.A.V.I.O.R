"""Write a copy of a pass's prob_u8 map with the fixed VH cut-off applied inside one routing scene (plan L3).

Our flood pixels (class 1) whose 5-pixel mean VH is not below -16.5 dB get probability 0; everything else,
and any pixel without radar data, stays as it was. The raster keeps its size and grid, so
uncertain_routing_eval.py reads it exactly like the original.

Usage: python vh_filtered_prob.py --pass-dir D (--key SCENE | --bbox W,S,E,N) --out-dir O
"""
import argparse
import datetime as dt
import glob
import gzip
import json
import os

import numpy as np
import rasterio
from optical_filter import catalog
from rasterio.windows import Window, from_bounds
from rasterio.windows import transform as wtransform
from scipy.ndimage import uniform_filter
from vh_cutoff_passes import CUT, cells

ap = argparse.ArgumentParser()
ap.add_argument("--pass-dir", required=True)
ap.add_argument("--key", default="", help="routing scene whose area is filtered")
ap.add_argument("--bbox", default=None, help="W,S,E,N instead of a scene: writes the filtered class map (for circle_check.py)")
ap.add_argument("--out-dir", required=True)
a = ap.parse_args()
map_f = glob.glob(os.path.join(a.pass_dir, "*_disaster_map_geo.tif"))[0]
prob_f = glob.glob(os.path.join(a.pass_dir, "*_prob_u8.tif"))[0]
out = os.path.join(a.out_dir, os.path.basename(prob_f).replace("_prob_u8", "_vhcut_prob_u8"))
if a.bbox:
    out = os.path.join(a.out_dir, os.path.basename(map_f).replace("_disaster_map", "_vhcut_disaster_map"))
if os.path.exists(out):
    raise SystemExit
if a.bbox:
    w, s, e, n = map(float, a.bbox.split(","))
else:
    with gzip.open(f"Clustering/scenes/{a.key}.json.gz", "rt") as fh:
        w, s, e, n = json.load(fh)["meta"]["bbox"]
with rasterio.open(map_f) as m, rasterio.open(prob_f) as p:
    assert m.crs.to_epsg() == 4326 and m.transform == p.transform and m.shape == p.shape
    src = m if a.bbox else p
    prof, prob = src.profile, src.read(1)
    win = from_bounds(w - .003, s - .003, e + .003, n + .003, m.transform).round_offsets().round_lengths()
    win = win.intersection(Window(0, 0, m.width, m.height))
    cls, tr = m.read(1, window=win), wtransform(win, m.transform)
t = dt.datetime.strptime([x for x in os.path.basename(map_f).split("_") if len(x) == 15 and x[8] == "T"][0], "%Y%m%dT%H%M%S")
z = "%Y-%m-%dT%H:%M:%SZ"
v = np.zeros(cls.shape, np.float32)
items = list(catalog().search(collections=["sentinel-1-rtc"], bbox=[w, s, e, n], datetime=f"{t - dt.timedelta(seconds=90):{z}}/"
                              f"{t + dt.timedelta(seconds=90):{z}}").items())
for it in items:
    x = cells(it.assets["vh"].href, (w - .005, s - .005, e + .005, n + .005), cls.shape, tr, "EPSG:4326")
    v = np.where(x > 0, x, v)
good = uniform_filter((v > 0).astype(np.float32), 5)
with np.errstate(divide="ignore", invalid="ignore"):
    db = 10 * np.log10(uniform_filter(v, 5) / good)
drop = (cls == 1) & (good > 0) & (db >= CUT)
if items:
    sub = prob[win.toslices()]
    sub[drop & (sub != 255)] = 0  # dry, or probability 0
    os.makedirs(a.out_dir, exist_ok=True)
    with rasterio.open(out + ".tmp", "w", **prof) as d:
        d.write(prob, 1)
    os.rename(out + ".tmp", out)
print(os.path.basename(a.pass_dir.rstrip("/")), a.key, "rtc", len(items), "radar cover", round(float((good > 0).mean()), 3),
      "flood share", round(float((cls == 1).mean()), 3), "removed share of flood", round(float(drop.sum() / max((cls == 1).sum(), 1)), 3))
