"""Cross-check the town water level used for flooded streets: river gauge vs flood edge.

The flooded-streets layer needs a water level (the radar sees that town streets are wet, not how
deep). We take it from the Barak gauge at Annapurna Ghat, Silchar. This script estimates the same
level independently from our own map: the terrain height (FABDEM) where flood meets dry ground,
within R km of the gauge. If the two agree, the gauge level is consistent with the satellite map.

Gauge, Assam Water Resources Department hourly readings as relayed by way2barak.com:
28 June 2022 1 AM 20.62 m, 2 PM 20.46 m, falling about 2 cm/h; Sentinel-1 pass 11:56 UTC
(5:26 PM IST), so about 20.39 m at the pass. Danger level 19.83 m.

Usage: python water_level_check.py --map M.tif --urban U.tif --dem FABDEM.tif --out out.json
"""
import argparse
import json

import numpy as np
import rasterio
from rasterio.warp import Resampling, reproject
from scipy import ndimage

GAUGE = {"name": "Barak at Annapurna Ghat, Silchar", "lon": 92.797, "lat": 24.82,
         "readings_m": {"2022-06-28T01:00+05:30": 20.62, "2022-06-28T14:00+05:30": 20.46},
         "fall_cm_per_h": 2.0, "danger_level_m": 19.83,
         "at_pass_m": round(20.46 - 0.02 * (17 + 26 / 60 - 14), 2),
         "source": "Assam Water Resources Department readings relayed by way2barak.com"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument("--urban", required=True)
    ap.add_argument("--dem", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with rasterio.open(a.map) as s:
        m, tr, crs = s.read(1), s.transform, s.crs
    dem = np.full(m.shape, np.nan, np.float32)
    with rasterio.open(a.dem) as d:
        reproject(rasterio.band(d, 1), dem, dst_transform=tr, dst_crs=crs, dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
    urb = np.zeros(m.shape, np.uint8)
    with rasterio.open(a.urban) as u:
        reproject(rasterio.band(u, 1), urb, dst_transform=tr, dst_crs=crs, resampling=Resampling.nearest)
    wet = (m == 1) | (m == 2) | (urb == 1)
    dry = (m == 0) & (urb == 0)
    edge = wet & ndimage.binary_dilation(dry)
    rows, cols = np.indices(m.shape)
    lon, lat = tr.c + tr.a * (cols + 0.5), tr.f + tr.e * (rows + 0.5)
    dist = np.hypot((lon - GAUGE["lon"]) * np.cos(np.radians(GAUGE["lat"])) * 111.32, (lat - GAUGE["lat"]) * 111.32)
    res = {"gauge": GAUGE, "edge": {}}
    for r in (3, 5, 8):
        z = dem[edge & (dist < r)]
        z = z[np.isfinite(z)]
        q = np.percentile(z, [10, 25, 50, 75, 90])
        res["edge"][f"{r}km"] = {"n_px": int(z.size), "median_m": round(float(q[2]), 2),
                                 "iqr_m": [round(float(q[1]), 2), round(float(q[3]), 2)],
                                 "p10_p90_m": [round(float(q[0]), 2), round(float(q[4]), 2)],
                                 "median_minus_gauge_m": round(float(q[2]) - GAUGE["at_pass_m"], 2)}
        print(f"within {r} km: edge median {q[2]:.2f} m (IQR {q[1]:.2f}-{q[3]:.2f}), "
              f"gauge at pass {GAUGE['at_pass_m']:.2f} m")
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
