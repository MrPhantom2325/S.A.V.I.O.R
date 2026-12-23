"""Wet-season control for town_optical.py: does the index also fire on ordinary monsoon days? Written before scoring.

Same dry image and same cut-offs, applied to every Sentinel-2 image of June-September 2018-2025 (not June-July 2022) in which at least 70% of the seven
roads and 70% of the other named roads are clear. The signal is accepted only if the median control day flags at most 15% of the seven roads and
27 June 2022 is higher than every control day. Some control days may have real waterlogging, which only makes the test harder.
"""
import json
from pathlib import Path

import numpy as np
import town_optical as T

r, q, w, seven = T.r, T.q, T.w, T.seven; cut = {k: T.out[k]["cut"] for k in ("ndwi", "mndwi")}; res = {}
KEEP = Path("datasets_used/03_flood_maps/town_optical_days.json"); seen = json.loads(KEEP.read_text()) if KEEP.exists() else {}
items = {}
for y in range(2018, 2026):
    for it in T.cat.search(collections=["sentinel-2-l2a"], bbox=T.BB, datetime=f"{y}-06-01/{y}-09-30", query={"eo:cloud_cover": {"lt": 70}}).items():
        d = it.id[11:19]
        if not (d.startswith("202206") or d.startswith("202207")):
            items.setdefault(d, it)
print(len(items), "candidate days", flush=True)
for d, it in sorted(items.items()):
    if d in seen:                     # days already scored in an earlier, interrupted run (None = too cloudy)
        if seen[d]:
            res[d] = seen[d]
        continue
    seen[d] = None
    try:
        x = T.load(it)[0]
    except Exception as e:
        print(d, "skipped", type(e).__name__); continue
    if x["ndwi"].shape != T.dry["ndwi"].shape:
        print(d, "other grid"); continue
    KEEP.write_text(json.dumps(seen))
    v = {k: (x[k] - T.dry[k])[r, q] for k in cut}; o = np.isfinite(v["ndwi"])
    if min(w[seven & o].sum() / w[seven].sum(), w[~seven & o].sum() / w[~seven].sum()) < .7:
        continue
    res[d] = {f"{k}_{n}": round(float(np.average(v[k][s & o] >= cut[k], weights=w[s & o])), 3) for k in cut for n, s in (("seven", seven), ("others", ~seven))}; seen[d] = res[d]; KEEP.write_text(json.dumps(seen)); print(d, res[d], flush=True)
s = {}
for k in cut:
    c = np.array([z[f"{k}_seven"] for z in res.values()]); f = T.out[k]["seven"]
    s[k] = dict(days=len(c), median=round(float(np.median(c)), 3), max=float(c.max()), flood=f, accepted=bool(np.median(c) <= .15 and f > c.max()))
print(s); Path("results/flood/phase1d/town_optical_control.json").write_text(json.dumps(dict(summary=s, days=res), indent=1))
