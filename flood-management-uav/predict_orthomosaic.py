#!/usr/bin/env python3
"""
Georeferenced UAV flood mapping: run pipeline.py over a drone orthomosaic.

pipeline.py works on a single photo in pixel space. To put its results on the
routing map (../Clustering), this script takes a georeferenced orthomosaic
GeoTIFF (ODM / Pix4D / DroneDeploy / OpenAerialMap export), cuts it into frames
covering about the same ground as a FloodNet training photo (--frame-m, ~60 m:
the segmentor squeezes each frame to 512 px, so the ground scale must match),
runs the detector + segmentor on each, and writes:

    <out>/<id>_disaster_map.tif   uint8, the mosaic's grid and CRS:
                                  0 dry, 1 flood (water / flooded road / flooded
                                  building), 2 pool, 255 no imagery
    <out>/<id>_assets.geojson     every detected building / vehicle as an EPSG:4326
                                  polygon with its impact status and triage rank
    <out>/<id>_report.json        totals over the whole mosaic

Each frame is read with a margin of context and only its core is kept, so a
building on a frame edge is assessed once, with the water around it in view.

Then, in ../Clustering:

    python sar_scenes.py ingest ../flood-management-uav/outputs/<id>_disaster_map.tif \
        --name "Place, date" --stride-m 30 \
        --assets ../flood-management-uav/outputs/<id>_assets.geojson

Usage:
    python predict_orthomosaic.py --ortho flight.tif [--frame-m 60] [--config config.yaml]
"""

import argparse
import json
import math
import os

import numpy as np
import rasterio
from rasterio.warp import transform_geom
from rasterio.windows import Window

POOL_CLASS = 8                 # flood_mask (pipeline) = Building Flooded | Road Flooded | Water
MARGIN_FRAC = 0.15             # context read around each frame, then discarded


def _frame_px(ds, frame_m):
    """Frame side in pixels covering frame_m metres of ground."""
    res_x = abs(ds.transform.a)
    if ds.crs is not None and ds.crs.is_geographic:
        lat = (ds.bounds.top + ds.bounds.bottom) / 2
        res_x *= 111_320.0 * math.cos(math.radians(lat))
    return max(256, int(round(frame_m / res_x))), res_x


def _classes(pred_mask, flood_mask):
    out = np.zeros(pred_mask.shape, np.uint8)
    out[flood_mask.astype(bool)] = 1
    out[pred_mask == POOL_CLASS] = 2
    return out


def run(ortho, out_dir, pipeline, frame_m=60.0):
    """Process an orthomosaic with an already-built UAVFloodMappingPipeline."""
    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(ortho))[0]
    map_path = os.path.join(out_dir, f"{stem}_disaster_map.tif")
    assets_path = os.path.join(out_dir, f"{stem}_assets.geojson")
    report_path = os.path.join(out_dir, f"{stem}_report.json")

    with rasterio.open(ortho) as ds:
        if ds.crs is None:
            raise SystemExit(f"{ortho} has no CRS - export the orthomosaic as a georeferenced GeoTIFF")
        if ds.count < 3:
            raise SystemExit(f"{ortho} has {ds.count} band(s); need RGB")
        core, gsd = _frame_px(ds, frame_m)
        margin = int(core * MARGIN_FRAC)
        n_rows, n_cols = math.ceil(ds.height / core), math.ceil(ds.width / core)
        print(f"Orthomosaic {ds.width} x {ds.height} px @ {gsd * 100:.1f} cm -> "
              f"{n_rows * n_cols} frames of {core} px (~{frame_m:.0f} m)")

        profile = {"driver": "GTiff", "count": 1, "dtype": "uint8", "nodata": 255,
                   "width": ds.width, "height": ds.height, "crs": ds.crs,
                   "transform": ds.transform, "compress": "deflate", "tiled": True,
                   "blockxsize": 256, "blockysize": 256, "BIGTIFF": "IF_SAFER"}
        features = []
        totals = {"frames": 0, "flood_px": 0, "valid_px": 0,
                  "buildings": {}, "vehicles": {}, "severed_frames": 0}
        with rasterio.open(map_path, "w", **profile) as dst:
            for fr in range(n_rows):
                for fc in range(n_cols):
                    r, c = fr * core, fc * core
                    h, w = min(core, ds.height - r), min(core, ds.width - c)
                    r0, c0 = max(0, r - margin), max(0, c - margin)
                    r1, c1 = min(ds.height, r + h + margin), min(ds.width, c + w + margin)
                    win = Window(c0, r0, c1 - c0, r1 - r0)
                    inner = (slice(r - r0, r - r0 + h), slice(c - c0, c - c0 + w))
                    valid = ds.read_masks(1, window=win) > 0
                    if not valid[inner].any():
                        dst.write(np.full((h, w), 255, np.uint8), 1, window=Window(c, r, w, h))
                        continue
                    rgb = np.moveaxis(ds.read([1, 2, 3], window=win), 0, -1)
                    if rgb.dtype != np.uint8:      # 16-bit / float exports -> 8-bit
                        hi = np.percentile(rgb[valid], 99.5) or 1
                        rgb = np.clip(rgb.astype(np.float32) / hi * 255, 0, 255).astype(np.uint8)
                    res = pipeline.process_image(np.ascontiguousarray(rgb), output_dir=None, save_vis=False)

                    cls = _classes(res["pred_mask"], res["flood_mask"])
                    cls[~valid] = 255
                    dst.write(cls[inner], 1, window=Window(c, r, w, h))
                    totals["frames"] += 1
                    totals["flood_px"] += int((cls[inner] == 1).sum())
                    totals["valid_px"] += int(valid[inner].sum())
                    totals["severed_frames"] += bool(res["report"]["road_corridor_status"]["corridor_severed"])

                    tr = ds.window_transform(win)
                    for a in res["assets"]:
                        x1, y1, x2, y2 = a["box"]
                        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                        # keep each asset once: in the frame whose core holds its centre
                        if not (inner[1].start <= cx < inner[1].stop and inner[0].start <= cy < inner[0].stop):
                            continue
                        ring = [tr * (x1, y1), tr * (x2, y1), tr * (x2, y2), tr * (x1, y2), tr * (x1, y1)]
                        geom = transform_geom(ds.crs, "EPSG:4326",
                                              {"type": "Polygon", "coordinates": [ring]})
                        kind = "buildings" if a["class_name"].lower().startswith("build") else "vehicles"
                        totals[kind][a["impact_status"]] = totals[kind].get(a["impact_status"], 0) + 1
                        features.append({"type": "Feature", "geometry": geom, "properties": {
                            "class_name": a["class_name"], "impact_status": a["impact_status"],
                            "priority_rank": a["priority_rank"], "confidence": round(a["confidence"], 3),
                            "submergence_ratio": a["submergence_ratio"]}})
                    print(f"  frame {fr * n_cols + fc + 1}/{n_rows * n_cols}: "
                          f"{len(features)} assets so far", end="\r")

    with open(assets_path, "w") as f:
        json.dump({"type": "FeatureCollection", "features": features}, f)
    totals["flood_fraction"] = round(totals["flood_px"] / max(1, totals["valid_px"]), 4)
    with open(report_path, "w") as f:
        json.dump(totals, f, indent=2)
    print(f"\n  flood {totals['flood_fraction'] * 100:.1f}% of the imaged area; "
          f"buildings {totals['buildings']}; vehicles {totals['vehicles']}")
    print(f"  wrote {map_path}\n        {assets_path}\n        {report_path}")
    print("\nNext - priority zones and evacuation routes:\n"
          f"  cd ../Clustering && python sar_scenes.py ingest {os.path.abspath(map_path)} "
          f"--name \"<place, date>\" --stride-m 30 --assets {os.path.abspath(assets_path)}")
    return map_path, assets_path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ortho", required=True, help="georeferenced RGB orthomosaic GeoTIFF")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--frame-m", type=float, default=60.0,
                    help="ground width of one frame (FloodNet photos cover ~60 m)")
    ap.add_argument("--output-dir", default="outputs")
    a = ap.parse_args()
    from pipeline import UAVFloodMappingPipeline     # heavy: torch, ultralytics, cv2
    run(a.ortho, a.output_dir, UAVFloodMappingPipeline(config_path=a.config), a.frame_m)


if __name__ == "__main__":
    main()
