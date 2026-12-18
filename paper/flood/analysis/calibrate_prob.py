"""Probability calibration against Copernicus GFM (limitation 6), and GFM as a scoring truth.

Our per-pixel flood probabilities rank well but are over-confident against GFM (a pixel at
p = 0.99 is GFM flood 28-39% of the time; landcover/ explains much of that as paddy and channels).
This script
  1. measures the reliability curve of each event's passes against GFM (pixels outside our
     permanent water, inside GFM's valid area);
  2. builds a calibrated probability map for every pass with the curve fitted on the OTHER event
     (leave-one-event-out, monotone piecewise-linear through the bin means), so no pass is
     calibrated with its own reference;
  3. writes each pass's GFM flood as a probability map (0.98 flood / 0.02 not), to score routes
     against an independent truth instead of our own next pass.
Outputs are uint8 (p x 250, 255 = no data), the format read_prob() reads.

Usage: python calibrate_prob.py --passes DIR --out-dir D --json out.json
"""
import argparse
import glob
import json
import os

import numpy as np
import rasterio

BINS = np.linspace(0, 1, 11)


def pass_files(root, ev):
    for d in sorted(glob.glob(os.path.join(root, ev, "2*"))):
        ag, pr, mp = (glob.glob(os.path.join(d, k)) for k in ("gfm_agreement_*.tif", "*prob_u8.tif", "*disaster_map_geo.tif"))
        if ag and pr and mp:
            yield os.path.basename(d), ag[0], pr[0], mp[0]


def curve(root, ev):
    H, F, S = np.zeros(10), np.zeros(10), np.zeros(10)
    for _, ag, pr, mp in pass_files(root, ev):
        a, u, m = (rasterio.open(x).read(1) for x in (ag, pr, mp))
        ok = (a != 255) & (u != 255) & (m != 2) & (m != 255)
        p, y = u[ok] / 250.0, np.isin(a[ok], (1, 3))
        i = np.clip(np.digitize(p, BINS) - 1, 0, 9)
        H += np.bincount(i, minlength=10); F += np.bincount(i, weights=y, minlength=10)
        S += np.bincount(i, weights=p, minlength=10)
    x, y = S / np.maximum(H, 1), F / np.maximum(H, 1)
    y = np.maximum.accumulate(y)                     # keep it monotone
    ece = float(np.sum(H / H.sum() * np.abs(x - F / np.maximum(H, 1))))
    return {"mean_p": x.tolist(), "gfm_share": y.tolist(), "pixel_share": (H / H.sum()).tolist(), "ece": ece}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--passes", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--json", required=True)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    evs = ["silchar2022", "assam2024"]
    cur = {ev: curve(a.passes, ev) for ev in evs}
    res = {"curves": cur, "after": {}}
    for ev in evs:
        other = cur[[e for e in evs if e != ev][0]]
        xs, ys = np.r_[0.0, other["mean_p"], 1.0], np.r_[0.0, other["gfm_share"], other["gfm_share"][-1]]
        H, F, S = np.zeros(10), np.zeros(10), np.zeros(10)
        for date, ag, pr, mp in pass_files(a.passes, ev):
            with rasterio.open(pr) as s:
                u, prof = s.read(1), s.profile
            ag_a, m = rasterio.open(ag).read(1), rasterio.open(mp).read(1)
            p = u / 250.0
            q = np.interp(p, xs, ys)
            q = np.where(m == 2, p, q)                           # permanent water untouched
            out = np.where(u == 255, 255, np.round(q * 250)).astype(np.uint8)
            prof.update(dtype="uint8", nodata=255, compress="deflate")
            with rasterio.open(os.path.join(a.out_dir, f"{ev}_{date}_calprob.tif"), "w", **prof) as d:
                d.write(out, 1)
            g = np.where(ag_a == 255, 255, np.where(np.isin(ag_a, (1, 3)), 245, 5)).astype(np.uint8)
            g = np.where(m == 2, 245, g).astype(np.uint8)        # permanent water is wet in any truth
            with rasterio.open(os.path.join(a.out_dir, f"{ev}_{date}_gfmprob.tif"), "w", **prof) as d:
                d.write(g, 1)
            ok = (ag_a != 255) & (u != 255) & (m != 2) & (m != 255)
            y = np.isin(ag_a[ok], (1, 3)); qq = q[ok]
            i = np.clip(np.digitize(qq, BINS) - 1, 0, 9)
            H += np.bincount(i, minlength=10); F += np.bincount(i, weights=y, minlength=10)
            S += np.bincount(i, weights=qq, minlength=10)
            print(f"{ev} {date}: written", flush=True)
        res["after"][ev] = {"ece": float(np.sum(H / H.sum() * np.abs(S / np.maximum(H, 1) - F / np.maximum(H, 1))))}
        print(f"{ev}: ECE vs GFM {cur[ev]['ece']:.3f} -> {res['after'][ev]['ece']:.3f} (curve from the other event)")
    json.dump(res, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
