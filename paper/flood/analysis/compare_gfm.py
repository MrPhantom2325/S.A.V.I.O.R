"""Compare our flood map with the Copernicus Global Flood Monitoring (GFM) product.

GFM (Copernicus Emergency Management Service, run by EODC) maps flood extent from the same
Sentinel-1 acquisitions with an ensemble of three independent algorithms (DLR, LIST, TU Wien).
It is an independent *method* on the same radar scene, not independent data, so agreement says
the segmentation is sound; it does not validate the radar itself. The layers are public on the
EODC STAC catalogue (https://stac.eodc.eu/api/v1, collection "GFM"), no account needed.

Our map: the *_disaster_map_geo.tif from test_custom_s1.py --bbox
    0 dry, 1 active flood, 2 permanent water (pre-flood scene), 255 steep terrain / no data
GFM layers used (EPSG:27703 Equi7 Asia, 20 m):
    ensemble_flood_extent   1 flood, 0 not flooded, 255 no data
    ensemble_water_extent   1 observed water (flood + permanent), 0 not water
    reference_water_mask    1 permanent / seasonal reference water
    exclusion_mask          1 pixels GFM cannot classify (radar shadow, urban, dense forest ...)

Compared on pixels both maps classify (ours != 255, GFM not excluded, GFM not no-data), after
nearest-neighbour resampling of GFM to our 10 m grid. GFM is treated as the reference for
precision / recall.

    python compare_gfm.py --ours <..._disaster_map_geo.tif> --time 2024-07-06T11:49:08Z \\
        --out-dir results/flood/phase1/assam2024
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject

STAC = "https://stac.eodc.eu/api/v1/search"
LAYERS = ("ensemble_flood_extent", "ensemble_water_extent", "reference_water_mask", "exclusion_mask")


def find_items(bbox, time_iso: str, window_s: int = 60) -> list[dict]:
    t = datetime.fromisoformat(time_iso.replace("Z", "+00:00")).astimezone(timezone.utc)
    lo, hi = t - timedelta(seconds=window_s), t + timedelta(seconds=window_s)
    body = {"collections": ["GFM"], "bbox": list(bbox), "limit": 50,
            "datetime": f"{lo:%Y-%m-%dT%H:%M:%SZ}/{hi:%Y-%m-%dT%H:%M:%SZ}"}
    req = urllib.request.Request(STAC, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)["features"]


def gfm_on_grid(items: list[dict], layer: str, shape, transform, crs) -> np.ndarray:
    """Mosaic one GFM layer from all items onto our grid (255 where no item covers)."""
    out = np.full(shape, 255, np.uint8)
    for it in items:
        if layer not in it["assets"]:  # some items ship without a layer (seen: no exclusion_mask, barak 20250612)
            continue
        tmp = np.full(shape, 255, np.uint8)
        with rasterio.open("/vsicurl/" + it["assets"][layer]["href"]) as src:
            nod = src.nodata if src.nodata is not None else 255
            reproject(rasterio.band(src, 1), tmp, src_nodata=nod, dst_transform=transform,
                      dst_crs=crs, dst_nodata=255, resampling=Resampling.nearest)
        fill = (out == 255) & (tmp != 255)
        out[fill] = tmp[fill]
    return out


def scores(pred: np.ndarray, ref: np.ndarray, px_km2: float) -> dict:
    tp = int((pred & ref).sum()); fp = int((pred & ~ref).sum()); fn = int((~pred & ref).sum())
    nan = float("nan")
    return {"iou": tp / (tp + fp + fn) if tp + fp + fn else nan,
            "f1": 2 * tp / (2 * tp + fp + fn) if tp + fp + fn else nan,
            "precision_vs_gfm": tp / (tp + fp) if tp + fp else nan,
            "recall_vs_gfm": tp / (tp + fn) if tp + fn else nan,
            "ours_km2": (tp + fp) * px_km2, "gfm_km2": (tp + fn) * px_km2,
            "agree_km2": tp * px_km2, "tp": tp, "fp": fp, "fn": fn}


def compare(ours: np.ndarray, g: dict, px_km2: float) -> tuple[dict, np.ndarray]:
    valid = (ours != 255) & (g["ensemble_flood_extent"] != 255) & (g["exclusion_mask"] != 1)
    o_flood, o_water = ours == 1, np.isin(ours, (1, 2))
    gf, gw, gref = (g["ensemble_flood_extent"] == 1), (g["ensemble_water_extent"] == 1), \
        (g["reference_water_mask"] == 1)
    res = {
        "valid_km2": float(valid.sum() * px_km2), "valid_share": float(valid.mean()),
        "gfm_excluded_share": float((g["exclusion_mask"] == 1).mean()),
        # compared pixels where no GFM item had an exclusion mask (counted as not excluded)
        "no_exclusion_info_share_of_compared": float((valid & (g["exclusion_mask"] == 255)).sum() / max(valid.sum(), 1)),
        "flood": scores(o_flood[valid], gf[valid], px_km2),
        "all_water": scores(o_water[valid], gw[valid], px_km2),
        # disagreement on "new flood vs permanent": our flood on GFM reference water,
        # and our permanent water that GFM calls flood
        "ours_flood_on_gfm_reference_km2": float((o_flood & gref & valid).sum() * px_km2),
        "ours_permanent_on_gfm_flood_km2": float(((ours == 2) & gf & valid).sum() * px_km2),
    }
    # agreement map: 0 both dry, 1 both flood, 2 ours only, 3 GFM only,
    # 4 our permanent water that GFM sees as non-flood water, 255 not compared
    agree = np.full(ours.shape, 255, np.uint8)
    agree[valid & ~o_water & ~gw] = 0
    agree[valid & o_flood & gf] = 1
    agree[valid & o_flood & ~gf] = 2
    agree[valid & ~o_flood & gf] = 3
    agree[valid & (ours == 2) & gw & ~gf] = 4
    return res, agree


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ours", required=True, help="*_disaster_map_geo.tif")
    ap.add_argument("--time", required=True, help="acquisition start of the post-flood scene (ISO, UTC)")
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--tag", default="assam2024")
    args = ap.parse_args()

    with rasterio.open(args.ours) as src:
        ours = src.read(1); transform, crs, b = src.transform, src.crs, src.bounds
    lat = np.deg2rad((b.top + b.bottom) / 2)          # EPSG:4326 grid: pixel area at the centre
    px_km2 = abs(transform.a) * 111.320 * np.cos(lat) * abs(transform.e) * 110.574
    items = find_items((b.left, b.bottom, b.right, b.top), args.time)
    if not items:
        raise SystemExit("no GFM item for that time and place")
    print(f"{len(items)} GFM item(s): " + ", ".join(i["id"] for i in items))
    g = {k: gfm_on_grid(items, k, ours.shape, transform, crs) for k in LAYERS}

    res, agree = compare(ours, g, px_km2)
    res = {"items": [i["id"] for i in items], "ours": os.path.basename(args.ours), **res}
    print(f"compared on {res['valid_share'] * 100:.1f}% of the window ({res['valid_km2']:.0f} km2); "
          f"GFM excludes {res['gfm_excluded_share'] * 100:.1f}%")
    for k in ("flood", "all_water"):
        s = res[k]
        print(f"  {k:9s} IoU {s['iou']:.3f}  F1 {s['f1']:.3f}  precision {s['precision_vs_gfm']:.3f}  "
              f"recall {s['recall_vs_gfm']:.3f}  ours {s['ours_km2']:.0f} km2  GFM {s['gfm_km2']:.0f} km2")
    print(f"  our flood on GFM reference water: {res['ours_flood_on_gfm_reference_km2']:.0f} km2; "
          f"our permanent water that GFM calls flood: {res['ours_permanent_on_gfm_flood_km2']:.0f} km2")

    os.makedirs(args.out_dir, exist_ok=True)
    out = os.path.join(args.out_dir, f"gfm_comparison_{args.tag}.json")
    with open(out, "w") as f:
        json.dump(res, f, indent=1)
    prof = {"driver": "GTiff", "height": ours.shape[0], "width": ours.shape[1], "count": 1,
            "dtype": "uint8", "crs": crs, "transform": transform, "nodata": 255, "compress": "deflate"}
    with rasterio.open(os.path.join(args.out_dir, f"gfm_agreement_{args.tag}.tif"), "w", **prof) as dst:
        dst.write(agree, 1)
    print("wrote", out)


if __name__ == "__main__":
    main()
