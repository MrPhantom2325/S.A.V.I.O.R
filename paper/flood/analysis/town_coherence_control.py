"""Control for the coherence signal: does it also fire in Silchar before the town flooded? Same cut-off as town_coherence.py
(0.2916, set on Tezpur). during = 4-16 Jun minus 16-28 Jun (spans the 19-20 Jun embankment break); control = the dry pair (28 Feb - 12 Mar)
minus 4-16 Jun (wet season, before the break). Tezpur gets the same two. Added 23 Dec after the brightness layer failed this kind of control.
"""
import json
from pathlib import Path

import numpy as np
from scipy import ndimage
from town_coherence import TEZPUR, coh, grid, roads

cut = json.loads(Path("results/flood/phase1d/town_coherence.json").read_text())["cut"]; out = dict(cut=cut)
for t, bb in (("silchar", (92.76, 24.79, 92.83, 24.85)), ("tezpur", TEZPUR)):
    dvv, tr, sh = grid(t); c = {k: coh(t, k) for k in ("dry", "before", "during")}; built = np.isfinite(dvv)
    c0, r0 = ~tr * (bb[0], bb[3]); c1, r1 = ~tr * (bb[2], bb[1]); box = np.zeros(sh, bool); box[int(r0):int(r1), int(c0):int(c1)] = True
    P = roads(tr) if t == "silchar" else []; w = np.array([p[3] for p in P])
    for tag, a, b in (("flood", "before", "during"), ("control", "dry", "before")):
        f = built & (c[a] >= .3) & np.isfinite(c[b]) & (c[a] - c[b] >= cut); r = dict(built_share=round(float(f[box & built].mean()), 3))
        if P:
            q = ndimage.binary_dilation(f, np.ones((3, 3))); h = np.array([q[y, x] for y, x, *_ in P]); r["road_share"] = round(float(h @ w / w.sum()), 3)
            r["by_road"] = {n: round(float(np.average(h[[p[2] == n for p in P]], weights=w[[p[2] == n for p in P]])), 2) for n in sorted({p[2] for p in P})}
        out[f"{t} {tag}"] = r; print(t, tag, r)
Path("results/flood/phase1d/town_coherence_control.json").write_text(json.dumps(out, indent=1))
