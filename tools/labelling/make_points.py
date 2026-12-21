"""Pick ~600 blind accuracy points and cut a picture for each (plan L3.2).

Frame: pixels compared with GFM on the 7 passes that have a Sentinel-2 L2A scene (< 40% cloud) within 2 days.
Strata: pass x agreement class. Per pass 30 ours only, 18 GFM only, 18 both, 20 neither (19 on the last two
passes) = 600. A point is used only if its own pixel is clear (SCL 4/5/6/7), at least 70% of the 640 m around
it is clear, and no other point is within 300 m. Seed 0. The key (class, stratum size) goes to points_key.csv
and never into the labelling page.

Picture per point (webp): flood-date true colour / short-wave infrared (B11, B08, B04) at 640 m and 2.5 km,
and the same infrared view plus true colour from the dry season (Dec-Mar before the flood).

Usage: python make_points.py --out-dir O
"""
import argparse
import csv
import datetime as dt
import glob
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from PIL import Image, ImageDraw
from rasterio.warp import transform, transform_bounds
from rasterio.windows import Window

R = "datasets_used/03_flood_maps/"
K, P = R + "phase1h_kaggle/results_flood_phase1h/", R + "phase1h_passes/results_flood_phase1h/"
PASSES = [(K, "cachar_may2022", "20220429"), (K, "cachar_jun2022_district", "20220712"), (K, "barak_2025", "20250612"),
          (P, "upper_assam_2026", "20260604"), (P, "upper_assam_2026", "20260703"), (P, "upper_assam_2026", "20260705"),
          (P, "upper_assam_2026", "20260810")]
NAMES = {1: "both", 2: "ours_only", 3: "gfm_only", 0: "neither"}
BANDS = ("B02", "B03", "B04", "B08", "B11")
T = 230  # tile size in the picture


def search(cat, bbox, t0, t1, cloud):
    its = cat.search(collections=["sentinel-2-l2a"], bbox=bbox, datetime=f"{t0:%Y-%m-%d}/{t1:%Y-%m-%d}",
                     query={"eo:cloud_cover": {"lt": cloud}}).items()
    return sorted(its, key=lambda i: i.properties["eo:cloud_cover"])


def read(item, key, x, y, half_m, n):
    with rasterio.open(pc.sign(item.assets[key].href)) as s:
        c, r = ~s.transform * (x, y)
        h = half_m / s.res[0]
        return s.read(1, window=Window(c - h, r - h, 2 * h, 2 * h), out_shape=(n, n), boundless=True, fill_value=0,
                      resampling=rasterio.enums.Resampling.bilinear).astype(np.float32)


def chip(item, lon, lat, half_m, n):
    (x,), (y,) = transform("EPSG:4326", item.properties.get("proj:code") or f"EPSG:{item.properties['proj:epsg']}", [lon], [lat])
    off = 1000 if float(item.properties.get("s2:processing_baseline", 0)) >= 4 else 0
    return {b: np.maximum(read(item, b, x, y, half_m, n) - off, 0) / 1e4 for b in BANDS}


def rgb(c, keys, ref=None):
    out = []
    for k in keys:
        lo, hi = np.percentile((ref or c)[k], (1, 99)) if ref is not None else (0.0, 0.4)
        out.append(np.clip((c[k] - lo) / max(hi - lo, 0.03), 0, 1) ** 0.8)
    return Image.fromarray((np.stack(out, -1) * 255).astype(np.uint8)).resize((T, T), Image.BICUBIC)


def cross(im, wide):
    d, m = ImageDraw.Draw(im), T / 2
    if wide:
        h = T * 640 / 2560 / 2
        d.rectangle([m - h, m - h, m + h, m + h], outline=(255, 230, 0), width=2)
    else:
        for a, b in ((14, 6), (-14, -6)):
            d.line([m + a, m, m + b, m], fill=(255, 230, 0), width=2)
            d.line([m, m + a, m, m + b], fill=(255, 230, 0), width=2)
    return im


def picture(p, out):
    f, g = p["item"], None
    near, wide = chip(f, p["lon"], p["lat"], 320, 64), chip(f, p["lon"], p["lat"], 1280, 128)
    for it in p["dry"]:
        g = chip(it, p["lon"], p["lat"], 320, 64)
        if (g["B04"] > 0).mean() > 0.99 and (g["B08"] > 0).mean() > 0.99:
            p["dry_id"] = it.id
            break
        g = None
    if g is None:
        raise RuntimeError("no dry-season picture")
    sw, tc = ("B11", "B08", "B04"), ("B04", "B03", "B02")
    tiles = [cross(rgb(near, tc, wide), 0), cross(rgb(near, sw), 0), cross(rgb(wide, sw), 1),
             cross(rgb(g, tc, g), 0), cross(rgb(g, sw), 0)]
    im = Image.new("RGB", (3 * T + 8, 2 * T + 4), (24, 24, 24))
    for i, t in enumerate(tiles):
        im.paste(t, ((i % 3) * (T + 4), (i // 3) * (T + 4)))
    im.save(out, "WEBP", quality=72)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir + "/img", exist_ok=True)
    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1")
    rng, pts = np.random.default_rng(0), []
    for pi, (root, ev, date) in enumerate(PASSES):
        with rasterio.open(glob.glob(f"{root}{ev}/{date}/gfm_agreement_*.tif")[0]) as s:
            agr, tr, bbox = s.read(1), s.transform, transform_bounds(s.crs, "EPSG:4326", *s.bounds)
        d = dt.datetime.strptime(date, "%Y%m%d")
        items = search(cat, bbox, d - dt.timedelta(days=2), d + dt.timedelta(days=2), 40)
        y0 = d.year
        dry = search(cat, bbox, dt.datetime(y0 - 1, 12, 1), dt.datetime(y0, 3, 31), 5)
        scl = []
        for it in items:
            with rasterio.open(pc.sign(it.assets["SCL"].href)) as s:
                v = s.read(1)
                scl.append((it, np.isin(v, (4, 5, 6, 7)), s.transform, s.crs))
        quota = {2: 30, 3: 18, 1: 18, 0: 20 if pi < 5 else 19}
        taken = []
        for k, q in quota.items():
            flat = np.flatnonzero(agr == k)
            size, got = len(flat), 0
            cand = rng.choice(flat, min(size, 6000), replace=False)
            rr, cc = np.divmod(cand, agr.shape[1])
            lon, lat = tr.c + (cc + .5) * tr.a, tr.f + (rr + .5) * tr.e
            xy = {str(c): transform("EPSG:4326", c, lon.tolist(), lat.tolist()) for c in {x[3] for x in scl}}
            for i in range(len(cand)):
                if got == q:
                    break
                if any(np.hypot((lon[i] - x) * 101000, (lat[i] - y) * 111000) < 300 for x, y in taken):
                    continue
                for it, ok, t, crs in scl:
                    c, r = ~t * (xy[str(crs)][0][i], xy[str(crs)][1][i])
                    c, r = int(c), int(r)
                    if not (16 <= r < ok.shape[0] - 16 and 16 <= c < ok.shape[1] - 16) or not ok[r, c]:
                        continue
                    if ok[r - 16:r + 16, c - 16:c + 16].mean() < 0.7:
                        continue
                    tile = it.properties["s2:mgrs_tile"]
                    pts.append({"event": ev, "sar_date": date, "stratum": NAMES[k], "stratum_px": size, "lon": round(float(lon[i]), 6),
                                "lat": round(float(lat[i]), 6), "item": it, "s2_id": it.id, "s2_date": f"{it.datetime:%Y-%m-%d}",
                                "dry": [x for x in dry if x.properties["s2:mgrs_tile"] == tile][:8]})
                    taken.append((lon[i], lat[i]))
                    got += 1
                    break
            print(ev, date, NAMES[k], "stratum", size, "points", got, flush=True)
    order = rng.permutation(len(pts))
    pts = [pts[i] for i in order]
    for i, p in enumerate(pts):
        p["id"] = f"P{i + 1:03d}"

    def one(p):
        out = f"{a.out_dir}/img/{p['id']}.webp"
        for n in range(4):
            try:
                return picture(p, out)
            except Exception as e:  # network reads fail now and then
                err = e
        print("FAILED", p["id"], err, flush=True)

    with ThreadPoolExecutor(12) as ex:
        list(ex.map(one, pts))
    cols = ["id", "event", "sar_date", "s2_date", "stratum", "stratum_px", "lon", "lat", "s2_id", "dry_id"]
    with open(a.out_dir + "/points_key.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(pts)
    print("points", len(pts), "pictures", len(glob.glob(a.out_dir + "/img/*.webp")))


if __name__ == "__main__":
    main()
