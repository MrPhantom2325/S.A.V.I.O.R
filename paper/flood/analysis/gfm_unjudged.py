"""How much of the road network does Copernicus GFM not judge (value 255 in gfm_agreement), per next pass? Raised 24 Dec 2026 by the "five gaps" thread.
Length share of road edges with at least one / both end nodes in an unjudged cell; the share of unjudged nodes our own map did cover; and, among those, the share we call flooded."""
import glob
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]; os.chdir(ROOT); sys.path[:0] = [str(ROOT / "Clustering"), str(ROOT / "paper/flood/analysis")]
import numpy as np  # noqa: E402
import rasterio  # noqa: E402

import next_pass_model as m  # noqa: E402

out = []
for ev, key in m.KEY.items():
    if key is None:
        continue
    g = np.load(f"Clustering/cache/graph_{key}.npz"); c, L = g["coords"], g["seg_len"].astype(float); src = np.repeat(np.arange(len(c)), np.diff(g["indptr"])); dst = g["indices"]
    for d, p, mp in m.passes(ev)[1:]:
        f = glob.glob(str(Path(p).parent / "gfm_agreement_*.tif"))[0]
        with rasterio.open(f) as s, rasterio.open(mp) as o:
            a = np.array([v[0] for v in s.sample(c[:, ::-1], 1)]); u = np.array([v[0] for v in o.sample(c[:, ::-1], 1)])
        n = a == 255; k = n & (u != 255); j = ~n & (u != 255)
        out.append(dict(event=ev, next_pass=d, any_end=float(L[n[src] | n[dst]].sum() / L.sum()), both_ends=float(L[n[src] & n[dst]].sum() / L.sum()), ours_covers=float(k.sum() / max(n.sum(), 1)),
                        ours_wet_where_unjudged=float(np.isin(u[k], (1, 2)).mean()) if k.any() else None, ours_wet_where_judged=float(np.isin(u[j], (1, 2)).mean())))
        print(*(f"{v:.2f}" if isinstance(v, float) else v for v in out[-1].values()), flush=True)
for ev in dict.fromkeys(r["event"] for r in out):
    print(ev, {k: round(float(np.mean([r[k] for r in out if r["event"] == ev and r[k] is not None])), 2) for k in list(out[0])[2:]})
Path("results/flood/phase1h/gfm_unjudged.json").write_text(json.dumps(out, indent=1))
