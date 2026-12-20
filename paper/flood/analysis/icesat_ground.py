"""How far above the true ground is FABDEM in built-up Silchar? Measured with ICESat-2 lidar (plan L4.1).

ICESat-2 ATL08 ground photons, fitted in 40 m segments every 20 m by SlideRule (atl06p with
atl08_class = ground, high-confidence land photons, 2018-10 to 2026-11), over 92.70-92.90 E,
24.72-24.90 N. Settings fixed beforehand:
  - quality: h_sigma <= 0.5 m, rms_misfit <= 1 m, >= 10 photons;
  - dry season only (Nov-Apr): monsoon returns over flooded fields are water, not ground;
  - datum: ICESat-2 heights are ellipsoidal and FABDEM is EGM2008. Instead of a geoid model, the offset
    is the median (lidar - FABDEM) over open ground (built fraction < 0.05) inside the town window, where
    FABDEM should be right. Over ~10 km the geoid changes by centimetres, so the offset cancels it;
  - bias per built-fraction bin = median(lidar - FABDEM) - offset; 95% intervals resample ground tracks
    (one track = rgt, cycle, beam), since points along one track are not independent.
Then: corrected ground = FABDEM + bias(bin) in built cells (fraction >= 0.15), checked on the 5 ASDMA
roads exactly as town_terrain.py does. Nothing is fitted to the reported depths.

Usage: python icesat_ground.py --points P.parquet --buildings DIR --dem FABDEM.tif --osm cache.json --out-dir D
"""
import argparse
import json
import os
import sys

import geopandas as gpd
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import town_terrain as tt  # noqa: E402

BINS = ((0, .05), (.05, .15), (.15, .3), (.3, .5), (.5, 1.01))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--points", required=True)
    ap.add_argument("--buildings", required=True)
    ap.add_argument("--dem", required=True)
    ap.add_argument("--osm", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--n-boot", type=int, default=2000)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    dem, frac, hgt, tr, crs = tt.load(a.dem, a.buildings)

    g = gpd.read_parquet(a.points)
    n_all = len(g)
    g = g[(g.h_sigma <= 0.5) & (g.rms_misfit <= 1.0) & (g.n_fit_photons >= 10)]
    n_q = len(g)
    g = g[g.index.month.isin([11, 12, 1, 2, 3, 4])]
    n_dry = len(g)
    x, y = g.geometry.x.values, g.geometry.y.values
    inside = (x >= tt.W) & (x <= tt.E) & (y >= tt.S) & (y <= tt.N)
    g, x, y = g[inside], x[inside], y[inside]
    cols, rows = (~tr) * (x, y)
    r, c = np.floor(rows).astype(int), np.floor(cols).astype(int)
    ok = (r >= 0) & (r < dem.shape[0]) & (c >= 0) & (c < dem.shape[1])
    g, r, c = g[ok], r[ok], c[ok]
    d = g.h_mean.values - dem[r, c]
    f = frac[r, c]
    track = (g["rgt"].astype(str) + "_" + g["cycle"].astype(str) + "_" + g["gt"].astype(str)).values
    good = np.isfinite(d) & np.isfinite(f)
    d, f, track = d[good], f[good], track[good]
    print(f"points: {n_all} fetched, {n_q} pass quality, {n_dry} dry season, {len(d)} in the town window; "
          f"{len(set(track))} tracks")

    def stats(dd, ff):
        off = np.median(dd[ff < .05])
        out = {"offset": off}
        for lo, hi in BINS:
            m = (ff >= lo) & (ff < hi)
            out[f"{lo:g}-{hi:g}"] = np.median(dd[m]) - off if m.sum() >= 20 else np.nan
        return out

    est = stats(d, f)
    rng = np.random.default_rng(0)
    ut = np.unique(track)
    idx = {t: np.where(track == t)[0] for t in ut}
    boots = []
    for _ in range(a.n_boot):
        pick = np.concatenate([idx[t] for t in rng.choice(ut, len(ut))])
        boots.append(stats(d[pick], f[pick]))
    res = {"points_fetched": n_all, "points_quality": n_q, "points_dry_season": n_dry, "points_used": int(len(d)),
           "tracks": int(len(ut)), "datum_offset_m": round(float(est["offset"]), 2), "bias_by_built_fraction_m": {}}
    for lo, hi in BINS:
        k = f"{lo:g}-{hi:g}"
        b = np.array([x[k] for x in boots], float)
        n = int(((f >= lo) & (f < hi)).sum())
        res["bias_by_built_fraction_m"][k] = {"n": n, "lidar_minus_fabdem": round(float(est[k]), 2),
                                              "ci95": [round(float(np.nanpercentile(b, 2.5)), 2),
                                                       round(float(np.nanpercentile(b, 97.5)), 2)]}
        print(f"built {k}: n {n:5d}  lidar - FABDEM {est[k]:+.2f} m  [{np.nanpercentile(b, 2.5):+.2f}, "
              f"{np.nanpercentile(b, 97.5):+.2f}]")

    roads = tt.road_points(json.load(open(a.osm)), tr, dem.shape)
    res["fabdem"] = tt.road_table(dem, roads)
    corr = dem.copy()
    for lo, hi in BINS[2:]:
        b = est[f"{lo:g}-{hi:g}"]
        if np.isfinite(b):
            corr[(frac >= lo) & (frac < hi)] += b
    res["lidar_corrected"] = tt.road_table(corr, roads)
    for k in ("fabdem", "lidar_corrected"):
        t = res[k]
        print(f"{k}: implied level median {t['implied_level_median_m']} m (gauge {tt.GAUGE}), spread "
              f"{t['implied_level_spread_m']} m, depth MAE at gauge {t['depth_mae_at_gauge_m']} m")
    json.dump(res, open(os.path.join(a.out_dir, "icesat_ground_silchar.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
