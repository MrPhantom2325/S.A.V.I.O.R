"""Silchar town, 28 June 2022: what reported road closures add when radar cannot see flooded streets (case study, not a validation).

234 town grid points to the nearest of 13 hospitals (inputs of town_hospitals/). Planned on our 28 June map only, no town layer, FABDEM.
"unknown": the router knows only the map. "known": it is also told that the ASDMA-listed roads are closed. Main list = the seven roads used
before (named in OSM). Wider list adds spelling variants of listed roads (Chincoori = Chengkoori, Chondi Choron = Chandicharan) and Jail Road
(30 June report). NH road, Bilpar, Subhas Nagar, Kanakpur and Meherpur are listed too but cannot be tied to one OSM road, so closures are incomplete.
Avoiding a road one was told about is no achievement; the results are the share of uninformed routes that use a closed road, and the cost of knowing.
Router settings were chosen on the other four floods (next_pass_route_summary.py): margin 0.4, tau 0.1 at both limits.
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

SET = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
SEVEN = ("Public School Road", "Vivekananda Road", "Asram Road", "Church Road", "NS Avenue", "Ambika Patty", "Panchayat Road - Das Colony")
WIDER = SEVEN + ("Chincoori Road", "Chondi Choron Road", "Jail Road")
T = Path("results/flood/phase1d/town_hospitals"); hosp, starts = (json.loads((T / f).read_text()) for f in ("hospitals.json", "starts.json"))
ways = [e for e in json.loads(Path("results/flood/phase1d/osm_named_roads_silchar_2022-06-28.json").read_text())["elements"] if e.get("geometry")]
key = npm.KEY["silchar2022"]; pf, mf = next((str(Path(p).resolve()), str(Path(m).resolve())) for d, p, m in npm.passes("silchar2022") if d == "20220628")
dem_fs = [str((ROOT / npm.FAB / d).resolve()) for d in npm.base("silchar2022")[1]]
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
g = roads.get_graph(key); c = np.asarray(g.coords); L = np.asarray(g.seg_len, float); src = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr)); M = np.array([110600., 101000.])
mid = (c[src] + c[g.indices]) / 2


def closed(names):
    """Graph edges whose two ends and middle all lie within 12 m of a listed road."""
    pts = []
    for e in ways:
        if e["tags"].get("name") in names:
            G = np.array([(p["lat"], p["lon"]) for p in e["geometry"]]) * M
            for u, v in zip(G, G[1:]):
                n = max(int(np.hypot(*(v - u)) // 3), 1); pts.append(u + (v - u) * np.linspace(0, 1, n + 1)[:, None])
    t = cKDTree(np.vstack(pts)); nd = t.query(c * M)[0] <= 12
    return nd[src] & nd[g.indices] & (t.query(mid * M)[0] <= 12)


rng = np.random.default_rng(0); nd = []
for _ in range(50):
    nd.append(ur.node_depth_from_mask(ur.correlated_uniform(P.shape, 100 / px, rng) < P, pm, D, tr, px, c))
e = ur.edge_depth(g, np.stack(nd)); det = ur.edge_depth(g, ur.node_depth_from_mask(P >= .5, pm, D, tr, px, c)); mean = e.mean(0); wet = (e > 30).mean(0)
st = [g.snap(lo, la) for _, lo, la in starts]; hn = [g.snap(lo, la) for _, lo, la in hosp]; out = dict(n_starts=len(st))
for lab, names in (("seven", SEVEN), ("wider", WIDER)):
    C = closed(names); out[f"{lab}_closed_km"] = round(float(L[C].sum() / 2000), 2); print(lab, "closed km", out[f"{lab}_closed_km"], flush=True)
    for B in (30, 60):
        k, t = SET.get(str(B), (.4, .1)); cost = L * (1 + .09 * mean); X = lambda b, w: np.where(b, L + routing._SENTINEL, w)
        W = dict(shortest=L.copy(), depth_only=X(det > B, L * (1 + .09 * det)), expected=X(mean > B, cost), margin=X(mean > k * B, cost), ours=X((e > B).mean(0) > t, cost + L * wet))
        for n, w in W.items():
            r0 = ur.route_edges(g, w, st, hn); r1 = ur.route_edges(g, np.where(C, L + routing._SENTINEL, w), st, hn)
            ok = [i for i, r in enumerate(r0) if r is not None]; use = [i for i in ok if C[r0[i]].any()]; alt = [i for i in use if r1[i] is not None]
            dk = [float(L[r1[i]].sum() - L[r0[i]].sum()) / 1000 for i in alt]
            out[f"{lab}_{B}_{n}"] = v = dict(routed=len(ok), use_closed=len(use), share=round(len(use) / max(len(ok), 1), 3), closed_km=round(float(sum(L[r0[i]][C[r0[i]]].sum() for i in use) / 1000), 1),
                                             still_routed_when_known=len(alt), extra_km_median=round(float(np.median(dk)), 2) if dk else None, extra_km_max=round(max(dk), 2) if dk else None)
            print(lab, B, n, v, flush=True)
Path(ROOT / "results/flood/phase1d/town_reported_closures.json").write_text(json.dumps(out | dict(settings=SET), indent=1))
