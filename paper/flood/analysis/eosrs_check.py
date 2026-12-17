"""Our Silchar flood maps and Copernicus GFM, both against Sentinel Asia's EOS-RS ALOS-2 flood
proxy map of 22 June 2022 (L-band, change since 11 May 2022; Sentinel Asia activation of 21 June).

The EOS-RS map is a third, independent reference made by a different team from a different radar.
For each of our passes near 22 June we read the Phase 1e GFM agreement raster (0 both dry, 1 both
flood, 2 ours only, 3 GFM only, 4 other, 255 outside GFM's valid area) and score ours and GFM
against EOS-RS on the same pixels (inside GFM's valid area). If ours scores about as well as GFM
does, our map is as good as the operational product by an outside yardstick.

Usage: python eosrs_check.py --eosrs FPM.shp --agreement DATE=path.tif [...] --out out.json
"""
import argparse
import json

import numpy as np
import pyogrio
import rasterio
from rasterio.features import rasterize


def scores(m, r):
    tp = float((m & r).sum()); fp = float((m & ~r).sum()); fn = float((~m & r).sum())
    return {"recall_of_eosrs": tp / (tp + fn) if tp + fn else None,
            "precision_vs_eosrs": tp / (tp + fp) if tp + fp else None,
            "iou": tp / (tp + fp + fn) if tp + fp + fn else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eosrs", required=True)
    ap.add_argument("--agreement", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    res = {"reference": "EOS-RS Flood Proxy Map v0.4, ALOS-2 22 Jun 2022 vs 11 May 2022 (Sentinel Asia)", "passes": {}}
    for item in a.agreement:
        date, path = item.split("=", 1)
        with rasterio.open(path) as s:
            ag, tr, b = s.read(1), s.transform, s.bounds
        gdf = pyogrio.read_dataframe(a.eosrs, bbox=(b.left, b.bottom, b.right, b.top))
        ref = rasterize([(g, 1) for g in gdf.geometry if g is not None], out_shape=ag.shape,
                        transform=tr, fill=0, dtype="uint8").astype(bool)
        valid = ag != 255
        ours, gfm, r = np.isin(ag, (1, 2))[valid], np.isin(ag, (1, 3))[valid], ref[valid]
        px_km2 = abs(tr.a * tr.e) * 111.32 * 110.57 * np.cos(np.radians((b.top + b.bottom) / 2))
        row = {"valid_km2": float(valid.sum() * px_km2), "eosrs_km2": float(r.sum() * px_km2),
               "ours_km2": float(ours.sum() * px_km2), "gfm_km2": float(gfm.sum() * px_km2),
               "ours": scores(ours, r), "gfm": scores(gfm, r), "ours_vs_gfm": scores(ours, gfm)}
        res["passes"][date] = row
        f = lambda d: f"recall {d['recall_of_eosrs']:.2f} precision {d['precision_vs_eosrs']:.2f} IoU {d['iou']:.2f}"
        print(f"{date}: EOS-RS {row['eosrs_km2']:.0f} km2, ours {row['ours_km2']:.0f}, GFM {row['gfm_km2']:.0f}\n"
              f"   ours vs EOS-RS: {f(row['ours'])}\n   GFM  vs EOS-RS: {f(row['gfm'])}")
    json.dump(res, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
