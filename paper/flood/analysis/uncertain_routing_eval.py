#!/usr/bin/env python3
"""Compare the four routers on one flood scene under map uncertainty (flood paper, plan 1b).

Inputs:
  --prob   water-probability GeoTIFF in a geographic CRS: the calibrated ensemble
           (or MC-dropout) mean from flood-management/test_custom_s1.py --save-prob
           --model <seeds...> --temperature <T>, then geocode.py
  --key    the scene built from the same map with sar_scenes.py (its bbox, road
           graph, safe points and severity zones are reused, so the zones and
           start points are the deterministic pipeline's)
  --perm   optional class map (value 2 = permanent water, from the dry-season scene)

Cost samples (--n-cost) set the risk-aware costs; held-out samples (--n-eval,
another seed) score every router (Clustering/uncertain_routing.py). Sweeps:
lambda, tau, the wading penalty a and the block depth, one at a time around the
defaults (a 0.09 /cm, block 250 cm, lambda 1, tau 0.1).

Run from Clustering/ (scene and cache paths are relative):
    python ../paper/flood/analysis/uncertain_routing_eval.py --prob assam_prob_4326.tif \
        --key sar_assam_2024 --perm assam_disaster_map_4326.tif
Writes results/flood/uncertain_routing_<key>.json and .csv (repo root).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Clustering"))
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
import roads  # noqa: E402
import routing  # noqa: E402
import sar_scenes  # noqa: E402
import uncertain_routing as ur  # noqa: E402
from common.runinfo import runinfo  # noqa: E402

DEFAULTS = dict(a=0.09, block_cm=250.0, lam=1.0, tau=0.1)
SWEEPS = {"lam": [0.0, 0.25, 0.5, 1.0, 2.0, 5.0], "tau": [0.01, 0.05, 0.1, 0.2, 0.5],
          "a": [0.03, 0.09, 0.2], "block_cm": [150.0, 250.0, 350.0]}


def read_on_grid(path, bbox, like_shape=None, resampling="nearest"):
    """Band 1 of a raster warped to EPSG:4326 over bbox (w, s, e, n) -> array, transform."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    from rasterio.windows import from_bounds
    with rasterio.open(path) as ds, WarpedVRT(ds, crs="EPSG:4326",
                                              resampling=getattr(Resampling, resampling)) as vrt:
        b = vrt.bounds
        bbox = (max(bbox[0], b.left), max(bbox[1], b.bottom), min(bbox[2], b.right), min(bbox[3], b.top))
        win = from_bounds(*bbox, vrt.transform).round_offsets().round_lengths()
        kw = {"out_shape": like_shape} if like_shape else {}
        arr = vrt.read(1, window=win, **kw)
        tr = vrt.window_transform(win)
        if like_shape:
            tr = tr * tr.scale(win.width / like_shape[1], win.height / like_shape[0])
    return arr, tr


def read_prob(path, bbox, like_shape=None):
    """Flood probability in [0, 1]. uint8 files are the Colab prob_u8 format (p x 250, 255 = no data)."""
    import rasterio
    with rasterio.open(path) as ds:
        u8 = ds.dtypes[0] == "uint8"
    arr, tr = read_on_grid(path, bbox, like_shape=like_shape, resampling="nearest" if u8 else "bilinear")
    arr = arr.astype(np.float64)
    if u8:
        arr[arr == 255] = np.nan
        arr /= 250.0
    return np.clip(np.nan_to_num(arr, nan=0.0), 0.0, 1.0), tr


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prob", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--perm", default=None)
    ap.add_argument("--dem", default=None,
                    help="comma-separated DEM GeoTIFFs to use instead of the default terrain tiles "
                         "(e.g. FABDEM, bare earth with buildings and trees removed)")
    ap.add_argument("--urban", default=None,
                    help="urban_flood_<tag>.tif: town pixels get the water level of the nearest open flood")
    ap.add_argument("--urban-level", default=None,
                    help="LO,HI water level for --urban pixels in the DEM datum (m), drawn per sample; "
                         "the deterministic map uses the midpoint")
    ap.add_argument("--eval-prob", default=None,
                    help="probability map the held-out scenarios are drawn from (default: --prob); "
                         "e.g. the map with the urban flood layer, to score routes planned without it")
    ap.add_argument("--starts", default=None,
                    help="JSON list of [name, lon, lat] to route from instead of the flood-zone centroids")
    ap.add_argument("--targets", default=None,
                    help="JSON list of [name, lon, lat] to route to instead of the scene's safe points")
    ap.add_argument("--n-cost", type=int, default=50)
    ap.add_argument("--n-eval", type=int, default=200)
    ap.add_argument("--corr-m", type=float, default=100.0,
                    help="correlation length of the sampled flood maps, metres")
    ap.add_argument("--dem-sigma-m", type=float, default=0.0,
                    help="std of terrain-height error added to each sample, metres (0 = DEM taken as exact)")
    ap.add_argument("--dem-corr-m", type=float, default=500.0,
                    help="correlation length of that error, metres")
    ap.add_argument("--tag", default="", help="suffix for the output file names")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-sweeps", action="store_true")
    ap.add_argument("--zone-taus", default=None,
                    help="comma-separated tau values: also write per-zone risk_aware results for each "
                         "(<key><tag>_zones_tau.csv), for the reach-vs-safety trade-off with intervals")
    ap.add_argument("--zone-lams", default=None,
                    help="comma-separated lambda values: also write per-zone risk_aware results for each "
                         "(<key><tag>_zones_lam.csv), at tau --lam-tau, to test whether lambda changes outcomes")
    ap.add_argument("--lam-tau", type=float, default=DEFAULTS["tau"], help="tau used with --zone-lams")
    ap.add_argument("--out-dir", default=str(ROOT / "results" / "flood"))
    args = ap.parse_args(argv)

    meta = sar_scenes._load(args.key)[1]
    bbox = tuple(meta["bbox"])
    prob, tr = read_prob(args.prob, bbox)
    perm = np.zeros(prob.shape, bool)
    if args.perm:
        cls, _ = read_on_grid(args.perm, bbox, like_shape=prob.shape)
        perm = cls == 2
    prob_eval = prob
    urban = None
    if args.urban:
        u, _ = read_on_grid(args.urban, bbox, like_shape=prob.shape)
        urban = u == 1
    if args.eval_prob:
        prob_eval, _ = read_prob(args.eval_prob, bbox, like_shape=prob.shape)
    lat_c = (bbox[1] + bbox[3]) / 2
    px_m = (abs(tr.a) * sar_scenes._M_PER_DEG * math.cos(math.radians(lat_c))
            + abs(tr.e) * sar_scenes._M_PER_DEG) / 2
    if args.dem:
        dem = None
        for path in args.dem.split(","):
            part = sar_scenes._dem_on_grid(bbox, prob.shape, tr, dem_path=path)
            if part is not None:
                dem = part if dem is None else np.where(np.isnan(dem), part, dem)
    else:
        dem = sar_scenes._dem_on_grid(bbox, prob.shape, tr)
    g = roads.get_graph(args.key)
    coords = g.coords

    res = app.run_flood(args.key, 0.0, 42, 400.0, 8, 0.65)
    zones = [z["properties"] for z in res["zones"]["features"] if z["properties"].get("hazard", "flood") == "flood"]
    if args.starts:
        zones = [{"name": n, "zone": i, "centroid_lon": lo, "centroid_lat": la}
                 for i, (n, lo, la) in enumerate(json.load(open(args.starts)))]
    starts = [g.snap(z["centroid_lon"], z["centroid_lat"]) for z in zones]
    if args.targets:
        safe_nodes = g.snap_many(np.array([[lo, la] for (_, lo, la) in json.load(open(args.targets))]))
    else:
        safe_nodes = g.snap_many(np.array([[lo, la] for (_, la, lo) in meta["safe_points"]]))
    print(f"{args.key}: {prob.shape[1]}x{prob.shape[0]} px @ {px_m:.1f} m, {g.n_nodes} road nodes, "
          f"{len(starts)} zones, {len(safe_nodes)} safe points", flush=True)

    t0 = time.time()
    lvl = tuple(float(x) for x in args.urban_level.split(",")) if args.urban_level else None
    det_nd = ur.node_depth_from_mask(prob >= 0.5, perm, dem, tr, px_m, coords, urban=urban,
                                     urban_level_m=None if lvl is None else sum(lvl) / 2)
    corr_px = args.corr_m / px_m
    dem_kw = {"dem_sigma_m": args.dem_sigma_m, "dem_corr_px": args.dem_corr_m / px_m, "urban": urban,
              "urban_level_range": lvl}
    nd_cost = ur.node_depth_samples(prob, perm, dem, tr, px_m, coords, args.n_cost, corr_px, args.seed,
                                    **dem_kw)
    nd_eval = ur.node_depth_samples(prob_eval, perm, dem, tr, px_m, coords, args.n_eval, corr_px,
                                    args.seed + 10_000, **dem_kw)
    print(f"sampled {args.n_cost} + {args.n_eval} flood maps in {time.time() - t0:.0f}s", flush=True)
    ed_cost, ed_eval, det = ur.edge_depth(g, nd_cost), ur.edge_depth(g, nd_eval), ur.edge_depth(g, det_nd)

    connected = ur.connected_starts(g, starts, safe_nodes)
    default, default_routes = ur.compare_routers(g, starts, safe_nodes, ed_cost, ed_eval, det,
                                                 connected=connected, return_routes=True, **DEFAULTS)
    runs = {"default": default}
    if not args.no_sweeps:
        for name, values in SWEEPS.items():
            for v in values:
                kw = dict(DEFAULTS, **{name: v})
                routers = ("risk_aware",) if name in ("lam", "tau") else ur.ROUTERS
                runs[f"{name}={v}"] = ur.compare_routers(g, starts, safe_nodes, ed_cost, ed_eval,
                                                         det, routers=routers, connected=connected, **kw)
    # Why lambda does (not) matter: how many edges are uncertain, how closely the lambda term
    # follows the depth term on them, and how many risk_aware routes change with lambda
    st = ur.edge_stats(ed_cost, block_cm=DEFAULTS["block_cm"])
    unc = (st["p_wet"] > 0) & (st["p_wet"] < 1)
    a_ = DEFAULTS["a"]
    lam_diag = {"share_edges_uncertain": float(unc.mean()),
                "corr_depth_term_vs_lambda_term": float(np.corrcoef(a_ * st["mean"][unc], st["p_wet"][unc])[0, 1])
                if unc.sum() > 2 else None, "routes_changed_vs_lam0": {}}
    base_routes = None
    for lv in (0.0, 1.0, 10.0, 100.0):
        _, rr = ur.compare_routers(g, starts, safe_nodes, ed_cost, ed_eval, det, routers=("risk_aware",),
                                   return_routes=True, **dict(DEFAULTS, lam=lv))
        rr = [None if x is None else tuple(map(int, np.asarray(x).ravel())) for x in rr["risk_aware"]]
        if base_routes is None:
            base_routes = rr
        lam_diag["routes_changed_vs_lam0"][str(lv)] = int(sum(x != y for x, y in zip(rr, base_routes)))
    print("  lambda diagnostics:", lam_diag)
    print(f"  {int((~connected).sum())} of {len(starts)} zones have no dry road to a safe point (disconnected)")
    for kind, r in runs["default"].items():
        print(f"  {kind:12s} cut {r['n_cut_off']} (flood {r.get('n_flood_cut')}, disconnected "
              f"{r.get('n_disconnected')})  km {r.get('route_km_mean', 0):.2f}  "
              f"wet>30 {r.get('wet_km_mean', 0):.3f} (p95 {r.get('wet_km_p95', 0):.3f})  "
              f">1m {r.get('deep_km_mean', 0):.3f}  fail {r.get('fail_share', 0):.3f}")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rec = {"key": args.key, "prob": args.prob, "perm": args.perm, "eval_prob": args.eval_prob, "urban": args.urban, "dem": args.dem, "starts": args.starts, "targets": args.targets, "urban_level": args.urban_level, "n_cost": args.n_cost,
           "n_eval": args.n_eval, "corr_m": args.corr_m, "px_m": px_m,
           "dem_sigma_m": args.dem_sigma_m, "dem_corr_m": args.dem_corr_m, "defaults": DEFAULTS,
           "n_zones": len(starts), "mean_prob_wet": float(prob[prob >= 0.5].mean()) if (prob >= 0.5).any() else None,
           "runs": runs, "lambda_diagnostics": lam_diag, "runinfo": runinfo(args)}
    with open(out / f"uncertain_routing_{args.key}{args.tag}.json", "w") as f:
        json.dump(rec, f, indent=2)
    zcols = ["zone", "name", "cluster", "tier", "area_km2", "mean_depth_cm", "lon", "lat", "router", "status", "route_km",
             "wet_km_mean", "deep_km_mean", "fail_share", "reachable_share", "fallback", "pred_success"]
    reach = ur.reachable_share(g, starts, safe_nodes, ed_eval, block_cm=DEFAULTS["block_cm"])
    # fallback: a zone our router calls cut off gets the route with the best chance of getting
    # through, with that chance from the planning samples; "+fb" always sends it, "+fb50" only
    # when the predicted chance is at least 50%
    fb_routes, fb_pred = ur.safest_routes(g, ed_cost, starts, safe_nodes, block_cm=DEFAULTS["block_cm"])

    def with_fallback(rr, name):
        out_ = {}
        for suffix, minp in (("+fb", 0.0), ("+fb50", 0.5)):
            out_[name + suffix] = [r if r is not None else
                                   (fb_routes[i] if fb_routes[i] is not None and fb_pred[i] >= minp else None)
                                   for i, r in enumerate(rr)]
        return out_

    def fb_rows(rr, name):
        rows_ = []
        for row in ur.zone_rows(g, with_fallback(rr, name), ed_eval, connected,
                                block_cm=DEFAULTS["block_cm"], reach=reach):
            i = row["zone"]
            row["fallback"] = int(rr[i] is None and row["status"] == "routed")
            row["pred_success"] = (round(float(fb_pred[i]), 4) if rr[i] is None and not np.isnan(fb_pred[i])
                                   else "")
            rows_.append(row)
        return rows_
    with open(out / f"uncertain_routing_{args.key}{args.tag}_zones.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=zcols)
        w.writeheader()
        for row in (ur.zone_rows(g, default_routes, ed_eval, connected, block_cm=DEFAULTS["block_cm"], reach=reach)
                    + fb_rows(default_routes["risk_aware"], "risk_aware")):
            z = zones[row["zone"]]
            w.writerow({"name": z.get("name"), "cluster": z.get("zone"), "tier": z.get("tier"), "area_km2": z.get("area_km2"),
                        "mean_depth_cm": z.get("mean_depth"),
                        "lon": round(z["centroid_lon"], 5), "lat": round(z["centroid_lat"], 5),
                        **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}})
    if args.zone_taus:
        with open(out / f"uncertain_routing_{args.key}{args.tag}_zones_tau.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["tau"] + zcols)
            w.writeheader()
            for tv in (float(x) for x in args.zone_taus.split(",")):
                _, rr = ur.compare_routers(g, starts, safe_nodes, ed_cost, ed_eval, det, routers=("risk_aware",),
                                           connected=connected, return_routes=True, **dict(DEFAULTS, tau=tv))
                for row in (ur.zone_rows(g, {f"risk_aware@{tv:g}": rr["risk_aware"]}, ed_eval, connected,
                                         block_cm=DEFAULTS["block_cm"], reach=reach)
                            + fb_rows(rr["risk_aware"], f"risk_aware@{tv:g}")):
                    z = zones[row["zone"]]
                    w.writerow({"tau": tv, "name": z.get("name"), "lon": round(z["centroid_lon"], 5),
                                "lat": round(z["centroid_lat"], 5),
                                **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}})
    if args.zone_lams:
        with open(out / f"uncertain_routing_{args.key}{args.tag}_zones_lam.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["lam", "tau"] + zcols)
            w.writeheader()
            for lv in (float(x) for x in args.zone_lams.split(",")):
                _, rr = ur.compare_routers(g, starts, safe_nodes, ed_cost, ed_eval, det, routers=("risk_aware",),
                                           connected=connected, return_routes=True,
                                           **dict(DEFAULTS, lam=lv, tau=args.lam_tau))
                for row in ur.zone_rows(g, {f"risk_aware@lam{lv:g}": rr["risk_aware"]}, ed_eval, connected,
                                        block_cm=DEFAULTS["block_cm"], reach=reach):
                    z = zones[row["zone"]]
                    w.writerow({"lam": lv, "tau": args.lam_tau, "name": z.get("name"), "lon": round(z["centroid_lon"], 5),
                                "lat": round(z["centroid_lat"], 5),
                                **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}})
    cols = ["n_starts", "n_cut_off", "n_flood_cut", "n_disconnected", "route_km_mean", "wet_km_mean", "wet_km_p95",
            "deep_km_mean", "deep_km_p95", "fail_share", "starts_failing_any"]
    with open(out / f"uncertain_routing_{args.key}{args.tag}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["setting", "router"] + cols)
        w.writeheader()
        for setting, rr in runs.items():
            for kind, r in rr.items():
                w.writerow({"setting": setting, "router": kind, **{c: r.get(c) for c in cols}})
    # routes of the default run as [lat, lon] node paths, for checks against reported roads
    def path(r):
        if r is None:
            return None
        src = np.searchsorted(g.indptr, r, side="right") - 1
        nodes = [int(src[0])] + [int(x) for x in g.indices[r]]
        return [[round(float(g.coords[n][0]), 6), round(float(g.coords[n][1]), 6)] for n in nodes]
    with open(out / f"uncertain_routing_{args.key}{args.tag}_routes.json", "w") as f:
        json.dump({k: [path(r) for r in rr] for k, rr in default_routes.items()}, f)
    print(f"Wrote {out}/uncertain_routing_{args.key}.json and .csv")


if __name__ == "__main__":
    main()
