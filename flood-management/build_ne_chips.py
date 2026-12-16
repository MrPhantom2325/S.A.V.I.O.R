"""Build North-East India training chips: real Sentinel-1 scenes + real Copernicus GFM labels.

Why: the Sen1Floods11-trained ensemble over-predicts on the 6 July 2024 Assam scene (water IoU
0.40 against GFM; results/flood/phase1/assam2024/README.md). These chips let it be fine-tuned on
the region it is used in (North-East India), on inputs made exactly the way inference makes them.
Nothing is synthetic: every chip is a real acquisition and its real GFM product.

Inputs per chip (512 x 512, ~10 m, EPSG:4326, the grid test_custom_s1.py --bbox uses):
    VV, VH   Sentinel-1 GRD from Microsoft Planetary Computer, calibrated to sigma0 dB and
             geocoded with test_custom_s1 / geocode (the inference code path).
             Stored as int16 = round(dB * 100), nodata -32768, to keep the dataset small.
Label (Copernicus GFM, EODC STAC, 20 m, nearest-resampled), int16:
    1  GFM observed water (flood + permanent)     -> matches Sen1Floods11 "water"
    0  not water
   -1  ignore: GFM exclusion mask (shadow, urban, dense vegetation ...) or no data

Splits are by year so test events are never seen in training:
    2022              -> test (whole season held out)
    2019-21, 2023     -> train, with ~10 % of the scenes (whole scenes) as val
    2024              -> not used (the Assam 6 July 2024 case study)
and no chip from any year may overlap the case-study window.

Output (read by sen1floods11.ChipFolderDataset):
    OUT/S1/<id>.tif  OUT/Label/<id>.tif  OUT/splits/{train,val,test}.csv  OUT/chips.csv

    python build_ne_chips.py --out data/ne_chips --years 2019 --per-scene 8 --max-scenes-per-year 12
    python build_ne_chips.py --out data/ne_chips --dry-run      # list the scenes only
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import shutil
import sys
import urllib.request
from datetime import datetime, timedelta

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import Resampling, reproject

GFM_STAC = "https://stac.eodc.eu/api/v1/search"
PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"

# North-East India study region (Varun, 16 Dec 2026): Brahmaputra valley and Barak valley
REGIONS = {
    "brahmaputra": (89.8, 25.7, 95.8, 27.9),
    "barak": (92.3, 24.3, 93.4, 25.2),
}
CASE_STUDY = (92.729404, 26.497426, 93.030519, 26.762699)   # Assam 6 July 2024, never trained on
SEASONS = {"monsoon": ("06-01", "09-30"), "dry": ("01-01", "03-31")}
TEST_YEARS = {2022}
CHIP_PX, PX_M = 512, 10.0
DB_SCALE, DB_NODATA = 100.0, -32768


def _post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def gfm_items(bbox, start: str, end: str) -> list[dict]:
    out, body = [], {"collections": ["GFM"], "bbox": list(bbox), "limit": 200,
                     "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z"}
    for _ in range(50):
        r = _post(GFM_STAC, body)
        out += r["features"]
        nxt = [l for l in r.get("links", []) if l.get("rel") == "next"]
        if not nxt or not r["features"] or "body" not in nxt[0]:
            break
        body = nxt[0]["body"]
    return out


def s1_scene_for(dt: str, bbox) -> str | None:
    """The dual-pol GRD scene whose acquisition start is the GFM item's datetime."""
    t = datetime.fromisoformat(dt.replace("Z", "+00:00"))
    r = _post(PC_STAC, {"collections": ["sentinel-1-grd"], "bbox": list(bbox), "limit": 5,
                        "datetime": f"{(t - timedelta(seconds=2)):%Y-%m-%dT%H:%M:%SZ}/"
                                    f"{(t + timedelta(seconds=2)):%Y-%m-%dT%H:%M:%SZ}"})
    ids = [f["id"] for f in r["features"] if "_1SDV_" in f["id"]]
    return ids[0] if ids else None


def chip_bbox(lon: float, lat: float):
    res_lat, res_lon = PX_M / 111320.0, PX_M / (111320.0 * math.cos(math.radians(lat)))
    w, n = lon - CHIP_PX * res_lon / 2, lat + CHIP_PX * res_lat / 2
    return (w, n - CHIP_PX * res_lat, w + CHIP_PX * res_lon, n), res_lat, res_lon


def overlaps(a, b) -> bool:
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def inside(a, b) -> bool:
    return a[0] >= b[0] and a[1] >= b[1] and a[2] <= b[2] and a[3] <= b[3]


def gfm_label(item: dict, bb, res_lat, res_lon) -> np.ndarray:
    """GFM water / exclusion on the chip grid -> int16 label (1 water, 0 dry, -1 ignore)."""
    tr = from_origin(bb[0], bb[3], res_lon, res_lat)
    lay = {}
    for k in ("ensemble_water_extent", "exclusion_mask"):
        dst = np.full((CHIP_PX, CHIP_PX), 255, np.uint8)
        with rasterio.open("/vsicurl/" + item["assets"][k]["href"]) as src:
            reproject(rasterio.band(src, 1), dst, src_nodata=255, dst_transform=tr,
                      dst_crs="EPSG:4326", dst_nodata=255, resampling=Resampling.nearest)
        lay[k] = dst
    lab = np.where(lay["ensemble_water_extent"] == 1, 1, 0).astype(np.int16)
    lab[(lay["ensemble_water_extent"] == 255) | (lay["exclusion_mask"] == 1)] = -1
    return lab


class Scene:
    """One GRD scene read remotely; calibrate + geocode a small bbox exactly as inference does."""

    def __init__(self, scene_id: str, cache: str):
        import fetch_s1_pc
        import geocode
        from test_custom_s1 import find_polarization_files
        self.safe = fetch_s1_pc.fetch(scene_id, cache, remote=True)
        lines, pixels, lats, lons = geocode.parse_geolocation_grid(geocode.find_annotation_xml(self.safe))
        self.il, self.ip = geocode.build_inverse_interpolator(lines, pixels, lats, lons)
        # scene footprint from the geolocation grid: candidate chip centres are drawn inside it
        # (a GFM tile is 300 km and mostly outside one 250 km-wide, ~170 km-long GRD slice)
        self.ll = np.column_stack([np.asarray(lons, float).ravel(), np.asarray(lats, float).ravel()])
        self.bbox = (self.ll[:, 0].min(), self.ll[:, 1].min(), self.ll[:, 0].max(), self.ll[:, 1].max())
        with rasterio.open(find_polarization_files(self.safe, "vv")[0]) as ds:
            self.H, self.W = ds.height, ds.width

    def db_on(self, bb, res_lat, res_lon, margin: int = 64):
        import geocode
        from test_custom_s1 import calibrate_safe_band
        w, s, e, n = bb
        qy, qx = np.meshgrid(np.linspace(s, n, 9), np.linspace(w, e, 9), indexing="ij")
        q = np.column_stack([qy.ravel(), qx.ravel()])
        ql, qp = self.il(q), self.ip(q)
        if np.isnan(ql).any() or np.isnan(qp).any():
            return None                                   # chip not fully inside the scene
        win = (max(int(ql.min()) - margin, 0), min(int(math.ceil(ql.max())) + margin, self.H),
               max(int(qp.min()) - margin, 0), min(int(math.ceil(qp.max())) + margin, self.W))
        if win[1] - win[0] < 64 or win[3] - win[2] < 64:
            return None
        out = []
        for pol in ("vv", "vh"):
            db = calibrate_safe_band(self.safe, pol, win)
            g = geocode.geocode_image(db, lambda p: self.il(p) - win[0], lambda p: self.ip(p) - win[2],
                                      CHIP_PX, CHIP_PX, res_lat, res_lon, s, n, w, e, order=1)
            out.append(np.asarray(g, np.float32)[:CHIP_PX, :CHIP_PX])
        return out


def write_tif(path, arr, bb, res_lat, res_lon, nodata):
    prof = {"driver": "GTiff", "height": CHIP_PX, "width": CHIP_PX, "count": arr.shape[0],
            "dtype": "int16", "crs": "EPSG:4326", "transform": from_origin(bb[0], bb[3], res_lon, res_lat),
            "compress": "deflate", "predictor": 2, "nodata": nodata}
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(arr.astype(np.int16))


def to_db100(a: np.ndarray) -> np.ndarray:
    return np.where(np.isfinite(a), np.round(np.clip(a, -60, 30) * DB_SCALE), DB_NODATA)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="data/ne_chips")
    ap.add_argument("--years", type=int, nargs="+", default=[2019, 2020, 2021, 2022, 2023])
    ap.add_argument("--seasons", nargs="+", default=["monsoon", "dry"], choices=list(SEASONS))
    ap.add_argument("--max-scenes-per-year", type=int, default=12,
                    help="per year and region for the monsoon; the dry season gets a third")
    ap.add_argument("--per-scene", type=int, default=8, help="chips kept per scene")
    ap.add_argument("--tries", type=int, default=120, help="candidate centres tried per scene")
    ap.add_argument("--val-share", type=float, default=0.1)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true", help="list scenes only")
    args = ap.parse_args()
    rng = random.Random(args.seed)
    for d in ("S1", "Label", "splits", "_safe"):
        os.makedirs(os.path.join(args.out, d), exist_ok=True)
    log_path = os.path.join(args.out, "chips.csv")
    cols = ["id", "scene", "gfm_item", "region", "season", "year", "split", "lon", "lat",
            "water_share", "ignore_share"]
    done = set()
    if os.path.exists(log_path):                     # resumable: skip scenes already processed
        with open(log_path) as f:
            done = {r["scene"] for r in csv.DictReader(f)}
        done |= set(open(os.path.join(args.out, "scenes_done.txt")).read().split()) \
            if os.path.exists(os.path.join(args.out, "scenes_done.txt")) else set()
    new_log = not os.path.exists(log_path)
    log = open(log_path, "a", newline="")
    wr = csv.DictWriter(log, fieldnames=cols)
    if new_log and not args.dry_run:
        wr.writeheader()
    done_f = open(os.path.join(args.out, "scenes_done.txt"), "a")

    for year in args.years:
        for season in args.seasons:
            a, b = SEASONS[season]
            cap = args.max_scenes_per_year if season == "monsoon" else max(1, args.max_scenes_per_year // 3)
            for region, rbb in REGIONS.items():
                by_time = {}
                for it in gfm_items(rbb, f"{year}-{a}", f"{year}-{b}"):
                    by_time.setdefault(it["properties"]["datetime"], []).append(it)
                times = sorted(by_time)
                rng.shuffle(times)
                print(f"{year} {season:7s} {region:11s}: {len(times)} acquisitions, using up to {cap}",
                      flush=True)
                used = 0
                for t in times:
                    if used >= cap:
                        break
                    scene_id = s1_scene_for(t, rbb)
                    if scene_id is None or scene_id in done:
                        continue
                    used += 1
                    if args.dry_run:
                        print("   ", t, scene_id, len(by_time[t]), "GFM tile(s)")
                        continue
                    split = "test" if year in TEST_YEARS else ("val" if rng.random() < args.val_share else "train")
                    try:
                        sc = Scene(scene_id, os.path.join(args.out, "_safe"))
                    except Exception as ex:                      # noqa: BLE001
                        print(f"    {scene_id}: skipped ({ex})", flush=True)
                        continue
                    kept = 0
                    for _ in range(args.tries):
                        if kept >= args.per_scene:
                            break
                        sb = sc.bbox
                        box = (max(sb[0], rbb[0]), max(sb[1], rbb[1]), min(sb[2], rbb[2]), min(sb[3], rbb[3]))
                        if box[0] >= box[2] or box[1] >= box[3]:
                            break                                # scene does not reach the region
                        lo, la = rng.uniform(box[0], box[2]), rng.uniform(box[1], box[3])
                        cover = [i for i in by_time[t] if i["bbox"][0] <= lo <= i["bbox"][2]
                                 and i["bbox"][1] <= la <= i["bbox"][3]]
                        if not cover:
                            continue
                        it = cover[0]
                        bb, res_lat, res_lon = chip_bbox(lo, la)
                        if overlaps(bb, CASE_STUDY) or not inside(bb, rbb):
                            continue
                        try:
                            lab = gfm_label(it, bb, res_lat, res_lon)
                        except Exception:                        # noqa: BLE001
                            continue
                        ign, wat = float((lab == -1).mean()), float((lab == 1).mean())
                        if ign > 0.4 or (wat < 0.02 and rng.random() > 0.3):
                            continue                             # keep some all-dry chips, not most
                        try:
                            got = sc.db_on(bb, res_lat, res_lon)
                        except Exception:                        # noqa: BLE001
                            got = None
                        if got is None or np.isfinite(got[0]).mean() < 0.95:
                            continue
                        vv, vh = got
                        lab[~np.isfinite(vv) | ~np.isfinite(vh)] = -1
                        cid = f"NE_{scene_id[17:32]}_{kept}"
                        write_tif(os.path.join(args.out, "S1", cid + ".tif"),
                                  np.stack([to_db100(vv), to_db100(vh)]), bb, res_lat, res_lon, DB_NODATA)
                        write_tif(os.path.join(args.out, "Label", cid + ".tif"), lab[None], bb,
                                  res_lat, res_lon, -1)
                        wr.writerow({"id": cid, "scene": scene_id, "gfm_item": it["id"], "region": region,
                                     "season": season, "year": year, "split": split,
                                     "lon": round(lo, 5), "lat": round(la, 5),
                                     "water_share": round(wat, 4), "ignore_share": round(ign, 4)})
                        log.flush()
                        kept += 1
                    print(f"    {scene_id} -> {kept} chips ({split})", flush=True)
                    done.add(scene_id)
                    done_f.write(scene_id + "\n"); done_f.flush()
                    shutil.rmtree(sc.safe, ignore_errors=True)   # annotations + VRTs only
    log.close()
    if not args.dry_run:
        write_splits(args.out)


def write_splits(out: str):
    rows = list(csv.DictReader(open(os.path.join(out, "chips.csv"))))
    for sp in ("train", "val", "test"):
        with open(os.path.join(out, "splits", f"{sp}.csv"), "w", newline="") as f:
            w = csv.writer(f)
            for r in rows:
                if r["split"] == sp:
                    w.writerow([f"S1/{r['id']}.tif", f"Label/{r['id']}.tif"])
        print(f"{sp}: {sum(r['split'] == sp for r in rows)} chips")


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
