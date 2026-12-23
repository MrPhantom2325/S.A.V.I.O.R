"""Pilot: a road-level forecast of "will this road be cut by the next pass", used for routing. GO / NO-GO ONLY (rule in results/flood/phase1i/README.md section 4,
committed d8ecbeb before this file existed): our router must gain >= 1.2 points at 30 cm and >= 2.3 at 60 cm over today's map with the same tuning, and gain in >= 3 of 5 floods
at each limit. Never evidence for the paper: these five floods have been used before.

Target   share of the 200 samples of the next pass in which the road is deeper than 30 / 60 cm (our own maps).
Inputs   (all known on the day) today's chance of 0/30/60 cm and mean depth on the road, the same at the pass before, wet share within 500 m and 2 km and its change, distance to and
         height above the nearest mapped water, height above and distance to permanent water, height against surroundings, slope, depth of the terrain hollow the road lies in, past rain
         (ERA5, days before the pass), rain forecast and soil wetness as issued (GEFS 00 UTC run of the pass day), days to the next pass.
         "basic" leaves out hollow, permanent-water height, forecast and soil; it only describes what they add.
Model    gradient-boosted trees, the fixed settings of next_pass_model.py; each flood has the same weight, roads weighted by length; trained on four floods, used on the fifth.
Routing  ours: closed if chance > tau, tau from the seven values of the routing test, chosen on the other four floods, for today and model alike. Baselines: tuned margin, and
         "close low roads near water" (today at tau 0.1 plus roads under h metres above water within 500 m, h tuned).
Bug note, 23 Dec 2026: run 1 (pilot_run1_bug.*) was a NO-GO but used distance to and height above water taken from next_pass_model.py, where the distance was measured the wrong way round
         (0 on almost all dry land). Found because the "low roads" baseline closed nearly every road. Fixed here; model, settings and go/no-go rule are unchanged; run 2 is final.
Usage: road_cut_pilot.py feat | run
"""
import json
import os
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]; os.chdir(ROOT)
sys.path[:0] = [str(ROOT / "Clustering"), str(ROOT), str(ROOT / "paper/flood/analysis")]
import numpy as np  # noqa: E402

import next_pass_model as m  # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)
ND = ROOT / m.R / "next_pass_nd"; FE = ROOT / m.R / "next_pass_features"; OUT = ROOT / m.R / "road_cut_pilot_v2"; OUT.mkdir(exist_ok=True)
FC = json.loads((ROOT / m.R / "gefs_rain.json").read_text()); PAIRS = {e: [(a[0], b[0], a[1]) for a, b in zip(m.passes(e), m.passes(e)[1:])] for e in m.EV if m.KEY[e]}
TAU = (0, .02, .05, .1, .2, .3, .5); MK = tuple(k / 10 for k in range(1, 11)); LOW = (.5, 1., 2.)
NEW = ["hollow", "above_perm", "dist_perm", "fc_total", "fc_3d", "fc_max24", "soil"]


def feat():
    import rasterio
    from rasterio.warp import Resampling, reproject
    from scipy import ndimage as ndi
    from skimage.morphology import reconstruction
    os.chdir(ROOT / "Clustering"); import roads; import uncertain_routing as ur; os.chdir(ROOT)
    for ev, ps in PAIRS.items():
        os.chdir(ROOT / "Clustering"); g = roads.get_graph(m.KEY[ev]); os.chdir(ROOT); c = np.asarray(g.coords); src = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr)); prev = None; terrain = None
        for a, b, tif in ps:
            f = OUT / f"{ev}__{a}_{b}.npz"; T = ur.edge_depth(g, np.load(ND / f"{ev}_{a}_{b}_plan_today.npy")); X = {f"now{q}": (T > q).mean(0) for q in (0, 30, 60)}; X["now_mean"] = T.mean(0)
            for q in (0, 30, 60):
                X[f"before{q}"] = prev[f"now{q}"] if prev else np.full(len(src), np.nan)
            prev = {k: X[k] for k in ("now0", "now30", "now60")}
            if f.exists():
                continue
            Y = ur.edge_depth(g, np.load(ND / f"{ev}_{a}_{b}_score_ours.npy")); z = np.load(FE / f"{ev}__{a}_{b}.npz"); t = m.load(tif)[1]; r0, c0 = z["crop"]; t = t * t.translation(c0, r0); px = abs(t.e) * 111320
            if terrain is None or terrain[0].shape != z["perm"].shape:
                D = np.full(z["perm"].shape, np.nan, np.float32)
                for d in m.base(ev)[1]:
                    q = np.full(D.shape, np.nan, np.float32)
                    with rasterio.open(m.FAB + d) as s:
                        reproject(rasterio.band(s, 1), q, src_nodata=s.nodata, dst_nodata=np.nan, dst_transform=t, dst_crs="EPSG:4326", resampling=Resampling.bilinear)
                    D = np.where(np.isnan(D), q, D)
                S = ndi.gaussian_filter(np.where(np.isfinite(D), D, np.nanmedian(D)), 30 / px); seed = S.copy(); seed[1:-1, 1:-1] = S.max(); terrain = (reconstruction(seed, S, method="erosion") - S, S)
            pd, ix = ndi.distance_transform_edt(~z["perm"], return_indices=True); G = {k: z[k].astype(np.float32) for k in ("p_500m", "p_2km", "dist_wet", "above_water", "rel_500m", "rel_2km", "slope", "prev_500m", "d_500m")}
            wet = (z["p"] >= .5) | z["perm"]; wd, wi = ndi.distance_transform_edt(~wet, return_indices=True)   # the saved features had this inverted, see the bug note above
            G |= dict(dist_wet=wd * px, above_water=terrain[1] - terrain[1][wi[0], wi[1]])
            G |= dict(hollow=terrain[0], above_perm=terrain[1] - terrain[1][ix[0], ix[1]], dist_perm=pd * px)
            cc, rr = ~t * (c[:, 1], c[:, 0]); rr = np.clip(rr.astype(int), 0, D.shape[0] - 1); cc = np.clip(cc.astype(int), 0, D.shape[1] - 1)
            for k, v in G.items():
                n = v[rr, cc]; X[k] = (np.maximum if k in ("p_500m", "p_2km", "prev_500m", "d_500m", "hollow", "slope") else np.minimum)(n[src], n[g.indices])
            sc = json.loads(str(z["scalars"])) | FC[f"{ev}_{a}_{b}"]
            for k in ("gap", "box_share", "box_change", "rain3", "rain7", "rain30", "fc_total", "fc_3d", "fc_max24", "soil"):
                X[k] = np.full(len(src), np.nan if sc[k] is None else sc[k], np.float32)
            np.savez_compressed(f, y30=(Y > 30).mean(0).astype(np.float32), y60=(Y > 60).mean(0).astype(np.float32), names=np.array(list(X)), X=np.stack([np.asarray(v, np.float32) for v in X.values()], 1), once=src < g.indices); print(f.name, len(src), flush=True)


def run():
    from sklearn.ensemble import HistGradientBoostingRegressor
    os.chdir(ROOT / "Clustering"); import app; import roads; import routing; import sar_scenes; import uncertain_routing as ur
    fl = {e: m.EV[e][2] for e in PAIRS}; files = [(e, a, b) for e in PAIRS for a, b, _ in PAIRS[e]]; P = {}; rng = np.random.default_rng(0); rows = []
    for e, a, b in files:
        z = np.load(OUT / f"{e}__{a}_{b}.npz"); names = list(z["names"]); ii = np.flatnonzero(z["once"]); ii = rng.choice(ii, min(40000, len(ii)), replace=False); rows.append((e, z["X"][ii], z["y30"][ii], z["y60"][ii], ii))
    LEN = {e: np.asarray(roads.get_graph(m.KEY[e]).seg_len, float) for e in PAIRS}
    for held in sorted(set(fl.values())):
        tr = [r for r in rows if fl[r[0]] != held]; X = np.concatenate([r[1] for r in tr]); f = np.concatenate([np.full(len(r[4]), fl[r[0]]) for r in tr]); w = np.concatenate([LEN[r[0]][r[4]] for r in tr])
        for u in np.unique(f):
            w[f == u] /= w[f == u].sum()
        w *= len(w) / w.sum()
        for v in ("full", "basic"):
            ix = [i for i, n in enumerate(names) if v == "full" or n not in NEW]
            for q, B in ((2, 30), (3, 60)):
                M = HistGradientBoostingRegressor(max_iter=300, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=2000, early_stopping=False, random_state=0).fit(X[:, ix], np.concatenate([r[q] for r in tr]), sample_weight=w)
                for e, a, b in files:
                    if fl[e] == held:
                        P[(v, B, e, a)] = np.clip(M.predict(np.load(OUT / f"{e}__{a}_{b}.npz")["X"][:, ix]), 0, 1).astype(np.float32)
        print("trained without", held, flush=True)
    A = {}; keys = []; road = []
    for e in PAIRS:
        meta = sar_scenes._load(m.KEY[e])[1]; g = roads.get_graph(m.KEY[e]); L = LEN[e]; Z = [f["properties"] for f in app.run_flood(m.KEY[e], 0.0, 42, 400.0, 8, 0.65)["zones"]["features"] if f["properties"].get("hazard", "flood") == "flood"]
        st = [g.snap(q["centroid_lon"], q["centroid_lat"]) for q in Z]; sn = g.snap_many(np.array([[lo, la] for (_, la, lo) in meta["safe_points"]]))
        for a, b, _ in PAIRS[e]:
            z = np.load(OUT / f"{e}__{a}_{b}.npz"); X = dict(zip(names, z["X"].T)); Y = ur.edge_depth(g, np.load(ND / f"{e}_{a}_{b}_score_ours.npy")).astype(np.float32); Yg = ur.edge_depth(g, np.load(ND / f"{e}_{a}_{b}_score_gfm.npy")).astype(np.float32); keys += [(e, a, i) for i in range(len(st))]
            cost = L * (1 + .09 * X["now_mean"])
            for B in (30, 60):
                pb = {"today": X[f"now{B}"], "full": P[("full", B, e, a)], "basic": P[("basic", B, e, a)]}; w30 = {"today": X["now30"], "full": P[("full", 30, e, a)], "basic": P[("basic", 30, e, a)]}

                def go(tag, shut):
                    k, wet = tag; R = []
                    for r in ur.route_edges(g, np.where(shut, L + routing._SENTINEL, cost + (L * wet if wet is not None else 0)), st, sn):
                        s, h = (np.nan, np.nan) if r is None else ((Y[:, r] > B).any(1).mean(), (Yg[:, r] > B).any(1).mean()); R.append((0, 0, 0, 0) if r is None else (1 - s, s, 1 - h, h))
                    A.setdefault((B, *k), []).append(np.array(R))
                for n in pb:
                    for t in TAU:
                        go((("ours_" + n, t), w30[n]), pb[n] > t)
                for k in MK:
                    go((("margin", k), None), X["now_mean"] > k * B)
                for h in LOW:
                    go((("low_roads", h), w30["today"]), (pb["today"] > .1) | ((X["above_water"] < h) & (X["dist_wet"] < 500)))
                o = pb["today"] <= .1; y = z[f"y{B}"]; s = o & (y >= .5); q = o & (y < .1)
                for n in ("full", "basic"):
                    road.append((e, B, n, L[s].sum(), L[s & (pb[n] > .1)].sum(), L[q].sum(), L[q & (pb[n] > .1)].sum(), float(np.average((pb[n] - y) ** 2, weights=L)), float(np.average((pb["today"] - y) ** 2, weights=L))))
            print(e, a, b, flush=True)
    A = {k: np.concatenate(v) for k, v in A.items()}; ev = np.array([k[0] for k in keys]); zone = np.array([f"{k[0]}{k[2]}" for k in keys]); E = list(PAIRS); uz = np.unique(zone); mem = {u: np.flatnonzero(zone == u) for u in uz}; out = {}
    boots = [np.concatenate([mem[u] for e in E for u in rng.choice([x for x in uz if x.startswith(e)], sum(x.startswith(e) for x in uz))]) for _ in range(1000)]

    def tuned(B, fam):
        S = [k for k in A if k[0] == B and k[1] == fam]; h = np.zeros((len(keys), 4)); ch = []
        for e in E:
            best = max(S, key=lambda k: np.mean([(A[k][ev == x][:, 0] - A[k][ev == x][:, 1]).mean() for x in E if x != e])); h[ev == e] = A[best][ev == e]; ch.append(best[2])
        return h * 100, ch
    verdict = []
    for B in (30, 60):
        base, c0 = tuned(B, "ours_today"); print(f"== {B} cm  today ours reached {base[:, 0].mean():.1f} stuck {base[:, 1].mean():.1f} tau {c0}")
        for fam in ("ours_full", "ours_basic", "margin", "low_roads"):
            h, ch = tuned(B, fam); d = (h[:, 0] - h[:, 1]) - (base[:, 0] - base[:, 1]); lo, hi = np.percentile([d[i].mean() for i in boots], [2.5, 97.5]); per = [float(d[ev == e].mean()) for e in E]; dg = ((h[:, 2] - h[:, 3]) - (base[:, 2] - base[:, 3])).mean()
            out[f"{B}_{fam}"] = dict(reached=h[:, 0].mean(), stuck=h[:, 1].mean(), gain=d.mean(), lo=lo, hi=hi, per_flood=dict(zip(E, per)), setting=ch, gain_on_gfm=dg)
            print(f"  {fam:11s} reached {h[:, 0].mean():5.1f} stuck {h[:, 1].mean():4.1f}  gain {d.mean():+.2f} [{lo:+.1f},{hi:+.1f}] floods {' '.join(f'{x:+.1f}' for x in per)}  on GFM {dg:+.1f}  setting {ch}")
        v = out[f"{B}_ours_full"]; verdict.append(v["gain"] >= {30: 1.2, 60: 2.3}[B] and sum(x > 0 for x in v["per_flood"].values()) >= 3)
        for n in ("full", "basic"):
            R = np.array([r[3:] for r in road if r[1] == B and r[2] == n]); print(f"  roads, {n}: warned of {R[:, 1].sum() / R[:, 0].sum():.2f} of later-cut length, false warnings {R[:, 3].sum() / R[:, 2].sum():.3f}, error {R[:, 4].mean():.4f} (today {R[:, 5].mean():.4f})")
    out["GO"] = bool(all(verdict)); print("GO" if out["GO"] else "NO-GO", verdict); (ROOT / "results/flood/phase1i/pilot.json").write_text(json.dumps(out, indent=1, default=float))


globals()[sys.argv[1]]()
