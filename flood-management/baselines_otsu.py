#!/usr/bin/env python3
"""Per-chip Otsu baseline on the Sen1Floods11 test split (audit D4, sanity check).

Copied from the audit's otsu_test90.py. For each of the 90 test chips, an Otsu
threshold on the band's dB values; pixels below it are water. Counts are pooled
over all valid pixels, as in train_cnn.evaluate. Not yet a paper number: per-chip
Otsu over-labels chips with little water; the global-threshold and fixed-dB
baselines are Phase 1 work (P1-4). Audit values: VV IoU 0.210, VH IoU 0.230.

Usage (from flood-management/):
    python baselines_otsu.py --data-dir data/sen1floods11
Writes results/flood/baseline_otsu.csv and baseline_otsu.json (repo root).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np
import rasterio

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import sen1floods11 as s1f  # noqa: E402
from common.runinfo import runinfo  # noqa: E402


def otsu(v: np.ndarray, bins: int = 256) -> float:
    h, e = np.histogram(v, bins=bins)
    c = (e[:-1] + e[1:]) / 2
    w0 = np.cumsum(h)
    w1 = w0[-1] - w0
    m0 = np.cumsum(h * c) / np.maximum(w0, 1)
    m1 = (np.sum(h * c) - np.cumsum(h * c)) / np.maximum(w1, 1)
    return float(c[np.argmax(w0 * w1 * (m0 - m1) ** 2)])


def run(data_dir: str) -> dict:
    pairs = s1f.parse_split_csv(os.path.join(data_dir, s1f.SPLIT_FILES["test"]))
    s1_dir = os.path.join(data_dir, "v1.1/data/flood_events/HandLabeled/S1Hand")
    lb_dir = os.path.join(data_dir, "v1.1/data/flood_events/HandLabeled/LabelHand")
    res = {}
    for band_name, band_idx in (("VV", 1), ("VH", 2)):
        tp = fp = fn = tn = 0
        for a, b in pairs:
            with rasterio.open(os.path.join(s1_dir, a)) as ds:
                x = ds.read(band_idx).astype(np.float64)
            with rasterio.open(os.path.join(lb_dir, b)) as ds:
                y = ds.read(1)
            h, w = min(x.shape[0], y.shape[0]), min(x.shape[1], y.shape[1])
            x, y = x[:h, :w], y[:h, :w]
            valid = (y >= 0) & np.isfinite(x)
            if not valid.any():
                continue
            t = otsu(x[valid])
            pred = (x < t) & valid
            gt = (y == 1) & valid
            tp += int((pred & gt).sum())
            fp += int((pred & ~gt & valid).sum())
            fn += int((~pred & gt & valid).sum())
            tn += int((~pred & ~gt & valid).sum())
        p, r = tp / (tp + fp), tp / (tp + fn)
        res[band_name] = dict(iou=tp / (tp + fp + fn), f1=2 * p * r / (p + r), precision=p,
                              recall=r, accuracy=(tp + tn) / (tp + tn + fp + fn),
                              tp=tp, fp=fp, fn=fn, tn=tn, n_chips=len(pairs))
        print(band_name, json.dumps(res[band_name]), flush=True)
    return res


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-dir", default="data/sen1floods11")
    ap.add_argument("--out-dir", default=str(ROOT / "results" / "flood"))
    args = ap.parse_args(argv)
    res = run(args.data_dir)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cols = ["iou", "f1", "precision", "recall", "accuracy", "tp", "fp", "fn", "tn", "n_chips"]
    with open(out / "baseline_otsu.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["method", "band"] + cols)
        w.writeheader()
        for band, m in res.items():
            w.writerow({"method": "otsu_per_chip", "band": band, **{k: m[k] for k in cols}})
    with open(out / "baseline_otsu.json", "w") as f:
        json.dump({"otsu_per_chip": res, "runinfo": runinfo(args)}, f, indent=2)
    print(f"Wrote {out}/baseline_otsu.csv")
    return res


if __name__ == "__main__":
    main()
