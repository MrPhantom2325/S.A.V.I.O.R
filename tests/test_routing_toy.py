"""Routing on a 6-node toy graph (audit E2, E4, E8).

Edge weight (Clustering/routing.py): len * (1 + 0.09 * depth_cm); depth above
250 cm or a landslide `blocked` edge is impassable; a `risky` edge costs 3x.

    node 3 ---150--- node 4
      |                |
     150              50          node 5: no edges (its own component)
      |                |
    node 0 --100-- node 1 --100-- node 2 (safe point)

Path A (0-1-2) is 200 m, path B (0-3-4-2) 350 m. Nodes sit 0.01 deg (~1.1 km)
apart, so water marks placed on node 1 reach no other node.
"""
import numpy as np
import pandas as pd
import pytest
from scipy.spatial import cKDTree

import routing

COORDS = np.array([[0.00, 0.00], [0.00, 0.01], [0.00, 0.02],
                   [0.01, 0.00], [0.01, 0.02], [0.05, 0.05]])   # lat, lon
EDGES = {(0, 1): 100.0, (1, 2): 100.0, (0, 3): 150.0, (3, 4): 150.0, (4, 2): 50.0}


class ToyGraph:
    def __init__(self):
        n = len(COORDS)
        adj = {i: [] for i in range(n)}
        for (a, b), L in EDGES.items():
            adj[a].append((b, L))
            adj[b].append((a, L))
        self.indptr = np.zeros(n + 1, np.int64)
        idx, seg = [], []
        for i in range(n):
            for j, L in sorted(adj[i]):
                idx.append(j)
                seg.append(L)
            self.indptr[i + 1] = len(idx)
        self.indices = np.array(idx, np.int64)
        self.seg_len = np.array(seg, np.float64)
        self.coords = COORDS
        self._tree = cKDTree(COORDS[:, ::-1])

    @property
    def n_nodes(self):
        return len(self.coords)

    def snap(self, lon, lat):
        return int(self._tree.query([lon, lat])[1])

    def snap_many(self, lonlat):
        return self._tree.query(lonlat)[1].astype(int)

    def snap_knn(self, lon, lat, k):
        return np.atleast_1d(self._tree.query([lon, lat], k=min(k, self.n_nodes))[1]).astype(int)

    def edge_mask(self, pairs):
        """Bool per CSR entry, True for the given undirected edges."""
        src = np.repeat(np.arange(self.n_nodes), np.diff(self.indptr))
        want = {frozenset(p) for p in pairs}
        return np.array([frozenset((int(a), int(b))) in want for a, b in zip(src, self.indices)])


@pytest.fixture
def g(monkeypatch):
    graph = ToyGraph()
    monkeypatch.setattr(routing, "get_graph", lambda key: graph)
    monkeypatch.setattr(routing, "WADE_PENALTY", 0.09)
    monkeypatch.setattr(routing, "BLOCK_DEPTH_CM", 250.0)
    return graph


def marks(depth_at_node1):
    lat, lon = COORDS[1]
    return pd.DataFrame({"lon": [lon] * 3, "lat": [lat] * 3, "depth_cm": [depth_at_node1] * 3})


def zone_at(node, zid=0):
    lat, lon = COORDS[node]
    return {"zone": zid, "tier": "High", "fill": "#f00", "centroid_lon": lon, "centroid_lat": lat}


CITY = {"key": "toy", "safe_points": [("Safe 2", COORDS[2][0], COORDS[2][1])]}


def route_nodes(feats, g):
    return [g.snap(lon, lat) for lon, lat in feats[0]["geometry"]["coordinates"]]


def run(g, depth=0.0, hazard=None, city=CITY, zones=None):
    return routing.compute_routes(marks(depth), zones or [zone_at(0)], city, hazard)


def no_hazard(g, **kw):
    h = {"blocked": np.zeros(len(g.indices), bool), "risky": np.zeros(len(g.indices), bool),
         "node_in_debris": np.zeros(g.n_nodes, bool)}
    for k, v in kw.items():
        h[k] = v
    return h


def test_dry_takes_the_short_path(g):
    feats, info = run(g, depth=0.0)
    assert route_nodes(feats, g) == [0, 1, 2]
    assert info[0]["reachable"]


@pytest.mark.parametrize("depth, path", [(8.0, [0, 1, 2]), (9.0, [0, 3, 4, 2])])
def test_depth_penalty_is_len_times_1_plus_0_09_depth(g, depth, path):
    # path A costs 200 * (1 + 0.09 d): below 350 for d = 8 (344), above for d = 9 (362)
    feats, _ = run(g, depth=depth)
    assert route_nodes(feats, g) == path


@pytest.mark.parametrize("depth, path", [(240.0, [0, 1, 2]), (260.0, [0, 3, 4, 2])])
def test_block_above_250_cm(g, monkeypatch, depth, path):
    monkeypatch.setattr(routing, "WADE_PENALTY", 0.0)   # isolate the block rule
    feats, info = run(g, depth=depth)
    assert route_nodes(feats, g) == path
    assert info[0]["reachable"]


def test_landslide_blocked_edge_is_avoided(g):
    h = no_hazard(g, blocked=g.edge_mask([(0, 1)]))
    feats, _ = run(g, hazard=h)
    assert route_nodes(feats, g) == [0, 3, 4, 2]


def test_landslide_blocked_everywhere_cuts_the_zone_off(g):
    h = no_hazard(g, blocked=g.edge_mask([(0, 1), (0, 3)]))
    feats, info = run(g, hazard=h)
    assert feats == [] and info[0]["reachable"] is False


@pytest.mark.parametrize("risky, path", [([(0, 1)], [0, 3, 4, 2]), ([], [0, 1, 2])])
def test_risky_edge_costs_three_times(g, risky, path):
    # 3 x 100 + 100 = 400 > 350; a factor of 2 would give 300 and keep path A
    h = no_hazard(g, risky=g.edge_mask(risky))
    feats, _ = run(g, hazard=h)
    assert route_nodes(feats, g) == path


def test_zone_on_disconnected_component_is_unreachable(g):
    feats, info = run(g, zones=[zone_at(5, zid=7)])
    assert feats == []
    assert info[7]["reachable"] is False and info[7]["distance_km"] is None


def test_multiple_sources_pick_the_nearest_safe_point(g):
    city = {"key": "toy", "safe_points": [("Safe 2", *COORDS[2]), ("Safe 3", *COORDS[3])]}
    feats, info = run(g, city=city, zones=[zone_at(0), zone_at(4, zid=1)])
    by_zone = {f["properties"]["zone"]: f for f in feats}
    assert info[0]["safe_name"] == "Safe 3"            # 150 m beats 200 m
    assert info[1]["safe_name"] == "Safe 2"            # 50 m beats 150 m
    assert [g.snap(*c) for c in by_zone[0]["geometry"]["coordinates"]] == [0, 3]
