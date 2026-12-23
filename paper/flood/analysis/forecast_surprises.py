"""Are roads that were open today and cut at the next pass real rising water, or our map changing its mind? (follows forecast_ceiling.py)

For each pair: km of such roads as a share of open roads, by whether the mapped flood area grew or shrank and by gap; and how often Copernicus GFM's next map
puts the same road under water, against roads that stay open (lift). Also: of those roads, how many were already cut at the pass before today (flicker).
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]; os.chdir(ROOT)
sys.path[:0] = [str(ROOT / "Clustering"), str(ROOT), str(ROOT / "paper/flood/analysis")]
import datetime as dt  # noqa: E402
import json  # noqa: E402

import numpy as np  # noqa: E402

import next_pass_model as npm  # noqa: E402

ND = ROOT / "datasets_used/03_flood_maps/next_pass_nd"; PASS = {e: [x[0] for x in npm.passes(e)] for e in npm.EV}
SC = {f.stem: json.loads(str(np.load(f)["scalars"])) for f in (ROOT / npm.R / "next_pass_features").glob("*.npz")}
os.chdir(ROOT / "Clustering")
import roads  # noqa: E402
import uncertain_routing as ur  # noqa: E402

T = []; B = 60; day = lambda s: dt.datetime.strptime(s, "%Y%m%d")
for ev, key in npm.KEY.items():
    if not key:
        continue
    g = roads.get_graph(key); L = np.asarray(g.seg_len, float) / 2000; ps = PASS[ev]
    pb = lambda a, b, t: (ur.edge_depth(g, np.load(ND / f"{ev}_{a}_{b}_{t}.npy")) > B).mean(0)
    old = None
    for i, (a, b) in enumerate(zip(ps, ps[1:])):
        t, y, gf = pb(a, b, "plan_today"), pb(a, b, "score_ours"), pb(a, b, "score_gfm"); o = t <= .1; s = o & (y >= .5); k = o & (y < .1); c = (t >= .5) & (y >= .5)
        x0 = SC[f"{ev}__{a}_{b}"]["box_share"]; x1 = SC.get(f"{ev}__{b}_{ps[i + 2]}", {}).get("box_share") if i + 2 < len(ps) else None
        r = dict(ev=ev, gap=(day(b) - day(a)).days, open=L[o].sum(), sur=L[s].sum(), gfm_sur=L[s & (gf >= .5)].sum(), stay=L[k].sum(), both=L[c].sum(), gfm_both=L[c & (gf >= .5)].sum(), gfm_stay=L[k & (gf >= .5)].sum(),
                 rise=None if x1 is None else x1 > x0, prev=L[s].sum() if old is not None else 0, flick=L[s & (old >= .5)].sum() if old is not None else 0)
        old = t; T.append(r)


def show(n, R):
    S = lambda c: sum(r[c] for r in R)
    if R and S("sur"):
        print(f"{n:26s} pairs {len(R):2d}  cut later {100 * S('sur') / S('open'):5.1f}% of open km | GFM also wet: on them {100 * S('gfm_sur') / S('sur'):5.1f}%, on roads that stay open {100 * S('gfm_stay') / S('stay'):4.2f}%, on roads cut both times {100 * S('gfm_both') / max(S('both'), 1e-9):4.1f}% | already cut one pass earlier {100 * S('flick') / max(S('prev'), 1e-9):4.0f}%")


show("all", T); show("mapped area grew", [r for r in T if r["rise"]]); show("mapped area shrank", [r for r in T if r["rise"] is False])
for n, f in (("gap 1-3 d", lambda q: q <= 3), ("gap 4-7 d", lambda q: 3 < q <= 7), ("gap 8+ d", lambda q: q > 7)):
    show(n, [r for r in T if f(r["gap"])])
for e in npm.EV:
    show(e, [r for r in T if r["ev"] == e])
