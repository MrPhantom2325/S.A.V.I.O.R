"""Plan routes on today's map, on the recalibrated map and on the forecast map; score all on the next real pass.

One pass pair per call. Same zones, safe points, planning seed (0) and scoring seed (10000) as the published next-pass
test, so "today" repeats it. Settings grid and road limits follow journal_readiness/whole_route_protocol.md. Routes are
scored on our own map of pass t+1 (200 samples) and on Copernicus GFM's map of it (50 samples), which is independent of
our model. GFM covers most but not all pixels; pixels it does not judge count as dry.

Routers: shortest, depth_only, margin_k, ours_tau, and "whole" (journal_readiness/whole_route/wr.py: of all candidate
routes, the one open in most planning samples; its share of open samples is kept in the last column as the go/no-go score).
Sampled node depths are kept in --nd so new planning maps can be added without re-sampling the truth.

Usage: next_pass_route.py --event E --pair 20220604_20220606 --maps DIR --out-dir D [--n-eval 200]
"""
import argparse
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
os.chdir(ROOT)
sys.path[:0] = [str(ROOT / "Clustering"), str(ROOT), str(ROOT / "paper/flood/analysis")]
import glob  # noqa: E402

import numpy as np  # noqa: E402
from scipy import ndimage  # noqa: E402

import next_pass_model as npm  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--event", required=True); ap.add_argument("--pair", required=True)
ap.add_argument("--maps", required=True); ap.add_argument("--out-dir", required=True)
ap.add_argument("--nd", required=True); ap.add_argument("--plans", nargs="+", default=["recal", "forecast"])
ap.add_argument("--n-eval", type=int, default=200); ap.add_argument("--n-cost", type=int, default=50)
a = ap.parse_args()
out = Path(a.out_dir).resolve() / f"{a.event}_{a.pair}.json"
if out.exists():
    sys.exit(0)
t0 = time.time()
A, B_ = a.pair.split("_")
ps = {d: (p, m) for d, p, m in npm.passes(a.event)}
key = npm.KEY[a.event]
files = {"today": ps[A][0], **{n: f"{a.maps}/{a.event}_{a.pair}_{n}_prob_u8.tif" for n in a.plans}}
files = {k: str(Path(v).resolve()) for k, v in files.items()}
nextp, perm_f = str(Path(ps[B_][0]).resolve()), str(Path(ps[A][1]).resolve())
gfm_f = str(Path(glob.glob(str(Path(ps[B_][0]).parent / "gfm_agreement_*.tif"))[0]).resolve())
dem_fs = [str((ROOT / npm.FAB / d).resolve()) for d in npm.base(a.event)[1]]
os.chdir(ROOT / "Clustering")
import app  # noqa: E402
import roads  # noqa: E402
import routing  # noqa: E402
import sar_scenes  # noqa: E402
import uncertain_routing as ur  # noqa: E402
from uncertain_routing_eval import read_on_grid, read_prob  # noqa: E402

meta = sar_scenes._load(key)[1]; bbox = tuple(meta["bbox"])
P = {}
P["today"], tr = read_prob(files["today"], bbox)
shape = P["today"].shape
for k in a.plans:
    P[k], _ = read_prob(files[k], bbox, like_shape=shape)
pe, _ = read_prob(nextp, bbox, like_shape=shape)
pm = read_on_grid(perm_f, bbox, like_shape=shape)[0] == 2
ag = read_on_grid(gfm_f, bbox, like_shape=shape)[0]
pg = np.where(np.isin(ag, (1, 3)), 0.98, 0.02); pg[ag == 255] = 0
lat = (bbox[1] + bbox[3]) / 2
px = (abs(tr.a) * math.cos(math.radians(lat)) + abs(tr.e)) * sar_scenes._M_PER_DEG / 2
D = None
for f in dem_fs:
    q = sar_scenes._dem_on_grid(bbox, shape, tr, dem_path=f)
    if q is not None:
        D = q if D is None else np.where(np.isnan(D), q, D)
known = ~np.isnan(D)
ground = ndimage.gaussian_filter(np.where(known, D, np.nanmedian(D)), sigma=max(1.0, 30.0 / px))


def fast_depth(flood, perm, dem, px_m, urban=None, urban_level_m=None):
    """sar_scenes._depth_cm with the smoothed ground kept between samples (no town layer here)."""
    dist, (iy, ix) = ndimage.distance_transform_edt(flood | perm, return_indices=True)
    proxy = np.clip(dist * px_m * sar_scenes.PROXY_CM_PER_M, sar_scenes.MIN_DEPTH_CM, 300.0)
    d = np.where(known & known[iy, ix], (ground[iy, ix] - ground) * 100.0, proxy)
    return np.clip(d, sar_scenes.MIN_DEPTH_CM, sar_scenes.MAX_DEPTH_CM).astype(np.float32), "fast"


g = roads.get_graph(key); c = g.coords
chk = ur.node_depth_from_mask(P["today"] >= .5, pm, D, tr, px, c)
sar_scenes._depth_cm = fast_depth
assert np.allclose(chk, ur.node_depth_from_mask(P["today"] >= .5, pm, D, tr, px, c), atol=.01), "fast depth differs"
z = [f["properties"] for f in app.run_flood(key, 0.0, 42, 400.0, 8, 0.65)["zones"]["features"]
     if f["properties"].get("hazard", "flood") == "flood"]
st = [g.snap(q["centroid_lon"], q["centroid_lat"]) for q in z]
sn = g.snap_many(np.array([[lo, la] for (_, la, lo) in meta["safe_points"]]))
cp = 100.0 / px


nd_dir = Path(ROOT / a.nd); nd_dir.mkdir(parents=True, exist_ok=True)


def many(probs, n, seed, tag):
    """Edge depths per map, all maps thresholded on the same random fields; node depths cached per map."""
    fs = {k: nd_dir / f"{a.event}_{a.pair}_{tag}_{k}.npy" for k in probs}
    todo = {k: p for k, p in probs.items() if not fs[k].exists()}
    rng = np.random.default_rng(seed); r = {k: [] for k in todo}
    for _ in range(n if todo else 0):
        u = ur.correlated_uniform(shape, cp, rng)
        for k, p in todo.items():
            r[k].append(ur.node_depth_from_mask(u < p, pm, D, tr, px, c))
    for k, v in r.items():
        np.save(str(fs[k]) + ".tmp.npy", np.stack(v).astype(np.float32)); os.replace(str(fs[k]) + ".tmp.npy", fs[k])
    return {k: ur.edge_depth(g, np.load(f)).astype(np.float32) for k, f in fs.items()}


ec = many(P, a.n_cost, 0, "plan")
truth = {"ours": many({"ours": pe}, a.n_eval, 10000, "score")["ours"], "gfm": many({"gfm": pg}, 50, 10000, "score")["gfm"]}
print(f"sampled in {time.time() - t0:.0f}s", flush=True)
L = np.asarray(g.seg_len, float); rows = []


def score(mp, name, B, i, r, go=None):
    rows.append([mp, name, B, i] + ([None] * 3 if r is None else [round(float((e[:, r] > B).any(1).mean()), 4) for e in truth.values()]
                                    + [round(float(L[r].sum() / 1000), 2)]) + [go])


def run(mp, name, B, w, cand=None):
    for i, r in enumerate(ur.route_edges(g, w, st, sn)):
        score(mp, name, B, i, r)
        if cand is not None and r is not None:
            cand[i].append(r)


def blk(b, w):
    return np.where(b, L + routing._SENTINEL, w)


for B in (30, 60, 100, 250):
    run("none", "shortest", B, L.copy())
    for mp, e in ec.items():
        det = ur.edge_depth(g, ur.node_depth_from_mask(P[mp] >= .5, pm, D, tr, px, c))
        mean, pb, wet = e.mean(0, dtype=np.float64), (e > B).mean(0), (e > 30).mean(0)
        cost, bc, cand = L * (1 + .09 * mean), e > B, [[] for _ in st]
        run(mp, "depth_only", B, blk(det > B, L * (1 + .09 * det)))
        run(mp, "expected", B, blk(mean > B, cost))
        for k in (.1, .2, .3, .4, .5, .6, .7, .8, .9, 1.0):
            run(mp, f"margin_{k}", B, blk(mean > k * B, cost), cand)
        for t in (0, .02, .05, .1, .2, .3, .5):
            run(mp, f"ours_{t}", B, blk(pb > t, cost + L * wet), cand)
        q = (bc.sum(0) + .5) / (len(bc) + 1)
        for w in [blk(b, L) for b in bc] + [-np.log1p(-q) * 1e3 + 1e-4 * L, pb * 1e3 + 1e-4 * L]:
            for i, r in enumerate(ur.route_edges(g, w, st, sn)):
                if r is not None:
                    cand[i].append(r)
        for i, cs in enumerate(cand):
            best = max(cs, key=lambda r, bc=bc: (1 - bc[:, r].any(1).mean(), -L[r].sum())) if cs else None
            score(mp, "whole", B, i, best, None if best is None else round(float(1 - bc[:, best].any(1).mean()), 3))
out.parent.mkdir(parents=True, exist_ok=True)
with tempfile.NamedTemporaryFile("w", dir=out.parent, delete=False, suffix=".part") as f:
    json.dump({"key": key, "event": a.event, "pair": a.pair, "cols": ["map", "router", "block_cm", "zone", "stuck_ours", "stuck_gfm", "km", "open_share"],
               "rows": rows}, f)
os.replace(f.name, out)
print(a.event, a.pair, len(z), "zones", round(time.time() - t0), "s", flush=True)
