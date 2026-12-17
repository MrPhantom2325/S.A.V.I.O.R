"""
uncertain_routing.py
====================
Evacuation routing that knows how sure the flood map is (flood paper, plan 1b).

The model gives a water probability per pixel (an ensemble or MC-dropout mean,
calibrated on validation: flood-management/calibrate.py). Here that becomes:

1. Sampled flood maps. Each sample marks a pixel wet when a spatially
   correlated uniform field falls below its probability, so neighbouring
   pixels tend to flood together (corr_px sets the correlation length).
2. Uncertain depth. Each sample goes through the same FwDET-style depth,
   flood marks and inverse-distance node depth as the deterministic scene
   (sar_scenes._depth_cm, sar_scenes._marks, routing._node_depth), giving a
   (samples x road nodes) depth matrix, and an edge takes the deeper of its
   two ends, as in routing.compute_routes.
3. Risk-aware cost. Per edge, with d the depth in a sample:
       cost = len * (1 + a * E[d]) + lam * len * P(d > wet_cm)
   and the edge is blocked when P(d > block_cm) > tau.
   With samples that all agree (probabilities 0 or 1) and lam = 0 this is
   exactly today's router: len * (1 + a * d), blocked above block_cm.
4. Scenario evaluation. Routes are scored on a second, independent set of
   sampled scenarios, never on the samples that set their costs (audit E5):
   length through water deeper than 30 cm and 1 m (mean and 95th percentile)
   and the share of scenarios in which a route crosses a blocked edge.

Four routers are compared: shortest path, today's depth-aware router on the
thresholded map (p >= 0.5), expected depth only, and the full risk-aware one.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.special import ndtr

import routing

WET_CM = 30.0
DEEP_CM = 100.0
ROUTERS = ("shortest", "depth_aware", "expected", "risk_aware")


# --------------------------------------------------------------------------- #
# 1-2. sampled flood maps -> node depth                                       #
# --------------------------------------------------------------------------- #
def correlated_uniform(shape, corr_px: float, rng: np.random.Generator) -> np.ndarray:
    """Uniform(0, 1) field whose values are correlated over about corr_px pixels."""
    z = rng.standard_normal(shape)
    if corr_px > 0:
        z = ndimage.gaussian_filter(z, sigma=corr_px, mode="reflect")
        z /= max(float(z.std()), 1e-12)
    return ndtr(z)


def sample_masks(prob: np.ndarray, n: int, corr_px: float, rng: np.random.Generator):
    """Yield n boolean flood maps, each pixel wet with probability prob."""
    p = np.nan_to_num(np.asarray(prob, np.float64), nan=0.0)
    for _ in range(n):
        yield correlated_uniform(p.shape, corr_px, rng) < p


def node_depth_from_mask(flood, perm, dem, tr, px_m, coords, stride_m=None, urban=None,
                         urban_level_m=None):
    """Depth (cm) at every road node for one flood map, as the deterministic scene does it."""
    import sar_scenes
    stride_m = stride_m or sar_scenes.STRIDE_M
    flood = flood & ~perm
    if not flood.any():
        return np.zeros(len(coords))
    depth, _ = sar_scenes._depth_cm(flood, perm, dem, px_m, urban=urban, urban_level_m=urban_level_m)
    marks, _, _ = sar_scenes._marks(flood, perm, depth, dem, tr, px_m, stride_m)
    if not len(marks):
        return np.zeros(len(coords))
    lat0 = float(coords[:, 0].mean())
    mx = np.radians(1.0) * np.cos(np.radians(lat0)) * routing._EARTH_R
    my = np.radians(1.0) * routing._EARTH_R
    return routing._node_depth(coords, marks.lon.to_numpy(float), marks.lat.to_numpy(float),
                               marks.depth_cm.to_numpy(float), mx, my)


def dem_error_field(shape, sigma_m: float, corr_px: float, rng: np.random.Generator) -> np.ndarray:
    """Gaussian elevation error (metres), standard deviation sigma_m, correlated over
    about corr_px pixels. Drawn on a coarse grid and interpolated up, which is cheap
    and loses nothing because the field is smooth on that scale anyway."""
    k = max(1, int(corr_px // 4))
    small = (max(2, -(-shape[0] // k)), max(2, -(-shape[1] // k)))
    z = rng.standard_normal(small)
    if corr_px > 0:
        z = ndimage.gaussian_filter(z, sigma=corr_px / k, mode="reflect")
        z /= max(float(z.std()), 1e-12)
    z = ndimage.zoom(z, (shape[0] / small[0], shape[1] / small[1]), order=1)[:shape[0], :shape[1]]
    return (sigma_m * z).astype(np.float32)


def node_depth_samples(prob, perm, dem, tr, px_m, coords, n, corr_px, seed, stride_m=None,
                       dem_sigma_m: float = 0.0, dem_corr_px: float = 0.0, urban=None,
                       urban_level_range=None):
    """(n, nodes) depth matrix from n sampled flood maps. With dem_sigma_m > 0 each
    sample also gets its own terrain-height error, so depth carries DEM uncertainty
    as well as uncertainty about which pixels are flooded. urban_level_range=(lo, hi):
    each sample draws the town water level uniformly from it (an uncertain gauge stage)."""
    rng = np.random.default_rng(seed)
    out = []
    for m in sample_masks(prob, n, corr_px, rng):
        d = dem
        if dem is not None and dem_sigma_m > 0:
            d = dem + dem_error_field(dem.shape, dem_sigma_m, dem_corr_px, rng)
        lvl = None if urban_level_range is None else rng.uniform(*urban_level_range)
        out.append(node_depth_from_mask(m, perm, d, tr, px_m, coords, stride_m, urban=urban,
                                        urban_level_m=lvl))
    return np.stack(out)


def edge_depth(g, node_depth: np.ndarray) -> np.ndarray:
    """Depth per CSR edge entry: the deeper end. Works on (nodes,) or (samples, nodes)."""
    src = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr))
    nd = np.asarray(node_depth, np.float64)
    return np.maximum(nd[..., src], nd[..., g.indices])


def edge_stats(ed_samples: np.ndarray, wet_cm=WET_CM, block_cm=None) -> dict:
    """Mean, 90th percentile and exceedance probabilities per edge over samples."""
    block_cm = routing.BLOCK_DEPTH_CM if block_cm is None else block_cm
    return {"mean": ed_samples.mean(axis=0),
            "p90": np.percentile(ed_samples, 90, axis=0),
            "p_wet": (ed_samples > wet_cm).mean(axis=0),
            "p_block": (ed_samples > block_cm).mean(axis=0)}


# --------------------------------------------------------------------------- #
# 3. edge costs                                                               #
# --------------------------------------------------------------------------- #
def router_weights(g, kind: str, stats: dict | None = None, det_edge_depth=None,
                   a: float | None = None, lam: float = 1.0, tau: float = 0.1,
                   block_cm: float | None = None) -> np.ndarray:
    """Edge weights (metres-equivalent) for one router; blocked edges get the sentinel.

    shortest     length only
    depth_aware  today's router on one depth map (det_edge_depth)
    expected     len * (1 + a * E[d]), blocked when E[d] > block_cm
    risk_aware   len * (1 + a * E[d]) + lam * len * P(d > wet), blocked when P(d > block) > tau
    """
    a = routing.WADE_PENALTY if a is None else a
    block_cm = routing.BLOCK_DEPTH_CM if block_cm is None else block_cm
    L = np.asarray(g.seg_len, np.float64)
    if kind == "shortest":
        return L.copy()
    if kind == "depth_aware":
        d = np.asarray(det_edge_depth, np.float64)
        blocked, w = d > block_cm, L * (1.0 + a * d)
    elif kind == "expected":
        blocked, w = stats["mean"] > block_cm, L * (1.0 + a * stats["mean"])
    elif kind == "risk_aware":
        p_block = ((stats["ed"] > block_cm).mean(axis=0) if "ed" in stats
                   else stats["p_block"])
        blocked = p_block > tau
        w = L * (1.0 + a * stats["mean"]) + lam * L * stats["p_wet"]
    else:
        raise ValueError(f"unknown router {kind!r}")
    return np.where(blocked, L + routing._SENTINEL, w)


# --------------------------------------------------------------------------- #
# routes as edge lists                                                        #
# --------------------------------------------------------------------------- #
def _entry(g, w, u: int, v: int) -> int:
    """CSR entry of edge u -> v (the cheapest if there are parallel edges)."""
    lo, hi = g.indptr[u], g.indptr[u + 1]
    cand = lo + np.flatnonzero(g.indices[lo:hi] == v)
    return int(cand[np.argmin(w[cand])])


def route_edges(g, w: np.ndarray, starts, safe_nodes) -> list:
    """For each start node, the CSR entries of its route to the nearest safe node,
    or None when the start cannot reach one without an impassable edge (cut off)."""
    graph = csr_matrix((w, g.indices, g.indptr), shape=(g.n_nodes, g.n_nodes))
    dist, pred, _ = dijkstra(graph, directed=False, indices=np.asarray(safe_nodes, int),
                             min_only=True, return_predecessors=True)
    out = []
    for s in starts:
        s = int(s)
        if not np.isfinite(dist[s]) or dist[s] >= routing._CUTOFF:
            out.append(None)
            continue
        edges, cur = [], s
        while pred[cur] >= 0:
            nxt = int(pred[cur])
            edges.append(_entry(g, w, cur, nxt))
            cur = nxt
        out.append(np.array(edges, int))
    return out


# --------------------------------------------------------------------------- #
# 4. scenario evaluation                                                      #
# --------------------------------------------------------------------------- #
def evaluate_routes(g, routes: list, ed_scen: np.ndarray, wet_cm=WET_CM, deep_cm=DEEP_CM,
                    block_cm=None) -> dict:
    """Score routes on held-out scenario edge depths ed_scen (scenarios, edges).

    Per routed start and scenario: km through water > wet_cm and > deep_cm, and
    whether the route crosses an edge deeper than block_cm (it fails). Reported:
    means over all start-scenario pairs, the 95th percentile over those pairs,
    the failure share, mean route km, and the cut-off count.
    """
    block_cm = routing.BLOCK_DEPTH_CM if block_cm is None else block_cm
    L = np.asarray(g.seg_len, np.float64)
    routed = [r for r in routes if r is not None]
    res = {"n_starts": len(routes), "n_cut_off": len(routes) - len(routed)}
    if not routed:
        return res
    wet, deep, fail, km = [], [], [], []
    for r in routed:
        d = ed_scen[:, r]                                   # (scenarios, route edges)
        wet.append((L[r] * (d > wet_cm)).sum(axis=1) / 1000.0)
        deep.append((L[r] * (d > deep_cm)).sum(axis=1) / 1000.0)
        fail.append((d > block_cm).any(axis=1))
        km.append(L[r].sum() / 1000.0)
    wet, deep, fail = np.array(wet), np.array(deep), np.array(fail)
    res.update({
        "route_km_mean": float(np.mean(km)),
        "wet_km_mean": float(wet.mean()), "wet_km_p95": float(np.percentile(wet, 95)),
        "deep_km_mean": float(deep.mean()), "deep_km_p95": float(np.percentile(deep, 95)),
        "fail_share": float(fail.mean()),
        "starts_failing_any": int(fail.any(axis=1).sum()),
    })
    return res


def connected_starts(g, starts, safe_nodes) -> np.ndarray:
    """True where a start reaches a safe node on the dry road network (lengths only).

    A start that fails this is "disconnected": no road joins it to a safe point at
    all, flood or not. A start that passes it but has no route under a router is
    "cut off" by that router's blocked (too deep) edges.
    """
    return np.array([r is not None for r in route_edges(g, router_weights(g, "shortest"),
                                                        starts, safe_nodes)])


def safest_routes(g, ed_cost: np.ndarray, starts, safe_nodes, block_cm=None):
    """Fallback for zones a router calls cut off: per start, the route with the best chance
    of getting through, and that chance as estimated from the planning samples ed_cost only.

    Edge cost -log(1 - p) with p the smoothed share of planning samples in which the edge is
    deeper than block_cm (so the route maximises the product of per-edge pass chances), plus a
    tiny length term to break ties. Returns (routes, predicted_success)."""
    block_cm = routing.BLOCK_DEPTH_CM if block_cm is None else block_cm
    n = ed_cost.shape[0]
    blk = ed_cost > block_cm
    p = (blk.sum(axis=0) + 0.5) / (n + 1.0)
    L = np.asarray(g.seg_len, np.float64)
    w = -np.log1p(-p) * 1.0e3 + 1.0e-4 * L
    routes = route_edges(g, w, starts, safe_nodes)
    pred = np.array([np.nan if r is None else float((~blk[:, r].any(axis=1)).mean()) for r in routes])
    return routes, pred


def reachable_share(g, starts, safe_nodes, ed_scen: np.ndarray, block_cm=None) -> np.ndarray:
    """Per start: share of scenarios in which SOME road path to a safe node avoids every
    edge deeper than block_cm (an oracle that knows the true flood). Tells whether a
    router's "cut off" call was right and how many reachable zones a router missed."""
    from scipy.sparse.csgraph import connected_components
    block_cm = routing.BLOCK_DEPTH_CM if block_cm is None else block_cm
    n = g.n_nodes
    src = np.repeat(np.arange(n), np.diff(g.indptr))
    hub = np.asarray(safe_nodes, int)
    starts = np.asarray(starts, int)
    hits = np.zeros(len(starts))
    for s in range(ed_scen.shape[0]):
        ok = ed_scen[s] <= block_cm
        rows = np.concatenate([src[ok], np.full(len(hub), n)])
        cols = np.concatenate([g.indices[ok], hub])
        m = csr_matrix((np.ones(len(rows)), (rows, cols)), shape=(n + 1, n + 1))
        _, lab = connected_components(m, directed=False)
        hits += lab[starts] == lab[n]
    return hits / ed_scen.shape[0]


def zone_rows(g, routes: dict, ed_eval: np.ndarray, connected, block_cm=None, reach=None) -> list:
    """Per start and router: status (routed / cut_off / disconnected), route km, and
    on the held-out scenarios the mean km through water > 30 cm and > 1 m and the
    share of scenarios in which the route crosses an edge deeper than block_cm."""
    block_cm = routing.BLOCK_DEPTH_CM if block_cm is None else block_cm
    L = np.asarray(g.seg_len, np.float64)
    rows = []
    for kind, rr in routes.items():
        for i, r in enumerate(rr):
            row = {"zone": i, "router": kind}
            if reach is not None:
                row["reachable_share"] = float(reach[i])
            if r is None:
                row["status"] = "cut_off" if connected[i] else "disconnected"
            else:
                d = ed_eval[:, r]
                row.update(status="routed", route_km=float(L[r].sum() / 1000.0),
                           wet_km_mean=float(((L[r] * (d > WET_CM)).sum(axis=1) / 1000.0).mean()),
                           deep_km_mean=float(((L[r] * (d > DEEP_CM)).sum(axis=1) / 1000.0).mean()),
                           fail_share=float((d > block_cm).any(axis=1).mean()))
            rows.append(row)
    return rows


def compare_routers(g, starts, safe_nodes, ed_cost: np.ndarray, ed_eval: np.ndarray,
                    det_edge_depth: np.ndarray, a=None, lam=1.0, tau=0.1, block_cm=None,
                    routers=ROUTERS, connected=None, return_routes=False):
    """Route every start with each router (costs from ed_cost samples), score on ed_eval.

    Each router's entry also has "common": the same scores over only the starts
    that every router in this call could route, so cut-offs do not bias the means.
    n_cut_off counts every unrouted start; with `connected` (connected_starts) it is
    split into n_disconnected (no dry road to a safe point) and n_flood_cut (the
    router's blocked edges). return_routes=True also returns the routes per router.
    """
    stats = edge_stats(ed_cost, block_cm=block_cm)
    stats["ed"] = ed_cost
    routes = {}
    for kind in routers:
        w = router_weights(g, kind, stats, det_edge_depth, a=a, lam=lam, tau=tau,
                           block_cm=block_cm)
        routes[kind] = route_edges(g, w, starts, safe_nodes)
    both = [all(routes[k][i] is not None for k in routers) for i in range(len(starts))]
    out = {}
    for kind, r in routes.items():
        out[kind] = evaluate_routes(g, r, ed_eval, block_cm=block_cm)
        if connected is not None:
            none = np.array([x is None for x in r], bool)
            out[kind]["n_disconnected"] = int((none & ~np.asarray(connected)).sum())
            out[kind]["n_flood_cut"] = int((none & np.asarray(connected)).sum())
        out[kind]["common"] = evaluate_routes(
            g, [x for x, keep in zip(r, both) if keep], ed_eval, block_cm=block_cm)
    return (out, routes) if return_routes else out
