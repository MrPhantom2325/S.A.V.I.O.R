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
VEHICLE_KMH = 30.0                     # nominal constant speed for the vehicle animation (illustration only)
WHATIF_CM = (150, 200, 250, 300)       # exploratory block depths; 250 cm is the published setting
TERRAIN_AOI = (75.95, 11.30, 76.32, 11.65)   # Wayanad raster-dem tiles (same box as the web basemap extract)
TERRAIN_Z = (8, 12)
BRANCH = "origin/landslide-management"
LSD = "landslide-management-landsat-col-2"
BRANCH_DIR = "branch_landslide-management"   # under story/audit/sources: committed files copied with `git show`
BRANCH_FILES = {
    f"{LSD}/REPORT.md": "REPORT.md",
    f"{LSD}/results/landsentry/runs.csv": "landsentry_runs.csv",
    f"{LSD}/results/landsentry/cross_event.json": "landsentry_cross_event.json",
    f"{LSD}/results/uttarakhand/auc_across_draws.csv": "uttarakhand_auc_across_draws.csv",
}
CHECKPOINT_FILES = {                   # untracked training outputs the page cites -> story/audit/sources
    f"{LSD}/checkpoints/l4s_val_metrics.json": "landslide_l4s_val_metrics.json",
    f"{LSD}/checkpoints/history.json": "landslide_event_history.json",
}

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
           command=None, status="sourced", note=None, url=None, exploratory=False):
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
    if exploratory:                    # new output, not a published result: the page labels it
        METRICS[mid]["exploratory"] = True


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
    elif p.endswith(".webp"):                   # display rasters: smaller and faster to decode than PNG
        img.save(p, "WEBP", quality=88, method=6)
    else:
        img.save(p, optimize=True)
    PRODUCED.append((rel(p), os.path.getsize(p)))
    if bounds is not None:
        w, s, e, n = bounds
        write_json(name.rsplit(".", 1)[0] + ".bounds.json",
                   {"bounds": [[s, w], [n, e]], "crs": "EPSG:4326", "size_px": list(img.size)})
    return p


def feather(valid, px):
    """Alpha 0..1 that ramps up over `px` pixels inside every edge of `valid` (soft chip edges)."""
    from scipy.ndimage import distance_transform_edt
    if not valid.any():
        return valid.astype(np.float32)
    return np.clip(distance_transform_edt(valid) / float(px), 0, 1).astype(np.float32)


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
    with open(os.path.join(SOURCES, "assam_july2024_pti.txt"), "w") as f:
        f.write("Source: PTI report, Telangana Today, 'Published Date - 6 July 2024, 12:01 PM'\n"
                "URL: https://telanganatoday.com/assam-flood-situation-remains-critical-24-5-lakh-reel-under-deluge-in-30-districts\n"
                "Retrieved: 2026-11-24\n\n"
                "\"over 24.5 lakh people reeling under the deluge in 30 districts\" (lede, attributed to \"an official bulletin\")\n"
                "\"according to the bulletin of the Assam State Disaster Management Authority (ASDMA)\"\n\n"
                "Primary source not retrievable: the ASDMA Daily Flood Report 06.07.2024\n"
                "(https://www.asdma.gov.in/pdf/flood_report/2024/Daily_Flood_Report_06.07.2024.pdf) fails TLS\n"
                "(expired / self-signed certificate) and ReliefWeb returns HTTP 403 to automated clients.\n")
    with open(os.path.join(SOURCES, "puthumala_2019_onmanorama.txt"), "w") as f:
        f.write("Source: Onmanorama, 'Published: August 08, 2026 02:01 PM IST'\n"
                "URL: https://www.onmanorama.com/news/kerala/2026/08/08/seven-years-after-puthumala-landslide-rehabilitation-colony-residents-protest.html\n"
                "Retrieved: 2026-11-24\n\n"
                "\"The Puthumala landslide occurred on August 8, 2019, destroying homes and sweeping away several people "
                "in one of Wayanad's worst natural disasters.\"\n"
                "\"the devastating landslide that claimed 17 lives in 2019\"\n"
                "\"A Ramkumar, a former member of the Puthumala ward of Meppadi panchayat\"\n")

    # committed files of the landslide-management branch: read with `git show`, never merged
    bdir = os.path.join(SOURCES, BRANCH_DIR)
    os.makedirs(bdir, exist_ok=True)
    try:
        sha = subprocess.check_output(["git", "-C", ROOT, "rev-parse", BRANCH], text=True,
                                      stderr=subprocess.DEVNULL).strip()
        for src, dst in BRANCH_FILES.items():
            blob = subprocess.check_output(["git", "-C", ROOT, "show", f"{BRANCH}:{src}"])
            with open(os.path.join(bdir, dst), "wb") as f:
                f.write(blob)
        with open(os.path.join(bdir, "PROVENANCE.txt"), "w") as f:
            f.write(f"Copied read-only with `git show {BRANCH}:<path>` at commit {sha}.\n"
                    "The branch is not merged. See story/AUDIT_landslide_region.md.\n\n")
            for src, dst in BRANCH_FILES.items():
                f.write(f"{dst}  <-  {src}\n")
    except (subprocess.CalledProcessError, FileNotFoundError):
        have = all(os.path.exists(os.path.join(bdir, d)) for d in BRANCH_FILES.values())
        (log if have else warn)(f"  {BRANCH} not available" + (" (keeping committed copies)" if have else ""))
    for src, dst in CHECKPOINT_FILES.items():           # untracked in git: keep a cited copy
        p = os.path.join(ROOT, src)
        if os.path.exists(p):
            shutil.copy(p, os.path.join(SOURCES, dst))
        elif not os.path.exists(os.path.join(SOURCES, dst)):
            warn(f"{src} missing and no copy in {rel(SOURCES)}")
    if not offline:                                       # licence evidence
        try:
            download("https://zenodo.org/api/records/10463239", os.path.join(SOURCES, "zenodo_10463239_record.json"))
        except Exception as exc:                                    # noqa: BLE001
            warn(f"Zenodo record download failed: {exc!r}")
        try:
            zp = download(f"{S1F}/catalog.zip", os.path.join(CACHE, "s1f11", "catalog.zip"))
            with zipfile.ZipFile(zp) as z:
                m = next(n for n in z.namelist() if n.endswith("sen1floods11_hand_labeled_label/collection.json"))
                with z.open(m) as src, open(os.path.join(SOURCES, "sen1floods11_hand_labeled_label_collection.json"),
                                            "wb") as out:
                    shutil.copyfileobj(src, out)
        except Exception as exc:                                    # noqa: BLE001
            warn(f"Sen1Floods11 STAC catalogue failed: {exc!r}")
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
    # display only: the ~150 m mark stride and this grid's cell size beat against each other, so now and
    # then a whole row/column of cells receives no mark and draws as a seam. Fill a NaN cell from its two
    # neighbours when both sides (up/down or left/right) hold a mark. No metric reads this image.
    up, dn = np.roll(grid, 1, 0), np.roll(grid, -1, 0)
    lf, rt = np.roll(grid, 1, 1), np.roll(grid, -1, 1)
    up[0], dn[-1], lf[:, 0], rt[:, -1] = np.nan, np.nan, np.nan, np.nan
    hole = np.isnan(grid)
    vert = hole & np.isfinite(up) & np.isfinite(dn)
    horz = hole & ~vert & np.isfinite(lf) & np.isfinite(rt)
    grid[vert] = (up[vert] + dn[vert]) / 2
    grid[horz] = (lf[horz] + rt[horz]) / 2
    rgba = np.zeros((H, W, 4), np.uint8)
    ok = np.isfinite(grid)
    rgba[ok, :3] = colormap(grid[ok], DEPTH_STOPS)
    rgba[ok, 3] = 230
    k = max(1, 1600 // max(H, W))
    write_png("assam/depth.png", np.kron(rgba, np.ones((k, k, 1), np.uint8)), bbox)
    write_json("assam/depth_legend.json", {"stops_cm": DEPTH_STOPS, "cell_m": stride, "n_marks": int(len(water))})

    # display-only water for the route-scale beats: the same depth grid, upsampled bilinearly with a
    # light blur and a soft (feathered) edge, coloured with the same ramp. No metric reads it.
    from scipy.ndimage import distance_transform_edt, gaussian_filter
    okg = np.isfinite(grid)
    near = distance_transform_edt(~okg, return_distances=False, return_indices=True)
    filled = grid[near[0], near[1]]                       # nearest mark under the gaps, masked below
    kd = max(1, 1600 // max(H, W))
    up = np.asarray(Image.fromarray(filled.astype(np.float32)).resize((W * kd, H * kd), Image.BILINEAR))
    mk = np.asarray(Image.fromarray(okg.astype(np.float32)).resize((W * kd, H * kd), Image.BILINEAR))
    up = gaussian_filter(up, sigma=kd * 0.5)
    alpha = np.clip((gaussian_filter(mk, sigma=kd * 1.1) - 0.12) / 0.55, 0, 1)   # ~20 px soft edge, chip edges too
    disp = np.zeros((*up.shape, 4), np.uint8)
    on = alpha > 0.01
    disp[on, :3] = colormap(up[on], DEPTH_STOPS)
    disp[..., 3] = (alpha * 215).astype(np.uint8)
    write_png("assam/depth_display.webp", disp, bbox)

    # the router's view of the roads: depth on every flooded edge, exactly as routing.compute_routes
    # sets it (max of the two end nodes' _node_depth), and which edges are closed (> BLOCK_DEPTH_CM)
    g = roads.get_graph(key)
    gc = g.coords
    lat0g = float(gc[:, 0].mean())
    mxg = np.radians(1.0) * np.cos(np.radians(lat0g)) * 6371000.0
    myg = np.radians(1.0) * 6371000.0
    nd = routing._node_depth(gc, water.lon.to_numpy(float), water.lat.to_numpy(float), water.depth_cm.to_numpy(float),
                             mxg, myg)
    src_n = np.repeat(np.arange(g.n_nodes), np.diff(g.indptr))
    ed = np.maximum(nd[src_n], nd[g.indices])
    inb = ((gc[src_n, 1] > w) & (gc[src_n, 1] < e) & (gc[src_n, 0] > s) & (gc[src_n, 0] < n))
    wet_feats = []
    for i in np.nonzero((ed >= 10) & (src_n < g.indices) & inb)[0]:
        a, b = src_n[i], g.indices[i]
        wet_feats.append({"type": "Feature",
                          "properties": {"depth_cm": round(float(ed[i])), "closed": bool(ed[i] > routing.BLOCK_DEPTH_CM)},
                          "geometry": {"type": "LineString", "coordinates": [[r5(gc[a, 1]), r5(gc[a, 0])],
                                                                             [r5(gc[b, 1]), r5(gc[b, 0])]]}})
    write_json("assam/roads_wet.geojson", fc(wet_feats))

    # static panels of the July 2024 full-scene result (not georeferenced)
    im = Image.open(os.path.join(FLOOD, "figures", "assam_2024_resnet34_response.png")).convert("RGB")
    if max(im.size) > MAX_PX:
        kk = MAX_PX / max(im.size)
        im = im.resize((round(im.size[0] * kk), round(im.size[1] * kk)), Image.LANCZOS)
    p = os.path.join(DATA, "assam", "assam2024_panels.jpg")
    im.save(p, quality=86, optimize=True)
    PRODUCED.append((rel(p), os.path.getsize(p)))
    # the four plot areas on their own (the page shows them on a dark background with its own captions):
    # find the non-white column and row runs of the figure
    g = np.asarray(im.convert("L")) < 235

    def runs(v):
        on = np.concatenate([[False], v > 0.5, [False]])
        d = np.diff(on.astype(int))
        return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))
    cols, rows = runs(g.mean(0)), runs(g.mean(1))
    if len(cols) == 4 and rows:
        r0, r1 = max(rows, key=lambda r: r[1] - r[0])
        for i, (c0, c1) in enumerate(cols):
            pi = os.path.join(DATA, "assam", f"assam2024_panel_{i}.jpg")
            im.crop((int(c0), int(r0), int(c1), int(r1))).save(pi, quality=88, optimize=True)
            PRODUCED.append((rel(pi), os.path.getsize(pi)))
    else:
        warn(f"assam2024 panels: expected 4 plot columns, found {len(cols)}; panel crops not written")

    # display imagery: Sentinel-1 RTC VV, 19 May vs 6 Jul 2024 (same S1A products as the model run)
    sar = {}
    prev_p = os.path.join(DATA, "assam", "sar_items.json")       # offline: keep the item ids of the last online run
    prev = json.load(open(prev_p)) if os.path.exists(prev_p) else {}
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
            sar[tag] = {"item": items[0]["id"] if items else prev.get(tag, {}).get("item", "(cached)"), "date": day,
                        "aoi_coverage": round(cover, 3)}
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
                n_naive=len(stats["naive"]), n_aware=len(stats["savior"]),
                naive=naive, depth_along=depth_along, key=key, bbox=bbox)


def timeline(cum_m):
    """Seconds from the start at VEHICLE_KMH for every cumulative distance (m)."""
    return [round(float(x) / (VEHICLE_KMH / 3.6), 1) for x in cum_m]


def assam_extras(A):
    """Depth along every route, vehicle timings, and the exploratory block-depth runs."""
    import app
    import routing
    log("[1b] Assam: depth profiles, vehicle timings, what-if block depths")
    depth_along = A["depth_along"]
    profiles, vehicles = {}, {}
    for kind, res in (("savior", A["aware"]), ("naive", A["naive"])):
        for f in res["routes"]["features"]:
            z = str(int(f["properties"]["zone"]))
            co = f["geometry"]["coordinates"]
            dep, seg, _ = depth_along(co)                   # router's own _node_depth at every vertex
            cum = np.concatenate([[0.0], np.cumsum(seg)])
            profiles.setdefault(z, {})[kind] = {
                "d_m": [round(float(x), 1) for x in cum], "depth_cm": [round(float(x), 1) for x in dep],
                "km": round(float(cum[-1]) / 1000, 3), "max_cm": round(float(dep.max()), 1)}
            over = np.nonzero(dep > DANGER_CM)[0]
            if kind == "savior" and len(over):
                raise RuntimeError(f"S.A.V.I.O.R route of zone {z} enters > {DANGER_CM:.0f} cm water")
            stop = None
            if kind == "naive" and len(over):               # first vertex deeper than 2 m
                i = int(over[0])
                stop = {"i": i, "d_m": round(float(cum[i]), 1), "t_s": timeline([cum[i]])[0],
                        "depth_cm": round(float(dep[i]), 1), "lonlat": [r5(co[i][0]), r5(co[i][1])]}
            vehicles.setdefault(z, {})[kind] = {"coords": [[r5(x), r5(y)] for x, y in co], "t_s": timeline(cum),
                                                "stop": stop}
    write_json("assam/profiles.json", {"danger_cm": DANGER_CM, "block_cm": routing.BLOCK_DEPTH_CM,
                                       "method": "routing._node_depth (inverse-distance depth of the 4 nearest flood "
                                                 "marks) at every route vertex; distance from the zone along the route",
                                       "zones": profiles})

    # what-if: same scene, zones and safe points; only BLOCK_DEPTH_CM changes
    block = routing.BLOCK_DEPTH_CM
    runs = {}
    for b in WHATIF_CM:
        routing.BLOCK_DEPTH_CM = float(b)
        try:
            res = app.run_flood(A["key"], None, 42, 400.0, 8, 0.65)
        finally:
            routing.BLOCK_DEPTH_CM = block
        feats, danger, per = [], [], {}
        for f in res["routes"]["features"]:
            co = f["geometry"]["coordinates"]
            dep, seg, dseg = depth_along(co)
            z = int(f["properties"]["zone"])
            per[z] = {"km": float(seg.sum() / 1000), "max_cm": float(dep.max()),
                      "wet100_km": float(seg[dseg > 100].sum() / 1000)}
            feats.append(route_feature(f, "savior", {"max_cm_on_route": round(per[z]["max_cm"]),
                                                     "route_km": round(per[z]["km"], 2)}))
            for run in flagged_runs(co, dseg > DANGER_CM):
                danger.append({"type": "Feature", "properties": {"zone": z},
                               "geometry": {"type": "LineString", "coordinates": run}})
        cut = sorted(int(r["zone"]) for r in res["summary"] if r.get("route") and not r["route"]["reachable"])
        runs[str(b)] = {"block_cm": b, "published": b == round(block), "routes": fc(feats), "danger": fc(danger),
                        "cut_zones": cut, "n_routed": len(per), "n_cut": len(cut),
                        "n_gt2": sum(v["max_cm"] > DANGER_CM for v in per.values()),
                        "total_km": round(sum(v["km"] for v in per.values()), 2),
                        "wet100_km": round(sum(v["wet100_km"] for v in per.values()), 2),
                        "zones": {str(z): {k: round(v, 2) for k, v in d.items()} for z, d in per.items()}}
    pub = runs[str(round(block))]
    ref_routes = [f["geometry"]["coordinates"] for f in A["aware"]["routes"]["features"]]
    got_routes = [f["geometry"]["coordinates"] for f in pub["routes"]["features"]]
    ref_km = round(sum(v["km"] for v in A["stats"]["savior"].values()), 2)
    checks = {"n_gt2": (pub["n_gt2"], A["da_gt2"]), "n_cut": (pub["n_cut"], len(A["cut"])),
              "n_routed": (pub["n_routed"], A["n_aware"]), "total_km": (pub["total_km"], ref_km),
              "routes": (len(got_routes), len(ref_routes))}
    bad = {k: v for k, v in checks.items() if v[0] != v[1]}
    if bad or [[r5(x), r5(y)] for r in got_routes for x, y in r] != [[r5(x), r5(y)] for r in ref_routes for x, y in r]:
        raise RuntimeError(f"what-if {block:.0f} cm run does not reproduce the published routing: {bad}")
    log(f"  what-if {block:.0f} cm run reproduces the published routes exactly")
    write_json("assam/whatif.json", {"danger_cm": DANGER_CM, "published_cm": block, "runs": runs})
    return dict(vehicles=vehicles, profiles=profiles, whatif=runs)


def mosaic_chips(A, offline):
    """Footprints of the 68 Sen1Floods11 India chips and a 2016 VV backdrop from their S1 bands."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.warp import reproject
    log("[1c] Sen1Floods11 India chips: footprints + 2016 VV backdrop")
    d = os.path.join(CACHE, "s1f11")
    chips = []
    for split in ("train", "valid", "test"):
        p = os.path.join(d, f"flood_{split}_data.csv")
        if not offline:
            try:
                download(f"{S1F}/splits/flood_handlabeled/flood_{split}_data.csv", p)
            except Exception as exc:                                   # noqa: BLE001
                warn(f"split {split}: {exc!r}")
        if os.path.exists(p):
            with open(p) as f:
                chips += [(r[0].strip(), split) for r in csv.reader(f) if r and r[0].strip().startswith("India_")]
    feats, have = [], []
    for s1, split in chips:
        ps = os.path.join(d, s1)
        if not offline and not os.path.exists(ps):
            try:
                download(f"{S1F}/data/flood_events/HandLabeled/S1Hand/{s1}", ps)
            except Exception as exc:                                   # noqa: BLE001
                warn(f"chip {s1}: {exc!r}")
        if not os.path.exists(ps):
            continue
        with rasterio.open(ps) as src:
            if src.crs is None or src.crs.to_epsg() != 4326:
                warn(f"{s1}: unexpected CRS {src.crs}")
            w, s, e, n = src.bounds
        feats.append({"type": "Feature", "properties": {"chip": s1.replace("_S1Hand.tif", ""), "split": split},
                      "geometry": {"type": "Polygon", "coordinates": [[[r5(w), r5(s)], [r5(e), r5(s)], [r5(e), r5(n)],
                                                                       [r5(w), r5(n)], [r5(w), r5(s)]]]}})
        have.append((ps, (w, s, e, n)))
    if not have:
        warn("no Sen1Floods11 India chips available: no footprints or 2016 backdrop")
        return None
    write_json("assam/chips.geojson", fc(feats))
    if len(feats) != 68:
        warn(f"{len(feats)} India chips found, expected 68")
    ub = (min(b[0] for _, b in have), min(b[1] for _, b in have), max(b[2] for _, b in have), max(b[3] for _, b in have))
    w, s, e, n = A["bbox"]

    def backdrop(name, bbox, px, edge):
        hh, ww = grid_shape(bbox, px)
        tr = from_bounds(*bbox, ww, hh)
        acc = np.full((hh, ww), np.nan, np.float32)
        for ps, b in have:
            if not (b[0] < bbox[2] and b[2] > bbox[0] and b[1] < bbox[3] and b[3] > bbox[1]):
                continue
            part = np.full((hh, ww), np.nan, np.float32)
            with rasterio.open(ps) as src:
                reproject(rasterio.band(src, 1), part, src_nodata=src.nodata, dst_transform=tr, dst_crs="EPSG:4326",
                          dst_nodata=np.nan, resampling=Resampling.average)
            acc = np.where(np.isnan(acc), part, acc)
        v = np.clip((acc + 25.0) / 22.0, 0, 1)             # S1Hand VV is already dB; same -25..-3 dB stretch
        grey8 = (np.nan_to_num(v) * 255).astype(np.uint8)
        # soft chip edges, narrow next to the chip size: a 20 px ramp on a ~50 px chip leaves only the
        # diagonal ridges of the distance field, and each chip reads as a broken-image glyph
        a8 = (feather(np.isfinite(acc), edge) * 255).astype(np.uint8)
        write_png(name, np.dstack([grey8] * 3 + [a8]), bbox)
        return float(np.isfinite(acc).mean())

    cover_all = backdrop("assam/sar_2016.webp", ub, 1800, 3)              # all 68 chips (overview)
    cover_win = backdrop("assam/sar_2016_window.webp", (w, s, e, n), 1600, 20)  # the 30 km routing window
    inside = sum(1 for _, b in have if b[0] < e and b[2] > w and b[1] < n and b[3] > s)
    return dict(n=len(feats), bbox=ub, cover=round(cover_all, 3), cover_window=round(cover_win, 3), n_in_window=inside)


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

    # distance along each route vs distance to the nearest relaxed debris point (10 m samples,
    # as debris_flags), and vehicle timings; a debris-blind vehicle stops at the first sample
    # inside the 25 m block buffer
    profiles, vehicles = {}, {}
    for kind, res in (("savior", aware), ("naive", naive)):
        for f in res["routes"]["features"]:
            z = str(int(f["properties"]["zone"]))
            co = np.asarray(f["geometry"]["coordinates"], float)
            xy = np.column_stack([co[:, 0] * mx, co[:, 1] * 111_320.0])
            seg = np.hypot(*np.diff(xy, axis=0).T)
            pts, dd = [co[0]], [0.0]
            for i, ln in enumerate(seg):
                for t in np.linspace(0, 1, max(2, int(ln / 10) + 1))[1:]:
                    pts.append(co[i] + (co[i + 1] - co[i]) * t)
                    dd.append(float(seg[:i].sum() + ln * t))
            pts = np.asarray(pts)
            deb = tree.query(np.column_stack([pts[:, 0] * mx, pts[:, 1] * 111_320.0]))[0]
            profiles.setdefault(z, {})[kind] = {"d_m": [round(x, 1) for x in dd],
                                                "debris_m": [round(float(x), 1) for x in deb]}
            near = np.nonzero(deb < L.BLOCK_BUFFER_M)[0]
            flagged = any(debris_flags(co.tolist(), tree, mx, L.BLOCK_BUFFER_M))
            if bool(len(near)) != flagged:
                raise RuntimeError(f"Wayanad zone {z} ({kind}): debris profile disagrees with debris_flags")
            if kind == "savior" and len(near):
                raise RuntimeError(f"Wayanad S.A.V.I.O.R route of zone {z} passes within the block buffer")
            stop = None
            if kind == "naive" and len(near):
                j = int(near[0])
                stop = {"d_m": round(dd[j], 1), "t_s": timeline([dd[j]])[0], "debris_m": round(float(deb[j]), 1),
                        "lonlat": [r5(pts[j, 0]), r5(pts[j, 1])]}
            cum = np.concatenate([[0.0], np.cumsum(seg)])
            vehicles.setdefault(z, {})[kind] = {"coords": [[r5(x), r5(y)] for x, y in co], "t_s": timeline(cum),
                                                "stop": stop}
    write_json("wayanad/profiles.json", {"buffer_m": L.BLOCK_BUFFER_M, "variant": "relaxed",
                                         "method": "nearest relaxed-debris point (30 m grid) to route samples every 10 m",
                                         "zones": profiles})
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
        # the same cells as points, ordered by 8-connected steps from a slide cell (animation only)
        from collections import deque
        steps = np.full(path.shape, -1, np.int32)
        q = deque()
        for r_, c_ in np.vstack(starts):
            if path[r_, c_] and steps[r_, c_] < 0:
                steps[r_, c_] = 0
                q.append((r_, c_))
        while q:
            r_, c_ = q.popleft()
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    rr_, cc_ = r_ + dr, c_ + dc
                    if 0 <= rr_ < h and 0 <= cc_ < w and path[rr_, cc_] and steps[rr_, cc_] < 0:
                        steps[rr_, cc_] = steps[r_, c_] + 1
                        q.append((rr_, cc_))
        rows_, cols_ = np.nonzero(path)
        smax = int(steps.max())
        write_json("wayanad/runout_cells.geojson", fc([
            {"type": "Feature", "properties": {"step": int(steps[r_, c_]) if steps[r_, c_] >= 0 else smax + 1},
             "geometry": {"type": "Point", "coordinates": [r5(tr.c + (c_ + 0.5) * tr.a), r5(tr.f + (r_ + 0.5) * tr.e)]}}
            for r_, c_ in zip(rows_, cols_)]))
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

    landsat, loss = {}, None
    try:
        landsat, loss = landsat_pair(bbox, offline)
    except Exception as exc:                                             # noqa: BLE001
        warn(f"Landsat imagery failed: {exc!r}")
    if landsat or not os.path.exists(os.path.join(DATA, "wayanad", "landsat_items.json")):
        write_json("wayanad/landsat_items.json", landsat, indent=1)
    fp = None
    if loss is not None and runout is not None:
        fp = ndvi_false_positives(loss, bbox, path, tr, L.polygons_in(bbox, "relaxed"), L)
    return dict(meta=meta, haz=haz, aware=aware, cross=cross, runout=runout, landsat=landsat,
                n_zones=len(aware["zones"]["features"]), vehicles=vehicles, fp=fp)


def ndvi_false_positives(loss, bbox, path, tr_path, polys, L, min_px=5):
    """NDVI-loss patches (drop > 0.2, 8-connected, >= min_px Landsat pixels) touching no relaxed slide
    polygon and no runout cell -> polygons for highlighting on the 'Why not just NDVI?' beat."""
    import rasterio.features
    from rasterio.transform import from_bounds
    from scipy import ndimage
    hh, ww = loss.shape
    lab, n = ndimage.label(np.nan_to_num(loss) > 0.2, structure=np.ones((3, 3)))
    trl = from_bounds(*bbox, ww, hh)
    rows, cols = np.nonzero(lab)
    lon, lat = trl.c + (cols + 0.5) * trl.a, trl.f + (rows + 0.5) * trl.e
    touch = np.zeros(len(lon), bool)
    for p in polys:
        touch |= L._inside(lon, lat, p["rings"])
    pr = np.floor((lat - tr_path.f) / tr_path.e).astype(int)
    pc = np.floor((lon - tr_path.c) / tr_path.a).astype(int)
    ok = (pr >= 0) & (pr < path.shape[0]) & (pc >= 0) & (pc < path.shape[1])
    touch[ok] |= path[pr[ok], pc[ok]]
    hit = np.zeros(n + 1, bool)
    np.logical_or.at(hit, lab[rows, cols], touch)
    size = np.bincount(lab.ravel(), minlength=n + 1)
    px_km2 = (abs(trl.a) * 111.32 * math.cos(math.radians((bbox[1] + bbox[3]) / 2))) * (abs(trl.e) * 111.32)
    keep = [k for k in range(1, n + 1) if not hit[k] and size[k] >= min_px]
    keep.sort(key=lambda k: -size[k])
    feats = []
    for rank, k in enumerate(keep, 1):
        m = lab == k
        for geom, _ in rasterio.features.shapes(m.astype(np.uint8), mask=m, transform=trl):
            feats.append({"type": "Feature",
                          "properties": {"patch": rank, "area_km2": round(float(size[k]) * px_km2, 4),
                                         "n_px": int(size[k]), "highlight": rank <= 6},
                          "geometry": {"type": "Polygon",
                                       "coordinates": [[[r5(x), r5(y)] for x, y in ring] for ring in geom["coordinates"]]}})
    write_json("wayanad/ndvi_false_pos.geojson", fc(feats))
    n_all = int(sum(1 for k in range(1, n + 1) if size[k] >= min_px))
    return dict(n=len(keep), n_all=n_all, km2=round(float(sum(size[k] for k in keep)) * px_km2, 3),
                km2_all=round(float(sum(size[k] for k in range(1, n + 1) if size[k] >= min_px)) * px_km2, 3),
                min_px=min_px)


def wayanad_terrain(offline):
    """Terrarium-encoded raster-dem PNG tiles (z8-12) for MapLibre 3D terrain, from the cached
    AWS Terrain Tiles GeoTIFFs (the same DEM the runout trace uses)."""
    import rasterio
    import sar_scenes
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.warp import reproject
    log("[3b] Wayanad terrain tiles (terrarium)")
    try:
        srcs = sar_scenes._dem_tiles(TERRAIN_AOI)
    except Exception as exc:                                             # noqa: BLE001
        warn(f"Wayanad terrain DEM unavailable{' (offline)' if offline else ''}: {exc!r}")
        return None
    out_dir = os.path.join(DATA, "wayanad", "terrain")
    shutil.rmtree(out_dir, ignore_errors=True)
    R = 6378137.0
    w, s, e, n = TERRAIN_AOI

    def tile_xy(lon, lat, z):
        k = 2 ** z
        x = int((lon + 180) / 360 * k)
        y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * k)
        return x, y

    count, nbytes, lo, hi = 0, 0, 1e9, -1e9
    for z in range(TERRAIN_Z[0], TERRAIN_Z[1] + 1):
        (x0, y0), (x1, y1) = tile_xy(w, n, z), tile_xy(e, s, z)
        size = 2 * math.pi * R / 2 ** z
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                X0, Y1 = -math.pi * R + x * size, math.pi * R - y * size
                tr = from_bounds(X0, Y1 - size, X0 + size, Y1, 256, 256)
                dem = np.full((256, 256), np.nan, np.float32)
                for p in srcs:
                    part = np.full((256, 256), np.nan, np.float32)
                    with rasterio.open(p) as src:
                        reproject(rasterio.band(src, 1), part, dst_transform=tr, dst_crs="EPSG:3857",
                                  dst_nodata=np.nan, resampling=Resampling.bilinear)
                    dem = np.where(np.isnan(dem), part, dem)
                dem[dem < -100] = np.nan                # source voids (e.g. -455 m pits in dem_11_1456_957)
                if np.isnan(dem).all():
                    continue
                if np.isnan(dem).any():                 # display only: fill voids from the nearest valid cell
                    from scipy import ndimage
                    _, (iy, ix) = ndimage.distance_transform_edt(np.isnan(dem), return_indices=True)
                    dem = dem[iy, ix]
                lo, hi = min(lo, float(dem.min())), max(hi, float(dem.max()))
                v = dem.astype(np.float64) + 32768.0
                rgb = np.stack([np.floor(v / 256), np.floor(v) % 256, np.floor((v - np.floor(v)) * 256)], -1)
                p = os.path.join(out_dir, str(z), str(x), f"{y}.png")
                os.makedirs(os.path.dirname(p), exist_ok=True)
                Image.fromarray(rgb.astype(np.uint8)).save(p, optimize=True)
                count += 1
                nbytes += os.path.getsize(p)
    write_json("wayanad/terrain.json", {"tiles": "data/wayanad/terrain/{z}/{x}/{y}.png", "encoding": "terrarium",
                                        "tileSize": 256, "minzoom": TERRAIN_Z[0], "maxzoom": TERRAIN_Z[1],
                                        "bounds": list(TERRAIN_AOI), "elevation_m": [round(lo), round(hi)],
                                        "source": "AWS Terrain Tiles (Clustering/cache/dem), "
                                                  "https://registry.opendata.aws/terrain-tiles/"}, indent=1)
    PRODUCED.append((rel(out_dir) + f"/ ({count} tiles)", nbytes))
    return dict(n=count, bytes=nbytes)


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
                return {}, None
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
                return {}, None
            os.makedirs(CACHE, exist_ok=True)
            json.dump(chosen, open(cache_meta, "w"))
        bands[tag] = {b: read_4326(hr, bbox, ww, hh, "bilinear", f"ls_{chosen['id']}_{b}") * 0.0000275 - 0.2
                      for b, hr in chosen["hrefs"].items()}
        out[tag] = {k: v for k, v in chosen.items() if k != "hrefs"}
    rgb = {t: np.stack([bands[t][b] for b in ("red", "green", "blue")], -1) for t in bands}
    lo, hi = np.nanpercentile(np.concatenate([v.ravel() for v in rgb.values()]), [2, 98])   # shared stretch
    for t, v in rgb.items():
        x = np.clip((v - lo) / (hi - lo), 0, 1) ** (1 / 1.4)
        rgb8 = (np.nan_to_num(x) * 255).astype(np.uint8)
        write_png(f"wayanad/landsat_{t}.webp", rgb8, bbox)
        write_png(f"wayanad/landsat_{t}.png", rgb8)       # the original story/ page still reads the PNGs
        if t == "post":                         # map overlay: edges feathered so the scene sits in the page
            write_png("wayanad/landsat_map.webp", np.dstack([rgb8, (feather(np.ones(rgb8.shape[:2], bool) & np.pad(
                np.ones((rgb8.shape[0] - 2, rgb8.shape[1] - 2), bool), 1), 14) * 255).astype(np.uint8)]), bbox)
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
    return out, loss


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
        sm = json.load(gzip.open(os.path.join(CLU, "scenes", f"{k}.json.gz"), "rt"))["meta"]
        row.update(name=sm["name"].replace(" landslides", ""), date=sm.get("event_date"),
                   lon=r5(sm["center"][1]), lat=r5(sm["center"][0]))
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
        for r in rows:                                   # per scene, not just the totals
            v = ref.get(r["scene"])
            if v is None or any(v[m][f] != r[m][f] for m in ("aware", "blind") for f in ("routes", "cut", "cross")):
                warn(f"28 scenes: {r['scene']} differs from the journal's ablation JSON")
    return dict(tot=tot, n=len(rows))


# --------------------------------------------------------------------------- #
# 5. metrics.json                                                             #
# --------------------------------------------------------------------------- #
def build_metrics(A, U, W, T, X=None, C=None, TR=None):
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
    metric("team.authors", ["Shriyans Nayak", "Priyam Sarkar", "Chethana V", "Riya Kumari"],
           "Authors", FJ, "Shriyans~Nayak",
           display="Shriyans Nayak · Priyam Sarkar · Chethana V · Riya Kumari",
           note="Resubmission author list (four authors); the first submission listed five")
    metric("team.dept", "Department of Machine Learning, B.M.S. College of Engineering, Bengaluru",
           "Department and college", FJ, "Department of Machine Learning, B.M.S. College of Engineering, Bengaluru")
    metric("team.guide", "Chethana V", "Project guide", FJ, "Chethana~V",
           note="Named as the project guide in the project brief; co-author on both journal manuscripts")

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
    PTI = "story/audit/sources/assam_july2024_pti.txt"
    PTI_URL = "https://telanganatoday.com/assam-flood-situation-remains-critical-24-5-lakh-reel-under-deluge-in-30-districts"
    metric("a24.context", 2_450_000, "People affected by floods in Assam (6 July 2024)", PTI, "over 24.5 lakh",
           display="24.5 lakh", unit="people", url=PTI_URL,
           note="PTI report of the ASDMA bulletin ('over 24.5 lakh people ... in 30 districts'). The ASDMA PDF "
                "itself could not be retrieved (TLS certificate failure) and ReliefWeb returns HTTP 403.")
    metric("a24.context_districts", 30, "Assam districts affected (6 July 2024)", PTI, "in 30 districts", url=PTI_URL)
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
    metric("mos.cell_m", float(A["meta"].get("stride_m", 152)), "Flood-mark cell size (the depth layer's pixels)", **V, unit="m",
           display=f"{float(A['meta'].get('stride_m', 152)):.0f}")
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
    BD = f"story/audit/sources/{BRANCH_DIR}"
    BR = f"{BD}/REPORT.md"
    br_note = (f"Copied from {BRANCH}:{LSD}/REPORT.md (branch not merged); no report JSON with these values is "
               "committed on the branch. Supersedes 0.751, whose epoch and threshold were chosen on the reported split.")
    metric("ls.l4s_f1", 0.759, "Landslide4Sense test F1, single U-Net (70/15/15 split, threshold frozen on val)",
           BR, "| Legacy baseline (SingleUNet + official norm, 60 ep) | 0.759", display="0.759", note=br_note)
    metric("ls.l4s_f1_ensemble", 0.762, "Landslide4Sense test F1, 3-model ensemble", BR,
           "| **New 3-Model Diverse Ensemble (Shipped Headline, TTA)** | **0.762**", display="0.762", note=br_note)
    metric("ls.l4s_test_n", 569, "Landslide4Sense held-out test patches", BR, "**held-out test**, n=569")
    EH = "story/audit/sources/landslide_event_history.json"
    metric("ls.event_val_f1", 0.44, "Event model validation F1 vs pseudo-labels (epoch 36)", EH,
           None, display="0.44",
           command=f"python -c \"import json;h=json.load(open('{EH}'));print(max(r['val']['f1'] for r in h))\"",
           note=f"Copy of the untracked {LSD}/checkpoints/history.json")
    metric("ls.event_train_f1", 0.827, "Event model training F1 (epoch 50)", EH, None, display="0.83",
           command=f"python -c \"import json;h=json.load(open('{EH}'));print(h[-1]['train']['f1'])\"",
           note=f"Copy of the untracked {LSD}/checkpoints/history.json")
    for mid, path in (("ls.event_val_f1", EH), ("ls.event_train_f1", EH)):      # recompute from the copy
        h = json.load(open(os.path.join(ROOT, path)))
        got = max(r["val"]["f1"] for r in h) if mid.endswith("val_f1") else h[-1]["train"]["f1"]
        if round(got, 2) != round(METRICS[mid]["value"], 2):
            warn(f"{mid}: {got} in {path} != {METRICS[mid]['value']}")

    # India experiments on the landslide-management branch (exploratory, not in the papers)
    import pandas as pd
    runs = pd.read_csv(os.path.join(ROOT, BD, "landsentry_runs.csv"))
    ce = json.load(open(os.path.join(ROOT, BD, "landsentry_cross_event.json")))

    def ls_agg(model, source, target="kodagu", region="test"):
        r = runs[(runs.model == model) & (runs.source == source) & (runs.target == target) & (runs.region == region)]
        mean, std = float(r.f1.mean()), float(r.f1.std(ddof=1)) if len(r) > 1 else 0.0
        ref = ce[f"{model}|{source}|{target}|{region}"]["f1"]
        if abs(mean - ref["mean"]) > 1e-9 or abs(std - ref["std"]) > 1e-9:
            raise RuntimeError(f"LandSentry {model}/{source}: runs.csv {mean}/{std} != cross_event.json {ref}")
        return mean, std, len(r)

    s_mean, s_std, s_n = ls_agg("siamese", "both")
    n_mean, _, _ = ls_agg("ndvi_diff", "kodagu")
    RC = "landsentry_runs.csv: mean f1 of model, source, target=kodagu, region=test; equals landsentry_cross_event.json"
    metric("ind.s2_siamese_f1", round(s_mean, 3), "Sentinel-2 Siamese CNN F1, held-out Kodagu block (real inventory)",
           f"{BD}/landsentry_runs.csv", None, display=f"{s_mean:.3f}", exploratory=True,
           command=f"pandas: {RC} (model=siamese, source=both)",
           note=f"Mean of {s_n} seeds, ± {s_std:.3f} (sample std); trained on Kodagu + Wayanad. Branch {BRANCH}")
    metric("ind.s2_siamese_std", round(s_std, 3), "Seed-to-seed std of the Sentinel-2 Siamese F1",
           f"{BD}/landsentry_runs.csv", None, display=f"{s_std:.3f}", exploratory=True,
           command=f"pandas: {RC} (model=siamese, source=both), std ddof=1")
    metric("ind.s2_ndvi_f1", round(n_mean, 3), "NDVI-difference baseline F1, same Kodagu block",
           f"{BD}/landsentry_runs.csv", None, display=f"{n_mean:.3f}", exploratory=True,
           command=f"pandas: {RC} (model=ndvi_diff, source=kodagu)")
    auc = pd.read_csv(os.path.join(ROOT, BD, "uttarakhand_auc_across_draws.csv"))
    om = auc[auc.design == "original matched"].pivot(index="draw", columns="test", values="auc")
    t_all, t_xy = om["terrain (all)"], om["coordinates only"]
    UC = f"{BD}/uttarakhand_auc_across_draws.csv"
    ucmd = "pandas: design == 'original matched', pivot draw x test, column "
    metric("ind.utk_auc", round(float(t_all.mean()), 3), "Uttarakhand (Rudraprayag) terrain susceptibility AUC, mean of draws",
           UC, None, display=f"{t_all.mean():.3f}", exploratory=True, command=ucmd + "'terrain (all)', mean")
    metric("ind.utk_auc_min", round(float(t_all.min()), 3), "Lowest terrain AUC across draws", UC, None,
           display=f"{t_all.min():.2f}", exploratory=True, command=ucmd + "'terrain (all)', min",
           note="Range across draws, not a confidence interval")
    metric("ind.utk_auc_max", round(float(t_all.max()), 3), "Highest terrain AUC across draws", UC, None,
           display=f"{t_all.max():.2f}", exploratory=True, command=ucmd + "'terrain (all)', max",
           note="Range across draws, not a confidence interval")
    metric("ind.utk_coords_auc", round(float(t_xy.mean()), 3), "Coordinates-only AUC, mean of draws", UC, None,
           display=f"{t_xy.mean():.3f}", exploratory=True, command=ucmd + "'coordinates only', mean")
    metric("ind.utk_wins", int((t_all > t_xy).sum()), "Draws in which terrain beats coordinates only", UC, None,
           exploratory=True, command=ucmd + "count(terrain (all) > coordinates only)")
    metric("ind.utk_draws", int(len(om)), "Random draws", UC, None, exploratory=True, command=ucmd + "row count")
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
    ev = set()                                             # events with >= 1 polygon in either layer
    for v in ("strict", "relaxed"):
        ev |= {p["event_id"] for p in L.polygons(v)}
    if len(ev) != 30:
        warn(f"{len(ev)} events have polygons, the journal says 30")
    metric("ls.n_events_mapped", len(ev), "Landslide events with at least one mapped polygon", LJ,
           "in 30 of the 39 events", display=f"{len(ev)} of 39",
           command="Clustering/landslides.py polygons('strict') + polygons('relaxed'): distinct event_id",
           note="The branch REPORT's '34/39' is wrong (story/AUDIT_landslide_region.md)")
    metric("ls.n_strict_all", 141, "Strict polygons, all events", LJ, "141 strict and 237 relaxed")
    metric("ls.n_relaxed_all", 237, "Relaxed polygons, all events", LJ, "141 strict and 237 relaxed")
    PU = "story/audit/sources/puthumala_2019_onmanorama.txt"
    PU_URL = ("https://www.onmanorama.com/news/kerala/2026/08/08/"
              "seven-years-after-puthumala-landslide-rehabilitation-colony-residents-protest.html")
    metric("ls.puthumala_date", "2019-08-08", "Earlier deadly landslide at Puthumala (Meppadi, Wayanad)", PU,
           "occurred on August 8, 2019", display="8 August 2019", url=PU_URL)
    metric("ls.puthumala_dead", 17, "Lives lost in the 2019 Puthumala landslide", PU, "claimed 17 lives", url=PU_URL)
    W_fp = W.get("fp")
    if W_fp:
        metric("ls.ndvi_fp_n", W_fp["n"], "NDVI-loss patches touching no mapped slide and no runout path", **V,
               exploratory=True, note=f"Patches of >= {W_fp['min_px']} Landsat pixels with NDVI drop > 0.2; display imagery")
        metric("ls.ndvi_fp_km2", W_fp["km2"], "Area of those patches", **V, unit="km²", exploratory=True)
        metric("ls.ndvi_patches_n", W_fp["n_all"], "All NDVI-loss patches of the same size", **V, exploratory=True)

    # new outputs for the web story (exploratory: not in the papers)
    metric("viz.vehicle_kmh", VEHICLE_KMH, "Nominal vehicle speed in the animations (illustration)",
           "story/build_story_data.py", "VEHICLE_KMH =", unit="km/h", display=f"{VEHICLE_KMH:.0f}", exploratory=True)
    if X:
        for b, r in X["whatif"].items():
            pre = f"whatif.b{b}"
            lbl = f"block depth {int(b) / 100:g} m"
            metric(f"{pre}.block_m", int(b) / 100, "Block depth for this run (roads closed above it)",
                   "story/build_story_data.py", "WHATIF_CM =", unit="m", display=f"{int(b) / 100:.1f}",
                   exploratory=not r["published"],
                   note="Published setting: routing.BLOCK_DEPTH_CM = 250" if r["published"] else
                   "Exploratory re-run; everything else unchanged")
            metric(f"{pre}.n_gt2", r["n_gt2"], f"Routes entering > 2 m water, {lbl}", **V, exploratory=not r["published"])
            metric(f"{pre}.n_routed", r["n_routed"], f"Zones routed, {lbl}", **V, exploratory=not r["published"])
            metric(f"{pre}.n_cut", r["n_cut"], f"Zones cut off, {lbl}", **V, exploratory=not r["published"])
            metric(f"{pre}.total_km", r["total_km"], f"Total route length, {lbl}", **V, unit="km",
                   exploratory=not r["published"])
            metric(f"{pre}.wet100_km", r["wet100_km"], f"Route length through > 1 m water, {lbl}", **V, unit="km",
                   exploratory=not r["published"])
    # per-zone numbers for the ranked list and the all-zones table (rank = severity order)
    zf = json.load(open(os.path.join(DATA, "assam", "zones.geojson")))["features"]
    for rank, f in enumerate(sorted(zf, key=lambda f: -f["properties"]["severity_score"]), 1):
        p = f["properties"]
        z = int(p["zone"])
        pre = f"zone.{z}"
        metric(f"{pre}.rank", rank, f"Zone {z}: severity rank", **V)
        metric(f"{pre}.name", p.get("name") or f"zone {z}", f"Zone {z}: nearest named place", **V)
        metric(f"{pre}.tier", p["tier"], f"Zone {z}: tier", **V)
        metric(f"{pre}.score", round(p["severity_score"], 3), f"Zone {z}: severity score (relative)", **V,
               display=f"{p['severity_score']:.2f}")
        for kind, tag in (("naive", "sp"), ("savior", "da")):
            v = A["stats"][kind].get(z)
            if v:
                who = "shortest path" if kind == "naive" else "S.A.V.I.O.R route"
                metric(f"{pre}.{tag}_max_cm", round(v["max_cm"]), f"Zone {z}: deepest water on the {who}", **V,
                       unit="m", display=f"{v['max_cm'] / 100:.1f}")
                metric(f"{pre}.{tag}_km", round(v["km"], 2), f"Zone {z}: {who} length", **V, unit="km",
                       display=f"{v['km']:.1f}")
        metric(f"{pre}.status", "cut off" if p.get("cut_off") else "routed", f"Zone {z}: routing result", **V)
        stop = ((X or {}).get("vehicles", {}).get(str(z), {}).get("naive") or {}).get("stop")
        if stop:
            metric(f"{pre}.sp_stop_cm", stop["depth_cm"], f"Zone {z}: water depth where the shortest path first "
                   "passes 2 m (where the animated vehicle stops)", **V, unit="m", display=f"{stop['depth_cm'] / 100:.1f}",
                   exploratory=True, note="Route vertex sample from routing._node_depth (assam/profiles.json)")
    # Wayanad zones (debris routing beats, live run): rank, name and tier for the zone badges
    wz = json.load(open(os.path.join(DATA, "wayanad", "zones.geojson")))["features"]
    for rank, f in enumerate(sorted(wz, key=lambda f: -f["properties"]["severity_score"]), 1):
        p = f["properties"]
        z = int(p["zone"])
        metric(f"wzone.{z}.rank", rank, f"Wayanad zone {z}: severity rank", **V)
        metric(f"wzone.{z}.name", p.get("name") or f"zone {z}", f"Wayanad zone {z}: nearest named place", **V)
        metric(f"wzone.{z}.tier", p["tier"], f"Wayanad zone {z}: tier", **V)
        metric(f"wzone.{z}.score", round(p["severity_score"], 3), f"Wayanad zone {z}: severity score (relative)", **V,
               display=f"{p['severity_score']:.2f}")
    # per-scene numbers for the 28-scene map
    for r in json.load(open(os.path.join(DATA, "landslide_28_scenes.json")))["scenes"]:
        pre = f"ls28.s.{r['scene']}"
        metric(f"{pre}.name", r["name"], "Landslide scene", **V)
        if r.get("date"):
            metric(f"{pre}.date", r["date"], "Event date", **V,
                   display=datetime.strptime(r["date"], "%Y-%m-%d").strftime("%-d %b %Y"))
        metric(f"{pre}.blind", r["blind"]["cross"], "Debris-blind routes through debris", **V,
               display=f"{r['blind']['cross']} of {r['blind']['routes']}")
        metric(f"{pre}.aware", r["aware"]["cross"], "S.A.V.I.O.R routes through debris", **V,
               display=f"{r['aware']['cross']} of {r['aware']['routes']}")
    if C:
        metric("mos.n_chip_footprints", C["n"], "Sen1Floods11 India chip footprints drawn", **V)
        metric("mos.n_chips_in_window", C["n_in_window"], "Sen1Floods11 India chips whose footprint intersects "
               "the 30 km routing window (meta.bbox)", **V)
    if TR:
        metric("viz.terrain_tiles", TR["n"], "Wayanad terrain tiles (AWS Terrain Tiles, terrarium)", **V)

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
    metric("credit.sen1floods11", "No open licence stated; the dataset's own STAC catalogue lists 'proprietary'",
           "Sen1Floods11 (Cloud to Street; Bonafilia et al., CVPR Workshops 2020)",
           "story/audit/sources/sen1floods11_hand_labeled_label_collection.json", '"license"',
           url="https://storage.googleapis.com/sen1floods11/v1.1/catalog.zip",
           note="The GitHub repository cloudtostreet/Sen1Floods11 has no LICENSE file. Used for research with citation.")
    metric("credit.l4s", "CC BY 4.0", "Landslide4Sense (IARAI; Ghorbanzadeh et al., IEEE TGRS 2022)",
           "story/audit/sources/zenodo_10463239_record.json", '"cc-by-4.0"',
           url="https://zenodo.org/records/10463239", note="Zenodo record 10463239, metadata.license.id")
    metric("credit.protomaps", "Map data © OpenStreetMap contributors (ODbL); basemap tiles and assets: Protomaps",
           "Offline dark basemap (web story)", url="https://docs.protomaps.com/basemaps/downloads")
    metric("credit.maplibre", "BSD-3-Clause", "MapLibre GL JS (web story)",
           url="https://github.com/maplibre/maplibre-gl-js/blob/main/LICENSE.txt")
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
    X = assam_extras(A)
    C = mosaic_chips(A, a.offline)
    U = None
    if not a.skip_unitbug:
        try:
            U = unit_bug(a.offline)
        except Exception as exc:                                         # noqa: BLE001
            warn(f"unit-bug beat failed: {exc!r}")
    W = wayanad(a.offline)
    TR = wayanad_terrain(a.offline)
    write_json("vehicles.json", {"speed_kmh": VEHICLE_KMH,
                                 "note": "Illustration: timestamps at a constant nominal speed along each route. "
                                         "A hazard-blind vehicle stops at the first vertex deeper than 2 m (flood) "
                                         "or the first 10 m sample within 25 m of relaxed debris (landslide).",
                                 "assam": X["vehicles"], "wayanad": W["vehicles"]})
    context_coast(a.offline)
    T = ls28()
    build_metrics(A, U, W, T, X, C, TR)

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
