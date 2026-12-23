"""Score the Silchar coherence rule in Sivasagar, July 2026. Written before any coherence value was read; rules in town_sivasagar/protocol.md.

Per path: control drop = baseline pair - control pair (no flood in either), flood drop = control pair - flood pair.
Silchar's cut-off and pixel rules: built-up (WorldCover 50), earlier pair >= 0.3, 5x5 mean, flags widened by one pixel.
Roads: the main closure stretches of town_closures_sivasagar.py, sampled every 3 m; points without data count as not flagged.
Pass, per path: flood >= 30% of the length and control <= 15%. Confirmed only if both paths pass.
"""
import json
import sys
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject
from scipy import ndimage

IN, ROADS, WC = (Path(p) for p in sys.argv[1:4])   # folder with *_corr_crop.tif, closure_points.json, folder with WorldCover tiles
CUT = json.loads(Path("results/flood/phase1d/town_coherence.json").read_text())["cut"]
W, S, E, N, d = 94.60, 26.96, 94.665, 27.008, 1e-4; tr = from_origin(W, N, d, d); sh = (round((N - S) / d), round((E - W) / d))


def warp(f, how, nod=None):
    out = np.full(sh, np.nan, np.float32)
    with rasterio.open(f) as s:
        reproject(rasterio.band(s, 1), out, src_nodata=nod if s.nodata is None else s.nodata, dst_nodata=np.nan, dst_transform=tr, dst_crs="EPSG:4326", resampling=how)
    return out


def coh(k):
    x = warp(IN / f"{k}_corr_crop.tif", Resampling.bilinear, 0); ok = np.isfinite(x) & (x > 0); n = ndimage.uniform_filter(ok.astype(np.float32), 5)
    return np.where(n > .5, ndimage.uniform_filter(np.where(ok, x, 0), 5) / np.maximum(n, 1e-6), np.nan)


wc = np.full(sh, np.nan)
for f in WC.glob("*.tif"):
    wc = np.where(np.isfinite(wc), wc, warp(f, Resampling.nearest))
built = wc == 50; pts = json.loads(ROADS.read_text()); out = dict(cut=CUT)
rc = np.array([(int((N - la) / d), int((lo - W) / d)) for la, lo in pts])
for p in ("siv70", "siv143"):
    c = {k: coh(f"{p}_{k}") for k in ("baseline", "control", "flood")}; r = {}
    for tag, a, b in (("control", "baseline", "control"), ("flood", "control", "flood")):
        see = built & np.isfinite(c[a]) & np.isfinite(c[b]); f = see & (c[a] >= .3) & (c[a] - c[b] >= CUT); q = ndimage.binary_dilation(f, np.ones((3, 3)))
        r[tag] = dict(road_share=round(float(q[tuple(rc.T)].mean()), 3), built_share=round(float(f[built].mean()), 3), seen_built=round(float(see[built].mean()), 3),
                      median_before=round(float(np.nanmedian(c[a][built])), 3), median_after=round(float(np.nanmedian(c[b][built])), 3))
    r["pass"] = r["flood"]["road_share"] >= .30 and r["control"]["road_share"] <= .15; out[p] = r
out["confirmed"] = out["siv70"]["pass"] and out["siv143"]["pass"]
Path("results/flood/phase1d/town_sivasagar/coherence.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
