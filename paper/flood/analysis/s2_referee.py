"""Who is right where our map and Copernicus GFM disagree? A Sentinel-2 optical referee (plan L3, 20 Dec).

On small floods our map marks far more water than GFM (flood IoU 0.02-0.15). Either we mark wet paddy or
GFM misses shallow water. Sentinel-2 sees open water directly when it is cloud-free, so for every pass
with a Sentinel-2 L2A scene under 40% cloud within 2 days we ask, per agreement class
(1 both, 2 ours only, 3 GFM only, 0 neither; compare_gfm.py), what share of the clear pixels are water.
Settings fixed before looking:
  - clear = scene classification (SCL) 4 vegetation, 5 bare, 6 water, 7 unclassified; the rest (cloud,
    shadow, cirrus, saturated, dark) is dropped;
  - water = MNDWI (B03, B11) > 0; also NDWI (B03, B08) > 0 and median NDVI, to tell open water from
    vegetated wet fields (flooded paddy with rice above the water reads as water in radar, not in MNDWI);
  - several tiles: the least cloudy clear pixel wins.
Reading: if "ours only" pixels are mostly water in Sentinel-2, GFM misses water; if they are mostly dry
or green, we over-mark. "Neither" is the false-alarm floor and "both" the ceiling.

Usage: python s2_referee.py --agreement A.tif --date YYYYMMDD --out out.json [--days 2] [--circles C.geojson]
"""
import argparse
import datetime as dt
import json

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import Resampling, reproject, transform_bounds, transform_geom

CLEAR = (4, 5, 6, 7)
CLASSES = {1: "both", 2: "ours_only", 3: "gfm_only", 0: "neither"}


def band(item, key, shape_, tr, crs, resampling):
    out = np.zeros(shape_, np.float32)
    with rasterio.open(item.assets[key].href) as s:
        reproject(rasterio.band(s, 1), out, dst_transform=tr, dst_crs=crs, resampling=resampling, dst_nodata=0)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agreement", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--max-cloud", type=float, default=40)
    ap.add_argument("--circles", default=None, help="also report inside these circles (geoBoundaries shapeName)")
    ap.add_argument("--circle-names", default="Algapur")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with rasterio.open(a.agreement) as s:
        agr, tr, crs = s.read(1), s.transform, s.crs
        bbox = transform_bounds(crs, "EPSG:4326", *s.bounds)
    d = dt.datetime.strptime(a.date, "%Y%m%d")
    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=pc.sign_inplace)
    items = sorted(cat.search(collections=["sentinel-2-l2a"], bbox=bbox,
                              datetime=f"{d - dt.timedelta(days=a.days):%Y-%m-%d}/{d + dt.timedelta(days=a.days):%Y-%m-%d}",
                              query={"eo:cloud_cover": {"lt": a.max_cloud}}).items(),
                   key=lambda i: i.properties["eo:cloud_cover"])
    if not items:
        raise SystemExit("no Sentinel-2 scene")
    sh = agr.shape
    bands = {k: np.zeros(sh, np.float32) for k in ("B03", "B04", "B08", "B11")}
    have = np.zeros(sh, bool)
    used = []
    for it in items:
        ok = np.isin(band(it, "SCL", sh, tr, crs, Resampling.nearest), CLEAR) & ~have
        if not ok.any():
            continue
        used.append({"id": it.id, "cloud": round(it.properties["eo:cloud_cover"], 1), "new_clear_px": int(ok.sum())})
        for k in bands:
            bands[k][ok] = band(it, k, sh, tr, crs, Resampling.bilinear if k == "B11" else Resampling.average)[ok]
        have |= ok
    g, r, n, s = (bands[k] for k in ("B03", "B04", "B08", "B11"))
    with np.errstate(divide="ignore", invalid="ignore"):
        mndwi, ndwi, ndvi = (g - s) / (g + s), (g - n) / (g + n), (n - r) / (n + r)

    def summarise(mask):
        res = {}
        for k, name in CLASSES.items():
            m = mask & (agr == k) & have & np.isfinite(mndwi)
            c = int(m.sum())
            res[name] = {"clear_px": c,
                         "s2_water_mndwi": round(float((mndwi[m] > 0).mean()), 3) if c else None,
                         "s2_water_ndwi": round(float((ndwi[m] > 0).mean()), 3) if c else None,
                         "median_ndvi": round(float(np.nanmedian(ndvi[m])), 3) if c else None}
        return res

    compared = np.isin(agr, list(CLASSES))
    out = {"agreement": a.agreement, "sar_date": a.date, "s2_scenes": used,
           "clear_share_of_compared": round(float((have & compared).sum() / max(compared.sum(), 1)), 3),
           "classes": summarise(np.ones(sh, bool))}
    if a.circles:
        for f in json.load(open(a.circles))["features"]:
            nm = f["properties"]["shapeName"]
            if nm in a.circle_names.split(","):
                inside = ~geometry_mask([transform_geom("EPSG:4326", crs, f["geometry"])], sh, tr)
                out[f"circle_{nm}"] = summarise(inside)
    json.dump(out, open(a.out, "w"), indent=1)
    print(a.date, "scenes", [u["id"][:30] for u in used], "clear share", out["clear_share_of_compared"])
    for name, v in out["classes"].items():
        print(f"  {name:9s} clear {v['clear_px']:8d}  S2 water MNDWI {v['s2_water_mndwi']}  NDWI {v['s2_water_ndwi']}  "
              f"NDVI {v['median_ndvi']}")
    for k in out:
        if k.startswith("circle_"):
            print(" ", k, {nm: (v["clear_px"], v["s2_water_mndwi"], v["median_ndvi"]) for nm, v in out[k].items()})


if __name__ == "__main__":
    main()
