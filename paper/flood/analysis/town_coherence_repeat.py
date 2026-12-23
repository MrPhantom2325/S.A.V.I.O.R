"""Score the second-orbit coherence repeat (path 77). Rule and cut-off are fixed in town_coherence_jobs.py (REPEAT), before the data arrived.
Fetches the jobs; exits 3 while any is unfinished.
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage
import town_coherence as T

if not T.fetch():
    sys.exit(3)
T.DVV["silchar77"] = T.DVV["silchar"]
cut = json.loads(Path("results/flood/phase1d/town_coherence.json").read_text())["cut"]
dvv, tr, sh = T.grid("silchar"); built = np.isfinite(dvv); c = {k: T.coh("silchar77", k) for k in ("dry", "before", "during", "after")}
c0, r0 = ~tr * (92.76, 24.85); c1, r1 = ~tr * (92.83, 24.79); box = np.zeros(sh, bool); box[int(r0):int(r1), int(c0):int(c1)] = True
P = T.roads(tr); w = np.array([p[3] for p in P]); out = dict(cut=cut)
for tag, a, b in (("control", "dry", "before"), ("flood", "before", "during"), ("after", "before", "after")):
    f = built & (c[a] >= .3) & np.isfinite(c[b]) & (c[a] - c[b] >= cut); q = ndimage.binary_dilation(f, np.ones((3, 3)))
    h = np.array([q[y, x] for y, x, *_ in P])
    out[tag] = dict(road_share=round(float(h @ w / w.sum()), 3), built_share=round(float(f[box & built].mean()), 3),
                    seen=round(float(np.isfinite(c[a] - c[b])[box & built].mean()), 3)); print(tag, out[tag])
out["confirmed"] = out["flood"]["road_share"] >= .30 and out["control"]["road_share"] <= .15; print("confirmed", out["confirmed"])
Path("results/flood/phase1d/town_coherence_repeat.json").write_text(json.dumps(out, indent=1))
