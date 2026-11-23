#!/usr/bin/env python
"""
build_story_data.py
===================
Turn S.A.V.I.O.R pipeline outputs into the web assets the story page reads
(story/data/). Re-runnable; nothing in the core pipeline is modified - the
pipeline modules are imported and their outputs exported.

Run from the repo root with the Clustering venv (numpy, pandas, scipy, rasterio,
torch, Pillow):

    Clustering/.venv/bin/python story/build_story_data.py
        [--offline]        skip every network step (STAC imagery, Sen1Floods11 chips);
                           previously downloaded files in story/.cache are reused
        [--skip-unitbug]   skip the Sen1Floods11 chip predictions

Every number the page shows comes from data/metrics.json, and every entry there
carries its source (repo path, line, command). Values that could not be produced
are written with status "TODO" and value null - the page renders a TODO badge.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone

import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
STORY = os.path.join(ROOT, "story")
DATA = os.path.join(STORY, "data")
CACHE = os.path.join(STORY, ".cache")
SOURCES = os.path.join(STORY, "audit", "sources")
CLU = os.path.join(ROOT, "Clustering")
FLOOD = os.path.join(ROOT, "flood-management")
CMD = "Clustering/.venv/bin/python story/build_story_data.py"
MAX_PX = 2048
UA = {"User-Agent": "story-page-build/1.0"}
EVENT_DATE = "2024-07-30"
DANGER_CM = 200.0                      # "entered > 2 m water" threshold for the routing beat
DEPTH_STOPS = [(10, "#1d4e89"), (50, "#2a7fb8"), (100, "#3fb1d6"), (200, "#8fdcea"), (300, "#e6fbff")]

sys.path.insert(0, CLU)
sys.path.insert(1, FLOOD)

PRODUCED: list[tuple[str, int]] = []
WARN: list[str] = []


def rel(p):
    return os.path.relpath(p, ROOT)


def log(msg):
    print(msg, flush=True)


def warn(msg):
    WARN.append(msg)
    print(f"  [warn] {msg}", flush=True)


# --------------------------------------------------------------------------- #
# metrics registry                                                            #
# --------------------------------------------------------------------------- #
METRICS: dict[str, dict] = {}


def find_line(path, needle):
    """1-based line of the first occurrence of `needle` in a repo file (None if absent)."""
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return None
    with open(full, encoding="utf-8", errors="replace") as f:
        for i, line in enumerate(f, 1):
            if needle in line:
                return i
    return None


def metric(mid, value, label, path=None, needle=None, *, display=None, unit=None,
           command=None, status="sourced", note=None, url=None):
    src = {"path": path, "line": find_line(path, needle) if (path and needle) else None,
           "command": command}
    if url:
        src["url"] = url
    if path and needle and src["line"] is None:
        warn(f"metric {mid}: '{needle}' not found in {path}")
    if value is None:
        status = "TODO"
    METRICS[mid] = {"value": value,
                    "display": display if display is not None else (None if value is None else str(value)),
                    "label": label, "unit": unit, "status": status, "source": src, "note": note}


def todo(mid, label, note):
    metric(mid, None, label, status="TODO", note=note)


# --------------------------------------------------------------------------- #
# small IO helpers                                                            #
# --------------------------------------------------------------------------- #
def write_json(name, obj, indent=None):
    p = os.path.join(DATA, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        json.dump(obj, f, indent=indent, separators=None if indent else (",", ":"))
    PRODUCED.append((rel(p), os.path.getsize(p)))
    if name.endswith(".geojson") and os.path.getsize(p) > 2_000_000:
        warn(f"{name} is {os.path.getsize(p) / 1e6:.1f} MB (> 2 MB)")
    return p


def write_png(name, rgba, bounds=None):
    """rgba: HxWx4 (or HxWx3) uint8. bounds (W, S, E, N) -> <name>.bounds.json for Leaflet."""
    p = os.path.join(DATA, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    img = Image.fromarray(rgba)
    if max(img.size) > MAX_PX:
        k = MAX_PX / max(img.size)
        img = img.resize((round(img.size[0] * k), round(img.size[1] * k)), Image.NEAREST)
    if p.endswith(".jpg"):                      # opaque imagery: JPEG keeps the page light
        img.convert("L" if rgba.ndim == 2 or img.mode in ("L", "LA") else "RGB").save(p, quality=82, optimize=True)
    else:
        img.save(p, optimize=True)
    PRODUCED.append((rel(p), os.path.getsize(p)))
    if bounds is not None:
        w, s, e, n = bounds
        write_json(name.rsplit(".", 1)[0] + ".bounds.json",
                   {"bounds": [[s, w], [n, e]], "crs": "EPSG:4326", "size_px": list(img.size)})
    return p


def fc(features):
    return {"type": "FeatureCollection", "features": features}


def r5(x):
    return round(float(x), 5)


def http_json(url, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    hdr = dict(UA, **({"Content-Type": "application/json"} if data else {}))
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=hdr), timeout=timeout) as r:
        return json.load(r)


def download(url, dest, timeout=120):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return dest
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r, \
            open(dest + ".tmp", "wb") as f:
        shutil.copyfileobj(r, f)
    os.replace(dest + ".tmp", dest)
    return dest


def colormap(values, stops):
    """Piecewise-linear colour ramp. stops: [(value, '#rrggbb'), ...] ascending."""
    xs = np.array([s[0] for s in stops], float)
    cols = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for _, c in stops], float)
    v = np.clip(values, xs[0], xs[-1])
    return np.stack([np.interp(v, xs, cols[:, k]) for k in range(3)], -1).astype(np.uint8)


def pct(a, b):
    return round(100.0 * a / b, 1) if b else None


# --------------------------------------------------------------------------- #
# 0. copy cited source files out of the untracked zips                         #
# --------------------------------------------------------------------------- #
ZIP_SOURCES = {
    os.path.join(ROOT, "..", "report_materials_v2.zip"): {
        "report_materials/02_flood_satellite_model/global_test_set_evaluation.csv": "global_test_set_evaluation.csv",
        "report_materials/02_flood_satellite_model/normalisation_fix_evaluation.csv": "normalisation_fix_evaluation.csv",
        "report_materials/05_integration_routing/assam_flood_zones.csv": "assam_flood_zones.csv",
        "report_materials/05_integration_routing/flood_scenes_summary.csv": "flood_scenes_summary.csv",
        "report_materials/05_integration_routing/landslide_scenes_summary.csv": "landslide_scenes_summary.csv",
        "report_materials/03_landslide_model/l4s_threshold_sweep.csv": "l4s_threshold_sweep.csv",
    },
    os.path.join(ROOT, "Claude outputs", "flood_journal_latex.zip"): {
        "flood_journal_latex/main.tex": "flood_journal_main.tex",
        "flood_journal_latex/analysis/ablation_routing.json": "flood_ablation_routing.json",
        "flood_journal_latex/analysis/ablate_routing.py": "flood_ablate_routing.py",
        "flood_journal_latex/analysis/sens_zoning.json": "flood_sens_zoning.json",
    },
    os.path.join(ROOT, "Claude outputs", "landslide_journal_latex.zip"): {
        "landslide_journal_latex/main.tex": "landslide_journal_main.tex",
        "landslide_journal_latex/analysis/ls_ablation.json": "landslide_ls_ablation.json",
        "landslide_journal_latex/analysis/ls_ablate.py": "landslide_ls_ablate.py",
        "landslide_journal_latex/analysis/ls_runs.json": "landslide_ls_runs.json",
    },
}


def copy_sources(offline):
    log("[0] cited source files -> story/audit/sources/")
    os.makedirs(SOURCES, exist_ok=True)
    for zpath, members in ZIP_SOURCES.items():
        if not os.path.exists(zpath):
            have = all(os.path.exists(os.path.join(SOURCES, d)) for d in members.values())
            (log if have else warn)(f"  {os.path.basename(zpath)} not found"
                                    + (" (keeping committed copies)" if have else ""))
            continue
        with zipfile.ZipFile(zpath) as z:
            for m, dest in members.items():
                with z.open(m) as src, open(os.path.join(SOURCES, dest), "wb") as out:
                    shutil.copyfileobj(src, out)
    if not offline:
        try:
            download("https://storage.googleapis.com/sen1floods11/v1.1/Sen1Floods11_Metadata.geojson",
                     os.path.join(SOURCES, "Sen1Floods11_Metadata.geojson"))
        except Exception as exc:                                    # noqa: BLE001
            warn(f"Sen1Floods11 metadata download failed: {exc!r}")
    with open(os.path.join(SOURCES, "kerala_sdma_memorandum_p18.txt"), "w") as f:
        f.write("Source: Kerala State Disaster Management Authority, Memorandum (17-08-2024), page 18\n"
                "URL: https://sdma.kerala.gov.in/wp-content/uploads/2024/12/Memorandum_17082024.pdf\n"
                "Retrieved: 2026-11-23 (text extracted with pypdf)\n\n"
                "2.1. Human Fatalities\n"
                "A total of 231 bodies have been found and 128 are reported to be missing as on 15-8-2024.\n")
    log(f"  {len(os.listdir(SOURCES))} files in {rel(SOURCES)}")


# --------------------------------------------------------------------------- #
# road network / route helpers                                                #
# --------------------------------------------------------------------------- #
def road_lines(g, bbox, pad=0.01):
    """Road graph -> polylines (chains of degree-2 nodes merged), clipped to bbox (+pad deg)."""
    indptr, idx = g.indptr, g.indices
    deg = np.diff(indptr)
    lat, lon = g.coords[:, 0].astype(float), g.coords[:, 1].astype(float)
    w, s, e, n = bbox
    inside = (lon > w - pad) & (lon < e + pad) & (lat > s - pad) & (lat < n + pad)
    seen = set()
    lines = []

    def nb(u):
        return [int(v) for v in idx[indptr[u]:indptr[u + 1]]]

    def walk(u, v):
        line = [u]
        prev, cur = u, v
        seen.add((min(u, v), max(u, v)))
        while True:
            line.append(cur)
            if deg[cur] != 2:
                break
            a, b = nb(cur)
            nxt = b if a == prev else a
            key = (min(cur, nxt), max(cur, nxt))
            if key in seen:
                break
            seen.add(key)
            prev, cur = cur, nxt
        return line

    for start_deg2 in (False, True):                 # chains first, then pure cycles
        for u in range(g.n_nodes):
            if (deg[u] == 2) != start_deg2:
                continue
            for v in nb(u):
                if (min(u, v), max(u, v)) not in seen:
                    lines.append(walk(u, v))
    return [{"type": "Feature", "properties": {},
             "geometry": {"type": "LineString", "coordinates": [[r5(lon[i]), r5(lat[i])] for i in ln]}}
            for ln in lines if inside[ln].any()]


def edge_features(g, mask):
    """Undirected edges where mask (per CSR entry) is True -> LineString features."""
    src = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr))
    dst = g.indices
    lat, lon = g.coords[:, 0], g.coords[:, 1]
    return [{"type": "Feature", "properties": {},
             "geometry": {"type": "LineString",
                          "coordinates": [[r5(lon[src[i]]), r5(lat[src[i]])], [r5(lon[dst[i]]), r5(lat[dst[i]])]]}}
            for i in np.nonzero(mask & (src < dst))[0]]


def route_feature(f, kind, extra=None):
    p = {k: v for k, v in f["properties"].items() if k != "color"}
    p["kind"] = kind
    p.update(extra or {})
    return {"type": "Feature", "properties": p,
            "geometry": {"type": "LineString",
                         "coordinates": [[r5(x), r5(y)] for x, y in f["geometry"]["coordinates"]]}}


def flagged_runs(coords, flags):
    """Consecutive flagged segments of a polyline -> list of coordinate runs."""
    runs, cur = [], []
    for i, fl in enumerate(flags):
        if fl:
            cur = cur or [coords[i]]
            cur.append(coords[i + 1])
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [[[r5(x), r5(y)] for x, y in run] for run in runs]


ZONE_KEYS = ("zone", "hazard", "tier", "severity_score", "name", "n_marks", "area_km2", "mean_depth",
             "max_depth", "p90_depth", "mean_impact", "max_impact", "n_slides", "slide_ha", "roads_cut",
             "centroid_lon", "centroid_lat")


def zone_features(result):
    info = {int(r["zone"]): r.get("route") for r in result["summary"]}
    feats = []
    for zf in result["zones"]["features"]:
        p = zf["properties"]
        keep = {k: p[k] for k in ZONE_KEYS if p.get(k) is not None}
        ri = info.get(int(p["zone"]))
        if ri is not None:
            keep.update(reachable=ri["reachable"], route_km=ri["distance_km"], safe_name=ri["safe_name"],
                        cut_off=not ri["reachable"])
        feats.append({"type": "Feature", "properties": keep,
                      "geometry": {"type": "Polygon", "coordinates": [[[r5(x), r5(y)] for x, y in ring]
                                                                      for ring in zf["geometry"]["coordinates"]]}})
    return feats


def safe_point_features(safe_points, role="safe"):
    return [{"type": "Feature", "properties": {"name": nm, "role": role},
             "geometry": {"type": "Point", "coordinates": [r5(lo), r5(la)]}} for nm, la, lo in safe_points]


def blind_hazard(orig):
    def blind(k, places=()):
        h = orig(k, places)
        if h is None:
            return None
        h = dict(h)
        for f in ("blocked", "risky", "node_in_debris"):
            h[f] = np.zeros_like(h[f])
        return h
    return blind


def debris_flags(coords, tree, mx, buffer_m):
    """Per segment of a lon/lat polyline: passes within buffer_m of debris (sampled every 10 m)."""
    c = np.asarray(coords, float)
    xy = np.column_stack([c[:, 0] * mx, c[:, 1] * 111_320.0])
    out = []
    for a, b in zip(xy[:-1], xy[1:]):
        m = max(2, int(np.hypot(*(b - a)) / 10) + 1)
        out.append(bool((tree.query(a + (b - a) * np.linspace(0, 1, m)[:, None])[0] < buffer_m).any()))
    return out


# --------------------------------------------------------------------------- #
# Planetary Computer STAC (display imagery)                                   #
# --------------------------------------------------------------------------- #
PC_SEARCH = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
PC_SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign?href="


def pc_search(body):
    return http_json(PC_SEARCH, body)["features"]


def pc_sign(href):
    return http_json(PC_SIGN + urllib.parse.quote(href, safe=""))["href"]


def read_4326(href, bbox, width, height, resampling, cache_name):
    """One band of a remote COG warped to EPSG:4326 on the bbox grid; cached in story/.cache."""
    cp = os.path.join(CACHE, cache_name + ".npy")
    if os.path.exists(cp):
        return np.load(cp)
    if href is None:
        raise RuntimeError("not cached and no URL (offline?)")
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT
    tr = from_bounds(*bbox, width, height)
    with rasterio.Env(GDAL_HTTP_MAX_RETRY="3", GDAL_HTTP_RETRY_DELAY="2",
                      GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rasterio.open(pc_sign(href)) as src:
            nod = src.nodata
            with WarpedVRT(src, crs="EPSG:4326", transform=tr, width=width, height=height,
                           resampling=getattr(Resampling, resampling)) as vrt:
                arr = vrt.read(1, masked=True)
    out = arr.astype(np.float32).filled(np.nan)
    if nod is not None and not np.isnan(nod):
        out[out == nod] = np.nan
    os.makedirs(CACHE, exist_ok=True)
    np.save(cp, out)
    return out


def grid_shape(bbox, max_px):
    """(rows, cols) with roughly square ground pixels and the long side = max_px."""
    w, s, e, n = bbox
    wx = (e - w) * math.cos(math.radians((s + n) / 2))
    hy = n - s
    return (max(1, round(max_px * hy / wx)), max_px) if wx >= hy else (max_px, max(1, round(max_px * wx / hy)))


# --------------------------------------------------------------------------- #
# 1. Assam                                                                    #
# --------------------------------------------------------------------------- #
def assam(offline):
    import app
    import roads
    import routing
    log("[1] Assam: Sen1Floods11 India-event mosaic (zones/routes) + July 2024 display imagery")
    key = "sar_assam_model"
    meta = json.load(gzip.open(os.path.join(CLU, "scenes", f"{key}.json.gz"), "rt"))["meta"]
    bbox = tuple(meta["bbox"])
    w, s, e, n = bbox
    water = app.scene_marks(key)

    app.run_flood(key, None, 42, 400.0, 8, 0.65)                     # warm the graph cache
    t0 = time.perf_counter()
    aware = app.run_flood(key, None, 42, 400.0, 8, 0.65)
    t_aware = time.perf_counter() - t0
    wade, block = routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM
    try:                                    # naive = same graph, zones and safe points, plain length
        routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = 0.0, 1e12
        naive = app.run_flood(key, None, 42, 400.0, 8, 0.65)
    finally:
        routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = wade, block

    def depth_along(coords):                # as the flood journal's ablate_routing.py
        c = np.array([[la, lo] for lo, la in coords])
        lat0 = c[:, 0].mean()
        mx = np.radians(1) * np.cos(np.radians(lat0)) * 6371000.0
        my = np.radians(1) * 6371000.0
        dep = routing._node_depth(c, water.lon.to_numpy(float), water.lat.to_numpy(float),
                                  water.depth_cm.to_numpy(float), mx, my)
        seg = np.hypot(np.diff(c[:, 1]) * mx, np.diff(c[:, 0]) * my)
        return dep, seg, np.maximum(dep[:-1], dep[1:])

    stats, feats, danger = {}, [], []
    for kind, res in (("savior", aware), ("naive", naive)):
        st = {}
        for f in res["routes"]["features"]:
            co = f["geometry"]["coordinates"]
            dep, seg, dseg = depth_along(co)
            z = int(f["properties"]["zone"])
            st[z] = dict(km=float(seg.sum() / 1000), max_cm=float(dep.max()),
                         wet100_km=float(seg[dseg > 100].sum() / 1000))
            feats.append(route_feature(f, kind, {"max_cm_on_route": round(float(dep.max())),
                                                 "km_over_1m": round(st[z]["wet100_km"], 2),
                                                 "route_km": round(st[z]["km"], 2)}))
            for run in flagged_runs(co, dseg > DANGER_CM):
                danger.append({"type": "Feature", "properties": {"zone": z, "kind": kind},
                               "geometry": {"type": "LineString", "coordinates": run}})
        stats[kind] = st
    write_json("assam/routes.geojson", fc(feats))
    write_json("assam/routes_danger.geojson", fc(danger))

    zfeats = zone_features(aware)
    for zf in zfeats:
        z = zf["properties"]["zone"]
        if z in stats["naive"]:
            zf["properties"]["naive_max_cm"] = round(stats["naive"][z]["max_cm"])
        if z in stats["savior"]:
            zf["properties"]["savior_max_cm"] = round(stats["savior"][z]["max_cm"])
    write_json("assam/zones.geojson", fc(zfeats))
    used = {r["route"]["safe_name"] for r in aware["summary"] if r.get("route") and r["route"]["reachable"]}
    sp = safe_point_features(meta["safe_points"])
    for f in sp:
        f["properties"]["used"] = f["properties"]["name"] in used
    write_json("assam/safe_points.geojson", fc(sp))
    write_json("assam/roads.geojson", fc(road_lines(roads.get_graph(key), bbox)))

    # flood extent overlay: the model's mosaic result as the app draws it
    os.makedirs(os.path.join(DATA, "assam"), exist_ok=True)
    dst = os.path.join(DATA, "assam", "flood_extent.png")
    shutil.copy(os.path.join(CLU, "scenes", f"{key}.png"), dst)
    PRODUCED.append((rel(dst), os.path.getsize(dst)))
    write_json("assam/flood_extent.bounds.json", {"bounds": [[s, w], [n, e]], "crs": "EPSG:4326",
                                                  "source": f"Clustering/scenes/{key}.png + meta.bbox"})

    # depth layer: DEM-estimated depth of every flood mark on its ~150 m cell
    stride = float(meta.get("stride_m", 152))
    dy = stride / 111_320.0
    dx = stride / (111_320.0 * math.cos(math.radians((s + n) / 2)))
    H, W = int(math.ceil((n - s) / dy)), int(math.ceil((e - w) / dx))
    grid = np.full((H, W), np.nan, np.float32)
    rr = np.clip(((n - water.lat.to_numpy()) / dy).astype(int), 0, H - 1)
    cc = np.clip(((water.lon.to_numpy() - w) / dx).astype(int), 0, W - 1)
    grid[rr, cc] = water.depth_cm.to_numpy(float)
    rgba = np.zeros((H, W, 4), np.uint8)
    ok = np.isfinite(grid)
    rgba[ok, :3] = colormap(grid[ok], DEPTH_STOPS)
    rgba[ok, 3] = 230
    k = max(1, 1600 // max(H, W))
    write_png("assam/depth.png", np.kron(rgba, np.ones((k, k, 1), np.uint8)), bbox)
    write_json("assam/depth_legend.json", {"stops_cm": DEPTH_STOPS, "cell_m": stride, "n_marks": int(len(water))})

    # static panels of the July 2024 full-scene result (not georeferenced)
    im = Image.open(os.path.join(FLOOD, "figures", "assam_2024_resnet34_response.png")).convert("RGB")
    if max(im.size) > MAX_PX:
        kk = MAX_PX / max(im.size)
        im = im.resize((round(im.size[0] * kk), round(im.size[1] * kk)), Image.LANCZOS)
    p = os.path.join(DATA, "assam", "assam2024_panels.jpg")
    im.save(p, quality=86, optimize=True)
    PRODUCED.append((rel(p), os.path.getsize(p)))

    # display imagery: Sentinel-1 RTC VV, 19 May vs 6 Jul 2024 (same S1A products as the model run)
    sar = {}
    hh, ww = grid_shape(bbox, 1800)
    for tag, day in (("pre", "2024-05-19"), ("post", "2024-07-06")):
        try:
            items = [] if offline else pc_search({"collections": ["sentinel-1-rtc"], "bbox": list(bbox),
                                                  "datetime": f"{day}T00:00:00Z/{day}T23:59:59Z", "limit": 5})
            href = items[0]["assets"]["vv"]["href"] if items else None
            vv = read_4326(href, bbox, ww, hh, "average", f"s1rtc_{day.replace('-', '')}_vv")
            db = 10 * np.log10(np.maximum(vv, 1e-5))
            v = np.clip((db + 25.0) / 22.0, 0, 1)                          # -25..-3 dB grey stretch
            cover = float(np.isfinite(vv).mean())
            grey8 = (np.nan_to_num(v) * 255).astype(np.uint8)
            if cover >= 0.999:                                             # opaque -> greyscale JPEG
                write_png(f"assam/sar_{tag}.jpg", grey8, bbox)
            else:
                write_png(f"assam/sar_{tag}.png", np.dstack([grey8] * 3 + [np.where(np.isfinite(vv), 255, 0)
                                                                         .astype(np.uint8)]), bbox)
            sar[tag] = {"item": items[0]["id"] if items else "(cached)", "date": day, "aoi_coverage": round(cover, 3)}
            if cover < 0.98:
                warn(f"S1 RTC {day}: only {cover:.0%} of the AOI covered")
        except Exception as exc:                                           # noqa: BLE001
            warn(f"S1 RTC {day} failed: {exc!r}")
    if sar or not os.path.exists(os.path.join(DATA, "assam", "sar_items.json")):
        write_json("assam/sar_items.json", sar, indent=1)

    common = sorted(set(stats["savior"]) & set(stats["naive"]))
    tiers = {t: sum(1 for z in aware["summary"] if z["tier"] == t) for t in ("Critical", "High", "Moderate", "Low")}
    cut = [z for z in aware["summary"] if z.get("route") and not z["route"]["reachable"]]
    return dict(meta=meta, aware=aware, stats=stats, common=common, tiers=tiers, cut=cut, t_aware=t_aware, sar=sar,
                sp_gt2=sum(v["max_cm"] > DANGER_CM for v in stats["naive"].values()),
                da_gt2=sum(v["max_cm"] > DANGER_CM for v in stats["savior"].values()),
                n_naive=len(stats["naive"]), n_aware=len(stats["savior"]))


# --------------------------------------------------------------------------- #
# 2. unit-detection bug on Sen1Floods11 India test chips                       #
# --------------------------------------------------------------------------- #
S1F = "https://storage.googleapis.com/sen1floods11/v1.1"


def unit_bug(offline):
    log("[2] unit-detection bug: old vs fixed normalisation, Sen1Floods11 India test chips")
    import rasterio
    import torch
    import predict_cnn
    import sen1floods11 as s1f

    def old_norm(band):        # origin/test/accuracy:flood-management/sen1floods11.py:185-198
        band = np.nan_to_num(band, nan=s1f.DB_MIN)
        band_db = 10.0 * np.log10(np.maximum(band, 1e-6)) if np.any(band > 1.0) else band
        return np.clip((band_db - s1f.DB_MIN) / (s1f.DB_MAX - s1f.DB_MIN), 0, 1).astype(np.float32)

    split = os.path.join(CACHE, "s1f11", "flood_test_data.csv")
    if not offline:
        download(f"{S1F}/splits/flood_handlabeled/flood_test_data.csv", split)
    if not os.path.exists(split):
        warn("Sen1Floods11 test split not available")
        return None
    with open(split) as f:
        pairs = [(a.strip(), b.strip()) for a, b in csv.reader(f) if a.strip().startswith("India_")]
    chips = []
    for s1, lb in pairs:
        ps, pl = os.path.join(CACHE, "s1f11", s1), os.path.join(CACHE, "s1f11", lb)
        try:
            if not offline:
                download(f"{S1F}/data/flood_events/HandLabeled/S1Hand/{s1}", ps)
                download(f"{S1F}/data/flood_events/HandLabeled/LabelHand/{lb}", pl)
        except Exception as exc:                                           # noqa: BLE001
            warn(f"chip {s1}: {exc!r}")
        if os.path.exists(ps) and os.path.exists(pl):
            chips.append((s1.replace("_S1Hand.tif", ""), ps, pl))
    if not chips:
        return None
    device = torch.device("cpu")
    model, arch, in_ch, _ = predict_cnn.load_model(os.path.join(FLOOD, "best_model.pth"), device)
    fixed_norm = predict_cnn.normalize_s1_band
    tot = {"old": np.zeros(3), "fixed": np.zeros(3)}                       # tp, fp, fn
    per = []
    for cid, ps, pl in chips:
        with rasterio.open(ps) as src:
            vv, vh = src.read(1).astype(np.float32), src.read(2).astype(np.float32)
        with rasterio.open(pl) as src:
            lab = src.read(1)
        valid = (lab != -1) & np.isfinite(vv) & np.isfinite(vh)
        row = {"chip": cid, "max_vv_db": float(np.nanmax(vv)),
               "water_frac": float((lab == 1)[valid].mean()) if valid.any() else 0.0}
        for mode, fn in (("old", old_norm), ("fixed", fixed_norm)):
            predict_cnn.normalize_s1_band = fn
            try:
                prob = predict_cnn.predict_sar_array(model, vv, vh, device, in_ch,
                                                     valid=np.isfinite(vv) & np.isfinite(vh))
            finally:
                predict_cnn.normalize_s1_band = fixed_norm
            pred = prob >= 0.5
            tp = float((pred & (lab == 1) & valid).sum())
            fp = float((pred & (lab == 0) & valid).sum())
            fn_ = float((~pred & (lab == 1) & valid).sum())
            tot[mode] += [tp, fp, fn_]
            row[f"iou_{mode}"] = tp / max(tp + fp + fn_, 1)
            row[f"_pred_{mode}"] = pred
            row[f"_norm_{mode}"] = fn(vv)
        row["_valid"], row["_lab"] = valid, lab
        per.append(row)
    pooled = {m: float(v[0] / max(v.sum(), 1)) for m, v in tot.items()}
    cands = [r for r in per if r["water_frac"] > 0.05] or per
    best = max(cands, key=lambda r: r["iou_fixed"] - r["iou_old"])

    def grey(a):
        g8 = (np.clip(a, 0, 1) * 255).astype(np.uint8)
        return np.stack([g8, g8, g8], -1)

    def overlay(base, mask, valid):
        img = grey(base).astype(float) * 0.5
        img[mask & valid] = [64, 170, 255]
        img[~valid] = [45, 45, 45]
        return img.astype(np.uint8)

    write_png("unitbug/input_old.png", grey(best["_norm_old"]))
    write_png("unitbug/input_fixed.png", grey(best["_norm_fixed"]))
    write_png("unitbug/pred_old.png", overlay(best["_norm_fixed"], best["_pred_old"], best["_valid"]))
    write_png("unitbug/pred_fixed.png", overlay(best["_norm_fixed"], best["_pred_fixed"], best["_valid"]))
    write_png("unitbug/label.png", overlay(best["_norm_fixed"], best["_lab"] == 1, best["_valid"]))
    table = [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items() if not k.startswith("_")}
             for r in per]
    write_json("unitbug/chips.json", {"chips": table, "pooled_iou": pooled, "shown": best["chip"],
                                      "model": "flood-management/best_model.pth", "arch": arch,
                                      "in_channels": int(in_ch), "threshold": 0.5}, indent=1)
    return dict(pooled=pooled, best=best, n=len(per))


# --------------------------------------------------------------------------- #
# 3. Wayanad                                                                  #
# --------------------------------------------------------------------------- #
def wayanad(offline):
    import app
    import landslides as L
    import rasterio.transform
    import roads
    import sar_scenes
    from scipy.spatial import cKDTree
    log("[3] Wayanad landslide")
    key = "ls_wayanad_in_2024"
    meta = json.load(gzip.open(os.path.join(CLU, "scenes", f"{key}.json.gz"), "rt"))["meta"]
    bbox = tuple(meta["bbox"])
    places = [tuple(p) for p in meta["places"]]
    orig = L.hazard_for

    aware = app.run_flood(key, None, 42, 400.0, 8, 0.65)
    try:
        app.hazard_for = L.hazard_for = blind_hazard(orig)
        naive = app.run_flood(key, None, 42, 400.0, 8, 0.65)
    finally:
        app.hazard_for = L.hazard_for = orig
    haz = orig(key, places)
    debris = haz["debris_ll"]
    mx = 111_320.0 * math.cos(math.radians(float(debris[:, 1].mean())))
    tree = cKDTree(np.column_stack([debris[:, 0] * mx, debris[:, 1] * 111_320.0]))

    feats, danger, cross = [], [], {}
    for kind, res in (("savior", aware), ("naive", naive)):
        n_cross = 0
        for f in res["routes"]["features"]:
            co = f["geometry"]["coordinates"]
            flags = debris_flags(co, tree, mx, L.BLOCK_BUFFER_M)
            n_cross += any(flags)
            feats.append(route_feature(f, kind, {"crosses_debris": any(flags)}))
            for run in flagged_runs(co, flags):
                danger.append({"type": "Feature", "properties": {"zone": f["properties"]["zone"], "kind": kind},
                               "geometry": {"type": "LineString", "coordinates": run}})
        cross[kind] = (n_cross, len(res["routes"]["features"]))
    write_json("wayanad/routes.geojson", fc(feats))
    write_json("wayanad/routes_danger.geojson", fc(danger))
    write_json("wayanad/zones.geojson", fc(zone_features(aware)))

    slides = [{"type": "Feature",
               "properties": {"variant": f["properties"]["variant"], "area_km2": round(f["properties"]["area_km2"], 4),
                              "road_cut": f["properties"]["road_cut"]},
               "geometry": {"type": "Polygon", "coordinates": [[[r5(x), r5(y)] for x, y in ring]
                                                               for ring in f["geometry"]["coordinates"]]}}
              for f in aware["landslides"]["features"]]
    write_json("wayanad/slides.geojson", fc(slides))

    roads.FETCH_BBOX[key] = (bbox[1], bbox[0], bbox[3], bbox[2])
    g = roads.get_graph(key)
    write_json("wayanad/roads.geojson", fc(road_lines(g, bbox)))
    write_json("wayanad/blocked_roads.geojson", fc(edge_features(g, haz["blocked"])))
    write_json("wayanad/places.geojson", fc([{"type": "Feature", "properties": {"name": nm},
                                              "geometry": {"type": "Point", "coordinates": [r5(lo), r5(la)]}}
                                             for nm, la, lo in places]))

    # runout guard: trace, excluded junctions, safe point with / without it (mirrors landslides.ingest)
    lat_c = (bbox[1] + bbox[3]) / 2
    mxs = L._M_PER_DEG * math.cos(math.radians(lat_c))
    dxs, dys = L.DEBRIS_STEP_M / mxs, L.DEBRIS_STEP_M / L._M_PER_DEG
    shape = (max(1, int((bbox[3] - bbox[1]) / dys)), max(1, int((bbox[2] - bbox[0]) / dxs)))
    tr = rasterio.transform.from_origin(bbox[0], bbox[3], dxs, dys)
    dem = sar_scenes._dem_on_grid(bbox, shape, tr)            # cached tiles in Clustering/cache/dem
    runout = None
    if dem is None:
        warn("Wayanad DEM unavailable: runout guard not exported")
    else:
        h, w = dem.shape
        starts = []                                           # as landslides._not_in_runout
        for p in L.polygons_in(bbox, "relaxed"):
            pts = L._interior(p, L.DEBRIS_STEP_M, "relaxed")
            pts = pts[::max(1, len(pts) // 200)]
            rc = np.column_stack([((pts[:, 1] - tr.f) / tr.e).astype(int), ((pts[:, 0] - tr.c) / tr.a).astype(int)])
            starts.append(rc[(rc[:, 0] >= 0) & (rc[:, 0] < h) & (rc[:, 1] >= 0) & (rc[:, 1] < w)])
        path = L._runout_cells(dem, np.vstack(starts), int(L.RUNOUT_M / L.DEBRIS_STEP_M))
        img = np.zeros((h, w, 4), np.uint8)
        img[path] = (110, 200, 255, 235)
        kk = max(1, 1200 // max(h, w))
        write_png("wayanad/runout.png", np.kron(img, np.ones((kk, kk, 1), np.uint8)), bbox)
        allowed = L._not_in_runout(g, dem, tr, bbox)
        excl = np.nonzero(~allowed)[0]
        write_json("wayanad/runout_nodes.geojson", fc([
            {"type": "Feature", "properties": {},
             "geometry": {"type": "Point", "coordinates": [r5(g.coords[i, 1]), r5(g.coords[i, 0])]}} for i in excl]))
        marks = haz["marks"]
        demand = marks.loc[marks.exposed if marks.exposed.any() else marks.index, ["lon", "lat"]].to_numpy()
        kw = dict(buffer_m=L.SAFE_CLEAR_M, terrain="flat", max_slope=L.SAFE_MAX_SLOPE)
        old = sar_scenes._safe_points(g, debris, demand, dem, tr, places, bbox, allowed=None, **kw)
        new = sar_scenes._safe_points(g, debris, demand, dem, tr, places, bbox, allowed=allowed, **kw)
        write_json("wayanad/safe_points.geojson",
                   fc(safe_point_features(old, "without_guard") + safe_point_features(new, "with_guard")))
        runout = dict(n_excl=int(len(excl)), n_nodes=int(g.n_nodes), old=old, new=new)
        if [list(x) for x in new] != [list(x) for x in meta["safe_points"]]:
            warn("recomputed guarded safe point differs from the stored scene")

    landsat = {}
    try:
        landsat = landsat_pair(bbox, offline)
    except Exception as exc:                                             # noqa: BLE001
        warn(f"Landsat imagery failed: {exc!r}")
    if landsat or not os.path.exists(os.path.join(DATA, "wayanad", "landsat_items.json")):
        write_json("wayanad/landsat_items.json", landsat, indent=1)
    return dict(meta=meta, haz=haz, aware=aware, cross=cross, runout=runout, landsat=landsat,
                n_zones=len(aware["zones"]["features"]))


def landsat_pair(bbox, offline):
    """Clearest (inside the AOI) dry-season Landsat 8/9 scenes before and after the event."""
    windows = {"pre": "2024-01-01/2024-04-30", "post": "2025-01-01/2025-04-30"}
    hh, ww = grid_shape(bbox, 300)                          # ~30 m: native Landsat resolution
    out, bands = {}, {}
    for tag, dt in windows.items():
        cache_meta = os.path.join(CACHE, f"landsat_{tag}.json")
        if offline:
            if not os.path.exists(cache_meta):
                warn(f"offline: Landsat {tag} not cached")
                return {}
            chosen = json.load(open(cache_meta))
        else:
            items = pc_search({"collections": ["landsat-c2-l2"], "bbox": list(bbox), "datetime": dt, "limit": 50,
                               "query": {"eo:cloud_cover": {"lt": 30}, "platform": {"in": ["landsat-8", "landsat-9"]}},
                               "sortby": [{"field": "eo:cloud_cover", "direction": "asc"}]})
            chosen = None
            for it in items[:8]:
                qa = read_4326(it["assets"]["qa_pixel"]["href"], bbox, ww, hh, "nearest", f"ls_{it['id']}_qa")
                qa = np.nan_to_num(qa, nan=1).astype(np.uint16)
                bad = (qa & 0b11110) > 0                     # dilated cloud, cirrus, cloud, shadow
                frac = float(bad.mean() + (qa == 1).mean())  # + fill
                if frac < 0.02:
                    chosen = {"id": it["id"], "date": it["properties"]["datetime"][:10],
                              "scene_cloud_pct": it["properties"]["eo:cloud_cover"], "aoi_cloud": round(frac, 4),
                              "hrefs": {b: it["assets"][b]["href"] for b in ("red", "green", "blue", "nir08")}}
                    break
            if chosen is None:
                warn(f"no clear Landsat {tag} scene in {dt}")
                return {}
            os.makedirs(CACHE, exist_ok=True)
            json.dump(chosen, open(cache_meta, "w"))
        bands[tag] = {b: read_4326(hr, bbox, ww, hh, "bilinear", f"ls_{chosen['id']}_{b}") * 0.0000275 - 0.2
                      for b, hr in chosen["hrefs"].items()}
        out[tag] = {k: v for k, v in chosen.items() if k != "hrefs"}
    rgb = {t: np.stack([bands[t][b] for b in ("red", "green", "blue")], -1) for t in bands}
    lo, hi = np.nanpercentile(np.concatenate([v.ravel() for v in rgb.values()]), [2, 98])   # shared stretch
    for t, v in rgb.items():
        x = np.clip((v - lo) / (hi - lo), 0, 1) ** (1 / 1.4)
        write_png(f"wayanad/landsat_{t}.png", (np.nan_to_num(x) * 255).astype(np.uint8), bbox)
    ndvi = {t: (bands[t]["nir08"] - bands[t]["red"]) / np.maximum(bands[t]["nir08"] + bands[t]["red"], 1e-6)
            for t in bands}
    loss = ndvi["pre"] - ndvi["post"]
    img = np.zeros((*loss.shape, 4), np.uint8)
    m = np.nan_to_num(loss) > 0.2
    img[m, :3] = colormap(loss[m], [(0.2, "#f2b27a"), (0.4, "#e07b39"), (0.6, "#b5521b")])
    img[m, 3] = np.clip(140 + (loss[m] - 0.2) * 300, 140, 240).astype(np.uint8)
    write_png("wayanad/ndvi_loss.png", img, bbox)
    px_km2 = ((bbox[2] - bbox[0]) / ww * 111.32 * math.cos(math.radians((bbox[1] + bbox[3]) / 2))) * \
             ((bbox[3] - bbox[1]) / hh * 111.32)
    out["ndvi_loss_threshold"] = 0.2
    out["ndvi_loss_km2"] = round(float(m.sum()) * px_km2, 2)
    return out


def context_coast(offline):
    """Offline map backdrop: Natural Earth 1:50m coastline (public domain), clipped to the region."""
    src = os.path.join(CACHE, "ne_50m_coastline.geojson")
    if not offline:
        try:
            download("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_coastline.geojson", src)
        except Exception as exc:                                         # noqa: BLE001
            warn(f"Natural Earth coastline download failed: {exc!r}")
    if not os.path.exists(src):
        if not os.path.exists(os.path.join(DATA, "context", "coast.geojson")):
            warn("no coastline backdrop (offline and not cached)")
        return
    w, s, e, n = 60.0, 0.0, 102.0, 38.0
    feats = []
    for f in json.load(open(src))["features"]:
        g = f["geometry"]
        for line in ([g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]):
            run = []
            for x, y in line:
                if w <= x <= e and s <= y <= n:
                    run.append([round(x, 3), round(y, 3)])
                elif run:
                    if len(run) > 1:
                        feats.append(run)
                    run = []
            if len(run) > 1:
                feats.append(run)
    write_json("context/coast.geojson", fc([{"type": "Feature", "properties": {},
                                             "geometry": {"type": "LineString", "coordinates": r}} for r in feats]))


# --------------------------------------------------------------------------- #
# 4. 28-scene landslide ablation                                              #
# --------------------------------------------------------------------------- #
def ls28():
    log("[4] 28 landslide scenes: debris-aware vs debris-blind routing")
    import app
    import landslides as L
    import sar_scenes
    from scipy.spatial import cKDTree
    orig = L.hazard_for
    rows = []
    for k in sorted(x for x in sar_scenes.scene_keys() if x.startswith("ls_")):
        row = {"scene": k}
        tree = mx = None
        for mode in ("aware", "blind"):
            app.hazard_for = L.hazard_for = (orig if mode == "aware" else blind_hazard(orig))
            try:
                r = app.run_flood(k, 0.0, 42, 400.0, 8, 0.65)
            finally:
                app.hazard_for = L.hazard_for = orig
            if tree is None:            # the first run registers the scene's bbox (scene_config)
                h = orig(k)
                deb = h["debris_ll"] if h is not None else np.zeros((0, 2))
                if len(deb):
                    mx = 111_320.0 * math.cos(math.radians(float(deb[:, 1].mean())))
                    tree = cKDTree(np.column_stack([deb[:, 0] * mx, deb[:, 1] * 111_320.0]))
            n_cross = sum(any(debris_flags(f["geometry"]["coordinates"], tree, mx, 25.0))
                          for f in r["routes"]["features"]) if tree is not None else 0
            row[mode] = {"routes": len(r["routes"]["features"]), "cut": r["stats"]["n_cutoff"], "cross": n_cross}
        rows.append(row)
    tot = {m: {f: sum(r[m][f] for r in rows) for f in ("routes", "cut", "cross")} for m in ("aware", "blind")}
    write_json("landslide_28_scenes.json", {"scenes": rows, "totals": tot}, indent=1)
    ref_p = os.path.join(SOURCES, "landslide_ls_ablation.json")
    if os.path.exists(ref_p):
        ref = json.load(open(ref_p))
        ref_tot = {m: {f: sum(v[m][f] for v in ref.values()) for f in ("routes", "cut", "cross")}
                   for m in ("aware", "blind")}
        if ref_tot != tot:
            warn(f"28-scene totals differ from the journal: {tot} vs {ref_tot}")
    return dict(tot=tot, n=len(rows))


# --------------------------------------------------------------------------- #
# 5. metrics.json                                                             #
# --------------------------------------------------------------------------- #
def build_metrics(A, U, W, T):
    import landslides as L
    import routing
    FJ = "story/audit/sources/flood_journal_main.tex"
    LJ = "story/audit/sources/landslide_journal_main.tex"
    PR = "flood-management/Project_Report.md"
    CR = "Clustering/README.md"
    NF = "story/audit/sources/normalisation_fix_evaluation.csv"
    GT = "story/audit/sources/global_test_set_evaluation.csv"
    MD = "story/audit/sources/Sen1Floods11_Metadata.geojson"
    V = dict(command=CMD, status="verified")

    # project / hero
    metric("team.authors", ["Shriyans Nayak", "Priyam Sarkar", "Riya Kumari", "Renganayaki Murugesh", "Chethana V"],
           "Authors", FJ, "Shriyans~Nayak",
           display="Shriyans Nayak · Priyam Sarkar · Riya Kumari · Renganayaki Murugesh · Chethana V")
    metric("team.dept", "Department of Machine Learning, B.M.S. College of Engineering, Bengaluru",
           "Department and college", FJ, "Department of Machine Learning, B.M.S. College of Engineering, Bengaluru")
    todo("team.guide", "Project guide", "Guide's name not provided ('<FILL IN>' in the Phase 1 decisions)")

    # July 2024 full scene
    metric("a24.post_date", "2024-07-06", "Post-flood Sentinel-1 acquisition", FJ, "post-flood acquisition from 6",
           display="6 July 2024")
    metric("a24.pre_date", "2024-05-19", "Dry-season Sentinel-1 acquisition", FJ, "dry-season acquisition from 19",
           display="19 May 2024")
    metric("a24.flood_km2", 8546.6, "Active flood mapped (model estimate)", PR, "8,546.56", display="8,546.6",
           unit="km²", note="Not validated against an independent reference map")
    metric("a24.perm_km2", 1385.3, "Permanent water (19 May baseline)", PR, "1,385.32", display="1,385.3", unit="km²")
    metric("a24.inference_s", 84, "Full-scene inference (one RTX A5000 GPU, 4-fold TTA)", PR, "84 seconds", unit="s")
    metric("a24.area_km2", 40000, "Scene footprint", PR, "covering over", display="40,000", unit="km²")
    todo("a24.context", "People affected in Assam, early July 2024 (official source)",
         "ASDMA bulletins (asdma.gov.in) fail TLS certificate verification; ReliefWeb returns HTTP 403 to "
         "automated clients and its API needs a registered appname; the MHA situation reports found are "
         "dated 23 July 2024 or later. Not filled.")
    for tag in ("pre", "post"):
        it = A["sar"].get(tag)
        if it:
            metric(f"a24.sar_{tag}", it["item"], f"Sentinel-1 RTC display imagery ({tag})",
                   "story/data/assam/sar_items.json", None, display=it["date"], **V,
                   url="https://planetarycomputer.microsoft.com/dataset/sentinel-1-rtc",
                   note="Planetary Computer sentinel-1-rtc (terrain-corrected); display only, not the model input")
        else:
            todo(f"a24.sar_{tag}", f"Sentinel-1 display imagery ({tag})", "Planetary Computer download failed")

    # mosaic (zones + routes)
    ev = None
    if os.path.exists(os.path.join(ROOT, MD)):
        for f in json.load(open(os.path.join(ROOT, MD)))["features"]:
            if f["properties"].get("ISO_CC") == "IND":
                ev = f["properties"]["s1_date"].replace("/", "-")
    metric("mos.event_date", ev, "Sen1Floods11 India event (Sentinel-1 date)", MD, "India",
           display=datetime.strptime(ev, "%Y-%m-%d").strftime("%-d %B %Y") if ev else None,
           url="https://storage.googleapis.com/sen1floods11/v1.1/Sen1Floods11_Metadata.geojson",
           note="Sen1Floods11 metadata, s1_date of the feature with ISO_CC = IND")
    metric("mos.n_chips", 68, "Sen1Floods11 India-event chips in the mosaic", CR, "68 Sen1Floods11")
    aw = A["aware"]["stats"]
    metric("mos.flood_km2", A["meta"]["flood_km2"], "Flood in the 30 km window", **V, unit="km²")
    metric("mos.n_marks", aw["n_candidates"], "Flood marks (~150 m cells)", **V, display=f"{aw['n_candidates']:,}")
    metric("mos.n_exposed", aw["n_wet"], "Marks within 500 m of a road", **V)
    metric("mos.n_zones", aw["n_zones"], "Priority zones", **V)
    metric("mos.n_noise", aw["n_noise"], "Marks labelled noise", **V)
    for t, v in A["tiers"].items():
        metric(f"mos.tier_{t.lower()}", v, f"{t} zones", **V)
    metric("mos.n_routed", A["n_aware"], "Zones with a depth-aware route", **V)
    metric("mos.n_cutoff", len(A["cut"]), "Zones flagged cut off", **V)
    if A["cut"]:
        c = A["cut"][0]
        metric("mos.cutoff_name", c["name"], "Cut-off zone", **V)
        metric("mos.cutoff_mean_cm", c["mean_depth"], "Cut-off zone mean depth", **V,
               display=f"{c['mean_depth'] / 100:.1f}", unit="m")
    metric("mos.iou_all68", 0.523, "IoU, all 68 Assam chips (fixed normalisation)", NF, "all 68 chips", display="0.52")
    metric("mos.iou_test14", 0.706, "IoU, 14 unseen Assam test chips (fixed)", NF, "test (14 chips", display="0.71")

    # routing beat
    metric("route.block_cm", routing.BLOCK_DEPTH_CM, "Road impassable above", "Clustering/routing.py",
           "BLOCK_DEPTH_CM =", display=f"{routing.BLOCK_DEPTH_CM / 100:.1f}", unit="m")
    metric("route.wade", routing.WADE_PENALTY, "Edge cost multiplier per cm of water", "Clustering/routing.py",
           "WADE_PENALTY =")
    metric("route.danger_m", DANGER_CM / 100, "Danger depth counted on routes", "story/build_story_data.py",
           "DANGER_CM =", display="2", unit="m")
    metric("route.sp_zones_gt2m", A["sp_gt2"], "Zones whose shortest path enters > 2 m water", **V,
           note="Reproduces the flood journal's routing table (story/audit/assam_routing_repro.log)")
    metric("route.n_zones_compared", A["n_naive"], "Zones routed by shortest path", **V)
    metric("route.da_zones_gt2m", A["da_gt2"], "Depth-aware routes entering > 2 m water", **V,
           note="The cut-off zone has no depth-aware route")
    st, common = A["stats"], A["common"]
    S = lambda kind, f: sum(st[kind][z][f] for z in common)          # noqa: E731
    w_sp, w_da, k_sp, k_da = S("naive", "wet100_km"), S("savior", "wet100_km"), S("naive", "km"), S("savior", "km")
    d_w, d_k = round(100 * (w_da - w_sp) / w_sp), round(100 * (k_da - k_sp) / k_sp)
    metric("route.n_common", len(common), "Zones routed by both methods", **V)
    metric("route.wet100_sp_km", round(w_sp, 2), "Distance through > 1 m water, shortest paths", **V, unit="km")
    metric("route.wet100_da_km", round(w_da, 2), "Distance through > 1 m water, S.A.V.I.O.R", **V, unit="km")
    metric("route.wet100_change_pct", d_w, "Change in > 1 m water distance", **V, unit="%",
           display=(f"−{abs(d_w)}" if d_w < 0 else f"+{d_w}"))
    metric("route.len_change_pct", d_k, "Change in total route length", **V, unit="%", display=f"+{d_k}")
    sp_max = max(v["max_cm"] for v in st["naive"].values())
    da_max = max(v["max_cm"] for v in st["savior"].values())
    metric("route.sp_max_cm", round(sp_max), "Deepest water on a shortest path", **V, display=f"{sp_max / 100:.1f}", unit="m")
    metric("route.da_max_cm", round(da_max), "Deepest water on a S.A.V.I.O.R route", **V, display=f"{da_max / 100:.2f}", unit="m")
    metric("speed.zoning_routing_s", 0.28, "Zoning + routing, Assam scene (CPU)", FJ, "took 0.28", unit="s")
    metric("speed.local_s", round(A["t_aware"], 3), "Zoning + routing, re-run on the presentation laptop", **V,
           unit="s", display=f"{A['t_aware']:.2f}")

    # flood model
    metric("model.test_iou_old", 44.13, "Sen1Floods11 test IoU, as trained (90 chips, pooled)", GT, "ALL,90,old",
           display="44.1", unit="%")
    metric("model.test_iou_fixed", 57.56, "Same weights, unit bug fixed", GT, "ALL,90,fixed", display="57.6", unit="%")
    metric("model.recall_old", 53.67, "Test recall, as trained", GT, "ALL,90,old", display="53.7", unit="%")
    metric("model.recall_fixed", 82.76, "Test recall, unit bug fixed", GT, "ALL,90,fixed", display="82.8", unit="%")
    metric("model.n_test", 90, "Sen1Floods11 test chips", GT, "ALL,90,old")
    metric("model.bug_chips", "67 of 68", "Assam chips whose dB bands were log-transformed twice",
           "flood-management/README.md", "67 of the 68")
    metric("model.pool", 753, "Training pool (chips)", FJ, "252 + 15 + 486 = 753")
    metric("model.perm_train", 486, "Permanent-water training chips", FJ, "252 + 15 + 486 = 753")
    metric("model.perm_total", 814, "Permanent-water chips in Sen1Floods11 (all splits)",
           "flood-management/sen1floods11.py", "814 permanent water chips")
    metric("model.optimiser", "AdamW", "Optimiser", "flood-management/train_cnn.py", "torch.optim.AdamW",
           note="Code default. An earlier project report says Adam 5e-4 (flood-management/Project_Report.md); "
                "the training run log that would settle it was not kept.")
    metric("model.lr", "3e-4", "Learning rate (code default)", "flood-management/train_cnn.py", "default=3e-4",
           display="3×10⁻⁴")
    hist = json.load(open(os.path.join(FLOOD, "training_history.json")))
    metric("model.best_val_iou", round(100 * max(hist["val_iou"]), 2), "Best validation IoU",
           "flood-management/training_history.json", None, unit="%", display=f"{100 * max(hist['val_iou']):.1f}",
           command="python -c \"import json;print(max(json.load(open('flood-management/training_history.json'))['val_iou']))\"")
    if U:
        b = U["best"]
        metric("unitbug.chip", b["chip"], "Sen1Floods11 chip shown", "story/data/unitbug/chips.json", None, **V)
        metric("unitbug.chip_iou_old", round(b["iou_old"], 2), "Chip IoU, buggy normalisation", **V, display=f"{b['iou_old']:.2f}")
        metric("unitbug.chip_iou_fixed", round(b["iou_fixed"], 2), "Chip IoU, fixed normalisation", **V,
               display=f"{b['iou_fixed']:.2f}")
        metric("unitbug.n_chips", U["n"], "India test chips re-run", **V)
        metric("unitbug.test14_old", round(U["pooled"]["old"], 3), "Pooled IoU, India test chips, buggy (re-run here)",
               **V, display=f"{U['pooled']['old']:.2f}")
        metric("unitbug.test14_fixed", round(U["pooled"]["fixed"], 3), "Pooled IoU, India test chips, fixed (re-run here)",
               **V, display=f"{U['pooled']['fixed']:.2f}")
    else:
        for k in ("chip", "chip_iou_old", "chip_iou_fixed", "n_chips", "test14_old", "test14_fixed"):
            todo(f"unitbug.{k}", f"Unit-bug beat ({k})", "Sen1Floods11 chips could not be downloaded or run")

    # landslide
    hz, cr, ro = W["haz"], W["cross"], W["runout"]
    metric("ls.wayanad_date", EVENT_DATE, "Wayanad debris flow", "landslide-management-landsat-col-2/landslide_events.csv",
           "wayanad_in_2024", display="30 July 2024")
    metric("ls.wayanad_dead", 231, "Bodies found, Wayanad (as on 15 Aug 2024)",
           "story/audit/sources/kerala_sdma_memorandum_p18.txt", "231 bodies",
           url="https://sdma.kerala.gov.in/wp-content/uploads/2024/12/Memorandum_17082024.pdf",
           note="Kerala State Disaster Management Authority memorandum, p. 18")
    metric("ls.wayanad_missing", 128, "Reported missing, Wayanad (as on 15 Aug 2024)",
           "story/audit/sources/kerala_sdma_memorandum_p18.txt", "128 are reported",
           url="https://sdma.kerala.gov.in/wp-content/uploads/2024/12/Memorandum_17082024.pdf")
    metric("ls.n_strict", hz["n_polygons"], "Slides mapped (strict)", **V)
    metric("ls.n_relaxed", hz["n_polygons_relaxed"], "Slides mapped (relaxed)", **V)
    metric("ls.slide_km2", hz["slide_km2"], "Area of strict slides", **V, unit="km²")
    metric("ls.roads_cut", hz["n_roads_cut"], "Slides cutting a road", **V)
    metric("ls.blocked_edges", hz["n_blocked_edges"], "Road segments blocked", **V)
    metric("ls.n_zones", W["n_zones"], "Landslide zones", **V)
    metric("ls.wayanad_blind_cross", f"{cr['naive'][0]} of {cr['naive'][1]}", "Wayanad debris-blind routes through debris", **V)
    metric("ls.wayanad_aware_cross", f"{cr['savior'][0]} of {cr['savior'][1]}", "Wayanad S.A.V.I.O.R routes through debris", **V)
    metric("ls.block_buffer_m", L.BLOCK_BUFFER_M, "Road blocked within", "Clustering/landslides.py", "BLOCK_BUFFER_M =",
           unit="m", display=f"{L.BLOCK_BUFFER_M:.0f}")
    metric("ls.risk_m", L.RISK_M, "Road penalised within", "Clustering/landslides.py", "RISK_M =", unit="m",
           display=f"{L.RISK_M:.0f}")
    metric("ls.risk_factor", routing.RISK_FACTOR, "Cost multiplier under an unstable slope", "Clustering/routing.py",
           "RISK_FACTOR =", display=f"{routing.RISK_FACTOR:.0f}×")
    metric("ls.runout_km", L.RUNOUT_M / 1000, "Runout trace length", "Clustering/landslides.py", "RUNOUT_M =",
           unit="km", display=f"{L.RUNOUT_M / 1000:.0f}")
    metric("ls.runout_buffer_m", L.RUNOUT_BUFFER_M, "Safe points kept off a runout path by", "Clustering/landslides.py",
           "RUNOUT_BUFFER_M =", unit="m", display=f"{L.RUNOUT_BUFFER_M:.0f}")
    metric("ls.safe_clear_m", L.SAFE_CLEAR_M, "Safe points kept this far from debris", "Clustering/landslides.py",
           "SAFE_CLEAR_M =", unit="m", display=f"{L.SAFE_CLEAR_M:.0f}")
    if ro:
        nm = lambda s: s.split(", ", 1)[1].split(" (")[0]                    # noqa: E731
        metric("ls.runout_nodes", ro["n_excl"], "Road junctions on a runout path", **V)
        metric("ls.graph_nodes", ro["n_nodes"], "Road junctions in the Wayanad network", **V, display=f"{ro['n_nodes']:,}")
        metric("ls.safe_old", nm(ro["old"][0][0]), "Safe point without the runout guard", **V)
        metric("ls.safe_new", nm(ro["new"][0][0]), "Safe point with the runout guard", **V)
    else:
        for k in ("runout_nodes", "graph_nodes", "safe_old", "safe_new"):
            todo(f"ls.{k}", k, "DEM unavailable")
    tt = T["tot"]
    metric("ls28.n_scenes", T["n"], "Landslide event scenes", **V)
    metric("ls28.blind_cross", tt["blind"]["cross"], "Debris-blind routes through debris", **V)
    metric("ls28.blind_routes", tt["blind"]["routes"], "Debris-blind routes", **V)
    metric("ls28.blind_pct", pct(tt["blind"]["cross"], tt["blind"]["routes"]), "Debris-blind routes through debris", **V, unit="%")
    metric("ls28.aware_cross", tt["aware"]["cross"], "S.A.V.I.O.R routes through debris", **V)
    metric("ls28.aware_routes", tt["aware"]["routes"], "S.A.V.I.O.R routes", **V)
    metric("ls28.aware_cut", tt["aware"]["cut"], "Zones cut off by S.A.V.I.O.R", **V)
    metric("ls28.len_change_pct", 3.3, "Route-length cost of avoiding debris", LJ, "grows by only 3.3", display="+3.3", unit="%")
    LSD = "landslide-management-landsat-col-2"
    metric("ls.l4s_f1", 0.751, "Landslide4Sense validation F1 (human labels)", f"{LSD}/checkpoints/l4s_val_metrics.json",
           None, display="0.75", note="Random patch split; possible spatial leakage (REPORT.md)",
           command=f"python -c \"import json;print(json.load(open('{LSD}/checkpoints/l4s_val_metrics.json'))['f1'])\"")
    metric("ls.event_val_f1", 0.44, "Event model validation F1 vs pseudo-labels (epoch 36)", f"{LSD}/checkpoints/history.json",
           None, display="0.44",
           command=f"python -c \"import json;h=json.load(open('{LSD}/checkpoints/history.json'));print(max(r['val']['f1'] for r in h))\"")
    metric("ls.event_train_f1", 0.827, "Event model training F1 (epoch 50)", f"{LSD}/checkpoints/history.json", None,
           display="0.83",
           command=f"python -c \"import json;h=json.load(open('{LSD}/checkpoints/history.json'));print(h[-1]['train']['f1'])\"")
    metric("ls.landsat_res_m", 30, "Landsat pixel size", "Clustering/landslides.py", "DEBRIS_STEP_M = 30.0", unit="m")
    metric("ls.dem_res_m", 30, "DEM used for flood depth (approx.)", CR, "~30 m DEM", display="~30", unit="m")
    li = W["landsat"]
    for tag in ("pre", "post"):
        if tag in li:
            metric(f"ls.landsat_{tag}", li[tag]["id"], f"Landsat display imagery ({tag})",
                   "story/data/wayanad/landsat_items.json", None, **V,
                   display=datetime.strptime(li[tag]["date"], "%Y-%m-%d").strftime("%-d %b %Y"),
                   url="https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2",
                   note=f"Cloud/shadow inside the AOI: {li[tag]['aoi_cloud']:.1%}")
        else:
            todo(f"ls.landsat_{tag}", f"Landsat display imagery ({tag})", "Planetary Computer download failed")
    if "ndvi_loss_km2" in li:
        metric("ls.ndvi_loss_km2", li["ndvi_loss_km2"], "Area with NDVI drop > 0.2 (display imagery)", **V, unit="km²")
    else:
        todo("ls.ndvi_loss_km2", "NDVI-loss area", "Landsat imagery unavailable")

    metric("a24.month", "July 2024", "Month of the full-scene Assam result", FJ, "post-flood acquisition from 6")
    metric("model.bug_threshold", "1", "Old unit test: 'any pixel > 1' treated a band as linear power",
           "story/build_story_data.py", "np.any(band > 1.0)",
           note="Replica of origin/test/accuracy:flood-management/sen1floods11.py:191")
    metric("route.wet_m", 1, "Depth threshold for the 'deep water' distance", FJ, "deeper than 1~m by 47", unit="m")
    metric("ls.ndvi_threshold", 0.2, "NDVI drop shown as vegetation loss", "story/build_story_data.py", "np.nan_to_num(loss) > 0.2")
    metric("ls.toll_date", "2024-08-15", "Date of the Kerala SDMA toll", "story/audit/sources/kerala_sdma_memorandum_p18.txt",
           "as on 15-8-2024", display="15 August 2024")
    metric("ls.composite_days", 180, "Pre/post Landsat median-composite window", LJ, "180-day pre- and post-event",
           unit="days")
    metric("ls.n_events", 39, "Landslide events processed", LJ, "For 39 landslide events worldwide")

    # credits and licences (checked against the primary page; TODO where not confirmed)
    metric("credit.sentinel1", "Free, full and open access (EU law); attribution: 'Contains modified Copernicus Sentinel data 2024'",
           "Copernicus Sentinel-1 (ESA)", url="https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice",
           note="Legal notice on the use of Copernicus Sentinel data, retrieved 2026-11-23")
    metric("credit.s1rtc", "CC BY 4.0", "Sentinel-1 RTC on Microsoft Planetary Computer (display imagery)",
           url="https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-1-rtc",
           note="STAC collection 'license' field")
    metric("credit.landsat", "Public domain (USGS data policy)", "Landsat 8/9 Collection 2 Level-2 (USGS)",
           url="https://www.usgs.gov/core-science-systems/hdds/data-policy",
           note="Planetary Computer landsat-c2-l2 collection licence link; cite doi:10.5066/P9OGBGM6")
    todo("credit.sen1floods11", "Sen1Floods11 (Cloud to Street) licence",
         "No licence stated in github.com/cloudtostreet/Sen1Floods11 (README or repo metadata). "
         "Cite: Bonafilia et al., CVPR Workshops 2020.")
    todo("credit.l4s", "Landslide4Sense (IARAI) dataset licence",
         "Zenodo record 10463239 is open access, but its licence could not be confirmed (zenodo.org failed TLS "
         "verification from this network). The benchmark code repository is MIT. Cite: Ghorbanzadeh et al., IEEE TGRS 2022.")
    metric("credit.osm", "ODbL (Open Data Commons Open Database License)", "Road network: © OpenStreetMap contributors",
           url="https://www.openstreetmap.org/copyright")
    metric("credit.terrain", "Attribution required: SRTM, GMTED2010 and 3DEP courtesy of the U.S. Geological Survey; ETOPO1: NOAA",
           "DEM: AWS Terrain Tiles (flood depth, runout trace)",
           url="https://github.com/tilezen/joerd/blob/master/docs/attribution.md")
    metric("credit.srtm_gee", "Courtesy of NASA and USGS, accessed through Google Earth Engine", "SRTM slope band (landslide model)",
           LJ, "SRTM elevation data are from NASA and USGS")
    metric("credit.naturalearth", "Public domain", "Coastline backdrop: Natural Earth 1:50m",
           url="https://github.com/nvkelso/natural-earth-vector/blob/master/LICENSE.md")
    metric("credit.leaflet", "BSD-2-Clause", "Leaflet 1.9.4 (vendored)", url="https://github.com/Leaflet/Leaflet/blob/main/LICENSE")
    metric("credit.kerala", "Kerala State Disaster Management Authority, Memorandum 17-08-2024", "Wayanad toll",
           url="https://sdma.kerala.gov.in/wp-content/uploads/2024/12/Memorandum_17082024.pdf")

    # side-by-side chart
    metric("chart.flood_naive_pct", pct(A["sp_gt2"], A["n_naive"]), "Flood (Assam): shortest paths entering > 2 m water", **V, unit="%")
    metric("chart.flood_savior_pct", pct(A["da_gt2"], A["n_aware"]), "Flood (Assam): S.A.V.I.O.R routes entering > 2 m water", **V, unit="%")
    metric("chart.ls_naive_pct", pct(tt["blind"]["cross"], tt["blind"]["routes"]), "Landslide (28 scenes): debris-blind routes through debris", **V, unit="%")
    metric("chart.ls_savior_pct", pct(tt["aware"]["cross"], tt["aware"]["routes"]), "Landslide (28 scenes): S.A.V.I.O.R routes through debris", **V, unit="%")

    try:
        head = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:                                                     # noqa: BLE001
        head = None
    out = {"generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "command": CMD,
           "git_head": head, "metrics": METRICS}
    write_json("metrics.json", out, indent=1)
    js = os.path.join(DATA, "metrics.js")            # same data, loadable from file:// too
    with open(js, "w") as f:
        f.write("window.STORY_METRICS = " + json.dumps(out) + ";\n")
    PRODUCED.append((rel(js), os.path.getsize(js)))


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Export S.A.V.I.O.R pipeline outputs for the story page")
    ap.add_argument("--offline", action="store_true", help="no network; reuse story/.cache")
    ap.add_argument("--skip-unitbug", action="store_true", help="skip the Sen1Floods11 chip predictions")
    a = ap.parse_args()
    os.makedirs(DATA, exist_ok=True)
    os.chdir(CLU)
    t0 = time.time()
    copy_sources(a.offline)
    A = assam(a.offline)
    U = None
    if not a.skip_unitbug:
        try:
            U = unit_bug(a.offline)
        except Exception as exc:                                         # noqa: BLE001
            warn(f"unit-bug beat failed: {exc!r}")
    W = wayanad(a.offline)
    context_coast(a.offline)
    T = ls28()
    build_metrics(A, U, W, T)

    log("\n=== summary ===")
    for p, nbytes in PRODUCED:
        log(f"  {nbytes / 1024:8.1f} KB  {p}")
    todo_ids = [k for k, v in METRICS.items() if v["status"] == "TODO"]
    log(f"\n{len(PRODUCED)} files, {sum(nb for _, nb in PRODUCED) / 1e6:.1f} MB; {len(METRICS)} metrics, "
        f"{len(todo_ids)} TODO: {', '.join(todo_ids) or '-'}")
    log(f"Assam: shortest paths enter > 2 m water in {A['sp_gt2']} of {A['n_naive']} zones; "
        f"S.A.V.I.O.R routes in {A['da_gt2']} of {A['n_aware']}; {len(A['cut'])} zone cut off")
    tt = T["tot"]
    log(f"{T['n']} landslide scenes: debris-blind {tt['blind']['cross']}/{tt['blind']['routes']} cross debris, "
        f"S.A.V.I.O.R {tt['aware']['cross']}/{tt['aware']['routes']}")
    if U:
        log(f"Unit bug, {U['n']} India test chips, pooled IoU {U['pooled']['old']:.3f} -> {U['pooled']['fixed']:.3f}; "
            f"shown: {U['best']['chip']}")
    if W["runout"]:
        log(f"Wayanad safe point: {W['runout']['old'][0][0]} -> {W['runout']['new'][0][0]}")
    for w in WARN:
        log(f"WARNING: {w}")
    log(f"done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
