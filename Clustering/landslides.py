"""
landslides.py
=============
Bridge from the landslide model (../landslide-management-landsat-col-2) to the
zoning and routing in this folder.

The model's result is a set of georeferenced polygons, one per mapped slide:

    results/landslides.geojson          strict ensemble  (precision-first)
    results/landslides_relaxed.geojson  relaxed ensemble (recall-first)

Wherever they fall inside a scene's road network they act in two ways:

    relaxed polygons -> debris   road edges running through a slide (+ BLOCK_BUFFER_M)
                                 are impassable; edges within RISK_M of one cost
                                 routing.RISK_FACTOR x more (unstable slope above)
    strict polygons  -> marks    points inside each slide, scored by its size and
                                 whether it cuts a road, clustered into priority
                                 zones by flood_zones.py exactly like flood marks

Strict for zones (a false slide sends rescuers to the wrong place), relaxed for
blocking (a missed slide sends evacuees into one).

The layer is global: a flood scene or city whose roads overlap a mapped slide
gets both hazards. `ingest` builds a scene for one landslide event - road graph,
place names, safe points on stable ground - listed next to the flood scenes:

    python landslides.py events                       # what the model mapped
    python landslides.py ingest wayanad_in_2024 [--pad-km 3] [--safe "Name,lat,lon"]
    python landslides.py ingest --all

Serving needs only numpy/scipy/pandas; `ingest` also needs rasterio (for the DEM).
"""

from __future__ import annotations
import argparse
import csv
import gzip
import json
import math
import os

import numpy as np
import pandas as pd
from scipy import ndimage
from scipy.spatial import cKDTree

import roads
import sar_scenes

LS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                      "landslide-management-landsat-col-2")
LAYERS = {
    "strict": os.path.join(LS_DIR, "results", "landslides.geojson"),
    "relaxed": os.path.join(LS_DIR, "results", "landslides_relaxed.geojson"),
}
EVENTS_CSV = os.path.join(LS_DIR, "landslide_events.csv")
_M_PER_DEG = 111_320.0

DEBRIS_STEP_M = 30.0      # Landsat pixel: spacing of the debris points used for blocking
MARK_STEP_M = 45.0        # spacing of the zoning marks inside a slide...
MAX_LS_MARKS = 4000       # ...widened until a scene's marks fit under this
BLOCK_BUFFER_M = 25.0     # a road this close to debris is blocked (covers the 30 m grid gaps)
RISK_M = 150.0            # a road this close to a slide runs under an unstable slope
                          # (routing.RISK_FACTOR x its length)
SAMPLE_M = 10.0           # road edges are checked every this many metres
EXPOSURE_M = 500.0        # a slide mark this close to a road counts as exposed
IMPACT_FULL_HA = 50.0     # slides this big (or bigger) score full size
PAD_KM = 3.0              # an event scene extends this far past its slides
MIN_SIDE_KM = 8.0
SAFE_CLEAR_M = 800.0      # a safe point keeps this far from any debris
SAFE_MAX_SLOPE = 8.0      # ...and sits on ground flatter than this (degrees)
RUNOUT_M = 5000.0         # ...and off the path debris would take downhill, traced this far
RUNOUT_BUFFER_M = 300.0   # ...by at least this much (lateral spread of the flow)


# --------------------------------------------------------------------------- #
# 1. the model's polygons                                                     #
# --------------------------------------------------------------------------- #
_LAYER: dict[str, tuple[float, list]] = {}


def _read(path):
    with open(path) as f:
        fc = json.load(f)
    polys = []
    for i, feat in enumerate(fc["features"]):
        g = feat["geometry"]
        parts = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        rings = [np.asarray(r, float)[:, :2] for part in parts for r in part]
        allv = np.vstack(rings)
        p = feat["properties"]
        polys.append({
            "id": i, "event_id": p["event_id"], "event_date": p.get("event_date", ""),
            "area_km2": float(p["area_km2"]), "rings": rings,
            "bbox": (allv[:, 0].min(), allv[:, 1].min(), allv[:, 0].max(), allv[:, 1].max()),
        })
    return polys


def polygons(variant="strict") -> list:
    """All polygons of one ensemble variant ([] if the model results are absent)."""
    path = LAYERS[variant]
    if not os.path.exists(path):
        return []
    mtime = os.path.getmtime(path)
    hit = _LAYER.get(variant)
    if hit is None or hit[0] != mtime:
        hit = _LAYER[variant] = (mtime, _read(path))
    return hit[1]


def polygons_in(bbox, variant="strict") -> list:
    """Polygons overlapping bbox = (W, S, E, N)."""
    w, s, e, n = bbox
    return [p for p in polygons(variant)
            if p["bbox"][0] < e and p["bbox"][2] > w and p["bbox"][1] < n and p["bbox"][3] > s]


def _inside(x, y, rings):
    """Even-odd point-in-polygon for many points against all rings (holes included)."""
    odd = np.zeros(len(x), bool)
    for r in rings:
        x0, y0, x1, y1 = r[:-1, 0], r[:-1, 1], r[1:, 0], r[1:, 1]
        dy = np.where(y1 == y0, 1.0, y1 - y0)
        step = max(1, 4_000_000 // max(len(x0), 1))
        for s in range(0, len(x), step):
            xs, ys = x[s:s + step, None], y[s:s + step, None]
            cross = ((y0 > ys) != (y1 > ys)) & (xs < (x1 - x0) * (ys - y0) / dy + x0)
            odd[s:s + step] ^= (cross.sum(axis=1) % 2).astype(bool)
    return odd


_PTS: dict[tuple, np.ndarray] = {}


def _interior(poly, step_m, variant):
    """Grid points (lon, lat) inside a polygon; its vertex mean if the grid misses it."""
    key = (variant, _LAYER[variant][0], poly["id"], step_m)
    if key not in _PTS:
        w, s, e, n = poly["bbox"]
        dy = step_m / _M_PER_DEG
        dx = step_m / (_M_PER_DEG * math.cos(math.radians((s + n) / 2)))
        gx, gy = np.meshgrid(np.arange(w + dx / 2, e, dx), np.arange(s + dy / 2, n, dy))
        gx, gy = gx.ravel(), gy.ravel()
        ok = _inside(gx, gy, poly["rings"]) if len(gx) else np.zeros(0, bool)
        ext = poly["rings"][0][:-1]
        _PTS[key] = (np.column_stack([gx[ok], gy[ok]]) if ok.any()
                     else ext.mean(axis=0, keepdims=True))
    return _PTS[key]


def debris_points(bbox, variant="relaxed"):
    """(N, 2) lon/lat points on a 30 m grid covering every slide in bbox, and the
    polygon id each belongs to."""
    polys = polygons_in(bbox, variant)
    if not polys:
        return np.zeros((0, 2)), np.zeros(0, int)
    pts = [_interior(p, DEBRIS_STEP_M, variant) for p in polys]
    ids = np.concatenate([np.full(len(q), p["id"]) for p, q in zip(polys, pts)])
    return np.vstack(pts), ids


# --------------------------------------------------------------------------- #
# 2. slides x roads                                                           #
# --------------------------------------------------------------------------- #
def road_hazard(g, debris_ll, labels=None):
    """
    Which road edges a set of debris points touches.

    Returns (blocked, risky, node_in_debris, hit): blocked / risky are booleans
    over the graph's CSR edge entries (edge within BLOCK_BUFFER_M / RISK_M of
    debris), node_in_debris over nodes, and hit the set of `labels` (polygon
    ids) whose debris blocks at least one edge. Each edge is sampled every
    SAMPLE_M metres, so a road crossing a slide between two nodes is caught.
    """
    n_e = len(g.indices)
    blocked, risky = np.zeros(n_e, bool), np.zeros(n_e, bool)
    if len(debris_ll) == 0 or g.n_nodes == 0:
        return blocked, risky, np.zeros(g.n_nodes, bool), set()
    lat = g.coords[:, 0].astype(float)
    lon = g.coords[:, 1].astype(float)
    mx = _M_PER_DEG * math.cos(math.radians(float(lat.mean())))
    tree = cKDTree(np.column_stack([debris_ll[:, 0] * mx, debris_ll[:, 1] * _M_PER_DEG]))
    nxy = np.column_stack([lon * mx, lat * _M_PER_DEG])
    d_node = tree.query(nxy)[0]

    src = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr))
    dst = g.indices
    # every point of an edge is within half its length of an endpoint
    ci = np.nonzero(np.minimum(d_node[src], d_node[dst]) <= g.seg_len / 2 + RISK_M)[0]
    hit = set()
    if len(ci):
        ns = np.maximum(2, np.ceil(g.seg_len[ci] / SAMPLE_M).astype(int) + 1)
        rep = np.repeat(np.arange(len(ci)), ns)
        t = (np.arange(ns.sum()) - np.repeat(np.cumsum(ns) - ns, ns)) / np.repeat(ns - 1, ns)
        a, b = nxy[src[ci]][rep], nxy[dst[ci]][rep]
        d, idx = tree.query(a + (b - a) * t[:, None])
        d_edge = np.full(len(ci), np.inf)
        np.minimum.at(d_edge, rep, d)
        blocked[ci] = d_edge < BLOCK_BUFFER_M
        risky[ci] = d_edge < RISK_M
        if labels is not None:
            hit = set(np.unique(labels[idx[d < BLOCK_BUFFER_M]]).tolist())
    return blocked, risky, d_node < BLOCK_BUFFER_M, hit


# --------------------------------------------------------------------------- #
# 3. hazard for one scene / city                                              #
# --------------------------------------------------------------------------- #
_EMPTY_MARKS = pd.DataFrame({c: pd.Series(dtype=t) for c, t in (
    ("lon", float), ("lat", float), ("impact", float), ("slide_ha", float),
    ("road_cut", bool), ("poly_id", int), ("event_id", object), ("exposed", bool),
    ("area", object), ("locality", object), ("ground_elev_m", float))})

_HAZ: dict[str, tuple] = {}


def scene_bbox(key):
    """(W, S, E, N) of a city / scene's road network."""
    s, w, n, e = roads.FETCH_BBOX[key]
    return (w, s, e, n)


def hazard_for(key, places=()):
    """
    Landslide hazard inside a scene or city: a dict with the zoning marks, the
    road blocking for routing and the polygons for the map. None if no mapped
    slide falls in its area. Cached until the model results change.
    """
    bbox = scene_bbox(key)
    if not polygons_in(bbox, "relaxed") and not polygons_in(bbox, "strict"):
        return None
    stamp = tuple(os.path.getmtime(p) if os.path.exists(p) else 0 for p in LAYERS.values())
    hit = _HAZ.get(key)
    if hit and hit[0] == stamp:
        return hit[1]

    g = roads.get_graph(key)
    debris, _ = debris_points(bbox, "relaxed")
    blocked, risky, node_in, _ = road_hazard(g, debris)

    strict = polygons_in(bbox, "strict")
    s_pts, s_ids = debris_points(bbox, "strict")
    cut_ids = road_hazard(g, s_pts, s_ids)[3] if len(s_pts) else set()
    marks = _marks(strict, cut_ids, g, bbox, places)

    haz = {
        "marks": marks,
        "blocked": blocked, "risky": risky, "node_in_debris": node_in,
        "debris_ll": debris,
        "n_polygons": len(strict),
        "n_polygons_relaxed": len(polygons_in(bbox, "relaxed")),
        "slide_km2": round(sum(p["area_km2"] for p in strict), 3),
        "n_roads_cut": len(cut_ids),
        "n_blocked_edges": int(blocked.sum() // 2),
        "geojson": _geojson(bbox, cut_ids),
    }
    _HAZ[key] = (stamp, haz)
    return haz


def _impact(area_ha, road_cut):
    """0-100: 60 for size (log scale, full at IMPACT_FULL_HA) + 40 if it cuts a road."""
    size = np.minimum(1.0, np.log10(1.0 + area_ha) / math.log10(1.0 + IMPACT_FULL_HA))
    return np.round(100.0 * (0.6 * size + 0.4 * road_cut), 1)


def _marks(strict, cut_ids, g, bbox, places):
    if not strict:
        return _EMPTY_MARKS.copy()
    total_m2 = sum(p["area_km2"] for p in strict) * 1e6
    step = max(MARK_STEP_M, round(math.sqrt(total_m2 / MAX_LS_MARKS)))
    rows = []
    for p in strict:
        pts = _interior(p, step, "strict")
        rows.append(pd.DataFrame({
            "lon": pts[:, 0].round(6), "lat": pts[:, 1].round(6),
            "slide_ha": round(p["area_km2"] * 100.0, 2),
            "road_cut": p["id"] in cut_ids, "poly_id": p["id"], "event_id": p["event_id"],
        }))
    m = pd.concat(rows, ignore_index=True)
    m["impact"] = _impact(m.slide_ha.to_numpy(), m.road_cut.to_numpy(float))
    m["exposed"] = (g.nearest_dist(m[["lon", "lat"]].to_numpy()) <= EXPOSURE_M
                    if g.n_nodes else False)
    m["area"] = sar_scenes._name_points(m.lon, m.lat, list(places), bbox)
    m["locality"] = "-"
    m["ground_elev_m"] = np.nan
    return m[_EMPTY_MARKS.columns]


def _geojson(bbox, cut_ids):
    """Strict and relaxed slide outlines for the map."""
    feats = []
    for variant in ("relaxed", "strict"):
        for p in polygons_in(bbox, variant):
            feats.append({
                "type": "Feature",
                "properties": {"variant": variant, "event_id": p["event_id"],
                               "event_date": p["event_date"], "area_km2": p["area_km2"],
                               "road_cut": variant == "strict" and p["id"] in cut_ids},
                "geometry": {"type": "Polygon",
                             "coordinates": [np.round(r, 6).tolist() for r in p["rings"]]},
            })
    return {"type": "FeatureCollection", "features": feats}


# --------------------------------------------------------------------------- #
# 4. a scene per landslide event                                              #
# --------------------------------------------------------------------------- #
def events() -> list[dict]:
    """The catalogued events, with how many slides the model mapped for each."""
    rows = []
    if not os.path.exists(EVENTS_CSV):
        return rows
    n_strict = pd.Series([p["event_id"] for p in polygons("strict")], dtype=object).value_counts()
    n_relax = pd.Series([p["event_id"] for p in polygons("relaxed")], dtype=object).value_counts()
    with open(EVENTS_CSV, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            eid = r["event_id"].strip()
            rows.append({"event_id": eid, "event_date": r["event_date"].strip(),
                         "lat": float(r["latitude"]), "lon": float(r["longitude"]),
                         "n_strict": int(n_strict.get(eid, 0)),
                         "n_relaxed": int(n_relax.get(eid, 0))})
    return rows


def _fill_pits(z, eps=1e-3):
    """Priority-flood depression filling (Barnes et al. 2014) with a tiny gradient,
    so steepest descent from any cell runs on to the grid edge instead of
    stopping in a DEM pit (noise, or a flat valley floor)."""
    import heapq
    h, w = z.shape
    out = z.copy()
    seen = np.zeros((h, w), bool)
    heap = []
    for r, c in ([(0, j) for j in range(w)] + [(h - 1, j) for j in range(w)]
                 + [(i, 0) for i in range(1, h - 1)] + [(i, w - 1) for i in range(1, h - 1)]):
        if not seen[r, c]:
            seen[r, c] = True
            heapq.heappush(heap, (out[r, c], r, c))
    while heap:
        e, r, c = heapq.heappop(heap)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                nr, nc = r + dr, c + dc
                if 0 <= nr < h and 0 <= nc < w and not seen[nr, nc]:
                    seen[nr, nc] = True
                    out[nr, nc] = max(out[nr, nc], e + eps)
                    heapq.heappush(heap, (out[nr, nc], nr, nc))
    return out


def _runout_cells(dem, starts_rc, max_steps):
    """Grid cells on the steepest-descent paths from each start (D8 on a smoothed,
    pit-filled DEM), followed until the grid edge or max_steps."""
    filled = np.where(np.isnan(dem), np.nanmax(dem), dem)      # unknown = high: flow avoids it
    z = np.pad(_fill_pits(ndimage.gaussian_filter(filled, 2.0)), 1, constant_values=np.inf)
    h, w = dem.shape
    path = np.zeros((h, w), bool)
    r, c = starts_rc[:, 0] + 1, starts_rc[:, 1] + 1               # padded coordinates
    dr = np.array([-1, -1, -1, 0, 0, 1, 1, 1])
    dc = np.array([-1, 0, 1, -1, 1, -1, 0, 1])
    for _ in range(max_steps):
        path[r - 1, c - 1] = True
        nz = z[r[:, None] + dr, c[:, None] + dc]
        k = nz.argmin(axis=1)
        moving = nz[np.arange(len(r)), k] < z[r, c]
        if not moving.any():
            break
        r, c = (r + dr[k])[moving], (c + dc[k])[moving]
    return path


def _not_in_runout(g, dem, tr, bbox):
    """
    Road nodes clear of every slide's runout path. Debris runs downhill along
    the drainage, so the flat valley floor below a slide - the obvious-looking
    refuge - is where it ends up (Chooralmala, Wayanad 2024). From every debris
    cell, follow steepest descent for up to RUNOUT_M; nodes within
    RUNOUT_BUFFER_M of those paths are not safe.
    """
    h, w = dem.shape
    starts = []
    for p in polygons_in(bbox, "relaxed"):
        pts = _interior(p, DEBRIS_STEP_M, "relaxed")
        pts = pts[::max(1, len(pts) // 200)]
        rc = np.column_stack([((pts[:, 1] - tr.f) / tr.e).astype(int),
                              ((pts[:, 0] - tr.c) / tr.a).astype(int)])
        starts.append(rc[(rc[:, 0] >= 0) & (rc[:, 0] < h) & (rc[:, 1] >= 0) & (rc[:, 1] < w)])
    if not starts or not sum(len(s) for s in starts):
        return np.ones(g.n_nodes, bool)
    path = _runout_cells(dem, np.vstack(starts), int(RUNOUT_M / DEBRIS_STEP_M))
    pr, pc = np.nonzero(path)
    p_lon, p_lat = tr.c + (pc + 0.5) * tr.a, tr.f + (pr + 0.5) * tr.e
    mx = _M_PER_DEG * math.cos(math.radians((bbox[1] + bbox[3]) / 2))
    lat, lon = g.coords[:, 0].astype(float), g.coords[:, 1].astype(float)
    d = cKDTree(np.column_stack([p_lon * mx, p_lat * _M_PER_DEG])).query(
        np.column_stack([lon * mx, lat * _M_PER_DEG]))[0]
    return d > RUNOUT_BUFFER_M


def _pretty(eid):
    """wayanad_in_2024 -> 'Wayanad, IN (2024)'."""
    parts = eid.split("_")
    if len(parts) >= 3 and parts[-1].isdigit():
        return f"{' '.join(parts[:-2]).title()}, {parts[-2].upper()} ({parts[-1]})"
    return eid


def ingest(event_id, pad_km=PAD_KM, safe=None):
    """Build and save the scene for one landslide event. Returns the scene key."""
    import rasterio.transform

    ev = next((e for e in events() if e["event_id"] == event_id), None)
    polys = ([p for p in polygons("relaxed") if p["event_id"] == event_id]
             + [p for p in polygons("strict") if p["event_id"] == event_id])
    if not polys:
        raise SystemExit(f"the landslide model mapped no slides for '{event_id}'")
    key = "ls_" + event_id
    print(f"Ingesting landslide event {event_id} as '{key}'")

    w = min(p["bbox"][0] for p in polys)
    s = min(p["bbox"][1] for p in polys)
    e = max(p["bbox"][2] for p in polys)
    n = max(p["bbox"][3] for p in polys)
    lat_c, lon_c = (s + n) / 2, (w + e) / 2
    mx = _M_PER_DEG * math.cos(math.radians(lat_c))
    half_x = max((e - w) * mx / 2 + pad_km * 1000, MIN_SIDE_KM * 500) / mx
    half_y = max((n - s) * _M_PER_DEG / 2 + pad_km * 1000, MIN_SIDE_KM * 500) / _M_PER_DEG
    bbox = (lon_c - half_x, lat_c - half_y, lon_c + half_x, lat_c + half_y)
    print(f"  AOI {bbox[0]:.4f} {bbox[1]:.4f} {bbox[2]:.4f} {bbox[3]:.4f}  "
          f"({2 * half_x * mx / 1000:.1f} x {2 * half_y * _M_PER_DEG / 1000:.1f} km)")

    roads.FETCH_BBOX[key] = (bbox[1], bbox[0], bbox[3], bbox[2])        # S, W, N, E
    g = roads.get_graph(key)
    if g.n_nodes == 0:
        for f in (f"graph_{key}.npz", f"roads_{key}.json"):
            p = os.path.join(roads.CACHE_DIR, f)
            if os.path.exists(p):
                os.remove(p)
        roads._GRAPHS.pop(key, None)
        raise SystemExit("OpenStreetMap has no roads in this area - nothing to route on")
    print(f"  road graph {g.n_nodes} nodes")

    places = sar_scenes._fetch_places(bbox)
    _HAZ.pop(key, None)
    haz = hazard_for(key, places)
    marks = haz["marks"]
    print(f"  {haz['n_polygons']} strict / {haz['n_polygons_relaxed']} relaxed slides, "
          f"{haz['slide_km2']} km2; {haz['n_roads_cut']} cut a road, "
          f"{haz['n_blocked_edges']} road segments blocked")
    print(f"  {len(marks)} slide marks, {int(marks.exposed.sum())} within {EXPOSURE_M:.0f} m of a road")

    if safe:
        safe_points = [(nm, float(la), float(lo)) for nm, la, lo in safe]
    else:
        dx, dy = DEBRIS_STEP_M / mx, DEBRIS_STEP_M / _M_PER_DEG
        shape = (max(1, int((bbox[3] - bbox[1]) / dy)), max(1, int((bbox[2] - bbox[0]) / dx)))
        tr = rasterio.transform.from_origin(bbox[0], bbox[3], dx, dy)
        dem = sar_scenes._dem_on_grid(bbox, shape, tr)
        demand = marks.loc[marks.exposed if marks.exposed.any() else marks.index,
                           ["lon", "lat"]].to_numpy()
        if not len(demand):
            demand = haz["debris_ll"]
        allowed = _not_in_runout(g, dem, tr, bbox) if dem is not None else None
        if allowed is not None:
            print(f"  {int((~allowed).sum())} of {g.n_nodes} road nodes lie on a slide's "
                  f"downhill runout path - not used as safe points")
        safe_points = sar_scenes._safe_points(
            g, haz["debris_ll"], demand, dem, tr, places, bbox,
            buffer_m=SAFE_CLEAR_M, terrain="flat", max_slope=SAFE_MAX_SLOPE, allowed=allowed)
    if not safe_points:
        raise SystemExit("no road junction clear of the slides found for a safe point - pass --safe")
    for nm, la, lo in safe_points:
        print(f"  safe point: {nm}  ({la:.4f}, {lo:.4f})")

    span = max(bbox[2] - bbox[0], bbox[3] - bbox[1])
    scene = {
        "meta": {
            "key": key, "name": f"{_pretty(event_id)} landslides", "hazard": "landslide",
            "event_id": event_id, "event_date": ev["event_date"] if ev else polys[0]["event_date"],
            "bbox": [round(v, 6) for v in bbox],
            "center": [round(lat_c, 5), round(lon_c, 5)],
            "zoom": int(min(15, max(9, math.floor(math.log2(360.0 / span)) + 1))),
            "n_polygons": haz["n_polygons"], "slide_km2": haz["slide_km2"],
            "exposure_m": EXPOSURE_M,
            "safe_points": safe_points,
            "safe_source": "given" if safe else ("auto: road junctions on stable ground clear of "
                                                 "the slides, not below them"),
            "places": [[nm, round(la, 6), round(lo, 6)] for nm, la, lo in places],
        },
        "marks": {c: [] for c in ("lon", "lat", "depth_cm", "ground_elev_m", "exposed", "area")},
    }
    os.makedirs(sar_scenes.SCENE_DIR, exist_ok=True)
    with gzip.open(os.path.join(sar_scenes.SCENE_DIR, f"{key}.json.gz"), "wt") as f:
        json.dump(scene, f)
    print(f"  saved scenes/{key}.json.gz - restart app.py and pick it in the dropdown")
    return key


def _main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("events", help="list the events and the slides the model mapped")
    ing = sub.add_parser("ingest", help="build a routable scene for landslide event(s)")
    ing.add_argument("event_ids", nargs="*", help="e.g. wayanad_in_2024")
    ing.add_argument("--all", action="store_true", help="every event with a mapped slide")
    ing.add_argument("--pad-km", type=float, default=PAD_KM)
    ing.add_argument("--safe", action="append", metavar="NAME,LAT,LON",
                     help="a known shelter / safe point; repeatable (default: auto)")
    a = ap.parse_args()

    if a.cmd == "events":
        have = set(sar_scenes.scene_keys())
        for ev in events():
            flag = "ingested" if "ls_" + ev["event_id"] in have else ""
            print(f"{ev['event_id']:24} {ev['event_date']}  {ev['n_strict']:3d} strict "
                  f"{ev['n_relaxed']:3d} relaxed  {flag}")
        return
    ids = ([ev["event_id"] for ev in events() if ev["n_strict"] or ev["n_relaxed"]]
           if a.all else a.event_ids)
    if not ids:
        ap.error("give event ids or --all")
    safe = None
    if a.safe:
        safe = [(nm.strip(), float(la), float(lo))
                for nm, la, lo in (s.rsplit(",", 2) for s in a.safe)]
    failed = []
    for eid in ids:
        try:
            ingest(eid, pad_km=a.pad_km, safe=safe)
        except SystemExit as exc:
            print(f"  skipped {eid}: {exc}")
            failed.append(eid)
        except Exception as exc:                    # noqa: BLE001 - keep going with --all
            print(f"  failed {eid}: {exc!r}")
            failed.append(eid)
    if failed:
        print(f"\n{len(failed)} event(s) not ingested: {', '.join(failed)}")


if __name__ == "__main__":
    _main()
