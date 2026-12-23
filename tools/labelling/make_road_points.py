"""Draw the extra points on roads Copernicus GFM did not judge. Rules: results/flood/labels_roads/RULES.md, committed before the first draw.
Usage: make_road_points.py --out-dir datasets_used/03_flood_maps/labelling_roads     then make_pictures.py --dir (same), then make_page.py --dir (same) --roads
"""
import argparse
import csv
import datetime as dt
import glob
import os

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from make_points import PASSES, search
from rasterio.warp import transform, transform_bounds
from scipy import ndimage

GRAPH = {"cachar_may2022": "sar_cachar_may2022_ne", "cachar_jun2022_district": "sar_silchar_2022_ne", "barak_2025": "sar_barak_2025_ne", "upper_assam_2026": "sar_upper_assam_2026_ne"}
QUOTA = {"ours_flood": 12, "ours_dry": 9}   # doubled for the July 2022 pass, which takes over the share of Barak 12 Jun 2025 (RULES.md)
ap = argparse.ArgumentParser(); ap.add_argument("--out-dir", required=True); a = ap.parse_args(); os.makedirs(a.out_dir, exist_ok=True)
cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1"); rng, pts = np.random.default_rng(1), []
for root, ev, date in PASSES:
    if ev == "barak_2025":
        continue
    d0 = f"{root}{ev}/{date}/"
    with rasterio.open(glob.glob(d0 + "gfm_agreement_*.tif")[0]) as s:
        agr, tr, bbox = s.read(1), s.transform, transform_bounds(s.crs, "EPSG:4326", *s.bounds)
    with rasterio.open(glob.glob(d0 + "*_disaster_map_geo.tif")[0]) as s:
        cls = s.read(1)
    assert cls.shape == agr.shape
    g = np.load(f"Clustering/cache/graph_{GRAPH[ev]}.npz"); c = g["coords"]; src = np.repeat(np.arange(len(c)), np.diff(g["indptr"])); dst = g["indices"]; one = src < dst
    src, dst, L = src[one], dst[one], g["seg_len"][one].astype(float)
    e = rng.choice(len(L), 400000, p=L / L.sum()); f = rng.random(len(e)); la, lo = (c[src[e], k] + f * (c[dst[e], k] - c[src[e], k]) for k in (0, 1))
    cc, rr = ~tr * (lo, la); cc, rr = np.floor(cc).astype(int), np.floor(rr).astype(int); ok = (rr >= 0) & (rr < agr.shape[0]) & (cc >= 0) & (cc < agr.shape[1])
    lo, la, rr, cc = lo[ok], la[ok], rr[ok], cc[ok]; km = L.sum() / 1000 / len(ok); un = agr[rr, cc] == 255; v = cls[rr, cc]
    near = ndimage.distance_transform_edt(agr == 255, return_distances=False, return_indices=True); near = np.isin(agr[near[0], near[1]], (1, 3))
    day = dt.datetime.strptime(date, "%Y%m%d"); items = search(cat, bbox, day - dt.timedelta(days=2), day + dt.timedelta(days=2), 40); dry = search(cat, bbox, dt.datetime(day.year - 1, 12, 1), dt.datetime(day.year, 3, 31), 5); scl = []
    for it in items:
        with rasterio.open(pc.sign(it.assets["SCL"].href)) as s:
            scl.append((it, np.isin(s.read(1), (4, 5, 6, 7)), s.transform, s.crs))
    taken = []
    for name, val in (("ours_flood", 1), ("ours_dry", 0)):
        ii = np.flatnonzero(un & (v == val)); size = len(ii) * km; got = 0; xy = {str(q): transform("EPSG:4326", q, lo[ii].tolist(), la[ii].tolist()) for q in {x[3] for x in scl}}
        for j, i in enumerate(ii):
            if got == QUOTA[name] * (2 if ev == "cachar_jun2022_district" else 1):
                break
            if any(np.hypot((lo[i] - x) * 101000, (la[i] - y) * 111000) < 300 for x, y in taken):
                continue
            for it, clear, t, q in scl:
                x, y = ~t * (xy[str(q)][0][j], xy[str(q)][1][j]); x, y = int(x), int(y)
                if not (16 <= y < clear.shape[0] - 16 and 16 <= x < clear.shape[1] - 16) or not clear[y, x] or clear[y - 16:y + 16, x - 16:x + 16].mean() < .7:
                    continue
                D = [z.id for z in sorted(dry, key=lambda z: z.properties["s2:mgrs_tile"] != it.properties["s2:mgrs_tile"])]
                pts.append(dict(event=ev, sar_date=date, stratum=name, road_km=round(size, 1), nearest=int(near[rr[i], cc[i]]), lon=round(float(lo[i]), 6), lat=round(float(la[i]), 6), s2_id=it.id, s2_date=f"{it.datetime:%Y-%m-%d}", dry=D))
                taken.append((lo[i], la[i])); got += 1; break
        print(ev, date, name, f"{size:.0f} km of road, {got} points", flush=True)


def covered(p):   # dry-season scene that really covers the 3 km view, cheapest check: its red band has data around the point
    for i in p["dry"]:
        it = SC[i]
        with rasterio.open(pc.sign(it.assets["B04"].href)) as s:
            (x,), (y,) = transform("EPSG:4326", s.crs, [p["lon"]], [p["lat"]]); r, q = s.index(x, y); w = s.read(1, window=((r - 50, r + 51), (q - 50, q + 51)), boundless=True, fill_value=0)
        if (w > 0).mean() > .99:
            return i
    raise SystemExit("no dry-season scene for a point")


SC = {i.id: i for i in cat.search(collections=["sentinel-2-l2a"], ids=sorted({x for p in pts for x in p["dry"]})).items()}
pts = [pts[i] for i in rng.permutation(len(pts))]
with open(a.out_dir + "/points_key.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, ["id", "event", "sar_date", "s2_date", "stratum", "road_km", "nearest", "lon", "lat", "s2_id", "dry_id"], extrasaction="ignore"); w.writeheader()
    for i, p in enumerate(pts):
        w.writerow(p | dict(id=f"X{i + 1:03d}", dry_id=covered(p)))
print("points", len(pts))
