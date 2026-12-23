"""Why did a better flood forecast not give better routes? Diagnosis before any new model (23 Dec 2026). Uses the cached node depths only.

1. Ceiling: plan on the NEXT pass itself (samples 0-49 of the truth) and score on samples 50-199, like a perfect forecast. No forecast can be expected to beat it.
2. Roads: how well today / corrected / forecast maps give each road's chance of being blocked at the next pass, on all roads and on the roads routes use.
3. Surprises: roads called open today (chance <= 0.1) that are blocked next time (chance >= 0.5): how common, and does the forecast warn of them?
4. Which failures: are our stuck routes stuck on surprise roads?
5. Split of the ceiling: "fix_a" gives the router the truth only on roads called open today (they flood later: what a build-up forecast can fix); "fix_b" only on
   roads today's map already calls risky (misjudged depth). Gate, set before running: if fix_a gains under 2 points over today, a build-up model cannot help routing.
Descriptive; router settings fixed (ours tau 0.1, margin 0.4), no tuning. Usage: forecast_ceiling.py OUT.json
"""
import glob
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]; os.chdir(ROOT)
sys.path[:0] = [str(ROOT / "Clustering"), str(ROOT), str(ROOT / "paper/flood/analysis")]
import numpy as np  # noqa: E402

import next_pass_model as npm  # noqa: E402

ND = ROOT / "datasets_used/03_flood_maps/next_pass_nd"; outf = ROOT / sys.argv[1]; PASS = {ev: [x[0] for x in npm.passes(ev)] for ev in npm.EV}   # before the chdir: paths are relative
os.chdir(ROOT / "Clustering")
import app  # noqa: E402
import roads  # noqa: E402
import routing  # noqa: E402
import sar_scenes  # noqa: E402
import uncertain_routing as ur  # noqa: E402

res = []
for ev in npm.EV:
    key = npm.KEY[ev]
    if not key:
        continue
    meta = sar_scenes._load(key)[1]; g = roads.get_graph(key); L = np.asarray(g.seg_len, float)
    z = [f["properties"] for f in app.run_flood(key, 0.0, 42, 400.0, 8, 0.65)["zones"]["features"] if f["properties"].get("hazard", "flood") == "flood"]
    st = [g.snap(q["centroid_lon"], q["centroid_lat"]) for q in z]; sn = g.snap_many(np.array([[lo, la] for (_, la, lo) in meta["safe_points"]]))
    ps = PASS[ev]
    for a, b in zip(ps, ps[1:]):
        load = lambda t: ur.edge_depth(g, np.load(ND / f"{ev}_{a}_{b}_{t}.npy")).astype(np.float32)
        tr = load("score_ours"); plan = {m: load(f"plan_{m}") for m in ("today", "recal", "forecast")}; plan["perfect"] = tr[:50]; tr = tr[50:]; today, perfect = plan["today"], plan["perfect"]
        for B in (30, 60):
            o_ = (today > B).mean(0) <= .1; plan["fix_a"] = np.where(o_, perfect, today); plan["fix_b"] = np.where(o_, today, perfect)
            y = (tr > B).mean(0); r = dict(event=ev, pair=f"{a}_{b}", B=B, n=len(st)); used = np.zeros(len(L), bool)
            sc = lambda rr: (float(np.mean([0 if x is None else 1 - (tr[:, x] > B).any(1).mean() for x in rr])), float(np.mean([0 if x is None else (tr[:, x] > B).any(1).mean() for x in rr])))
            pb = {m: (e > B).mean(0) for m, e in plan.items()}
            for m, e in plan.items():
                mean = e.mean(0, dtype=np.float64); cost = L * (1 + .09 * mean); X = lambda c, w: np.where(c, L + routing._SENTINEL, w)
                for n, w in (("ours", X(pb[m] > .1, cost + L * (e > 30).mean(0))), ("margin", X(mean > .4 * B, cost)), ("expected", X(mean > B, cost))):
                    rr = ur.route_edges(g, w, st, sn); r[f"{m}|{n}"] = sc(rr)
                    if m == "today" and n == "ours":
                        S = (pb["today"] <= .1) & (y >= .5); stuck = [x for x in rr if x is not None and (tr[:, x] > B).any(1).mean() >= .5]
                        r["stuck_routes"] = len(stuck); r["stuck_on_surprise"] = sum(bool(S[x].any()) for x in stuck)
                    if n != "expected" and m in ("today", "recal", "forecast"):
                        for x in rr:
                            if x is not None:
                                used[x] = True
            for tag, s in (("all", np.ones(len(L), bool)), ("used", used)):
                if s.any():
                    for m in ("today", "recal", "forecast"):
                        r[f"brier_{tag}_{m}"] = float(np.average((pb[m] - y)[s] ** 2, weights=L[s]))
            op = pb["today"] <= .1; r["open_km"] = float(L[op].sum() / 2000); r["surprise_km"] = float(L[S].sum() / 2000)
            r["warned"] = {m: float(L[S & (pb[m] > .1)].sum() / max(L[S].sum(), 1)) for m in ("recal", "forecast")}
            r["false_warned"] = {m: float(L[op & (y < .1) & (pb[m] > .1)].sum() / max(L[op & (y < .1)].sum(), 1)) for m in ("recal", "forecast")}
            res.append(r)
        print(ev, a, b, flush=True)
outf.write_text(json.dumps(res))
