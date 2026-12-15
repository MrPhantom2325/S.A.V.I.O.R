#!/usr/bin/env python3
"""Non-learned flood-mapping baselines on Sen1Floods11 (audit D4, plan 1a).

Every baseline marks a pixel as water when its backscatter in dB is below a
threshold, on one band (VV or VH). They differ in where the threshold comes from:

  otsu_per_chip   Otsu's threshold on each chip's own histogram (the audit's
                  otsu_test90.py; it over-labels chips with little water)
  otsu_global     one Otsu threshold on the pooled histogram of the validation
                  chips, applied to every test chip
  fixed_db        one fixed threshold, the dB value that gives the best pooled
                  IoU on the validation chips (grid -30 to -10 dB, 0.25 dB step)

Thresholds are fitted on the validation split only, then scored once on the
test split (90 chips) and on the 15 Bolivia chips, with the same pooled and
per-chip-mean scores as eval_test.py. The fourth baseline in the plan, the
2-channel U-Net, is a training run: train_cnn.py --arch unet --in-channels 2.

Usage (from flood-management/):
    python baselines.py --data-dir data/sen1floods11 --download
Writes results/flood/baselines.csv and baselines.json (repo root).
With the 90 test chips, otsu_per_chip gives pooled IoU 0.210 (VV) and 0.230 (VH),
as in the audit.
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
from seg_metrics import summarize  # noqa: E402
from common.runinfo import runinfo  # noqa: E402

BANDS = {"VV": 1, "VH": 2}
GRID_DB = np.arange(-30.0, -10.0 + 1e-9, 0.25)


def otsu(v: np.ndarray, bins: int = 256) -> float:
    """Otsu's threshold (between-class variance maximum) of a 1-D sample."""
    h, e = np.histogram(v, bins=bins)
    c = (e[:-1] + e[1:]) / 2
    w0 = np.cumsum(h)
    w1 = w0[-1] - w0
    m0 = np.cumsum(h * c) / np.maximum(w0, 1)
    m1 = (np.sum(h * c) - np.cumsum(h * c)) / np.maximum(w1, 1)
    return float(c[np.argmax(w0 * w1 * (m0 - m1) ** 2)])


def load_chips(data_dir: str, split: str) -> list[dict]:
    """Valid dB values per band and the water label, for every chip of a split."""
    pairs = s1f.parse_split_csv(os.path.join(data_dir, s1f.SPLIT_FILES[split]))
    s1_dir = os.path.join(data_dir, "v1.1/data/flood_events/HandLabeled/S1Hand")
    lb_dir = os.path.join(data_dir, "v1.1/data/flood_events/HandLabeled/LabelHand")
    chips = []
    for a, b in pairs:
        pa, pb = os.path.join(s1_dir, a), os.path.join(lb_dir, b)
        if not (os.path.exists(pa) and os.path.exists(pb)):
            continue
        with rasterio.open(pa) as ds:
            x = ds.read([1, 2]).astype(np.float64)
        with rasterio.open(pb) as ds:
            y = ds.read(1)
        h, w = min(x.shape[1], y.shape[0]), min(x.shape[2], y.shape[1])
        x, y = x[:, :h, :w], y[:h, :w]
        chip = {"chip": a.replace("_S1Hand.tif", ""), "gt": None, "VV": None, "VH": None}
        valid = (y >= 0) & np.isfinite(x).all(axis=0)
        chip["gt"] = (y[valid] == 1)
        for name, i in BANDS.items():
            chip[name] = x[i - 1][valid]
        chips.append(chip)
    return chips


def counts(pred: np.ndarray, gt: np.ndarray) -> dict:
    return {"tp": int((pred & gt).sum()), "fp": int((pred & ~gt).sum()),
            "fn": int((~pred & gt).sum()), "tn": int((~pred & ~gt).sum())}


def score(chips: list[dict], band: str, thr) -> dict:
    """thr: a number, or a function chip-values -> threshold (per-chip methods)."""
    rows = []
    for c in chips:
        v = c[band]
        t = thr(v) if callable(thr) else thr
        rows.append({"chip": c["chip"], **counts(v < t, c["gt"])})
    return summarize(rows)


def fit_fixed_db(chips: list[dict], band: str) -> float:
    """dB threshold with the best pooled IoU on these chips (validation)."""
    v = np.concatenate([c[band] for c in chips])
    g = np.concatenate([c["gt"] for c in chips])
    order = np.argsort(v)
    v, g = v[order], g[order]
    cum_tp = np.concatenate([[0], np.cumsum(g)])
    n_pos = int(g.sum())
    best, best_t = -1.0, float(GRID_DB[0])
    for t in GRID_DB:
        k = int(np.searchsorted(v, t, side="left"))     # pixels with v < t
        tp = int(cum_tp[k])
        iou = tp / (k + n_pos - tp) if k + n_pos - tp else 0.0
        if iou > best:
            best, best_t = iou, float(t)
    return best_t


def run(data_dir: str, eval_splits=("test", "bolivia")) -> dict:
    val = load_chips(data_dir, "val")
    if not val:
        raise SystemExit(f"No validation chips under {data_dir}; run with --download")
    fitted = {}
    for band in BANDS:
        fitted[("otsu_global", band)] = otsu(np.concatenate([c[band] for c in val]))
        fitted[("fixed_db", band)] = fit_fixed_db(val, band)
    res = {"thresholds_db": {f"{m}/{b}": t for (m, b), t in fitted.items()},
           "fitted_on": f"val ({len(val)} chips)"}
    for split in eval_splits:
        chips = load_chips(data_dir, split)
        if not chips:
            print(f"[{split}] no chips - skipped")
            continue
        for band in BANDS:
            for method, thr in (("otsu_per_chip", otsu),
                                ("otsu_global", fitted[("otsu_global", band)]),
                                ("fixed_db", fitted[("fixed_db", band)])):
                m = score(chips, band, thr)
                m["threshold_db"] = None if callable(thr) else thr
                res.setdefault(split, {})[f"{method}/{band}"] = m
                print(f"[{split}] {method:13s} {band}: pooled IoU {m['iou']:.3f}  "
                      f"per-chip mean IoU {m['chip_mean_iou']:.3f}", flush=True)
    return res


def download(data_dir: str) -> None:
    import eval_test
    for split in ("val", "test", "bolivia"):
        eval_test.download_test_split(data_dir, split)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-dir", default="data/sen1floods11")
    ap.add_argument("--download", action="store_true",
                    help="fetch the val, test and Bolivia chips if missing (~400 MB)")
    ap.add_argument("--out-dir", default=str(ROOT / "results" / "flood"))
    args = ap.parse_args(argv)
    if args.download:
        download(args.data_dir)
    res = run(args.data_dir)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cols = ["iou", "f1", "precision", "recall", "accuracy", "chip_mean_iou", "chip_mean_f1",
            "n_chips", "n_empty", "threshold_db", "tp", "fp", "fn", "tn"]
    with open(out / "baselines.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["split", "method", "band"] + cols)
        w.writeheader()
        for split in ("test", "bolivia"):
            for key, m in res.get(split, {}).items():
                method, band = key.split("/")
                w.writerow({"split": split, "method": method, "band": band,
                            **{k: m[k] for k in cols}})
    with open(out / "baselines.json", "w") as f:
        json.dump({**res, "runinfo": runinfo(args)}, f, indent=2)
    print(f"Wrote {out}/baselines.csv and baselines.json")
    return res


if __name__ == "__main__":
    main()
