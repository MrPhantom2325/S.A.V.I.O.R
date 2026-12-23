"""How much town street flooding does the free 10 m Sentinel-2 image of 27 June 2022 show in Silchar?

Rule written before scoring: index = NDWI (B03, B08) minus the same in the clearest Feb-Mar 2022 image; cut-off = the 95th percentile of that change on all
named town roads in the clearest Oct-Dec 2022 image (no flood), so 5% false alarms. Second index: MNDWI (B03, B11 at 20 m), same recipe. Cloud,
shadow and cirrus (SCL 3, 8, 9, 10, plus 30 m) are left out. Report the length share flagged on the seven ASDMA roads and on the other named
roads. Useful only if the seven roads reach at least 30%. Unlisted roads may also have been flooded, so they are not a clean "dry" reference.
"""
import json
from pathlib import Path

import numpy as np
import planetary_computer as pc
import pystac_client
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import transform, transform_bounds
from rasterio.windows import from_bounds
from scipy import ndimage

SEVEN = ("Public School Road", "Vivekananda Road", "Asram Road", "Church Road", "NS Avenue", "Ambika Patty", "Panchayat Road - Das Colony")
BB = (92.76, 24.77, 92.84, 24.86); cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1")


def load(it):
    out = {}; shape = None
    for b in ("B03", "B08", "B11", "SCL"):
        with rasterio.open(pc.sign(it.assets[b].href)) as d:
            w = from_bounds(*transform_bounds("EPSG:4326", d.crs, *BB), d.transform)
            shape = shape or (round(w.height), round(w.width))
            out[b] = d.read(1, window=w, out_shape=shape, resampling=Resampling.nearest if b == "SCL" else Resampling.bilinear).astype(np.float32)
            if b == "B03":
                tr, crs = d.window_transform(w), d.crs
    off = 1000 if float(it.properties.get("s2:processing_baseline", "0")) >= 4 else 0
    g, n, s = (np.maximum(out[b] - off, 1) for b in ("B03", "B08", "B11"))
    bad = ndimage.binary_dilation(np.isin(out["SCL"], (0, 1, 3, 8, 9, 10)), iterations=3)
    return dict(ndwi=np.where(bad, np.nan, (g - n) / (g + n)), mndwi=np.where(bad, np.nan, (g - s) / (g + s)), ok=float((~bad).mean())), tr, crs


def clearest(when):
    L = sorted(cat.search(collections=["sentinel-2-l2a"], bbox=BB, datetime=when, query={"eo:cloud_cover": {"lt": 20}}).items(), key=lambda i: i.properties["eo:cloud_cover"])[:5]
    return max(((load(i), i.id[11:19]) for i in L), key=lambda x: x[0][0]["ok"])


(dry, tr, crs), dd = clearest("2022-02-01/2022-03-31"); (post, *_), pd = clearest("2022-10-01/2022-12-31")
fl, *_ = load(next(cat.search(collections=["sentinel-2-l2a"], bbox=BB, datetime="2022-06-27").items()))
P = []
for e in json.loads(Path("results/flood/phase1d/osm_named_roads_silchar_2022-06-28.json").read_text())["elements"]:
    if e.get("geometry") and e.get("tags", {}).get("name"):
        x, y = transform("EPSG:4326", crs, [p["lon"] for p in e["geometry"]], [p["lat"] for p in e["geometry"]])
        for a, b, c, d in zip(x, y, x[1:], y[1:]):
            m = np.hypot(c - a, d - b); k = max(int(m // 5), 1)
            for t in (np.arange(k) + .5) / k:
                q, r = ~tr * (a + t * (c - a), b + t * (d - b))
                if 0 <= r < dry["ndwi"].shape[0] and 0 <= q < dry["ndwi"].shape[1]:
                    P.append((int(r), int(q), e["tags"]["name"], m / k))
r, q = np.array([p[0] for p in P]), np.array([p[1] for p in P]); w = np.array([p[3] for p in P]); seven = np.array([p[2] in SEVEN for p in P]); nm = np.array([p[2] for p in P])
out = dict(dry=dd, control=pd, clear_share_27jun=round(fl["ok"], 3))
for ix in ("ndwi", "mndwi"):
    ch, cc = (x[ix] - dry[ix] for x in (fl, post)); v, u = ch[r, q], cc[r, q]; cut = float(np.nanpercentile(u, 95)); o = np.isfinite(v)
    sh = lambda s: round(float(np.average(v[s & o] >= cut, weights=w[s & o])), 3) if (s & o).any() else None
    out[ix] = dict(cut=round(cut, 3), seven=sh(seven), others=sh(~seven), seven_visible=round(float(w[seven & o].sum() / w[seven].sum()), 2), control_seven=round(float(np.nanmean(u[seven] >= cut)), 3),
                   by_road={n: sh(nm == n) for n in SEVEN})
Path("results/flood/phase1d/town_optical.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
