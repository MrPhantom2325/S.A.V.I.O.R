"""Score today's-map routes on Copernicus GFM again, without treating the places it never judged as dry (24 Dec 2026).

Why     next_pass_route.py set unjudged GFM cells to dry. About half of the road length has both ends in such cells (gfm_unjudged.json).
Rule, written before any new score was seen. Same routers, planning samples (today's map), zones and limits; settings chosen on the other four floods, per truth.
  dry      unjudged = dry (the old way)
  nearest  unjudged = what the nearest judged cell shows (uses no map of ours)
  ours     unjudged = our own map of the next pass (favours us; shown, never used as evidence)
  Also shown: of the shortest and of our routes, the share of length GFM judged, and the split: cut on judged road / fully judged and open / cannot tell.
A statement about which router is best on Copernicus may be made only if it holds with a 95% interval clear of 0 under BOTH dry and nearest. If they disagree: "Copernicus cannot decide this".
Usage: gfm_rescore.py sample | score
"""
import glob
import json
import math
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]; os.chdir(ROOT); sys.path[:0] = [str(ROOT / "Clustering"), str(ROOT), str(ROOT / "paper/flood/analysis")]
import numpy as np  # noqa: E402
from scipy import ndimage  # noqa: E402

import next_pass_model as m  # noqa: E402

ND = ROOT / m.R / "next_pass_nd"; OUT = ROOT / m.R / "gfm_rescore"; OUT.mkdir(exist_ok=True)
PASS = {e: [(d, str((ROOT / p).resolve()), str((ROOT / q).resolve())) for d, p, q in m.passes(e)] for e in m.KEY if m.KEY[e]}
DEM = {e: [str(ROOT / m.FAB / f) for f in m.base(e)[1]] for e in PASS}
os.chdir(ROOT / "Clustering")
import app  # noqa: E402
import roads  # noqa: E402
import routing  # noqa: E402
import sar_scenes  # noqa: E402
import uncertain_routing as ur  # noqa: E402
from uncertain_routing_eval import read_on_grid, read_prob  # noqa: E402

PAIRS = [(e, i) for e in PASS for i in range(len(PASS[e]) - 1)]


def sample():
    for e, i in PAIRS[::-1] if "back" in sys.argv else PAIRS:   # a second worker can start from the other end
        (da, pa, ma), (db, pb, _) = PASS[e][i], PASS[e][i + 1]; f = OUT / f"{e}_{da}_{db}.npz"
        if f.exists():
            continue
        t0 = time.time(); meta = sar_scenes._load(m.KEY[e])[1]; bb = tuple(meta["bbox"]); g = roads.get_graph(m.KEY[e]); c = g.coords
        pt, tr = read_prob(pa, bb); sh = pt.shape; pe, _ = read_prob(pb, bb, like_shape=sh); pm = read_on_grid(ma, bb, like_shape=sh)[0] == 2
        ag = read_on_grid(glob.glob(str(Path(pb).parent / "gfm_agreement_*.tif"))[0], bb, like_shape=sh)[0]; un = ag == 255
        base = np.where(np.isin(ag, (1, 3)), .98, .02); ix = ndimage.distance_transform_edt(un, return_distances=False, return_indices=True)
        P = {"nearest": np.where(un, base[ix[0], ix[1]], base), "ours": np.where(un, pe, base)}
        lat = (bb[1] + bb[3]) / 2; px = (abs(tr.a) * math.cos(math.radians(lat)) + abs(tr.e)) * sar_scenes._M_PER_DEG / 2; D = None
        for q in (sar_scenes._dem_on_grid(bb, sh, tr, dem_path=x) for x in DEM[e]):
            if q is not None:
                D = q if D is None else np.where(np.isnan(D), q, D)
        known = ~np.isnan(D); ground = ndimage.gaussian_filter(np.where(known, D, np.nanmedian(D)), sigma=max(1.0, 30.0 / px))

        def fast(flood, perm, dem, px_m, urban=None, urban_level_m=None):   # as in next_pass_route.py, checked there against the original
            dist, (iy, jx) = ndimage.distance_transform_edt(flood | perm, return_indices=True)
            proxy = np.clip(dist * px_m * sar_scenes.PROXY_CM_PER_M, sar_scenes.MIN_DEPTH_CM, 300.0)
            d = np.where(known & known[iy, jx], (ground[iy, jx] - ground) * 100.0, proxy)
            return np.clip(d, sar_scenes.MIN_DEPTH_CM, sar_scenes.MAX_DEPTH_CM).astype(np.float32), "fast"
        sar_scenes._depth_cm = fast; rng = np.random.default_rng(10000); r = {k: [] for k in P}
        for _ in range(50):
            u = ur.correlated_uniform(sh, 100.0 / px, rng)
            for k in P:
                r[k].append(ur.node_depth_from_mask(u < P[k], pm, D, tr, px, c))
        cc, rr = ~tr * (c[:, 1], c[:, 0]); rr = np.clip(rr.astype(int), 0, sh[0] - 1); cc = np.clip(cc.astype(int), 0, sh[1] - 1)
        tmp = OUT / f"tmp{os.getpid()}.npz"; np.savez_compressed(tmp, judged=~un[rr, cc], **{k: np.stack(v).astype(np.float16) for k, v in r.items()}); os.replace(tmp, f); print(f.name, round(time.time() - t0), "s", flush=True)


def score():
    TAU, MK = (0, .02, .05, .1, .2, .3, .5), tuple(k / 10 for k in range(1, 11)); T = ("own", "dry", "nearest", "ours"); A, keys = {}, []
    for e, i in PAIRS:
        da, db = PASS[e][i][0], PASS[e][i + 1][0]; g = roads.get_graph(m.KEY[e]); L = np.asarray(g.seg_len, float); s = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr)); meta = sar_scenes._load(m.KEY[e])[1]
        Z = [f["properties"] for f in app.run_flood(m.KEY[e], 0.0, 42, 400.0, 8, 0.65)["zones"]["features"] if f["properties"].get("hazard", "flood") == "flood"]
        st = [g.snap(q["centroid_lon"], q["centroid_lat"]) for q in Z]; sn = g.snap_many(np.array([[lo, la] for (_, la, lo) in meta["safe_points"]])); z = np.load(OUT / f"{e}_{da}_{db}.npz")
        nd = lambda t: ur.edge_depth(g, np.load(ND / f"{e}_{da}_{db}_{t}.npy")).astype(np.float32)  # noqa: E731
        X = nd("plan_today"); Y = {"own": nd("score_ours"), "dry": nd("score_gfm"), "nearest": ur.edge_depth(g, z["nearest"].astype(np.float32)), "ours": ur.edge_depth(g, z["ours"].astype(np.float32))}
        J = z["judged"][s] & z["judged"][g.indices]; mean, wet = X.mean(0, dtype=np.float64), (X > 30).mean(0); cost = L * (1 + .09 * mean); keys += [(e, q) for q in range(len(st))]
        for B in (30, 60):
            pb = (X > B).mean(0)
            W = {("shortest", 0): L, ("expected", 0): np.where(mean > B, L + routing._SENTINEL, cost), ("median_depth", 0): np.where(np.median(X, 0) > B, L + routing._SENTINEL, L * (1 + .09 * np.median(X, 0)))}
            W |= {("margin", k): np.where(mean > k * B, L + routing._SENTINEL, cost) for k in MK} | {("ours", t): np.where(pb > t, L + routing._SENTINEL, cost + L * wet) for t in TAU}
            for k, w in W.items():
                rows = []
                for r in ur.route_edges(g, w, st, sn):
                    if r is None:
                        rows.append([0] * 9); continue
                    x = [float((Y[t][:, r] > B).any(1).mean()) for t in T]; j = J[r]; cut = float((Y["dry"][:, r[j]] > B).any(1).mean()) if j.any() else 0.
                    rows.append([1, *x, float(L[r[j]].sum() / L[r].sum()), cut, float(j.all()) * (1 - cut), 1 - cut - float(j.all()) * (1 - cut)])
                A.setdefault((B, *k), []).append(np.array(rows))
        print(e, da, db, flush=True)
    A = {k: np.concatenate(v) for k, v in A.items()}; ev = np.array([k[0] for k in keys]); zn = np.array([f"{k[0]}|{k[1]}" for k in keys]); E = list(PASS); uz = np.unique(zn); mem = {u: np.flatnonzero(zn == u) for u in uz}; rng = np.random.default_rng(0); out = {}
    boots = [np.concatenate([mem[u] for e in E for u in rng.choice([x for x in uz if x.startswith(e + "|")], sum(x.startswith(e + "|") for x in uz))]) for _ in range(1000)]
    for B in (30, 60):
        for q, t in enumerate(T, 1):
            sc = {k: (A[k][:, 0] - 2 * A[k][:, q]) * 100 for k in A if k[0] == B}; pick = {}
            for fam in ("shortest", "median_depth", "expected", "margin", "ours"):
                S = [k for k in sc if k[1] == fam]; h = np.zeros(len(ev)); full = np.zeros((len(ev), 9))
                for e in E:
                    b = max(S, key=lambda k: np.mean([sc[k][ev == x].mean() for x in E if x != e])); h[ev == e] = sc[b][ev == e]; full[ev == e] = A[b][ev == e]
                pick[fam] = (h, full)
            for fam, (h, full) in pick.items():
                n = full[:, 0].sum(); d = pick["ours"][0] - h; lo, hi = np.percentile([d[i].mean() for i in boots], [2.5, 97.5]); out[f"{B}|{t}|{fam}"] = r = dict(routed=n / len(h), stuck_of_routed=full[:, q].sum() / n, score=h.mean(), ours_minus=d.mean(), lo=lo, hi=hi,
                    per_flood=[float(d[ev == e].mean()) for e in E], judged_length=full[:, 5].sum() / n, cut_judged=full[:, 6].sum() / n, open_judged=full[:, 7].sum() / n, cannot_tell=full[:, 8].sum() / n)
                print(f"{B} {t:8s}{fam:13s} routed {r['routed']:.2f} flooded {r['stuck_of_routed']:.2f} score {r['score']:6.1f}  ours minus it {r['ours_minus']:+6.1f} [{lo:+.1f},{hi:+.1f}] floods {' '.join(f'{x:+.0f}' for x in r['per_flood'])} | judged {r['judged_length']:.2f} cut {r['cut_judged']:.2f} open {r['open_judged']:.2f} cannot tell {r['cannot_tell']:.2f}")
    (ROOT / "results/flood/phase1h/gfm_rescore.json").write_text(json.dumps(out, indent=1, default=float))


globals()[sys.argv[1]]()
