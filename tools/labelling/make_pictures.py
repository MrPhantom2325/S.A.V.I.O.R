"""Sharper pictures for the points already chosen by make_points.py (same points, same ids, same scenes).

Sentinel-2 pixels are 10 m, so a 640 m view is only 64 pixels wide and always looks soft. Here every view is read
at native pixels (no resampling on read), covers 1 km or 3 km, is enlarged once (Lanczos) and lightly sharpened.
Tiles are 420 px. Order in the picture: flood true colour, flood infrared, flood infrared wide / dry true colour,
dry infrared, dry infrared wide.

Usage: python make_pictures.py --dir D [--only P001,P002]
"""
import argparse
import csv
import os
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from PIL import Image, ImageDraw, ImageFilter
from rasterio.warp import transform
from rasterio.windows import Window

T, G = 420, 4
NEAR, WIDE = 50, 150  # half width in 10 m pixels
TC, SW = ("B04", "B03", "B02"), ("B11", "B08", "B04")
local = threading.local()


def ds(item, band):
    d = local.__dict__.setdefault("ds", {})
    k = (item.id, band)
    if k not in d:
        d[k] = rasterio.open(pc.sign(item.assets[band].href))
    return d[k]


def view(item, lon, lat):
    """All bands on a 2*WIDE+1 pixel, 10 m grid whose centre pixel holds the point."""
    out, off = {}, 1000 if float(item.properties.get("s2:processing_baseline", 0)) >= 4 else 0
    b0 = ds(item, "B04")
    (x,), (y,) = transform("EPSG:4326", b0.crs, [lon], [lat])
    r, c = b0.index(x, y)
    n = 2 * WIDE + 1
    for b in ("B02", "B03", "B04", "B08", "B11"):
        s = ds(item, b)
        if b == "B11":  # 20 m: read natively, then place on the 10 m grid
            r0, c0 = (r - WIDE) // 2, (c - WIDE) // 2
            a = s.read(1, window=Window(c0, r0, WIDE + 2, WIDE + 2), boundless=True, fill_value=0).astype(np.float32)
            a = np.asarray(Image.fromarray(a).resize((2 * a.shape[1], 2 * a.shape[0]), Image.BICUBIC))
            a = a[r - WIDE - 2 * r0:, c - WIDE - 2 * c0:][:n, :n]
        else:
            a = s.read(1, window=Window(c - WIDE, r - WIDE, n, n), boundless=True, fill_value=0).astype(np.float32)
        out[b] = np.maximum(a - off, 0) / 1e4
    return out


def tile(v, keys, wide):
    ch = []
    for k in keys:
        lo, hi = np.percentile(v[k], (1, 98)) if keys is TC else (0.0, 0.4)
        a = np.clip((v[k] - lo) / max(hi - lo, 0.04), 0, 1) ** 0.8
        ch.append(a if wide else a[WIDE - NEAR:WIDE + NEAR + 1, WIDE - NEAR:WIDE + NEAR + 1])
    im = Image.fromarray((np.stack(ch, -1) * 255).astype(np.uint8)).resize((T, T), Image.LANCZOS)
    im = im.filter(ImageFilter.UnsharpMask(radius=3, percent=90, threshold=2))
    d, m = ImageDraw.Draw(im), T / 2
    if wide:
        h = T * NEAR / WIDE / 2
        d.rectangle([m - h, m - h, m + h, m + h], outline=(255, 230, 0), width=2)
    else:
        for w, col in ((4, (0, 0, 0)), (2, (255, 230, 0))):
            for a, b in ((22, 7), (-22, -7)):
                d.line([m + a, m, m + b, m], fill=col, width=w)
                d.line([m, m + a, m, m + b], fill=col, width=w)
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    os.makedirs(a.dir + "/img2", exist_ok=True)
    rows = list(csv.DictReader(open(a.dir + "/points_key.csv")))
    if a.only:
        rows = [r for r in rows if r["id"] in a.only.split(",")]
    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1")
    ids = sorted({r[k] for r in rows for k in ("s2_id", "dry_id")})
    items = {i.id: i for i in cat.search(collections=["sentinel-2-l2a"], ids=ids).items()}
    assert set(ids) <= set(items)

    def one(r):
        out = f"{a.dir}/img2/{r['id']}.webp"
        if os.path.exists(out) and not a.only:
            return
        for n in range(4):
            try:
                lon, lat = float(r["lon"]), float(r["lat"])
                f, g = view(items[r["s2_id"]], lon, lat), view(items[r["dry_id"]], lon, lat)
                break
            except Exception as e:  # network reads fail now and then
                local.__dict__.pop("ds", None)
                err = e
        else:
            print("FAILED", r["id"], err, flush=True)
            return
        im = Image.new("RGB", (3 * T + 2 * G, 2 * T + G))
        for i, t in enumerate(tile(v, k, w) for v in (f, g) for k, w in ((TC, 0), (SW, 0), (SW, 1))):
            im.paste(t, ((i % 3) * (T + G), (i // 3) * (T + G)))
        im.save(out, "WEBP", quality=80)

    rows.sort(key=lambda r: (r["s2_id"], r["dry_id"]))  # threads keep their open files
    with ThreadPoolExecutor(12) as ex:
        list(ex.map(one, rows))
    print("pictures", len([f for f in os.listdir(a.dir + "/img2") if f.endswith(".webp")]))


if __name__ == "__main__":
    main()
