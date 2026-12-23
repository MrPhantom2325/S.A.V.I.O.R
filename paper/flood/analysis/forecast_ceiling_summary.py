"""Table for forecast_ceiling.py. Same weighting as the routing test: every zone-pair counts once. Intervals resample pairs within floods (rough)."""
import json
import sys

import numpy as np

R = json.load(open(sys.argv[1])); rng = np.random.default_rng(0)
for B in (30, 60):
    D = [r for r in R if r["B"] == B]; n = np.array([r["n"] for r in D], float); ev = np.array([r["event"] for r in D]); E = list(dict.fromkeys(ev))
    A = lambda v, i=None: float(np.average(np.asarray(v)[i] if i is not None else v, weights=n[i] if i is not None else n)) * 100
    bs = [np.concatenate([rng.choice(np.flatnonzero(ev == e), (ev == e).sum()) for e in E]) for _ in range(1000)]
    print(f"== {B} cm, {len(D)} pairs, {int(n.sum())} zone-pairs")
    for f in ("ours", "margin", "expected"):
        for m in ("today", "recal", "forecast", "fix_a", "fix_b", "perfect"):
            x = np.array([r[f"{m}|{f}"] for r in D]); t = np.array([r[f"today|{f}"] for r in D]); s = x[:, 0] - x[:, 1]; d = s - (t[:, 0] - t[:, 1]); q = np.percentile([A(d, i) for i in bs], [2.5, 97.5])
            print(f"  {f:9s}{m:9s} reached {A(x[:, 0]):5.1f} stuck {A(x[:, 1]):5.1f} score {A(s):6.1f}  vs today {A(d):+5.1f} [{q[0]:+.1f},{q[1]:+.1f}]  " + " ".join(f"{e[:6]}{A(d, np.flatnonzero(ev == e)):+.1f}" for e in E))
    print("  road error (Brier) all:", *(f"{m} {A([r['brier_all_' + m] for r in D]) / 100:.4f}" for m in ("today", "recal", "forecast")), "| used by routes:",
          *(f"{m} {A([r.get('brier_used_' + m, np.nan) for r in D if 'brier_used_today' in r] if all('brier_used_today' in r for r in D) else [0] * len(D)) / 100:.4f}" for m in ("today", "recal", "forecast")))
    print("  open today km", round(sum(r["open_km"] for r in D)), "| later cut km", round(sum(r["surprise_km"] for r in D), 1), "=", round(100 * sum(r["surprise_km"] for r in D) / sum(r["open_km"] for r in D), 2), "%",
          "| warned:", {m: round(sum(r["warned"][m] * r["surprise_km"] for r in D) / sum(r["surprise_km"] for r in D), 2) for m in ("recal", "forecast")},
          "false:", {m: round(float(np.mean([r["false_warned"][m] for r in D])), 3) for m in ("recal", "forecast")})
    print("  our stuck routes", sum(r["stuck_routes"] for r in D), "of which cross a road that was open today and is cut later:", sum(r["stuck_on_surprise"] for r in D))
