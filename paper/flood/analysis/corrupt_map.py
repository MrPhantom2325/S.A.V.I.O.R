"""Deliberately damaged copies of a flood probability map, for the routing stress test.

Routes are planned on the damaged map and scored on the original (uncertain_routing_eval.py
--prob damaged --eval-prob original), so the test asks: when the flood map is wrong in a known
way, how much worse do the routers get, and does the uncertainty-aware router degrade more
gracefully? Damage comes in ~1 km patches (a smoothed random field), since real map errors are
patchy, not salt-and-pepper:

  miss25 / miss50   25% / 50% of the flooded area (p > 0.5) turned confidently dry (p = 0.02)
  false25 / false50 dry land equal to 25% / 50% of the flooded area turned confidently wet (p = 0.98)
  shift100          the whole map moved ~100 m north-east (georeferencing error)
  hard              probabilities rounded to 0.02 / 0.98 (map right, uncertainty thrown away)
  noisy             p shifted by a patchy random amount, up to about +-0.3

Written as uint8 (p x 250, 255 = no data), the format read_prob() reads.
Usage: python corrupt_map.py --prob P.tif --perm MAP.tif --out-dir D [--seed 0]
"""
import argparse
import os

import numpy as np
import rasterio
from scipy import ndimage


def patches(shape, px_m, rng, scale_m=1000.0):
    f = ndimage.gaussian_filter(rng.standard_normal(shape), sigma=scale_m / px_m / 2.0)
    return (f - f.mean()) / f.std()


def pick(field, where, n_px):
    """The n_px cells of `where` with the highest field value: whole patches, not scattered pixels."""
    if n_px <= 0 or not where.any():
        return np.zeros_like(where)
    thr = np.sort(field[where])[::-1][min(n_px, where.sum()) - 1]
    return where & (field >= thr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prob", required=True)
    ap.add_argument("--perm", required=True, help="disaster map (2 = permanent water, left alone)")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    with rasterio.open(a.prob) as s:
        p, prof = s.read(1).astype(np.float64), s.profile
    with rasterio.open(a.perm) as s:
        perm = s.read(1) == 2
    valid = np.isfinite(p)
    p = np.where(valid, p, 0.0)
    px_m = abs(prof["transform"].a) * 111320 * np.cos(np.radians(prof["transform"].f))
    rng = np.random.default_rng(a.seed)
    field = patches(p.shape, px_m, rng)
    wet, dry = (p > 0.5) & ~perm & valid, (p <= 0.5) & ~perm & valid
    n_wet = int(wet.sum())
    out = {}
    for k in (25, 50):
        q = p.copy(); q[pick(field, wet, n_wet * k // 100)] = 0.02; out[f"miss{k}"] = q
        q = p.copy(); q[pick(-field, dry, n_wet * k // 100)] = 0.98; out[f"false{k}"] = q
    sh = max(1, int(round(100.0 / px_m)))
    out["shift100"] = np.roll(np.roll(p, -sh, axis=0), sh, axis=1)
    out["hard"] = np.where(p > 0.5, 0.98, 0.02)
    out["noisy"] = np.clip(p + 0.3 * np.tanh(patches(p.shape, px_m, rng)), 0.0, 1.0)
    prof.update(dtype="uint8", nodata=255, compress="deflate", predictor=2)
    for name, q in out.items():
        u8 = np.where(valid, np.round(np.clip(q, 0, 1) * 250), 255).astype(np.uint8)
        path = os.path.join(a.out_dir, f"{name}_prob.tif")
        with rasterio.open(path, "w", **prof) as d:
            d.write(u8, 1)
        changed = float((np.abs(q - p) > 0.25)[valid].mean())
        print(f"{name:9s} wet share {float((q > 0.5)[valid].mean()):.3f} (was {float(wet.mean()):.3f}), "
              f"pixels changed by >0.25: {changed:.1%}")


if __name__ == "__main__":
    main()
