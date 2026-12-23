"""Score the extra points on roads Copernicus skipped. Rules: results/flood/labels_roads/RULES.md, fixed before the points were drawn.
Files in --dir: flood_labels_person{21,22,23}.csv, settling round flood_labels_person{31,32,33}.csv
Usage: score_road_points.py settle|score [--dir results/flood/labels_roads] [--key datasets_used/03_flood_maps/labelling_roads/points_key.csv]
"""
import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

YES, NO, N = {"flood", "wet_veg"}, {"dry", "always"}, 4000
ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["settle", "score"]); ap.add_argument("--dir", default="results/flood/labels_roads"); ap.add_argument("--key", default="datasets_used/03_flood_maps/labelling_roads/points_key.csv")
a = ap.parse_args(); D = Path(a.dir); KEY = list(csv.DictReader(open(a.key))); ids = {r["id"] for r in KEY}
yes = lambda v: 1 if v in YES else 0 if v in NO else None  # noqa: E731


def answers(n):
    f, out = D / f"flood_labels_person{n}.csv", {}
    for r in csv.DictReader(open(f, encoding="utf-8-sig")) if f.exists() else []:
        if r["label"] not in YES | NO | {"unsure"} or r["id"] not in ids or r["id"] in out:
            sys.exit(f"{f.name}: unexpected row {r['id']} {r['label']}")
        out[r["id"]] = r["label"]
    return out


P = {n: answers(20 + n) for n in (1, 2, 3)}; got = {i: {n: P[n][i] for n in P if i in P[n]} for i in (r["id"] for r in KEY)}
agree = lambda g: len(g) == 2 and len({yes(x) for x in g.values()}) == 1 and None not in {yes(x) for x in g.values()}  # noqa: E731
if a.cmd == "settle":
    if not all(P.values()):
        sys.exit("wait for all three first rounds")
    out = {i: ({1, 2, 3} - set(g)).pop() for i, g in got.items() if len(g) == 2 and not agree(g)}
    (D / "settle.json").write_text(json.dumps(out)); print(len(out), "points to settle", dict(Counter(out.values())), "| without two answers:", sum(len(g) != 2 for g in got.values())); sys.exit()
S = {k: v for n in (31, 32, 33) for k, v in answers(n).items()}; truth = {}; wait = 0
for i, g in got.items():
    if agree(g):
        truth[i] = yes(next(iter(g.values())))
    elif i in S:
        c = Counter(x for x in [yes(v) for v in g.values()] + [yes(S[i])] if x is not None).most_common(2); truth[i] = c[0][0] if c and (len(c) == 1 or c[0][1] > c[1][1]) else None
    else:
        wait += 1
if wait:
    print(f"NOT FINAL: {wait} points still wait for an answer or the settling round")
pair = [[yes(x) for x in g.values()] for g in got.values() if len(g) == 2]; pair = [q for q in pair if None not in q]; x, y = np.array(pair).T if pair else (np.zeros(0),) * 2
pe = x.mean() * y.mean() + (1 - x.mean()) * (1 - y.mean()) if len(x) else 1; out = dict(waiting=wait, agreement=dict(n=len(x), raw=float((x == y).mean()) if len(x) else None, kappa=float(((x == y).mean() - pe) / (1 - pe)) if pe < 1 else None), groups={})
cell = defaultdict(list); km = {}
for r in KEY:
    k = (r["event"], r["sar_date"], r["stratum"]); cell[k].append(r); km[k] = float(r["road_km"])
big = lambda k: k[0] == "cachar_jun2022_district"  # noqa: E731
for g, sel in (("big", big), ("small", lambda k: not big(k)), ("all", lambda k: True)):
    K = [k for k in cell if sel(k)]; T = [truth.get(r["id"]) for k in K for r in cell[k] if r["id"] in truth]; res = dict(points=len(T), cannot_tell=round(sum(t is None for t in T) / max(len(T), 1), 3))
    for name, fill in (("main", None), ("cannot_tell_flooded", 1), ("cannot_tell_not", 0)):
        rng = np.random.default_rng(0); W, M, B, lost = [], [], [], 0.
        for k in K:   # joint counts: truth x nearest judged pixel, inside one class of our map
            c = np.zeros((2, 2))
            for r in cell[k]:
                t = truth.get(r["id"], "none"); t = fill if t is None else t
                if t in (0, 1):
                    c[t, int(r["nearest"])] += 1
            if c.sum() == 0:
                lost += km[k]; continue
            o = int(k[2] == "ours_flood"); f = lambda q, o=o: np.stack([q[..., 1, :].sum(-1), q[..., 1, 0] + q[..., 0, 1], q[..., 1 - o, :].sum(-1)], -1)  # noqa: E731   wrong if: dry, nearest, ours
            W.append((km[k], o)); M.append(f(c / c.sum())); B.append(f(rng.dirichlet(c.ravel() + .25, N).reshape(N, 2, 2)))
        if not W:
            continue
        w, o = np.array(W).T; M, B = np.array(M), np.array(B); e, b = (w[:, None] * M).sum(0) / w.sum(), (w[:, None, None] * B).sum(0) / w.sum(); ci = lambda v: [round(float(z), 3) for z in np.percentile(v, [2.5, 97.5])]  # noqa: E731
        q = dict(road_km=round(float(w.sum())), road_km_without_points=round(lost), wrong={n: [round(float(e[j]), 3), ci(b[:, j])] for j, n in enumerate(("as_dry", "nearest", "ours"))})
        for n, v in (("flooded_where_we_say_flooded", 1), ("flooded_where_we_say_dry", 0)):
            m = o == v
            if m.any():
                q[n] = [round(float((w[m] * M[m, 0]).sum() / w[m].sum()), 3), ci((w[m, None] * B[m, :, 0]).sum(0) / w[m].sum())]
        q["ours_minus"] = {n: [round(float(e[2] - e[j]), 3), ci(b[:, 2] - b[:, j])] for j, n in enumerate(("as_dry", "nearest"))}; res[name] = q
    if all(n in res for n in ("main", "cannot_tell_flooded", "cannot_tell_not")):
        def says(n):
            d = [res[z]["ours_minus"][n] for z in ("main", "cannot_tell_flooded", "cannot_tell_not")]
            return "ours closer" if d[0][1][1] < 0 and all(z[0] < 0 for z in d) else f"{n} closer" if d[0][1][0] > 0 and all(z[0] > 0 for z in d) else "not decided"
        res["verdict"] = "cannot be judged from these pictures" if res["cannot_tell"] > 1 / 3 else {n: says(n) for n in ("as_dry", "nearest")} | {"our_flood_mostly_real": res["main"].get("flooded_where_we_say_flooded", [0, [0, 0]])[1][0] > .5}
    out["groups"][g] = res
(D / "road_scores.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
