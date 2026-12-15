"""Golden numbers from the audit (section 1, "Which branch produced the paper numbers").

Re-runs the Assam routing ablation, the 28-scene landslide ablation and the
Wayanad runout guard from the stored scenes and road caches, and checks the
paper's numbers to 2 decimals. Logic copied from story/audit/*_repro.py.
"""
import gzip
import json
import math
import os

import numpy as np
import pytest

from conftest import CLUSTERING

pytestmark = pytest.mark.skipif(not (CLUSTERING / "scenes" / "sar_assam_model.json.gz").exists(),
                                reason="routing scenes not present")


@pytest.fixture(scope="module")
def clustering():
    cwd = os.getcwd()
    os.chdir(CLUSTERING)          # scene, cache and DEM paths are relative to Clustering/
    try:
        import app, landslides, routing, sar_scenes, roads  # noqa: E401
        yield dict(app=app, landslides=landslides, routing=routing, sar_scenes=sar_scenes, roads=roads)
    finally:
        os.chdir(cwd)


@pytest.fixture(scope="module")
def assam(clustering):
    app, routing = clustering["app"], clustering["routing"]
    w = app.scene_marks("sar_assam_model")

    def run(wade, block):
        routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = wade, block
        try:
            r = app.run_flood("sar_assam_model", None, 42, 400.0, 8, 0.65)
        finally:
            routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = 0.09, 250.0
        out = {}
        for f in r["routes"]["features"]:
            c = np.array([[lat, lon] for lon, lat in f["geometry"]["coordinates"]])
            lat0 = c[:, 0].mean()
            mx = np.radians(1) * np.cos(np.radians(lat0)) * 6371000.0
            my = np.radians(1) * 6371000.0
            dep = routing._node_depth(c, w.lon.to_numpy(float), w.lat.to_numpy(float),
                                      w.depth_cm.to_numpy(float), mx, my)
            seg = np.hypot(np.diff(c[:, 1]) * mx, np.diff(c[:, 0]) * my)
            dseg = np.maximum(dep[:-1], dep[1:])
            out[f["properties"]["zone"]] = dict(km=seg.sum() / 1000, wet=seg[dseg > 100].sum() / 1000,
                                                max_cm=dep.max())
        return out, r

    aware, ra = run(0.09, 250.0)
    short, rb = run(0.0, 1e12)
    return aware, short, ra, rb


def test_assam_zones(assam):
    aware, short, ra, rb = assam
    assert ra["stats"]["n_zones"] == 7
    assert sum(v["max_cm"] > 200 for v in short.values()) == 3
    assert sum(v["max_cm"] > 200 for v in aware.values()) == 0


def test_assam_water_and_length(assam):
    aware, short, _, _ = assam
    both = sorted(set(aware) & set(short))          # zones reached by both routers
    assert round(sum(short[z]["wet"] for z in both), 2) == 2.77
    assert round(sum(aware[z]["wet"] for z in both), 2) == 1.47
    assert round(sum(short[z]["km"] for z in both), 2) == 17.54
    assert round(sum(aware[z]["km"] for z in both), 2) == 28.43


@pytest.fixture(scope="module")
def ls_ablation(clustering):
    from scipy.spatial import cKDTree
    app, landslides, sar_scenes = clustering["app"], clustering["landslides"], clustering["sar_scenes"]
    keys = sorted(k for k in sar_scenes.scene_keys() if k.startswith("ls_"))
    orig = landslides.hazard_for

    def blind(key, places=()):
        h = orig(key, places)
        if h is None:
            return None
        h = dict(h)
        for k in ("blocked", "risky", "node_in_debris"):
            h[k] = np.zeros_like(h[k])
        return h

    def exposure(routes, debris):
        if len(debris) == 0:
            return 0, 0.0, 0.0
        lat0 = debris[:, 1].mean()
        mx, my = 111320 * math.cos(math.radians(lat0)), 111320
        tree = cKDTree(np.column_stack([debris[:, 0] * mx, debris[:, 1] * my]))
        n_cross, l25, l150 = 0, 0.0, 0.0
        for coords in routes:
            c = np.array(coords)
            xy = np.column_stack([c[:, 0] * mx, c[:, 1] * my])
            crossed = False
            for a, b in zip(xy[:-1], xy[1:]):
                L = float(np.hypot(*(b - a)))
                n = max(2, int(L / 10) + 1)
                d = tree.query(a + (b - a) * np.linspace(0, 1, n)[:, None])[0]
                seg = L / (n - 1)
                l25 += seg * float((d[:-1] < 25).sum())
                l150 += seg * float((d[:-1] < 150).sum())
                crossed |= bool((d < 25).any())
            n_cross += crossed
        return n_cross, l25, l150

    tot = {m: dict(routes=0, cross=0, km25=0.0, km150=0.0) for m in ("aware", "blind")}
    try:
        for k in keys:
            for mode in ("aware", "blind"):
                app.hazard_for = landslides.hazard_for = (orig if mode == "aware" else blind)
                r = app.run_flood(k, 0.0, 42, 400.0, 8, 0.65)
                h = orig(k)
                deb = h["debris_ll"] if h is not None else np.zeros((0, 2))
                routes = [f["geometry"]["coordinates"] for f in r["routes"]["features"]]
                nc, l25, l150 = exposure(routes, deb)
                t = tot[mode]
                t["routes"] += len(routes)
                t["cross"] += nc
                t["km25"] += l25 / 1000
                t["km150"] += l150 / 1000
    finally:
        app.hazard_for = landslides.hazard_for = orig
    return len(keys), tot


def test_landslide_ablation(ls_ablation):
    n_scenes, tot = ls_ablation
    assert n_scenes == 28
    assert (tot["blind"]["cross"], tot["blind"]["routes"]) == (25, 65)
    assert tot["aware"]["cross"] == 0
    assert round(tot["blind"]["km25"], 2) == 5.95
    assert round(tot["aware"]["km25"], 2) == 0.0
    assert round(tot["aware"]["km150"], 2) == 13.97
    assert round(tot["blind"]["km150"], 2) == 28.79


def test_wayanad_runout_guard(clustering):
    import rasterio.transform
    L, roads, sar_scenes = clustering["landslides"], clustering["roads"], clustering["sar_scenes"]
    key = "ls_wayanad_in_2024"
    meta = json.load(gzip.open(CLUSTERING / "scenes" / f"{key}.json.gz", "rt"))["meta"]
    bbox = tuple(meta["bbox"])
    roads.FETCH_BBOX[key] = (bbox[1], bbox[0], bbox[3], bbox[2])
    g = roads.get_graph(key)
    lat_c = (bbox[1] + bbox[3]) / 2
    mx = L._M_PER_DEG * math.cos(math.radians(lat_c))
    dx, dy = L.DEBRIS_STEP_M / mx, L.DEBRIS_STEP_M / L._M_PER_DEG
    shape = (max(1, int((bbox[3] - bbox[1]) / dy)), max(1, int((bbox[2] - bbox[0]) / dx)))
    tr = rasterio.transform.from_origin(bbox[0], bbox[3], dx, dy)
    dem = sar_scenes._dem_on_grid(bbox, shape, tr)
    allowed = L._not_in_runout(g, dem, tr, bbox)
    assert (int((~allowed).sum()), g.n_nodes) == (451, 2470)
