"""Forecast the flood map of the next Sentinel-1 pass, so routes can be planned on it (23 Dec 2026).

Today's map is what the routers plan on, but people travel until the next pass. This model takes pass t (and the pass
before it), terrain, past rain and the known gap in days, and predicts the flood probability at pass t+1 per 20 m cell.
Its output is an ordinary prob_u8 map, so every router can plan on it with no change.

Rules written before any score was seen:
  data     the 41 next-pass pairs of the routing test (5 floods), plus the 7 pairs of the June 2022 Cachar district box
           as extra training cells for the June 2022 flood (never in training when June 2022 is held out).
  target   the mapped flood probability at t+1; squared error, so the output is the expected probability.
  inputs   known at time t only. No rain after t. No orbit direction: the model must not learn differences between
           morning and evening passes instead of water.
  test     each flood is predicted by a model trained on the other four. Check: hold out the whole region (the three
           Barak-valley floods together).
  model    gradient-boosted trees with fixed settings, no tuning; every flood has the same total weight.
  compared with  today: p(t) as it is.   recal: the same model given only p(t) and the gap, so any gain of "forecast"
           over "recal" comes from terrain, history and rain rather than from softening over-confident probabilities.
  gate     "forecast" must have a lower Brier score than both in at least 4 of 5 floods to be called a better map.
  routing  scored as in journal_readiness/whole_route_protocol.md: reached minus stuck, road limits 30 and 60 cm main.

Usage: features --out DIR [--jobs 2] | evaluate --feat DIR --out J.json | write --feat DIR --out-dir DIR
"""
import argparse
import datetime as dt
import glob
import gzip
import json
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

R = Path("datasets_used/03_flood_maps")
FAB = "flood-management/data/fabdem/"
# 25 Dec 2026: the Barak events had only N24E092; 28% of each pass (past 93 E or 25 N) got the median height. The routing areas lie inside that tile.
EV = {  # event: (pass folder, DEMs, flood it belongs to, region, rain points lat/lon: the area and upstream)
    "silchar2022": (R / "phase1e_passes/results_flood_phase1e/silchar2022", [f"fabdem_{t}.tif" for t in ("N24E092", "N24E093", "N25E092", "N25E093")], "jun2022", "barak",
                    [(24.8, 92.8), (24.9, 93.4), (24.4, 93.3), (25.2, 93.0)]),
    "cachar_jun2022_district": (R / "phase1h_kaggle/results_flood_phase1h/cachar_jun2022_district", None, "jun2022", "barak", None),
    "cachar_may2022": (R / "phase1h_kaggle/results_flood_phase1h/cachar_may2022", None, "may2022", "barak", None),
    "barak_2025": (R / "phase1h_kaggle/results_flood_phase1h/barak_2025", None, "barak2025", "barak", None),
    "assam2024": (R / "phase1e_passes/results_flood_phase1e/assam2024", ["fabdem_N26E092.tif", "fabdem_N26E093.tif"],
                  "assam2024", "assam2024", [(26.6, 92.9), (27.3, 92.8), (27.2, 94.2), (27.8, 95.3)]),
    "upper_assam_2026": (R / "phase1h_passes/results_flood_phase1h/upper_assam_2026", ["fabdem_N26-27E094.tif"],
                         "upper2026", "upper", [(26.9, 94.5), (27.4, 94.2), (27.8, 95.3), (26.6, 94.6)]),
}
COLS = ["p", "p_100m", "p_500m", "p_2km", "dist_wet", "above_water", "rel_500m", "rel_2km", "slope", "prev_p", "prev_500m",
        "d_500m", "box_share", "box_change", "prev_gap", "gap", "rain3", "rain7", "rain30"]
RECAL = ["p", "gap"]
N = 60000   # cells sampled per pair
KEY = {"silchar2022": "sar_silchar_2022_ne", "cachar_jun2022_district": None, "cachar_may2022": "sar_cachar_may2022_ne",
       "barak_2025": "sar_barak_2025_ne", "assam2024": "sar_assam_2024_ne", "upper_assam_2026": "sar_upper_assam_2026_ne"}


def base(ev):
    return EV["silchar2022"] if EV[ev][1] is None else EV[ev]


def passes(ev):
    out = []
    for d in sorted(glob.glob(str(EV[ev][0] / "2*"))):
        p = [x for x in glob.glob(d + "/*prob_u8.tif") if "vhcut" not in x]
        m = [x for x in glob.glob(d + "/*disaster_map_geo.tif") if "vhcut" not in x]
        out.append((Path(d).name, p[0], m[0]))
    return out


def rain(ev, days, cache):
    """Mean daily rain (mm) over the event's points, from the ERA5 archive on open-meteo.com."""
    f = Path(cache) / f"rain_{base(ev)[2]}_{days[0]}.json"
    a, b = (dt.datetime.strptime(x, "%Y%m%d").date() for x in (days[0], days[-1]))
    if not f.exists():
        pts = base(ev)[4]
        u = ("https://archive-api.open-meteo.com/v1/archive?latitude=" + ",".join(str(p[0]) for p in pts)
             + "&longitude=" + ",".join(str(p[1]) for p in pts)
             + f"&start_date={a - dt.timedelta(31)}&end_date={b}&daily=precipitation_sum&timezone=Asia%2FKolkata")
        f.write_text(urllib.request.urlopen(u, timeout=60).read().decode())
    j = json.loads(f.read_text())
    v = np.nanmean([np.array(x["daily"]["precipitation_sum"], float) for x in j], axis=0)
    return dict(zip(j[0]["daily"]["time"], v))


def load(path, k=2):
    import rasterio
    with rasterio.open(path) as d:
        a = d.read(1); t = d.transform
    h, w = a.shape[0] // k * k, a.shape[1] // k * k
    return a[:h, :w], t * t.scale(k, k)


def coarse(a, k=2):
    return np.nanmean(a.reshape(a.shape[0] // k, k, a.shape[1] // k, k), axis=(1, 3), dtype=np.float32)


def one(job):
    import rasterio
    from rasterio.warp import Resampling, reproject
    from scipy import ndimage as ndi
    ev, i, out = job
    ps = passes(ev); (da, pa, ma), (db, pb, _) = ps[i], ps[i + 1]
    f = Path(out) / f"{ev}__{da}_{db}.npz"
    if f.exists():
        return f"{f.name} cached"

    def prob(x):
        a, t = load(x); z = a.astype(np.float32) / 250; z[a == 255] = np.nan
        with np.errstate(all="ignore"):
            return coarse(z), t
    p, t = prob(pa); q, _ = prob(pb)
    m, _ = load(ma); perm = coarse((m == 2).astype(np.float32)) >= .5
    bad = ~np.isfinite(p) | ~np.isfinite(q)
    px = abs(t.e) * 111320
    dem = np.full(p.shape, np.nan, np.float32)
    for d in base(ev)[1]:
        part = np.full(p.shape, np.nan, np.float32)
        with rasterio.open(FAB + d) as s:
            reproject(rasterio.band(s, 1), part, src_nodata=s.nodata, dst_nodata=np.nan, dst_transform=t,
                      dst_crs="EPSG:4326", resampling=Resampling.bilinear)
        dem = np.where(np.isnan(dem), part, dem)
    known = np.isfinite(dem) & (dem > -100); D = np.where(known, dem, np.nanmedian(dem)).astype(np.float32)
    p0 = np.nan_to_num(p); p0[perm] = 1

    def g(a, s):
        return ndi.gaussian_filter(a.astype(np.float32), s / px)
    wet = (p0 >= .5) | perm
    dist, idx = ndi.distance_transform_edt(~wet, return_indices=True)   # 23 Dec 2026: was (wet), i.e. distance to DRY ground, so 0 on dry land
    S30 = g(D, 30); surf = S30[idx[0], idx[1]]
    X = dict(p=np.where(perm, 1, p0), p_100m=g(p0, 100), p_500m=g(p0, 500), p_2km=g(p0, 2000), dist_wet=dist * px,
             above_water=S30 - surf, rel_500m=S30 - g(D, 500), rel_2km=S30 - g(D, 2000), slope=np.hypot(*np.gradient(S30, px)))
    X["above_water"][~known] = np.nan
    ok = ~bad & ~perm
    box = float((p0[ok] >= .5).mean())

    def day(s):
        return dt.datetime.strptime(s, "%Y%m%d").date()
    sc = dict(box_share=box, box_change=np.nan, prev_gap=np.nan, gap=(day(db) - day(da)).days)
    if i > 0:
        r, _ = prob(ps[i - 1][1]); r = np.where(np.isfinite(r), r, p0); r[perm] = 1
        X.update(prev_p=r, prev_500m=g(r, 500)); X["d_500m"] = X["p_500m"] - X["prev_500m"]
        sc.update(box_change=box - float((r[ok] >= .5).mean()), prev_gap=(day(da) - day(ps[i - 1][0])).days)
    else:
        for c in ("prev_p", "prev_500m", "d_500m"):
            X[c] = np.full(p.shape, np.nan, np.float32)
    rr = rain(ev, [x[0] for x in ps], out)
    for n in (3, 7, 30):   # whole days before the pass only
        sc[f"rain{n}"] = float(np.nansum([rr.get(str(day(da) - dt.timedelta(j)), np.nan) for j in range(1, n + 1)]))
    y = np.nan_to_num(q); cols = [np.full(p.shape, sc[c], np.float32) if c in sc else X[c] for c in COLS]
    ii = np.flatnonzero(ok); ii = np.random.default_rng(int(da)).choice(ii, min(N, len(ii)), replace=False)
    keep = dict(X=np.stack([c.ravel()[ii] for c in cols], 1).astype(np.float32), y=y.ravel()[ii].astype(np.float32), scalars=json.dumps(sc))
    if KEY[ev]:   # the routing area only (whole box would need 15 GB), with its place in the full grid
        w, so, e, n_ = json.load(gzip.open(f"Clustering/scenes/{KEY[ev]}.json.gz"))["meta"]["bbox"]
        c0, r0 = (int(np.floor(v)) for v in ~t * (w, n_)); c1, r1 = (int(np.ceil(v)) for v in ~t * (e, so))
        r0, c0 = max(r0, 0), max(c0, 0); cr = (slice(r0, r1 + 1), slice(c0, c1 + 1))
        keep.update(crop=np.array([r0, c0]), perm=perm[cr], **{k: v[cr].astype(np.float16) for k, v in X.items()})
    np.savez_compressed(f, **keep)
    return f"{f.name} {p.shape} share {box:.3f} -> {float((np.nan_to_num(q)[ok] >= .5).mean()):.3f} {sc}"


def design(z, sel, cols):
    sc = json.loads(str(z["scalars"]))
    return np.stack([np.full(len(sel[0]), sc[c], np.float32) if c in sc else z[c][sel].astype(np.float32) for c in cols], 1)


def sample(files):
    rows = []
    for f in files:
        with np.load(f) as z:
            rows.append((z["X"], z["y"], f.name.split("__")[0], f.stem.split("__")[1]))
    return rows


def fit(rows, cols):
    from sklearn.ensemble import HistGradientBoostingRegressor
    ix = [COLS.index(c) for c in cols]
    X = np.concatenate([r[0][:, ix] for r in rows]); y = np.concatenate([r[1] for r in rows])
    fl = np.concatenate([np.full(len(r[1]), EV[r[2]][2]) for r in rows])
    w = np.zeros(len(y))
    for u in np.unique(fl):
        w[fl == u] = 1 / (fl == u).sum()
    m = HistGradientBoostingRegressor(max_iter=300, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=2000,
                                      early_stopping=False, random_state=0)
    return m.fit(X, y, sample_weight=w * len(y) / w.sum()), ix


def scores(p, y):
    b, h, t = float(((p - y) ** 2).mean()), p >= .5, y >= .5
    k = np.clip((p * 10).astype(int), 0, 9)
    e = np.abs(np.bincount(k, p, 10) - np.bincount(k, y, 10)).sum() / len(p)
    return dict(brier=b, iou=float((h & t).sum() / max((h | t).sum(), 1)), ece=float(e),
                share=float(h.mean()), share_next=float(t.mean()))


def evaluate(a):
    files = sorted(Path(a.feat).glob("*.npz")); rows = sample(files); out = {}
    for mode, key in (("flood", 2), ("region", 3)):
        out[mode] = {}
        for held in sorted({EV[r[2]][key] for r in rows}):
            tr = [r for r in rows if EV[r[2]][key] != held]
            te = [r for r in rows if EV[r[2]][key] == held and r[2] != "cachar_jun2022_district"]
            pr = {"today": [r[0][:, 0] for r in te]}
            for name, cols in (("recal", RECAL), ("forecast", COLS)):
                m, ix = fit(tr, cols); pr[name] = [np.clip(m.predict(r[0][:, ix]), 0, 1) for r in te]
            res = dict(pairs={r[2] + "_" + r[3]: {k: scores(v[i], r[1]) for k, v in pr.items()} for i, r in enumerate(te)})
            for k, v in pr.items():
                s = [scores(v[i], r[1]) for i, r in enumerate(te)]
                res[k] = {c: round(float(np.mean([x[c] for x in s])), 4) for c in s[0]}
            out[mode][held] = res
            print(mode, held, *(f"{k}: Brier {res[k]['brier']:.4f} IoU {res[k]['iou']:.3f} ECE {res[k]['ece']:.3f} |" for k in pr), flush=True)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True); Path(a.out).write_text(json.dumps(out, indent=1))


def write(a):
    """Full-resolution next-pass maps for the routing test, each from the model that never saw that flood."""
    import rasterio
    from scipy import ndimage as ndi
    files = sorted(Path(a.feat).glob("*.npz")); rows = sample(files); o = Path(a.out_dir); o.mkdir(parents=True, exist_ok=True)
    for held in sorted({EV[r[2]][2] for r in rows}):
        ms = {n: fit([r for r in rows if EV[r[2]][2] != held], c) for n, c in (("recal", RECAL), ("forecast", COLS))}
        for f in files:
            ev, pair = f.stem.split("__")
            if EV[ev][2] != held or ev == "cachar_jun2022_district":
                continue
            z = np.load(f); sel = np.nonzero(~z["perm"]); X = design(z, sel, COLS)
            src = [x for x in passes(ev) if x[0] == pair[:8]][0][1]
            with rasterio.open(src) as d:
                today, prof = d.read(1), d.profile
            for n, (m, ix) in ms.items():
                q = z["p"].astype(np.float32); q[sel] = np.clip(m.predict(X[:, ix]), 0, 1)
                u = np.clip(ndi.zoom(q, 2, order=1, grid_mode=True, mode="nearest"), 0, 1)
                w = today.copy(); r, c = z["crop"] * 2
                win = w[r:r + u.shape[0], c:c + u.shape[1]]; win[:] = np.round(u * 250)[:win.shape[0], :win.shape[1]]
                w[today == 255] = 255
                prof.update(compress="deflate")
                with rasterio.open(o / f"{ev}_{pair}_{n}_prob_u8.tif", "w", **prof) as d:
                    d.write(w, 1)
            print(ev, pair, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); s = ap.add_subparsers(dest="cmd", required=True)
    q = s.add_parser("features"); q.add_argument("--out", required=True); q.add_argument("--jobs", type=int, default=2)
    q = s.add_parser("evaluate"); q.add_argument("--feat", required=True); q.add_argument("--out", required=True)
    q = s.add_parser("write"); q.add_argument("--feat", required=True); q.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    if a.cmd == "features":
        Path(a.out).mkdir(parents=True, exist_ok=True)
        for ev in EV:
            rain(ev, [x[0] for x in passes(ev)], a.out)
        jobs = [(ev, i, a.out) for ev in EV for i in range(len(passes(ev)) - 1)]
        print(len(jobs), "pairs", flush=True)
        with ProcessPoolExecutor(a.jobs) as ex:
            for r in ex.map(one, jobs):
                print(r, flush=True)
    else:
        globals()[a.cmd](a)
