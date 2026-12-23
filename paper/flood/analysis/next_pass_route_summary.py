"""Tables for the forecast routing test (next_pass_route.py): every router on every planning map, settings chosen on the
other four floods (equal weight per flood), scored on the held-out flood as reached minus stuck.

Main question, fixed before the results: for the same router, does the forecast map beat today's map at 30 and 60 cm?
A win needs, at both limits, a 95% interval over zones above zero, at least 2 points, and at least 4 of 5 floods better.
Added 23 Dec 2026, 17:20 IST, with 9 of 41 pairs finished. Seen by then: only a glance at the first 3 pairs (all Assam 2024, forecast
slightly worse); no summary had been run. The question above is unchanged.
Second bar (asked for by Varun; needed to aim above Natural Hazards): the full method = forecast map with the router family (margin, ours, whole)
and setting that did best on the other four floods. It must win, by the same three conditions, over BOTH expected depth and the
safety margin planned on today's corrected map (recal).
Intervals: zones are resampled whole (all pairs of a zone together), over the five floods as they are. They do not cover "another
flood": zones and passes of one flood share its weather. So the per-flood gains are always shown, and a second interval that resamples
floods, then zones, is printed as "new flood"; with five floods it is rough and is reported, not used as a gate.
By gap: the main comparison is also split by days to the next pass (1-3, 4-7, 8+), descriptive only.
Usage: next_pass_route_summary.py DIR [--truth ours|gfm]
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
    H = {("none", "shortest"): (A[(B, "none", "shortest", 0.0)], [])}
    for mp in ("today", "recal", "forecast"):
        for fam in FAM:
            H[(mp, fam)] = held(B, mp, fam)
    H[("forecast", "method")] = held(B, "forecast", ("margin", "ours", "whole"))
    print(f"\n== {B} cm: reached/stuck, score, settings per held-out flood")
    for k, (h, ch) in H.items():
        print(f"  {k[0]:9s}{k[1]:11s}{h[:, 0].mean():5.1f}/{h[:, 1].mean():5.1f} {(h @ [1, -1]).mean():6.1f}  {ch if len(set(ch)) > 1 else ch[:1]}")
    for fam in FAM:
        for m2 in ("today", "recal"):
            t, r = diff(H[("forecast", fam)][0], H[(m2, fam)][0]); res[f"{B}|{fam}|forecast-{m2}"] = r; print(f"  {fam:10s} forecast - {m2:6s} {t}")
    for fam in ("expected", "margin"):
        t, r = diff(H[("forecast", "method")][0], H[("recal", fam)][0]); res[f"{B}|second bar|{fam}"] = r; print(f"  SECOND BAR method - recal/{fam}: {t}")
    for x, y in ((("forecast", "ours"), ("forecast", "margin")), (("forecast", "whole"), ("forecast", "margin")),
                 (("forecast", "whole"), ("today", "margin")), (("forecast", "ours"), ("today", "margin")), (("forecast", "ours"), ("today", "expected"))):
        t, r = diff(H[x][0], H[y][0]); res[f"{B}|{x}-{y}"] = r; print(f"  {'/'.join(x)} - {'/'.join(y)}: {t}")
if a.out:
    json.dump(res, open(a.out, "w"), indent=1)
