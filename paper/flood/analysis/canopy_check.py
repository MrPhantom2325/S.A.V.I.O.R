#!/usr/bin/env python3
"""Tree-cover check on a flood map: flood the radar cannot judge under canopy.

C-band SAR sees open water as dark and smooth. Under a tree canopy it mostly sees the
leaves, so flooded forest and village groves are missed or misread, and the model's
"flood" there is a guess. Copernicus GFM handles this with an exclusion mask; this does
the same with one fixed rule, applied after the model and before anything downstream
(zoning, routing, people counts):

  flood pixel (class 1) on ESA WorldCover 2021 tree cover (10) or mangroves (95)
      -> class 3, "flood the radar cannot judge"

Nothing is set to dry: class 3 is reported separately. Permanent water (2) is untouched.

--veg chm uses Meta/WRI's 1 m global canopy height map (Tolan et al. 2024, built from Maxar
imagery, CC BY 4.0, read over the network): a pixel is canopy when trees >= 5 m tall cover more
than half of it (both numbers fixed before looking).

--veg ndvi uses green cover instead of the land-cover classes: the median Sentinel-2 NDVI of the
cloud-free (< 10 %, SCL cloud/shadow masked) pre-monsoon scenes in --ndvi-dates, canopy where
NDVI >= --ndvi-min (0.6, a common dense-vegetation threshold, fixed before looking; 0.5 and 0.7
are reported as a sensitivity check only).

Optional --gfm-time scores the map against Copernicus GFM before and after the check,
in total and on each bank of the main river (north / south of the permanent-water centre
line), using compare_gfm.py.

Usage:
  python canopy_check.py --map <..._disaster_map_geo.tif> --out <..._canopy.tif> \
      [--gfm-time 2024-07-06T11:49:08Z --tag assam2024]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np
import rasterio
from rasterio.warp import Resampling

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import urban_flood as uf  # noqa: E402  (WorldCover helpers)

TREE_CLASSES = (10, 95)
CANT_JUDGE = 3


def landcover(shape, tr, crs, bbox) -> np.ndarray:
    lc = np.full(shape, np.nan, np.float32)
    for h in uf.worldcover_hrefs(bbox):
        a = uf.on_grid(h, shape, tr, crs, Resampling.nearest)
        lc = np.where(np.isnan(lc), a, lc)
    return lc


def s2_ndvi(bbox, dates: str, shape, tr, crs) -> np.ndarray:
    """Median NDVI of the low-cloud Sentinel-2 L2A scenes over bbox in the date range."""
    body = json.dumps({"collections": ["sentinel-2-l2a"], "bbox": list(bbox), "datetime": dates, "limit": 100,
                       "query": {"eo:cloud_cover": {"lt": 10}}}).encode()
    feats, seen = [], set()
    for f in sorted(uf._get(f"{uf.STAC}/search", body)["features"], key=lambda f: f["id"], reverse=True):
        k = (f["properties"]["datetime"][:10], f["properties"]["s2:mgrs_tile"])
        if k not in seen:            # one processing baseline per date and tile
            seen.add(k)
            feats.append(f)
    stack = []
    for f in feats:
        red = uf.on_grid(uf._signed(f["assets"]["B04"]["href"]), shape, tr, crs, Resampling.bilinear)
        nir = uf.on_grid(uf._signed(f["assets"]["B08"]["href"]), shape, tr, crs, Resampling.bilinear)
        scl = uf.on_grid(uf._signed(f["assets"]["SCL"]["href"]), shape, tr, crs, Resampling.nearest)
        # processing baseline 04.00 and later store reflectance with a +1000 offset
        if float(f["properties"].get("s2:processing_baseline", "0")) >= 4.0:
            red, nir = red - 1000.0, nir - 1000.0
        bad = ~np.isfinite(scl) | np.isin(scl, (0, 1, 3, 8, 9, 10, 11)) | ((red + nir) <= 0)
        nd = np.where(bad, np.nan, (nir - red) / np.where(red + nir > 0, red + nir, 1))
        stack.append(nd.astype(np.float32))
        print(f"  NDVI {f['id']}: {np.isfinite(nd).mean():.0%} usable", flush=True)
    with np.errstate(all="ignore"):
        return np.nanmedian(np.stack(stack), axis=0), len(stack)


CHM = "/vsicurl/https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/chm/{}.tif"


def _quadkey(lon, lat, z=9):
    n = 2 ** z
    x = int((lon + 180) / 360 * n)
    y = int((1 - np.log(np.tan(np.radians(lat)) + 1 / np.cos(np.radians(lat))) / np.pi) / 2 * n)
    return "".join(str(((x >> (i - 1)) & 1) + 2 * ((y >> (i - 1)) & 1)) for i in range(z, 0, -1))


def canopy_fraction(bbox, shape, tr, crs, min_h=5.0, strips=12) -> np.ndarray:
    """Share of each target pixel covered by trees >= min_h metres, from the 1 m canopy height map."""
    from rasterio.warp import reproject, transform_bounds
    from rasterio.windows import from_bounds
    keys = sorted({_quadkey(lo, la) for lo in (bbox[0], bbox[2]) for la in (bbox[1], bbox[3])})
    frac = np.full(shape, np.nan, np.float32)
    for k in keys:
        with rasterio.open(CHM.format(k)) as src:
            l, b_, r, t = transform_bounds("EPSG:4326", src.crs, *bbox)
            win = from_bounds(l, b_, r, t, src.transform).intersection(
                rasterio.windows.Window(0, 0, src.width, src.height))
            step = int(np.ceil(win.height / strips))
            for i in range(strips):
                w = rasterio.windows.Window(win.col_off, win.row_off + i * step, win.width,
                                            min(step, win.row_off + win.height - (win.row_off + i * step)))
                if w.height <= 0:
                    continue
                h = src.read(1, window=w, out_shape=(int(w.height // 2), int(w.width // 2)))
                tall = np.where(h >= 0, (h >= min_h).astype(np.float32), np.nan)
                wt = rasterio.windows.transform(w, src.transform) * rasterio.Affine.scale(
                    w.width / tall.shape[1], w.height / tall.shape[0])
                part = np.full(shape, np.nan, np.float32)
                reproject(tall, part, src_transform=wt, src_crs=src.crs, src_nodata=np.nan, dst_transform=tr,
                          dst_crs=crs, dst_nodata=np.nan, resampling=Resampling.average)
                frac = np.where(np.isnan(frac), part, frac)
            print(f"  canopy height tile {k} read", flush=True)
    return frac


def apply(cls: np.ndarray, canopy: np.ndarray) -> np.ndarray:
    out = cls.copy()
    out[(cls == 1) & canopy] = CANT_JUDGE
    return out


def bank_split(cls: np.ndarray) -> np.ndarray:
    """True south of the main river: per column, below the mean row of permanent water."""
    perm = cls == 2
    rows = np.arange(cls.shape[0])[:, None]
    cnt = perm.sum(0)
    centre = np.where(cnt > 0, (perm * rows).sum(0) / np.maximum(cnt, 1), np.nan)
    centre = np.where(np.isnan(centre), np.nanmedian(centre), centre)
    return rows > centre[None, :]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--map", required=True, help="*_disaster_map_geo.tif (0 dry, 1 flood, 2 permanent)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--gfm-time", default=None, help="post-flood acquisition time (ISO UTC) for the GFM check")
    ap.add_argument("--tag", default="scene")
    ap.add_argument("--veg", choices=("worldcover", "ndvi", "chm"), default="worldcover")
    ap.add_argument("--ndvi-dates", default=None, help="pre-monsoon date range, e.g. 2022-02-01/2022-05-15")
    ap.add_argument("--ndvi-min", type=float, default=0.6)
    args = ap.parse_args(argv)

    with rasterio.open(args.map) as src:
        cls, prof, tr, crs = src.read(1), src.profile, src.transform, src.crs
        b = src.bounds
    bbox = (b.left, b.bottom, b.right, b.top)
    variants = {}
    if args.veg == "worldcover":
        canopy = np.isin(landcover(cls.shape, tr, crs, bbox), TREE_CLASSES)
        rule = "flood on WorldCover 2021 classes 10, 95 -> 3"
    elif args.veg == "chm":
        cf = canopy_fraction(bbox, cls.shape, tr, crs)
        canopy = cf > 0.5
        rule = "flood where trees >= 5 m (Meta 1 m canopy height) cover > 50% of the pixel -> 3"
        variants = {f"chm_share>{t}": apply(cls, cf > t) for t in (0.25, 0.75)}
        with rasterio.open(os.path.splitext(args.out)[0] + "_canopy_share.tif", "w",
                           **dict(prof, dtype="uint8", nodata=255, compress="deflate")) as d:
            d.write(np.where(np.isnan(cf), 255, np.round(cf * 100)).astype("uint8"), 1)
    else:
        ndvi, n_sc = s2_ndvi(bbox, args.ndvi_dates, cls.shape, tr, crs)
        canopy = ndvi >= args.ndvi_min
        rule = f"flood where median Sentinel-2 NDVI ({args.ndvi_dates}, {n_sc} scenes) >= {args.ndvi_min} -> 3"
        variants = {f"ndvi>={t}": apply(cls, ndvi >= t) for t in (0.5, 0.7)}
    new = apply(cls, canopy)
    prof.update(compress="deflate", nodata=255)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with rasterio.open(args.out, "w", **prof) as dst:
        dst.write(new, 1)

    px_km2 = abs(tr.a * tr.e) * (111.32 ** 2) * np.cos(np.radians((b.bottom + b.top) / 2))
    rec = {"map": os.path.basename(args.map), "rule": rule,
           "flood_km2_before": float((cls == 1).sum() * px_km2),
           "flood_km2_after": float((new == 1).sum() * px_km2),
           "cant_judge_km2": float((new == CANT_JUDGE).sum() * px_km2)}
    if args.gfm_time:
        import compare_gfm as cg
        g = {l: cg.gfm_on_grid(cg.find_items(bbox, args.gfm_time), l, cls.shape, tr, crs) for l in cg.LAYERS}
        valid = (cls != 255) & (g["ensemble_flood_extent"] != 255) & (g["exclusion_mask"] != 1)
        gf = g["ensemble_flood_extent"] == 1
        south = bank_split(cls)
        rec["gfm"] = {}
        for part, m in (("all", np.ones_like(valid)), ("north", ~south), ("south", south)):
            v = valid & m
            rec["gfm"][part] = {
                "before": cg.scores((cls == 1)[v], gf[v], px_km2),
                "after": cg.scores((new == 1)[v], gf[v], px_km2),
                **{f"sensitivity_{k}": cg.scores((x == 1)[v], gf[v], px_km2) for k, x in variants.items()},
                # the strictest reading: score "cannot judge" pixels as not compared at all
                "after_cant_judge_not_scored": cg.scores((new == 1)[v & (new != CANT_JUDGE)],
                                                         gf[v & (new != CANT_JUDGE)], px_km2)}
    with open(os.path.splitext(args.out)[0] + ".json", "w") as f:
        json.dump(rec, f, indent=2)
    print(json.dumps({k: v for k, v in rec.items() if k != "gfm"}, indent=1))
    for part, r in rec.get("gfm", {}).items():
        print(f"  {part:5s} flood IoU vs GFM: before {r['before']['iou']:.3f}  after {r['after']['iou']:.3f}  "
              f"(cant-judge unscored {r['after_cant_judge_not_scored']['iou']:.3f}); precision "
              f"{r['before']['precision_vs_gfm']:.3f} -> {r['after']['precision_vs_gfm']:.3f}, recall "
              f"{r['before']['recall_vs_gfm']:.3f} -> {r['after']['recall_vs_gfm']:.3f}"
              + "".join(f"; {k[12:]} {x['iou']:.3f}" for k, x in r.items() if k.startswith("sensitivity_")))


if __name__ == "__main__":
    sys.exit(main())
