"""
app.py
======
Flask viewer: simulate a flood over a real city map, then identify and rank the
affected zones with the clustering / scoring / tiering in flood_zones.py.

  cities.py      -> where each city floods + a "stage" dial to control how bad it is
  sar_scenes.py  -> real floods: the trained model's output raster as flood marks
  landslides.py  -> real landslides: the Landsat model's polygons as marks + road blocks
  flood_zones.py -> DBSCAN footprints -> severity score (depth x density) -> tiers
  this file      -> serves the map (Leaflet) and the /api/flood endpoint

Flood and landslide zones are scored and tiered separately (depth vs impact),
then routed together: one road network carrying both hazards.

Cities: New York City (hurricane surge), Chennai (monsoon deluge),
        Cuttack (Mahanadi-delta river flood).

Run:   python app.py      then open  http://127.0.0.1:5001
"""

from __future__ import annotations
import numpy as np
from flask import Flask, jsonify, render_template, request, send_from_directory

from cities import (CITIES, DEFAULT_CITY, inundated_marks, generate_candidates,
                    city_meta)
from flood_zones import FloodSeverityZones, _hull_ring_lonlat
from landslides import hazard_for
from routing import compute_routes
from sar_scenes import (SCENE_DIR, scene_assets, scene_config, scene_hazard, scene_keys,
                        scene_marks, scene_meta, scene_places)
from scipy.spatial import cKDTree

app = Flask(__name__)

LS_ZONE_OFFSET = 1000          # landslide zone ids start here, so they never clash with flood ones

TIER_COLOUR = {
    "Critical": "#7f0000",
    "High":     "#d7301f",
    "Moderate": "#fc8d59",
    "Low":      "#fdcc8a",
}


def _safe(v):
    if isinstance(v, (np.floating, np.integer)):
        v = v.item()
    if isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
        return None
    return v


def _zones(marks, sev_col, eps_m, min_samples, weight, hazard, offset):
    """Cluster one hazard's marks; returns (mark features, zone features, summary rows, n_noise)."""
    model = FloodSeverityZones(eps_m=eps_m, min_samples=min_samples,
                               severity_col=sev_col, depth_weight=weight)
    model.fit(marks)
    pts = model.points_
    mark_feats, zone_feats, rows = [], [], []

    for _, r in pts.iterrows():
        zid = int(r["zone"]) + offset if r["zone"] >= 0 else -1
        props = {"hazard": hazard, "area": r["area"], "locality": r["locality"],
                 "zone": zid, "noise": bool(r["zone"] == -1),
                 "ground_elev_m": _safe(float(r["ground_elev_m"]))}
        if hazard == "flood":
            props["depth_cm"] = _safe(round(float(r["depth_cm"]), 1))
        else:
            props.update(impact=_safe(float(r["impact"])), slide_ha=_safe(float(r["slide_ha"])),
                         road_cut=bool(r["road_cut"]), event_id=r["event_id"])
        mark_feats.append({"type": "Feature", "properties": props,
                           "geometry": {"type": "Point",
                                        "coordinates": [float(r["lon"]), float(r["lat"])]}})

    for row in model.zones_.to_dict("records"):
        g = pts[pts.zone == row["zone"]]
        row["zone"] = int(row["zone"]) + offset
        if hazard == "landslide":
            # the severity columns hold impact (0-100), not depth
            for a, b in (("mean_depth", "mean_impact"), ("max_depth", "max_impact"),
                         ("p90_depth", "p90_impact")):
                row[b] = row.pop(a, None)
            slides = g.drop_duplicates("poly_id")
            row["n_slides"] = int(len(slides))
            row["slide_ha"] = round(float(slides.slide_ha.sum()), 2)
            row["roads_cut"] = int(slides.road_cut.sum())
        props = {k: _safe(v) for k, v in row.items()}
        props["hazard"] = hazard
        props["fill"] = TIER_COLOUR.get(row["tier"], "#fdcc8a")
        props["name"] = g["area"].mode().iat[0] if len(g) else "zone"
        props["localities"] = sorted(set(g["locality"]) - {"-"})
        ring = _hull_ring_lonlat(g.lon.to_numpy(), g.lat.to_numpy())
        zone_feats.append({"type": "Feature", "properties": props,
                           "geometry": {"type": "Polygon", "coordinates": [ring]}})
        rows.append(props)
    return mark_feats, zone_feats, rows, int(model.n_noise_)


def _attach_assets(result, assets, eps_m):
    """UAV-triaged buildings / vehicles: map layer + per-zone rescue counts.
    Each asset belongs to the zone of its nearest clustered mark within eps_m."""
    result["assets"]["features"] = [
        {"type": "Feature",
         "properties": {k: a[k] for k in ("class_name", "status", "rank", "submergence")},
         "geometry": {"type": "Polygon", "coordinates": [a["ring"]]}}
        for a in assets]
    pts = [(f["geometry"]["coordinates"], f["properties"]["zone"])
           for f in result["marks"]["features"] if f["properties"]["zone"] >= 0]
    if not pts or not assets:
        return
    lat0 = float(np.mean([a["lat"] for a in assets]))
    mx = 111_320.0 * np.cos(np.radians(lat0))
    xy = np.array([[c[0] * mx, c[1] * 111_320.0] for c, _ in pts])
    zone_of = np.array([z for _, z in pts])
    d, i = cKDTree(xy).query(np.array([[a["lon"] * mx, a["lat"] * 111_320.0] for a in assets]))
    counts = {}
    for a, dist, idx in zip(assets, d, i):
        if dist <= eps_m and a["rank"] <= 3:
            c = counts.setdefault(int(zone_of[idx]), {"rank1": 0, "rank2": 0, "rank3": 0})
            c[f"rank{a['rank']}"] += 1
    for zf in result["zones"]["features"]:
        zf["properties"]["rescue"] = counts.get(int(zf["properties"]["zone"]),
                                                {"rank1": 0, "rank2": 0, "rank3": 0})
    result["stats"]["n_rescue"] = sum(a["rank"] <= 2 for a in assets)


def run_flood(city_key, stage_m, seed, eps_m, min_samples, depth_weight):
    places = ()
    assets = []
    if city_key in CITIES:
        marks = inundated_marks(city_key, stage_m, seed=seed)
        total_candidates = len(generate_candidates(city_key, seed))
        water, meta, config = marks, city_meta(city_key), CITIES[city_key]
    else:
        # A model scene: the water field for routing is every mark the model
        # flooded; the zones are built from the ones within reach of a road.
        water = scene_marks(city_key)
        marks = water[water.exposed].reset_index(drop=True)
        total_candidates = len(water)
        meta, config = scene_meta(city_key), scene_config(city_key)
        places = scene_places(city_key)
        assets = scene_assets(city_key)

    # Landslides mapped anywhere in this road network - a landslide scene, or a
    # flood scene / city that a mapped slide happens to fall in.
    ls = hazard_for(city_key, places)
    ls_marks = (ls["marks"][ls["marks"].exposed].reset_index(drop=True)
                if ls is not None else None)

    result = {
        "city": meta,
        "params": {"city": city_key, "stage_m": stage_m, "seed": seed,
                   "eps_m": eps_m, "min_samples": min_samples,
                   "depth_weight": depth_weight},
        "tier_colour": TIER_COLOUR,
        "hazards": (["flood"] if len(water) or meta.get("hazard", "flood") == "flood" else [])
                   + (["landslide"] if ls is not None else []),
        "marks": {"type": "FeatureCollection", "features": []},
        "zones": {"type": "FeatureCollection", "features": []},
        "routes": {"type": "FeatureCollection", "features": []},
        "landslides": ls["geojson"] if ls else {"type": "FeatureCollection", "features": []},
        "assets": {"type": "FeatureCollection", "features": []},
        "summary": [],
        "stats": {"n_wet": int(len(marks)), "n_candidates": int(total_candidates),
                  "n_zones": 0, "n_noise": 0, "n_cutoff": 0,
                  "max_depth_cm": float(marks.depth_cm.max()) if len(marks) else 0.0},
    }
    if ls is not None:
        result["stats"].update(
            n_slides=ls["n_polygons"], n_slides_relaxed=ls["n_polygons_relaxed"],
            slide_km2=ls["slide_km2"], n_roads_cut=ls["n_roads_cut"],
            n_blocked_edges=ls["n_blocked_edges"], n_slide_marks=int(len(ls_marks)))

    if len(marks) >= max(min_samples, 3):
        mf, zf, rows, noise = _zones(marks, "depth_cm", eps_m, min_samples,
                                     depth_weight, "flood", 0)
        result["marks"]["features"] += mf
        result["zones"]["features"] += zf
        result["summary"] += rows
        result["stats"]["n_noise"] = noise
    if ls_marks is not None and len(ls_marks):
        # every mapped slide is already a model detection, so none is noise:
        # min_samples=1 makes each slide (or group within eps) its own zone
        mf, zf, rows, _ = _zones(ls_marks, "impact", eps_m, 1,
                                 depth_weight, "landslide", LS_ZONE_OFFSET)
        result["marks"]["features"] += mf
        result["zones"]["features"] += zf
        result["summary"] += rows

    _attach_assets(result, assets, eps_m)
    if not result["zones"]["features"]:
        return result

    # --- evacuation routes: every zone -> nearest safe ground, around both hazards --
    zone_dicts = [
        {"zone": int(zf["properties"]["zone"]), "tier": zf["properties"]["tier"],
         "fill": zf["properties"]["fill"], "hazard": zf["properties"]["hazard"],
         "centroid_lon": zf["properties"]["centroid_lon"],
         "centroid_lat": zf["properties"]["centroid_lat"]}
        for zf in result["zones"]["features"]
    ]
    route_feats, route_info = compute_routes(
        water[["lon", "lat", "depth_cm"]], zone_dicts, config, hazard=ls)
    result["routes"]["features"] = route_feats

    for row in result["summary"]:
        row["route"] = route_info.get(int(row["zone"]))
    result["stats"]["n_zones"] = len(result["summary"])
    result["stats"]["n_cutoff"] = sum(
        1 for v in route_info.values() if not v["reachable"])
    return result


@app.route("/")
def index():
    cities = [{"key": k, "name": c["name"]} for k, c in CITIES.items()]
    scenes = [{"key": k, "name": scene_meta(k)["name"]} for k in scene_keys()
              if scene_hazard(k) == "flood"]
    ls_scenes = sorted(({"key": k, "name": scene_meta(k)["name"]} for k in scene_keys()
                        if scene_hazard(k) == "landslide"), key=lambda s: s["name"])
    start = request.args.get("city")
    if start not in CITIES and start not in scene_keys():
        start = DEFAULT_CITY
    return render_template("index.html", cities=cities, scenes=scenes,
                           ls_scenes=ls_scenes, default_city=start)


@app.route("/scenes/<key>.png")
def scene_overlay(key):
    return send_from_directory(SCENE_DIR, f"{key}.png")


@app.route("/api/flood")
def api_flood():
    city_key = request.args.get("city", default=DEFAULT_CITY)
    if city_key not in CITIES and city_key not in scene_keys():
        city_key = DEFAULT_CITY
    stage_m = None                      # a model scene has no stage: the flood is measured
    if city_key in CITIES:
        c = CITIES[city_key]
        stage_m = request.args.get("stage_m", default=c["stage_default"], type=float)
        stage_m = min(max(stage_m, 0.1), c["stage_max"] + 1.0)
    seed = request.args.get("seed", default=42, type=int)
    eps_m = request.args.get("eps_m", default=400.0, type=float)
    min_samples = request.args.get("min_samples", default=8, type=int)
    depth_weight = request.args.get("depth_weight", default=0.65, type=float)
    depth_weight = min(max(depth_weight, 0.0), 1.0)
    return jsonify(run_flood(city_key, stage_m, seed, eps_m, min_samples, depth_weight))


if __name__ == "__main__":
    import os
    # 5000 is hijacked by macOS AirPlay Receiver on recent macOS; default to 5001.
    # No reloader: it forks the process, which does not mix well with the large
    # NumPy road graphs held in memory.
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5001)),
            threaded=True, use_reloader=False)
