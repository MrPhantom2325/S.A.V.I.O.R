"""Uncertainty-aware routing (plan 1b) on the 6-node toy graph of test_routing_toy.

Path A (0-1-2) is 200 m through node 1; path B (0-3-4-2) is 350 m and stays dry.
Depth samples are given per node directly, so these tests cover the cost, the
chance constraint and the scenario scoring without any raster.
"""
import numpy as np
import pytest

import routing
import uncertain_routing as ur
from test_routing_toy import ToyGraph

A_EDGES = {(0, 1), (1, 2)}
B_EDGES = {(0, 3), (3, 4), (2, 4)}


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(routing, "WADE_PENALTY", 0.09)
    monkeypatch.setattr(routing, "BLOCK_DEPTH_CM", 250.0)
    return ToyGraph()


def node_samples(depths_at_node1):
    """(samples, 6) node depths: water only at node 1."""
    nd = np.zeros((len(depths_at_node1), 6))
    nd[:, 1] = depths_at_node1
    return nd


def route_pairs(g, route):
    src = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr))
    return {tuple(sorted((int(src[e]), int(g.indices[e])))) for e in route}


def best_route(g, kind, nd_cost, **kw):
    ed = ur.edge_depth(g, nd_cost)
    stats = ur.edge_stats(ed)
    stats["ed"] = ed
    w = ur.router_weights(g, kind, stats, ed.mean(axis=0), **kw)
    (r,) = ur.route_edges(g, w, [0], [2])
    return None if r is None else route_pairs(g, r)


def test_reduces_to_todays_router_when_samples_agree(g):
    nd = node_samples([120.0] * 8)                     # every sample the same map
    ed = ur.edge_depth(g, nd)
    stats = ur.edge_stats(ed)
    stats["ed"] = ed
    det = ed[0]
    for tau in (0.0, 0.5, 0.99):
        w_risk = ur.router_weights(g, "risk_aware", stats, det, lam=0.0, tau=tau)
        w_today = ur.router_weights(g, "depth_aware", stats, det)
        assert np.allclose(w_risk, w_today)
    # and today's weight is routing.py's formula
    L = g.seg_len
    assert np.allclose(w_today, np.where(det > 250, L + routing._SENTINEL, L * (1 + 0.09 * det)))


def test_wet_probability_term_moves_the_route(g):
    nd = node_samples([60.0, 0.0] * 10)                # node 1 wet in half the samples
    kw = dict(a=0.001, tau=0.99)
    assert best_route(g, "expected", nd, **kw) == A_EDGES          # 206 < 350
    assert best_route(g, "risk_aware", nd, lam=0.0, **kw) == A_EDGES
    assert best_route(g, "risk_aware", nd, lam=2.0, **kw) == B_EDGES   # 206 + 200 > 350


def test_chance_constraint_blocks_rare_deep_water(g):
    nd = node_samples([300.0] * 2 + [0.0] * 8)         # > 2.5 m in 20 % of samples
    kw = dict(a=0.001, lam=0.0)
    assert best_route(g, "expected", nd, **kw) == A_EDGES           # mean 60 cm, not blocked
    assert best_route(g, "risk_aware", nd, tau=0.1, **kw) == B_EDGES
    assert best_route(g, "risk_aware", nd, tau=0.25, **kw) == A_EDGES


def test_scenario_scores_on_held_out_samples(g):
    rng = np.random.default_rng(0)
    cost = node_samples(np.where(rng.random(200) < 0.2, 300.0, 0.0))
    held = node_samples(np.where(rng.random(500) < 0.2, 300.0, 0.0))
    res = ur.compare_routers(g, [0], [2], ur.edge_depth(g, cost), ur.edge_depth(g, held),
                             det_edge_depth=np.zeros(len(g.seg_len)), lam=1.0, tau=0.1)
    assert res["risk_aware"]["fail_share"] == 0.0 and res["risk_aware"]["route_km_mean"] == pytest.approx(0.35)
    assert res["shortest"]["fail_share"] == pytest.approx(0.2, abs=0.05)
    assert res["depth_aware"]["route_km_mean"] == pytest.approx(0.2)   # dry map -> path A
    assert res["shortest"]["deep_km_mean"] == pytest.approx(0.2 * 0.2, abs=0.01)


def test_cut_off_start_is_reported(g):
    nd = node_samples([300.0] * 5)
    nd[:, 3] = 300.0                                    # both ways out under deep water
    ed = ur.edge_depth(g, nd)
    w = ur.router_weights(g, "depth_aware", None, ed[0])
    assert ur.route_edges(g, w, [0], [2]) == [None]
    r = ur.evaluate_routes(g, [None], ed)
    assert r == {"n_starts": 1, "n_cut_off": 1}


def test_correlated_field_is_uniform_and_masks_follow_probability():
    rng = np.random.default_rng(1)
    u = ur.correlated_uniform((200, 200), 4.0, rng)
    assert 0.45 < u.mean() < 0.55 and u.min() >= 0 and u.max() <= 1
    p = np.full((60, 60), 0.3)
    frac = np.mean([m.mean() for m in ur.sample_masks(p, 200, 3.0, rng)])
    assert frac == pytest.approx(0.3, abs=0.03)
    assert not any(m.any() for m in ur.sample_masks(np.zeros((10, 10)), 5, 2.0, rng))
    assert all(m.all() for m in ur.sample_masks(np.ones((10, 10)), 5, 2.0, rng))


def test_node_depth_from_raster_mask():
    from affine import Affine
    flood = np.zeros((200, 200), bool)
    flood[20:60, 20:60] = True
    perm = np.zeros_like(flood)
    tr = Affine(0.0001, 0, 90.0, 0, -0.0001, 26.0)      # ~11 m pixels near 26 N
    coords = np.array([[26.0 - 40 * 0.0001, 90.0 + 40 * 0.0001],   # centre of the flood
                       [26.0 - 190 * 0.0001, 90.0 + 190 * 0.0001]])  # dry, ~1.6 km away
    d = ur.node_depth_from_mask(flood, perm, None, tr, 11.0, coords, stride_m=50.0)
    assert d[0] > 0 and d[1] == 0
    assert ur.node_depth_from_mask(np.zeros_like(flood), perm, None, tr, 11.0, coords).sum() == 0


def test_disconnected_is_reported_apart_from_cut_off(g):
    """Node 5 has no road at all (disconnected); node 0 has roads but both of its
    paths are under 300 cm of water (cut off by the flood) for the depth routers."""
    nd = np.zeros((8, 6))
    nd[:, 1] = 300.0                                   # path A deep
    nd[:, 3] = 300.0                                   # path B deep
    ed = ur.edge_depth(g, nd)
    starts, safe = [0, 5], [2]
    connected = ur.connected_starts(g, starts, safe)
    assert connected.tolist() == [True, False]
    out, routes = ur.compare_routers(g, starts, safe, ed, ed, ed.mean(axis=0),
                                     connected=connected, return_routes=True)
    assert (out["shortest"]["n_disconnected"], out["shortest"]["n_flood_cut"]) == (1, 0)
    for kind in ("depth_aware", "expected", "risk_aware"):
        assert (out[kind]["n_disconnected"], out[kind]["n_flood_cut"]) == (1, 1)
    rows = ur.zone_rows(g, routes, ed, connected)
    status = {(r["router"], r["zone"]): r["status"] for r in rows}
    assert status[("shortest", 0)] == "routed" and status[("shortest", 1)] == "disconnected"
    assert status[("risk_aware", 0)] == "cut_off"
    shortest0 = next(r for r in rows if r["router"] == "shortest" and r["zone"] == 0)
    assert shortest0["fail_share"] == 1.0 and shortest0["route_km"] == pytest.approx(0.2)


def test_dem_error_field_has_requested_spread_and_is_smooth():
    rng = np.random.default_rng(0)
    f = ur.dem_error_field((400, 300), 2.0, 40.0, rng)
    assert f.shape == (400, 300)
    assert abs(float(f.std()) - 2.0) < 0.6
    # neighbouring pixels nearly agree; far-apart ones do not
    assert np.abs(np.diff(f, axis=0)).mean() < 0.2
    assert np.corrcoef(f[:, :100].ravel(), f[:, 200:].ravel())[0, 1] < 0.5


def test_dem_error_makes_depth_samples_differ():
    rng = np.random.default_rng(1)
    dem = np.tile(np.linspace(10.0, 0.0, 60, dtype=np.float32), (60, 1))
    prob = np.zeros((60, 60))
    prob[:, 40:] = 1.0
    perm = np.zeros((60, 60), bool)
    import rasterio.transform
    tr = rasterio.transform.from_origin(92.0, 26.0, 0.0001, 0.0001)
    coords = np.array([[26.0 - 0.0001 * 30, 92.0 + 0.0001 * 50]])
    a = ur.node_depth_samples(prob, perm, dem, tr, 10.0, coords, 4, 0.0, 0)
    b = ur.node_depth_samples(prob, perm, dem, tr, 10.0, coords, 4, 0.0, 0, dem_sigma_m=1.0, dem_corr_px=5.0)
    assert np.ptp(a) == 0          # exact DEM, certain map: every sample identical
    assert np.ptp(b) > 0           # DEM error spreads the depths


def test_town_pixels_take_the_open_flood_level():
    import sar_scenes
    dem = np.full((40, 60), 8.0, np.float32)   # town ground at 8 m
    dem[:, :20] = 7.0                     # floodplain on the left, flooded
    dem[:, 18:24] = 10.0                  # its bank: the open water's edge stands at about 10 m
    flood = np.zeros((40, 60), bool)
    flood[:, :20] = True
    flood[:, 25:40] = True                # flooded streets in town
    perm = np.zeros_like(flood)
    urban = np.zeros_like(flood)
    urban[:, 25:40] = True
    plain, _ = sar_scenes._depth_cm(flood, perm, dem, 10.0)
    town, _ = sar_scenes._depth_cm(flood, perm, dem, 10.0, urban=urban)
    assert town[20, 38] >= plain[20, 38] + 50   # edge rule puts town water near street level
    assert 100 <= town[20, 30] <= 250     # ~10 m open-water level minus 8 m ground


def test_safest_route_picks_the_path_that_floods_less_often(g):
    nd = np.zeros((10, 6))
    nd[:8, 1] = 300.0                                   # path A blocked in 8 of 10 samples
    nd[:3, 3] = 300.0                                   # path B blocked in 3 of 10
    ed = ur.edge_depth(g, nd)
    (r,), pred = ur.safest_routes(g, ed, [0], [2])
    assert route_pairs(g, r) == B_EDGES
    assert pred[0] == pytest.approx(0.7)
    w = ur.router_weights(g, "risk_aware", {**ur.edge_stats(ed), "ed": ed}, ed.mean(axis=0), tau=0.1)
    assert ur.route_edges(g, w, [0], [2]) == [None]     # the risk-aware router alone gives up
