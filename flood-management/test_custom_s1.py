#!/usr/bin/env python3
"""
End-to-End Testing Pipeline for Raw Sentinel-1 (.SAFE / .zip) from NASA Earthdata.

Does NOT require ESA SNAP. Automatically performs:
  1. Extraction of raw measurement TIFFs & calibration XMLs for VV + VH.
  2. Radiometric calibration (DN -> Sigma0 dB) and thermal noise removal.
  3. Sliding-window U-Net flood inference with Hann window blending.
  4. DEM slope masking (> 5.0 deg) to eliminate mountain radar shadows.
  5. Permanent water separation (if pre-flood scene provided).
  6. Exports multi-class Disaster Map GeoTIFF and high-res visualization figure.

Usage:
    uv run python test_custom_s1.py --post-flood data/S1A_...20240706...SAFE
    uv run python test_custom_s1.py --post-flood data/post.SAFE --pre-flood data/pre.SAFE
"""

import argparse
import glob
import math
import os
import sys
import time
import xml.etree.ElementTree as ET
import zipfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.transform import from_origin
from scipy.interpolate import RegularGridInterpolator
from scipy.signal.windows import hann
import torch

from cnn_model import UNet
from postprocess import compute_terrain_slope, fetch_dem_for_raster, generate_disaster_response_map
from sen1floods11 import normalize_s1_band


# ---------------------------------------------------------------------------
# 1. SAFE Helpers & Radiometric Calibration
# ---------------------------------------------------------------------------
def ensure_extracted_safe(path: str) -> str:
    """If path is a .zip file, extract it to a .SAFE folder and return its directory."""
    if path.endswith(".zip"):
        extract_dir = os.path.dirname(path) or "."
        print(f"Extracting zip archive '{path}'...")
        with zipfile.ZipFile(path, "r") as zip_ref:
            zip_ref.extractall(extract_dir)
        safe_dirs = glob.glob(os.path.join(extract_dir, "*.SAFE"))
        if not safe_dirs:
            raise FileNotFoundError(f"No .SAFE folder found inside {path}")
        return safe_dirs[0]
    return path


def find_polarization_files(safe_dir: str, pol: str):
    """Find measurement TIFF, calibration XML, and noise XML for a polarization (vv or vh)."""
    pol_lower = pol.lower()
    tiffs = glob.glob(os.path.join(safe_dir, "measurement", f"*{pol_lower}*.tiff")) + \
            glob.glob(os.path.join(safe_dir, "measurement", f"*{pol_lower}*.tif")) + \
            glob.glob(os.path.join(safe_dir, "measurement", f"*{pol_lower}*.vrt"))   # fetch_s1_pc.py --remote
    if not tiffs:
        raise FileNotFoundError(f"No {pol.upper()} measurement TIFF found in {safe_dir}/measurement/")

    cal_xmls = glob.glob(os.path.join(safe_dir, "annotation", "calibration", f"calibration-*{pol_lower}*.xml"))
    noise_xmls = glob.glob(os.path.join(safe_dir, "annotation", "calibration", f"noise-*{pol_lower}*.xml"))

    cal_xml = cal_xmls[0] if cal_xmls else None
    noise_xml = noise_xmls[0] if noise_xmls else None
    return tiffs[0], cal_xml, noise_xml


def parse_xml_lut(xml_path: str, list_tag: str, possible_tags: list):
    """Parse calibration or noise LUT vectors from Sentinel-1 XML supporting multiple schema versions."""
    if not xml_path or not os.path.exists(xml_path):
        return None, None, None
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
        vlist = root.find(f".//{list_tag}")
        if vlist is None:
            return None, None, None

        lines = []
        pixels = None
        values = []
        for vec in vlist:
            line_elem = vec.find("line")
            if line_elem is None or not line_elem.text:
                continue
            line_val = float(line_elem.text)

            pix_elem = vec.find("pixel")
            if pix_elem is None or not pix_elem.text:
                continue
            pix_vals = np.array([float(x) for x in pix_elem.text.split()], dtype=np.float64)
            if pixels is None:
                pixels = pix_vals

            val_elem = None
            for tag in possible_tags:
                elem = vec.find(tag)
                if elem is not None and elem.text:
                    val_elem = elem
                    break
            if val_elem is None or not val_elem.text:
                continue

            val_vals = np.array([float(x) for x in val_elem.text.split()], dtype=np.float64)
            if len(val_vals) != len(pixels):
                continue
            lines.append(line_val)
            values.append(val_vals)

        if not lines or pixels is None or not values:
            return None, None, None

        return np.array(lines, dtype=np.float64), pixels, np.array(values, dtype=np.float64)
    except Exception as e:
        print(f"    [Warning] XML parse warning for {list_tag}: {e}")
        return None, None, None


def interpolate_lut(lines, pixels, values, n_lines, n_pixels, row0=0, col0=0):
    """Interpolate 2D LUT to raster dimensions (a window starting at row0, col0)."""
    interp = RegularGridInterpolator(
        (lines, pixels), values, method="linear", bounds_error=False, fill_value=None
    )
    LL, PP = np.meshgrid(np.arange(row0, row0 + n_lines, dtype=np.float64),
                         np.arange(col0, col0 + n_pixels, dtype=np.float64), indexing="ij")
    points = np.column_stack([LL.ravel(), PP.ravel()])
    return interp(points).reshape(n_lines, n_pixels).astype(np.float32)


def calibrate_safe_band(safe_dir: str, pol: str, window=None) -> np.ndarray:
    """Read and radiometrically calibrate a Sentinel-1 polarization band to dB.

    window: (row0, row1, col0, col1) in the scene's radar geometry, or None for all of it.
    """
    tiff_path, cal_xml, noise_xml = find_polarization_files(safe_dir, pol)
    print(f"  Calibrating {pol.upper()} from {os.path.basename(tiff_path)}...")

    row0 = col0 = 0
    with rasterio.open(tiff_path) as ds:
        if window is None:
            dn = ds.read(1).astype(np.float32)
        else:
            from rasterio.windows import Window
            row0, row1, col0, col1 = window
            dn = ds.read(1, window=Window(col0, row0, col1 - col0, row1 - row0)).astype(np.float32)

    n_lines, n_pixels = dn.shape

    if cal_xml:
        c_lines, c_pixels, c_vals = parse_xml_lut(cal_xml, "calibrationVectorList", ["sigmaNought", "betaNought", "gamma"])
        if c_lines is not None:
            cal_lut = interpolate_lut(c_lines, c_pixels, c_vals, n_lines, n_pixels, row0, col0)
        else:
            cal_lut = np.ones((n_lines, n_pixels), dtype=np.float32)
    else:
        cal_lut = np.ones((n_lines, n_pixels), dtype=np.float32)

    if noise_xml:
        n_lines_lut, n_pixels_lut, n_vals = parse_xml_lut(noise_xml, "noiseRangeVectorList", ["noiseRangeLut", "noiseRangeLinearValue", "noiseLut"])
        if n_lines_lut is not None:
            noise_lut = interpolate_lut(n_lines_lut, n_pixels_lut, n_vals, n_lines, n_pixels, row0, col0)
        else:
            noise_lut = np.zeros((n_lines, n_pixels), dtype=np.float32)
    else:
        noise_lut = np.zeros((n_lines, n_pixels), dtype=np.float32)

    power = np.maximum(dn**2 - noise_lut, 0.0) / (cal_lut**2 + 1e-7)
    db = 10.0 * np.log10(np.maximum(power, 1e-6))
    return np.clip(db, -35.0, 0.0).astype(np.float32)


# ---------------------------------------------------------------------------
# 2. Sliding Window Inference with 2D Hann Blending & TTA
# ---------------------------------------------------------------------------
def get_hann_window_2d(patch_size: int = 512) -> np.ndarray:
    """Create a 2D Hann (cosine) tapered window for smooth boundary blending."""
    w1 = hann(patch_size, sym=True)
    w2 = hann(patch_size, sym=True)
    w2d = np.outer(w1, w2)
    return np.maximum(w2d, 1e-4).astype(np.float32)


def predict_patch_tta(model, patch_tensor: torch.Tensor, use_tta: bool = False,
                      temperature: float = 1.0) -> torch.Tensor:
    """Water probability sigmoid(logits / temperature), with optional 4-fold TTA."""
    def prob_of(x):
        return torch.sigmoid(model(x) / temperature)

    prob = prob_of(patch_tensor)
    if not use_tta:
        return prob

    # 1. Horizontal Flip
    prob_h = torch.flip(prob_of(torch.flip(patch_tensor, dims=[-1])), dims=[-1])
    # 2. Vertical Flip
    prob_v = torch.flip(prob_of(torch.flip(patch_tensor, dims=[-2])), dims=[-2])
    # 3. 90-degree Rotation
    prob_r = torch.rot90(prob_of(torch.rot90(patch_tensor, 1, dims=[-2, -1])), -1, dims=[-2, -1])

    return (prob + prob_h + prob_v + prob_r) / 4.0


def predict_full_raster(model, vv_db: np.ndarray, vh_db: np.ndarray, device,
                        in_channels: int = 2, patch_size: int = 512,
                        stride: int = 256, use_tta: bool = False,
                        temperature: float = 1.0, mc: int = 0, return_std: bool = False):
    """Run sliding-window inference on large SAR raster with 2D Hann blending and TTA.

    model may be one network or a list (a deep ensemble, plan 1b); with mc > 0 each
    member is run mc times with dropout on (MC dropout). The probability is the mean
    over members and passes of sigmoid(logits / temperature); with return_std the
    per-pixel standard deviation across them is returned too.
    """
    from calibrate import enable_mc_dropout
    members = model if isinstance(model, (list, tuple)) else [model]
    for m in members:
        if mc:
            enable_mc_dropout(m)
        else:
            m.eval()
    passes = [m for m in members for _ in range(max(mc, 1))]
    H, W = vv_db.shape
    vv_norm = normalize_s1_band(vv_db)
    vh_norm = normalize_s1_band(vh_db)

    if in_channels == 3:
        diff_norm = np.clip((vh_norm - vv_norm + 1.0) / 2.0, 0.0, 1.0).astype(np.float32)
        X = np.stack([vv_norm, vh_norm, diff_norm], axis=0)
    else:
        X = np.stack([vv_norm, vh_norm], axis=0)

    prob_accum = np.zeros((H, W), dtype=np.float32)
    sq_accum = np.zeros((H, W), dtype=np.float32) if return_std else None
    weight_accum = np.zeros((H, W), dtype=np.float32)
    window = get_hann_window_2d(patch_size)

    y_steps = list(range(0, H - patch_size + 1, stride))
    if y_steps[-1] + patch_size < H:
        y_steps.append(H - patch_size)

    x_steps = list(range(0, W - patch_size + 1, stride))
    if x_steps[-1] + patch_size < W:
        x_steps.append(W - patch_size)

    total_patches = len(y_steps) * len(x_steps)
    done = 0

    with torch.no_grad():
        for py in y_steps:
            for px in x_steps:
                patch = X[:, py:py+patch_size, px:px+patch_size]
                t_in = torch.from_numpy(patch).unsqueeze(0).to(device)
                preds = np.stack([predict_patch_tta(m, t_in, use_tta=use_tta,
                                                    temperature=temperature).squeeze().cpu().numpy()
                                  for m in passes])
                prob_accum[py:py+patch_size, px:px+patch_size] += preds.mean(axis=0) * window
                if return_std:
                    sq_accum[py:py+patch_size, px:px+patch_size] += preds.std(axis=0) * window
                weight_accum[py:py+patch_size, px:px+patch_size] += window
                done += 1
                if done % 10 == 0 or done == total_patches:
                    print(f"  Inference Progress: {done}/{total_patches} patches ({(done/total_patches)*100:.1f}%)", end="\r")

    print(f"\n  Inference completed across {done} patches (TTA={use_tta}).")
    weight_accum = np.maximum(weight_accum, 1e-6)
    prob = (prob_accum / weight_accum).astype(np.float32)
    if return_std:
        return prob, (sq_accum / weight_accum).astype(np.float32)
    return prob



# ---------------------------------------------------------------------------
# 2b. One area of a scene, straight to EPSG:4326 (--bbox; plan 1c)
# ---------------------------------------------------------------------------
def _bbox_grid(bbox, px_m: float = 10.0):
    """Output lat/lon grid over bbox (W, S, E, N): (out_h, out_w, res_lat, res_lon)."""
    w, s, e, n = bbox
    res_lat = px_m / 111320.0
    res_lon = px_m / (111320.0 * math.cos(math.radians((s + n) / 2)))
    return int(math.ceil((n - s) / res_lat)), int(math.ceil((e - w) / res_lon)), res_lat, res_lon


def scene_prob_on_bbox(model, safe_dir, bbox, device, in_channels, args, want_std=False,
                       margin: int = 384, px_m: float = 10.0):
    """Calibrate only the radar-geometry window that covers bbox, run the model on it, and
    resample the probability (and member spread) onto a regular EPSG:4326 grid over bbox.
    Keeps memory to the window instead of the whole ~25,000 x 17,000 px scene."""
    import geocode
    lines, pixels, lats, lons = geocode.parse_geolocation_grid(geocode.find_annotation_xml(safe_dir))
    il, ip = geocode.build_inverse_interpolator(lines, pixels, lats, lons)
    w, s, e, n = bbox
    qy, qx = np.meshgrid(np.linspace(s, n, 25), np.linspace(w, e, 25), indexing="ij")
    q = np.column_stack([qy.ravel(), qx.ravel()])
    ql, qp = il(q), ip(q)
    if np.isnan(ql).any() or np.isnan(qp).any():
        raise SystemExit(f"--bbox is not fully inside {os.path.basename(safe_dir)}")
    tiff_path, _, _ = find_polarization_files(safe_dir, "vv")
    with rasterio.open(tiff_path) as ds:
        H, W = ds.height, ds.width
    win = (max(int(ql.min()) - margin, 0), min(int(math.ceil(ql.max())) + margin, H),
           max(int(qp.min()) - margin, 0), min(int(math.ceil(qp.max())) + margin, W))
    print(f"  radar window rows {win[0]}-{win[1]}, cols {win[2]}-{win[3]} of {H} x {W}")
    vv = calibrate_safe_band(safe_dir, "vv", win)
    vh = calibrate_safe_band(safe_dir, "vh", win)
    out = predict_full_raster(model, vv, vh, device, in_channels=in_channels, patch_size=512,
                              stride=256, use_tta=args.tta, temperature=args.temperature,
                              mc=args.mc if want_std else 0, return_std=want_std)
    prob, std = out if want_std else (out, None)
    out_h, out_w, res_lat, res_lon = _bbox_grid(bbox, px_m)
    il_w = lambda pts: il(pts) - win[0]          # noqa: E731
    ip_w = lambda pts: ip(pts) - win[2]          # noqa: E731
    geo = lambda a: geocode.geocode_image(a, il_w, ip_w, out_h, out_w, res_lat, res_lon,   # noqa: E731
                                          s, n, w, e, order=1)
    return geo(prob), (geo(std) if std is not None else None), (res_lat, res_lon), vv, vh


def run_bbox(args, model, in_channels, device, want_std):
    """--bbox: post- and pre-flood scenes resampled to one EPSG:4326 grid, then the
    disaster map (flood / permanent water / slope-masked) on that grid."""
    import geocode
    from postprocess import fetch_dem_on_grid
    w, s, e, n = args.bbox
    post_safe = ensure_extracted_safe(args.post_flood)
    event = os.path.basename(post_safe).replace(".SAFE", "")
    print(f"\n[1/3] Post-flood {event} over {args.bbox}")
    prob, std, (res_lat, res_lon), vv, vh = scene_prob_on_bbox(
        model, post_safe, args.bbox, device, in_channels, args, want_std)
    perm = None
    if args.pre_flood:
        pre_safe = ensure_extracted_safe(args.pre_flood)
        print(f"\n[2/3] Pre-flood {os.path.basename(pre_safe)}")
        pre, _, _, _, _ = scene_prob_on_bbox(model, pre_safe, args.bbox, device, in_channels, args)
        perm = np.nan_to_num(pre, nan=0.0) > args.threshold
        print(f"  Permanent baseline water: {int(perm.sum()):,} pixels")
    print("\n[3/3] Slope mask and disaster map on the EPSG:4326 grid")
    transform = from_origin(w, s + prob.shape[0] * res_lat, res_lon, res_lat)
    dem = fetch_dem_on_grid(transform, prob.shape, rasterio.crs.CRS.from_epsg(4326))
    slope = None
    if dem is not None and not np.isnan(dem).all():
        slope = compute_terrain_slope(np.nan_to_num(dem, nan=float(np.nanmedian(dem))),
                                      pixel_size_x_m=10.0, pixel_size_y_m=10.0)
    disaster_map, stats = generate_disaster_response_map(
        prob_map=np.nan_to_num(prob, nan=0.0), slope_deg=slope, max_slope=args.max_slope,
        perm_water_mask=perm, threshold=args.threshold)
    disaster_map = np.where(np.isnan(prob), 255, disaster_map).astype(np.uint8)
    print(f"  Active flood: {stats['flood_area_sqkm']:.2f} km2, permanent water: "
          f"{stats.get('permanent_water_area_sqkm', 0):.2f} km2")
    outs = {"disaster_map_geo": (disaster_map, True), "prob_geo": (prob, False)}
    if std is not None:
        outs["prob_std_geo"] = (std, False)
    for suffix, (arr, is_int) in outs.items():
        path = os.path.join(args.output_dir, f"{event}_{suffix}.tif")
        geocode.save_geocoded_geotiff(path, arr, res_lat, res_lon, s, w, is_integer=is_int)
        print(f"  Saved {path}")
    with open(os.path.join(args.output_dir, f"{event}_bbox_stats.json"), "w") as f:
        import json
        json.dump({"bbox": list(args.bbox), "temperature": args.temperature, "models": args.model,
                   "mc": args.mc, "tta": args.tta, **{k: (float(v) if isinstance(v, (int, float, np.floating, np.integer)) else v)
                                                       for k, v in stats.items()}}, f, indent=2)

# ---------------------------------------------------------------------------
# 3. Main Testing Routine
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Test raw Sentinel-1 (.SAFE) from NASA Earthdata with U-Net")
    parser.add_argument("--post-flood", required=True, help="Path to post-flood .SAFE folder or .zip")
    parser.add_argument("--pre-flood", default=None, help="Path to pre-flood .SAFE folder or .zip (for permanent water baseline)")
    parser.add_argument("--model", nargs="+", default=["models/best_model.pth"],
                        help="Checkpoint(s); several make a deep ensemble (plan 1b)")
    parser.add_argument("--temperature", type=float, default=1.0,
                        help="Temperature from calibrate.py (calibration_<tag>.json); 1.0 = none")
    parser.add_argument("--mc", type=int, default=0, help="MC-dropout passes per member (0: off)")
    parser.add_argument("--bbox", type=float, nargs=4, metavar=("W", "S", "E", "N"),
                        help="Only this area: window the scenes, write EPSG:4326 outputs (*_geo.tif)")
    parser.add_argument("--save-prob", action="store_true",
                        help="Also write the water probability (and member spread) as float GeoTIFFs")
    parser.add_argument("--tta", action="store_true", help="Enable 4-fold Test-Time Augmentation")
    parser.add_argument("--dem", default=None, help="Path to external DEM GeoTIFF (optional)")
    parser.add_argument("--max-slope", type=float, default=5.0, help="Slope threshold in degrees (default: 5.0)")
    parser.add_argument("--threshold", type=float, default=0.5, help="Water probability threshold (default: 0.5)")
    parser.add_argument("--output-dir", default="predictions_custom", help="Output directory")
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print("=" * 70)
    print("Sentinel-1 Automated Disaster Response Testing Pipeline")
    print("=" * 70)
    print(f"Device: {device}")

    # --- 1. Load Model with Auto-Architecture Detection ---
    from cnn_model import get_model
    model = []
    for path in args.model:
        checkpoint = torch.load(path, map_location=device, weights_only=False)
        in_channels = checkpoint.get("in_channels", 2)
        arch = checkpoint.get("arch", "unet")
        m = get_model(arch=arch, in_channels=in_channels, pretrained=False).to(device)
        m.load_state_dict(checkpoint["model_state_dict"])
        model.append(m)
        print(f"Loaded {arch.upper()} checkpoint '{path}' (in_channels={in_channels}, Val IoU: {checkpoint.get('val_iou', 0.0)*100:.2f}%)")
    want_std = args.save_prob and (len(model) > 1 or args.mc > 0)
    if args.bbox:
        run_bbox(args, model, in_channels, device, want_std)
        return

    # --- 2. Process Post-Flood Scene ---
    post_safe = ensure_extracted_safe(args.post_flood)
    event_name = os.path.basename(post_safe).replace(".SAFE", "")
    print(f"\n[1/4] Calibrating Post-Flood Scene: {event_name}")
    t0 = time.time()
    post_vv = calibrate_safe_band(post_safe, "vv")
    post_vh = calibrate_safe_band(post_safe, "vh")
    H, W = post_vv.shape
    print(f"  Calibrated in {time.time() - t0:.1f}s. Image size: {W} x {H} pixels")

    # --- 3. Neural Network Inference ---
    print("\n[2/4] Running Neural Network Sliding-Window Inference...")
    t0 = time.time()
    prob_map = predict_full_raster(
        model, post_vv, post_vh, device, in_channels=in_channels,
        patch_size=512, stride=256, use_tta=args.tta,
        temperature=args.temperature, mc=args.mc, return_std=want_std,
    )
    prob_std = None
    if want_std:
        prob_map, prob_std = prob_map
    print(f"  Inference completed in {time.time() - t0:.1f}s.")

    # --- 4. Permanent Water Separation (if pre-flood provided) ---
    perm_water_mask = None
    if args.pre_flood:
        pre_safe = ensure_extracted_safe(args.pre_flood)
        print(f"\n[3/4] Calibrating & Evaluating Pre-Flood Baseline: {os.path.basename(pre_safe)}")
        pre_vv = calibrate_safe_band(pre_safe, "vv")
        pre_vh = calibrate_safe_band(pre_safe, "vh")
        pre_prob = predict_full_raster(
            model, pre_vv, pre_vh, device, in_channels=in_channels,
            patch_size=512, stride=256, use_tta=args.tta, temperature=args.temperature,
        )
        perm_water_mask = pre_prob > args.threshold
        print(f"  Permanent baseline water: {int(perm_water_mask.sum()):,} pixels")

    # --- 5. DEM Slope Masking ---
    print("\n[4/4] Applying Topographic & Permanent Water Post-Processing...")
    vh_tiff, _, _ = find_polarization_files(post_safe, "vh")
    dem_fetched = fetch_dem_for_raster(vh_tiff)
    slope_deg = None
    if dem_fetched is not None and not np.isnan(dem_fetched).all():
        slope_deg = compute_terrain_slope(dem_fetched, pixel_size_x_m=10.0, pixel_size_y_m=10.0)
        print(f"  Auto-fetched elevation: Mean slope={slope_deg.mean():.1f}°, Steep (> {args.max_slope}°): {int((slope_deg > args.max_slope).sum()):,} px")

    # Assemble Disaster Response Map
    disaster_map, stats = generate_disaster_response_map(
        prob_map=prob_map,
        slope_deg=slope_deg,
        max_slope=args.max_slope,
        perm_water_mask=perm_water_mask,
        threshold=args.threshold,
    )

    print("\n" + "=" * 70)
    print("Operational Disaster Response Summary:")
    print("=" * 70)
    print(f"  Active Flood Inundation: {stats['flood_pixels']:,} pixels ({stats['flood_area_sqkm']:.2f} km²)")
    if stats["permanent_water_pixels"] > 0:
        print(f"  Permanent Water Bodies:  {stats['permanent_water_pixels']:,} pixels ({stats['permanent_water_area_sqkm']:.2f} km²)")
    if stats["slope_masked_pixels"] > 0:
        print(f"  Radar Shadows Excluded:  {stats['slope_masked_pixels']:,} pixels")

    # Save Output GeoTIFF
    out_tif = os.path.join(args.output_dir, f"{event_name}_disaster_map.tif")
    transform = from_origin(0, H * 10.0, 10.0, 10.0)
    with rasterio.open(
        out_tif, "w", driver="GTiff", height=H, width=W, count=1,
        dtype=rasterio.uint8, crs=None, transform=transform, compress="deflate", nodata=255
    ) as dst:
        dst.write(disaster_map, 1)
    print(f"\n  Saved Disaster Map GeoTIFF: {out_tif}")
    if args.save_prob:
        # radar geometry like the map; geocode.py turns both into EPSG:4326
        for suffix, arr in (("prob", prob_map), ("prob_std", prob_std)):
            if arr is None:
                continue
            path = os.path.join(args.output_dir, f"{event_name}_{suffix}.tif")
            with rasterio.open(path, "w", driver="GTiff", height=H, width=W, count=1,
                               dtype=rasterio.float32, crs=None, transform=transform,
                               compress="deflate") as dst:
                dst.write(arr.astype(np.float32), 1)
            print(f"  Saved {suffix} GeoTIFF: {path}")

    # Generate Visualization PNG (downsampled for fast viewing)
    vis_stride = max(H // 1000, 1)
    fig, axes = plt.subplots(1, 4, figsize=(20, 5))

    # Downsampled previews
    axes[0].imshow(post_vv[::vis_stride, ::vis_stride], cmap="gray", vmin=np.percentile(post_vv, 2), vmax=np.percentile(post_vv, 98))
    axes[0].set_title("Sentinel-1 SAR (VV)")
    axes[0].axis("off")

    axes[1].imshow(post_vh[::vis_stride, ::vis_stride], cmap="gray", vmin=np.percentile(post_vh, 2), vmax=np.percentile(post_vh, 98))
    axes[1].set_title("Sentinel-1 SAR (VH)")
    axes[1].axis("off")

    axes[2].imshow(prob_map[::vis_stride, ::vis_stride], cmap="inferno", vmin=0, vmax=1)
    axes[2].set_title("U-Net Water Probability")
    axes[2].axis("off")

    # Color Map: 0=Dark, 1=Red (Flood), 2=Blue (Permanent), 255=Grey (Slope)
    sub_map = disaster_map[::vis_stride, ::vis_stride]
    map_vis = np.zeros((*sub_map.shape, 3), dtype=np.float32)
    map_vis[sub_map == 0] = [0.12, 0.12, 0.12]
    map_vis[sub_map == 1] = [1.0, 0.15, 0.15]
    map_vis[sub_map == 2] = [0.1, 0.55, 1.0]
    map_vis[sub_map == 255] = [0.4, 0.35, 0.3]

    axes[3].imshow(map_vis)
    axes[3].set_title("Disaster Response Map\n(Red: Flood, Blue: Perm Water)")
    axes[3].axis("off")

    plt.tight_layout()
    out_png = os.path.join(args.output_dir, f"{event_name}_disaster_response.png")
    plt.savefig(out_png, dpi=150, bbox_inches="tight")
    print(f"  Saved Visualization Figure: {out_png}")
    print("=" * 70)


if __name__ == "__main__":
    main()

