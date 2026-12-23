"""Sivasagar town, 27 July 2026: the Silchar road-closure case study (town_reported_closures.py) repeated in a second town.

Same routers, settings, depth model and seed as Silchar. Differences: ASDMA gives a coordinate for each road, so a listed road is matched to the
nearest OSM way (at most 40 m). "point" closes that way within 100 m of the coordinate (all of it if the OSM name is the listed one); "way" closes
the whole matched way. Rules were written before any route was run (town_sivasagar/protocol.md). Avoiding a road one was told about is no achievement.
"""
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]; os.chdir(ROOT)
sys.path[:0] = [str(ROOT / "Clustering"), str(ROOT), str(ROOT / "paper/flood/analysis")]
import numpy as np  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402

import next_pass_model as npm  # noqa: E402

EV, DAY, T = "upper_assam_2026", "20260727", ROOT / "results/flood/phase1d/town_sivasagar"
hosp, starts, listed = (json.loads((T / f).read_text()) for f in ("hospitals.json", "starts.json", "asdma_roads.json")); listed = listed["roads"]
key = npm.KEY[EV]; pf, mf = next((str(Path(p).resolve()), str(Path(m).resolve())) for d, p, m in npm.passes(EV) if d == DAY)
dem_fs = [str((ROOT / npm.FAB / d).resolve()) for d in npm.base(EV)[1]]
osm = json.loads((ROOT / f"Clustering/cache/roads_{key}.json").read_text())["elements"]
os.chdir(ROOT / "Clustering")
import roads  # noqa: E402
import routing  # noqa: E402
import sar_scenes  # noqa: E402
import uncertain_routing as ur  # noqa: E402
from uncertain_routing_eval import read_on_grid, read_prob  # noqa: E402

bbox = tuple(sar_scenes._load(key)[1]["bbox"]); P, tr = read_prob(pf, bbox); pm = read_on_grid(mf, bbox, like_shape=P.shape)[0] == 2
lat = (bbox[1] + bbox[3]) / 2; px = (abs(tr.a) * math.cos(math.radians(lat)) + abs(tr.e)) * sar_scenes._M_PER_DEG / 2; D = None
for f in dem_fs:
    q = sar_scenes._dem_on_grid(bbox, P.shape, tr, dem_path=f)
    if q is not None:
        D = q if D is None else np.where(np.isnan(D), q, D)
g = roads.get_graph(key); c = np.asarray(g.coords, float); L = np.asarray(g.seg_len, float); src = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr))
M = np.array([110600., 110600. * math.cos(math.radians(26.98))]); mid = (c[src] + c[g.indices]) / 2

# OSM ways near the town, sampled every 3 m
node = {e["id"]: (e["lat"], e["lon"]) for e in osm if e["type"] == "node"}; way = {}
for e in osm:
    if e["type"] == "way":
        G = np.array([node[i] for i in e["nodes"] if i in node])
        if len(G) > 1 and (G[:, 0] > 26.94).any() and (G[:, 0] < 27.03).any() and (G[:, 1] > 94.58).any() and (G[:, 1] < 94.69).any():
            G = G * M; way[e["id"]] = np.vstack([u + (v - u) * np.linspace(0, 1, max(int(np.hypot(*(v - u)) // 3), 1) + 1)[:, None] for u, v in zip(G, G[1:])])
ids = np.concatenate([np.full(len(p), i) for i, p in way.items()]); allp = np.vstack(list(way.values())); tree = cKDTree(allp)
point, whole, match = [], [], []
for r in listed:
    q = np.array([r["lat"], r["lon"]]) * M; dist, i = tree.query(q); w = int(ids[i]); r["m"] = round(float(dist), 1); r["way"] = w
    if dist > 40:
        match.append((r["name"], r["m"], None)); continue
    same = [k for k in r["osm_same_name"] if k in way]; pts = way[w]
    point.append(np.vstack([way[k] for k in same]) if same else pts[np.hypot(*(pts - q).T) <= 100]); whole.append(np.vstack([way[k] for k in same + [w]]))
    match.append((r["name"], r["m"], "name" if same else "point"))


def closed(pts):
    """Graph edges whose two ends and middle all lie within 12 m of a closed stretch."""
    t = cKDTree(np.vstack(pts)); nd = t.query(c * M)[0] <= 12
    return nd[src] & nd[g.indices] & (t.query(mid * M)[0] <= 12)


(T / "closure_points.json").write_text(json.dumps([[round(float(v), 6) for v in x] for x in np.vstack(point) / M]))   # for the coherence check
rng = np.random.default_rng(0); nd = []
for _ in range(50):
    nd.append(ur.node_depth_from_mask(ur.correlated_uniform(P.shape, 100 / px, rng) < P, pm, D, tr, px, c))
e = ur.edge_depth(g, np.stack(nd)); det = ur.edge_depth(g, ur.node_depth_from_mask(P >= .5, pm, D, tr, px, c)); mean = e.mean(0); wet = (e > 30).mean(0)
st = [g.snap(lo, la) for _, lo, la in starts]; hn = [g.snap(lo, la) for _, lo, la in hosp]
out = dict(n_starts=len(st), distinct_start_nodes=len(set(st)), n_hospitals=len(hosp), matched=match); k, t = .4, .1
for lab, pts in (("point", point), ("way", whole)):
    C = closed(pts); out[f"{lab}_closed_km"] = round(float(L[C].sum() / 2000), 2)
    out[f"{lab}_closed_median_depth_cm"] = round(float(np.median(det[C])), 1); out[f"{lab}_closed_share_seen_wet"] = round(float(np.average(det[C] > 0, weights=L[C])), 3)
    for B in (30, 60):
        cost = L * (1 + .09 * mean); X = lambda b, w: np.where(b, L + routing._SENTINEL, w)
        W = dict(shortest=L.copy(), depth_only=X(det > B, L * (1 + .09 * det)), expected=X(mean > B, cost), margin=X(mean > k * B, cost), ours=X((e > B).mean(0) > t, cost + L * wet))
        for n, w in W.items():
            r0 = ur.route_edges(g, w, st, hn); r1 = ur.route_edges(g, np.where(C, L + routing._SENTINEL, w), st, hn)
            ok = [i for i, r in enumerate(r0) if r is not None]; use = [i for i in ok if C[r0[i]].any()]; alt = [i for i in use if r1[i] is not None]
            dk = [float(L[r1[i]].sum() - L[r0[i]].sum()) / 1000 for i in alt]
            out[f"{lab}_{B}_{n}"] = dict(routed=len(ok), use_closed=len(use), share=round(len(use) / max(len(ok), 1), 3), still_routed_when_known=len(alt),
                                         extra_km_median=round(float(np.median(dk)), 2) if dk else None, extra_km_max=round(max(dk), 2) if dk else None)
(T / "closures.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out))
