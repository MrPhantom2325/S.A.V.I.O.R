"""Next-pass test: routes planned on one Sentinel-1 pass, scored on the next real pass.

Reads results/flood/phase1d/next_pass/uncertain_routing_<key>_<a>_to_<b>_zones(.csv, _tau.csv)
written by uncertain_routing_eval.py (--prob pass a, --eval-prob pass b). For every pair and
router: reached (trip gets through on pass b's flood) and stuck (trip sent, blocked), per zone;
cut-off zones count as neither. Pooled over all pairs with 95% intervals from resampling zones
(each event-zone with all its pairs, so repeated zones are not counted as independent), plus
paired differences of our router against the others.

Usage: python next_pass_summary.py [--dir results/flood/phase1d/next_pass] [--b 2000]
"""
import argparse
import csv
import glob
import json
import os
import re

import numpy as np


def load(d):
    rows = []
    for f in sorted(glob.glob(os.path.join(d, "*_zones.csv"))):
        m = re.search(r"uncertain_routing_(.+?)_(\d{8})_to_(\d{8})_zones\.csv$", f)
        if not m:
            continue
        key, a, b = m.groups()
        for path in (f, f.replace("_zones.csv", "_zones_tau.csv"), f.replace("_zones.csv", "_zones_lam.csv")):
            if os.path.exists(path):
                for r in csv.DictReader(open(path)):
                    rows.append({"event": key, "pair": f"{a}->{b}", "zone": int(r["zone"]),
                                 "router": r["router"], "routed": r["status"] == "routed",
                                 "fail": float(r["fail_share"]) if r["status"] == "routed" else 0.0})
    return rows


def table(rows):
    routers = list(dict.fromkeys(r["router"] for r in rows))
    units = sorted({(r["event"], r["pair"], r["zone"]) for r in rows})
    idx = {u: i for i, u in enumerate(units)}
    R = np.zeros((len(routers), len(units)))
    S = np.zeros_like(R)
    for r in rows:
        j, i = routers.index(r["router"]), idx[(r["event"], r["pair"], r["zone"])]
        R[j, i] = (1 - r["fail"]) if r["routed"] else 0.0
        S[j, i] = r["fail"] if r["routed"] else 0.0
    names = sorted({(u[0], u[2]) for u in units})
    clusters = np.array([names.index((u[0], u[2])) for u in units])
    return routers, units, R, S, clusters


def summary(routers, R, S, sel):
    out = {}
    for j, k in enumerate(routers):
        out[k] = {"reached": float(R[j, sel].mean()), "stuck": float(S[j, sel].mean())}
    for ours in [k for k in routers if k.startswith("risk_aware")]:
        for k in [k for k in routers if not k.startswith("risk_aware")]:
            out[f"{ours} - {k}"] = {m: out[ours][m] - out[k][m] for m in ("reached", "stuck")}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="results/flood/phase1d/next_pass")
    ap.add_argument("--b", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    rows = load(a.dir)
    routers, units, R, S, cl = table(rows)
    rng = np.random.default_rng(a.seed)
    res = {}
    for scope in ["all"] + sorted({u[0] for u in units}):
        sel = np.array([scope == "all" or u[0] == scope for u in units])
        point = summary(routers, R, S, sel)
        ids = np.unique(cl[sel])
        members = {c: np.flatnonzero(sel & (cl == c)) for c in ids}
        boot = {k: {m: [] for m in v} for k, v in point.items()}
        for _ in range(a.b):
            pick = np.concatenate([members[c] for c in rng.choice(ids, len(ids))])
            bs = summary(routers, R[:, pick], S[:, pick], np.ones(len(pick), bool))
            for k, v in bs.items():
                for m, x in v.items():
                    boot[k][m].append(x)
        res[scope] = {"n_pairs": len({u[1] for u in units if scope == "all" or u[0] == scope}),
                      "n_zone_pairs": int(sel.sum()), "n_zones": int(len(ids)),
                      **{k: {m: {"value": v[m], "ci95": [float(np.percentile(boot[k][m], 2.5)),
                                                         float(np.percentile(boot[k][m], 97.5))]}
                             for m in v} for k, v in point.items()}}
        r = res[scope]
        print(f"\n{scope}: {r['n_pairs']} pass pairs, {r['n_zones']} zones, {r['n_zone_pairs']} zone-pairs")
        for k in point:
            print(f"  {k:32s} " + "  ".join(
                f"{m} {100*r[k][m]['value']:+6.1f}% [{100*r[k][m]['ci95'][0]:+.1f}, {100*r[k][m]['ci95'][1]:+.1f}]"
                for m in ("reached", "stuck")))
    per_pair = {}
    for u in sorted({(u[0], u[1]) for u in units}):
        sel = np.array([(x[0], x[1]) == u for x in units])
        per_pair[f"{u[0]} {u[1]}"] = summary(routers, R, S, sel)
    res["per_pair"] = per_pair
    json.dump(res, open(os.path.join(a.dir, "next_pass_summary.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
