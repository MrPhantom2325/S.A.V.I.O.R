"""Uncertainty-aware routers against plain ones on the same map (today, recal), same data, tuning and intervals as
next_pass_route_summary.py. Run after the headline test failed (23 Dec 2026), to check the fallback paper's claim; not pre-registered here.
Usage: next_pass_route_fallback.py DIR [--truth ours|gfm]
"""
import argparse
import glob
import json
from collections import defaultdict

import numpy as np

ap = argparse.ArgumentParser(); ap.add_argument("dir"); ap.add_argument("--truth", default="ours"); ap.add_argument("--out")
a = ap.parse_args()
SS = (.1, .2, .3, .4, .5, .6, .7, .8, .9, .95, 1.0)
D = defaultdict(dict); T = 4 if a.truth == "ours" else 5
for f in sorted(glob.glob(a.dir + "/*.json")):
    j = json.load(open(f))
    for r in j["rows"]:
        mp, name, B, i = r[:4]; z = (j["event"], j["pair"], i); v = (0., 0.) if r[T] is None else (100 * (1 - r[T]), 100 * r[T])
        if name == "whole":
            for s in SS:
                D[(B, mp, "whole", s)][z] = v if r[7] is not None and r[7] >= s - 1e-9 else (0., 0.)
        else:
            fam, _, k = name.partition("_") if name.startswith(("margin", "ours")) else (name, "", "0")
            D[(B, mp, fam, float(k))][z] = v
keys = sorted(D[(30, "none", "shortest", 0.0)]); ev = np.array([k[0] for k in keys]); E = sorted(set(ev))
u = sorted({(k[0], k[2]) for k in keys}); cl = np.array([u.index((k[0], k[2])) for k in keys])
mem = [np.flatnonzero(cl == c) for c in range(len(u))]
A = {k: np.array([v[x] for x in keys]) for k, v in D.items()}
ef = np.array([u_[0] for u_ in u]); gap = np.array([(np.datetime64(f"{b[:4]}-{b[4:6]}-{b[6:]}") - np.datetime64(f"{c[:4]}-{c[4:6]}-{c[6:]}")).astype(int)
                                                   for c, b in (k[1].split("_") for k in keys)])
rng = np.random.default_rng(0); picks = [np.concatenate([mem[c] for c in rng.integers(0, len(u), len(u))]) for _ in range(2000)]
fp = [np.concatenate([mem[c] for e in rng.choice(E, len(E)) for c in rng.choice(np.flatnonzero(ef == e), (ef == e).sum())]) for _ in range(2000)]
print(f"truth {a.truth}: {len({k[:2] for k in keys})} pairs, {len(keys)} zone-pairs, {len(u)} zones, floods {E}")
FAM = ("depth_only", "expected", "margin", "ours", "whole"); res = {}


def held(B, mp, fam):
    fam = (fam,) if isinstance(fam, str) else fam; S = [k for k in A if k[:2] == (B, mp) and k[2] in fam]; h = np.zeros((len(keys), 2)); ch = []
    for e in E:
        o = [x for x in E if x != e]
        best = max(S, key=lambda k: np.mean([(A[k][ev == x] @ [1, -1]).mean() for x in o])) if o else S[0]
        h[ev == e] = A[best][ev == e]; ch.append(best[3] if len(fam) == 1 else best[2:])
    return h, ch


def diff(x, y):
    d = np.c_[x - y, (x - y) @ [1, -1]]; q = np.array([d[p].mean(0) for p in picks]); lo, hi = np.percentile(q, [2.5, 97.5], axis=0); m = d.mean(0)
    pe = [d[ev == e, 2].mean() for e in E]
    win = lo[2] > 0 and m[2] >= 2 and sum(v > 0 for v in pe) >= 4
    nf = np.percentile([d[p, 2].mean() for p in fp], [2.5, 97.5]); gp = {n: round(float(d[g_, 2].mean()), 1) for n, g_ in (("1-3d", gap <= 3), ("4-7d", (gap > 3) & (gap <= 7)), ("8d+", gap > 7)) if g_.any()}
    return (f"reach {m[0]:+.1f} stuck {m[1]:+.1f} SCORE {m[2]:+.1f} [{lo[2]:+.1f},{hi[2]:+.1f}] floods "
            + " ".join(f"{v:+.1f}" for v in pe) + ("  WIN" if win else "") + f"  | new flood [{nf[0]:+.1f},{nf[1]:+.1f}] gap {gp}"), dict(new_flood=nf.tolist(), by_gap=gp, d=m.tolist(), lo=lo.tolist(), hi=hi.tolist(), floods=pe, win=bool(win))


for B in (30, 60, 100, 250):
    print(f"== {B} cm")
    for mp in ("today", "recal"):
        for x in ("margin", "ours", "whole"):
            for y in ("depth_only", "expected") + (("margin",) if x != "margin" else ()):
                t, r = diff(held(B, mp, x)[0], held(B, mp, y)[0]); print(f"  {mp:6s}{x:7s}- {y:11s}{t}")
    t, r = diff(held(B, "today", "whole")[0], A[(B, "none", "shortest", 0.0)]); print("  today whole - shortest", t)
