"""Score the hand labels. Rules: results/flood/labels/SCORING_RULES.md, fixed before any label came back.

layers   land cover and VH at every point (network) -> point_layers.csv, for the field rule
settle   list the points two people disagree on -> settle.json, read by make_page.py --settle
score    everything else -> label_scores.json
Files: flood_labels_person{1,2,3}.csv, flood_labels_person1_repeat.csv, flood_labels_person{11,12,13}.csv (settling round: 10 + person)
Usage: score_labels.py layers|settle|score [--dir results/flood/labels] [--key points_key.csv]
"""
import argparse
import csv
import datetime as dt
import glob
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

YES, NO = {"flood", "wet_veg"}, {"dry", "always"}
BIG = {("barak_2025", "20250612"), ("cachar_jun2022_district", "20220712")}
CUT, CROP, NB = -16.5, 40, 2000
ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["layers", "settle", "score"])
ap.add_argument("--dir", default="results/flood/labels"); ap.add_argument("--key"); a = ap.parse_args()
D = Path(a.dir); KEY = list(csv.DictReader(open(a.key or D / "points_key.csv")))


def yes(v):
    return 1 if v in YES else 0 if v in NO else None


def answers(n):
    f = D / f"flood_labels_person{n}.csv"
    if not f.exists():
        return {}
    out = {}
    for r in csv.DictReader(open(f, encoding="utf-8-sig")):
        if r["label"] not in YES | NO | {"unsure"}:
            sys.exit(f"{f.name}: unknown answer {r['label']!r} at {r['id']}")
        if r["id"] in out:
            sys.exit(f"{f.name}: {r['id']} answered twice")
        out[r["id"]] = r["label"]
    return out


def layers():
    import planetary_computer as pc
    import pystac_client
    import rasterio
    from rasterio.warp import transform
    from rasterio.windows import Window
    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1")
    R = "datasets_used/03_flood_maps/"; by = defaultdict(list)
    for r in KEY:
        by[r["event"], r["sar_date"]].append(r)

    def at(href, pts, half):
        for k in range(6):
            try:
                return read(href, pts, half)
            except rasterio.errors.RasterioIOError:   # network reads fail now and then
                if k == 5:
                    raise

    def read(href, pts, half):
        with rasterio.open(pc.sign(href)) as s:
            x, y = transform("EPSG:4326", s.crs, [float(p["lon"]) for p in pts], [float(p["lat"]) for p in pts]); res = []
            for u, v in zip(x, y):
                c, r = ~s.transform * (u, v); n = max(int(round(2 * half / s.res[0])), 1) if half else 1
                w = s.read(1, window=Window(int(np.floor(c - (n - 1) / 2)), int(np.floor(r - (n - 1) / 2)), n, n), boundless=True, fill_value=0).astype(float)
                w[(w <= 0) | (w == s.nodata if s.nodata is not None else False)] = np.nan
                res.append(np.nanmean(w) if np.isfinite(w).any() else np.nan)
        return res
    cache = Path(R + "labelling/point_layers.json"); keep = json.loads(cache.read_text()) if cache.exists() else {}
    for (ev, d), pts in by.items():
        if all(p["id"] in keep for p in pts):
            continue
        f = glob.glob(f"{R}phase1h_*/results_flood_phase1h/{ev}/{d}/*_disaster_map_geo.tif")[0]
        t = dt.datetime.strptime([x for x in Path(f).name.split("_") if len(x) == 15 and x[8] == "T"][0], "%Y%m%dT%H%M%S"); z = "%Y-%m-%dT%H:%M:%SZ"
        lo, la = [float(p["lon"]) for p in pts], [float(p["lat"]) for p in pts]; bb = [min(lo), min(la), max(lo), max(la)]
        vh, wc = np.full(len(pts), np.nan), np.full(len(pts), np.nan)
        for it in cat.search(collections=["sentinel-1-rtc"], bbox=bb, datetime=f"{t - dt.timedelta(seconds=90):{z}}/{t + dt.timedelta(seconds=90):{z}}").items():
            v = np.array(at(it.assets["vh"].href, pts, 25)); vh = np.where(np.isfinite(v), v, vh)
        for it in cat.search(collections=["esa-worldcover"], bbox=bb, datetime="2021").items():   # WorldCover 2021
            v = np.array(at(it.assets["map"].href, pts, 0)); wc = np.where(np.isfinite(v), v, wc)
        for p, v, w in zip(pts, vh, wc):
            keep[p["id"]] = (float(10 * np.log10(v)) if v > 0 else None, float(w))
        cache.write_text(json.dumps(keep))
        print(ev, d, len(pts), "VH known", int(np.isfinite(vh).sum()), "land cover known", int(np.isfinite(wc).sum()), flush=True)
    with open(D / "point_layers.csv", "w") as fh:
        fh.write("id,vh_db,worldcover\n" + "".join(f"{r['id']},{'' if keep[r['id']][0] is None else round(keep[r['id']][0], 2)},{keep[r['id']][1]:.0f}\n" for r in KEY))


def first_round():
    P = {n: answers(n) for n in (1, 2, 3)}; got = {}
    for i, r in enumerate(KEY):
        got[r["id"]] = {n: P[n][r["id"]] for n in P if r["id"] in P[n]}
    return P, got


def kappa(x, y):
    x, y = np.array(x), np.array(y); po = (x == y).mean(); pe = x.mean() * y.mean() + (1 - x.mean()) * (1 - y.mean())
    return dict(n=len(x), agree=round(float(po), 3), kappa=round(float((po - pe) / (1 - pe)), 3) if pe < 1 else None)


def settle():
    P, got = first_round(); out = {}
    if not all(P.values()):
        sys.exit("wait for all three first rounds: " + ", ".join(f"person {n}: {len(P[n])}" for n in P))
    for i, g in got.items():
        if len(g) != 2:
            print("skipped, needs two answers:", i, g); continue
        v = [yes(x) for x in g.values()]
        if None in v or v[0] != v[1]:
            out[i] = ({1, 2, 3} - set(g)).pop()
    (D / "settle.json").write_text(json.dumps(out)); print(len(out), "points to settle, per person", dict(Counter(out.values())))


def measure(W, p):
    """W, p: (passes, 4) class sizes and flooded shares, classes ours_only, gfm_only, both, neither."""
    A = np.where(W > 0, W * np.nan_to_num(p), 0).sum(-2); T = W.sum(-2); t = A.sum(-1); r = {}
    for n, k in (("ours", 0), ("gfm", 1)):
        hit, size = A[..., k] + A[..., 2], T[k] + T[2]; r[n] = np.stack([hit / size, hit / t, hit / (size + t - hit)], -1)
    return r


def score():
    P, got = first_round(); S = {k: v for n in (1, 2, 3) for k, v in answers(10 + n).items()}; rep = answers("1_repeat"); out = {}; truth = {}
    out["answers"] = {f"person{n}": dict(Counter(P[n].values())) for n in P}; out["agreement"] = {}
    for u, v in ((1, 2), (2, 3), (1, 3)):
        c = [(yes(g[u]), yes(g[v])) for g in got.values() if u in g and v in g]; c = [q for q in c if None not in q]
        if c:
            out["agreement"][f"{u}-{v}"] = kappa(*zip(*c))
    c = [(yes(P[1].get(i)), yes(v)) for i, v in rep.items()]; c = [q for q in c if None not in q]
    if c:
        out["agreement"]["1 a week later"] = kappa(*zip(*c))
    wait = 0
    for i, g in got.items():
        v = [yes(x) for x in g.values()]
        if len(v) == 2 and None not in v and v[0] == v[1]:
            truth[i] = v[0]
        elif i in S:
            n = Counter(x for x in v + [yes(S[i])] if x is not None); top = n.most_common(2)
            truth[i] = top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None
        else:
            wait += 1
    cant = [i for i, v in truth.items() if v is None]; out["points"] = dict(all=len(KEY), settled=len(truth) - len(cant), cannot_tell=len(cant), waiting=wait)
    if wait:
        print(f"NOT FINAL: {wait} points still wait for an answer or the settling round")
    C = ["ours_only", "gfm_only", "both", "neither"]; ps = sorted({(r["event"], r["sar_date"]) for r in KEY}); rng = np.random.default_rng(0)
    groups = {"big": [q for q in ps if q in BIG], "small": [q for q in ps if q not in BIG], "all": ps}; out["scores"] = {}

    def table(fill):
        W = np.zeros((len(ps), 4)); V = [[[] for _ in C] for _ in ps]
        for r in KEY:
            i, k = ps.index((r["event"], r["sar_date"])), C.index(r["stratum"]); W[i, k] = float(r["stratum_px"]); t = truth.get(r["id"], "none")
            t = fill if t is None else t
            if t in (0, 1):
                V[i][k].append(t)
        return W, V
    for g, q in groups.items():
        ix = [ps.index(x) for x in q]; res = {}
        for name, fill in (("main", None), ("cannot_tell_flooded", 1), ("cannot_tell_not", 0)):
            W, V = table(fill); W, V = W[ix], [V[i] for i in ix]; empty = [f"{q[i]} {C[k]}" for i in range(len(q)) for k in range(4) if not V[i][k]]
            if empty:
                res[name] = dict(missing=empty); continue
            p = np.array([[np.mean(v) for v in row] for row in V]); m = measure(W, p)
            b = np.stack([np.stack([rng.beta(sum(v) + .5, len(v) - sum(v) + .5, NB) for v in row], -1) for row in V], 1); mb = measure(W, b); d = mb["ours"][:, 2] - mb["gfm"][:, 2]
            ci = lambda x: [round(float(z), 3) for z in np.nanpercentile(x, [2.5, 97.5])]  # noqa: E731
            res[name] = {n: dict(zip(("precision", "recall", "iou"), ([round(float(m[n][j]), 3), ci(mb[n][:, j])] for j in range(3)))) for n in m}
            res[name]["iou_ours_minus_gfm"] = [round(float(m["ours"][2] - m["gfm"][2]), 3), ci(d)]
            res[name]["flooded_share"] = {C[k]: [round(float((W[:, k] * p[:, k]).sum() / W[:, k].sum()), 3), ci((W[:, k] * b[:, :, k]).sum(1) / W[:, k].sum()), sum(len(v[k]) for v in V)] for k in range(4)}
        if all("ours" in r for r in res.values()):
            s = [r["iou_ours_minus_gfm"] for r in res.values()]
            res["verdict"] = "ours better" if s[0][1][0] > 0 and all(x[0] > 0 for x in s) else "Copernicus better" if s[0][1][1] < 0 and all(x[0] < 0 for x in s) else "not decided"
        out["scores"][g] = res
    L = {r["id"]: r for r in csv.DictReader(open(D / "point_layers.csv"))} if (D / "point_layers.csv").exists() else {}; out["field_rule"] = {}
    for g, q in groups.items():
        num = den = n = 0
        for x in q:
            for k in ("ours_only", "both"):
                R = [r for r in KEY if (r["event"], r["sar_date"], r["stratum"]) == (*x, k)]; z = [r for r in R if r["id"] in L and L[r["id"]]["worldcover"] == str(CROP) and float(L[r["id"]]["vh_db"] or -99) >= CUT and truth.get(r["id"]) is not None]
                w = float(R[0]["stratum_px"]) / len(R); num += w * sum(truth[r["id"]] for r in z); den += w * len(z); n += len(z)
        s = num / den if den else None; out["field_rule"][g] = dict(points=n, flooded_share=None if s is None else round(s, 3), verdict="not decided" if n < 20 else "adopt" if s < .2 else "do not adopt")
    (D / "label_scores.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))


globals()[a.cmd]()
