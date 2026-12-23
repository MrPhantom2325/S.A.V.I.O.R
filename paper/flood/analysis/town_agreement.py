"""Do radar coherence loss and the 27 June 2022 optical image mark the same places in Silchar? Independent sensors, cut-offs as already fixed.

Built-up pixels of the town core (92.76-92.83 E, 24.79-24.85 N), 10 m, clear in the image. Optical wet = MNDWI change over its cut-off (town_optical.py; accepted by
town_optical_control.py). Radar = coherence drop over 0.2916: path 41 (4-16 Jun minus 16-28 Jun) and path 77 (25 May-6 Jun minus 6-18 Jun). Reported: share wet where radar
flags and where it does not, their ratio, AUC of the coherence drop, and the same per 250 m block. Descriptive; no rule depends on it.
"""
import json
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from sklearn.metrics import roc_auc_score

import town_coherence as C
import town_optical as O

C.DVV["silchar77"] = C.DVV["silchar"]; dvv, tr, sh = C.grid("silchar"); built = np.isfinite(dvv); cut = json.loads(Path("results/flood/phase1d/town_coherence.json").read_text())["cut"]
opt = np.full(sh, np.nan, np.float32); reproject((O.fl["mndwi"] - O.dry["mndwi"]).astype(np.float32), opt, src_transform=O.tr, src_crs=O.crs, src_nodata=np.nan, dst_transform=tr, dst_crs="EPSG:4326", dst_nodata=np.nan, resampling=Resampling.bilinear)
c0, r0 = ~tr * (92.76, 24.85); c1, r1 = ~tr * (92.83, 24.79); s = np.s_[int(r0):int(r1), int(c0):int(c1)]; wet = opt[s] >= O.out["mndwi"]["cut"]; out = {}
for n, t, a, b in (("path 41", "silchar", "before", "during"), ("path 77", "silchar77", "early", "before")):
    x, y = C.coh(t, a)[s], C.coh(t, b)[s]; ok = built[s] & np.isfinite(opt[s]) & (x >= .3) & np.isfinite(y); d = x - y; f = d >= cut
    A, W = f[ok], wet[ok]; k = 25; H, V = (ok.shape[0] // k, ok.shape[1] // k); B = lambda m: m[:H * k, :V * k].reshape(H, k, V, k).sum((1, 3))
    m = B(ok) >= 100; p, q = B(f & ok)[m] / B(ok)[m], B(wet & ok)[m] / B(ok)[m]
    out[n] = dict(pixels=int(ok.sum()), radar_flagged=round(float(A.mean()), 3), optical_wet=round(float(W.mean()), 3), wet_where_flagged=round(float(W[A].mean()), 3), wet_where_not=round(float(W[~A].mean()), 3),
                  auc=round(float(roc_auc_score(W, d[ok])), 3), blocks=int(m.sum()), block_corr=round(float(np.corrcoef(p, q)[0, 1]), 3)); print(n, out[n])
Path("results/flood/phase1d/town_agreement.json").write_text(json.dumps(out, indent=1))
