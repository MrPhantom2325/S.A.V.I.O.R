#!/usr/bin/env python3
"""Pooled Sen1Floods11 test-set evaluation (paper Table II, audit C7, C8).

Evaluates one checkpoint on the 90 chips of the official hand-labelled test
split (flood_test_data.csv), pooling TP/FP/FN/TN over all valid pixels, once
with the fixed `normalize_s1_band` (dB detected by sign) and once with the old
rule (any pixel > 1.0 means linear power, after NaN -> -35 dB). Same weights.

Started from the audit's eval_test90.py. With flood-management/best_model.pth
the fixed row is IoU 0.575615 (TP 2,123,621, FP 1,123,207, FN 442,480) and the
old row IoU 0.441312.

Usage (from flood-management/):
    python eval_test.py --download                      # fetch the 90 test chips if missing
    python eval_test.py --model models/resnet34_fixed/best_model.pth

Writes to results/flood/ (repo root):
    test_pooled.csv     one row per normalisation (old, fixed)
    test_per_chip.csv   per-chip counts, for the per-region figure
    test_pooled.json    the same pooled numbers plus the run record
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.request
from pathlib import Path

import numpy as np
import torch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import sen1floods11 as s1f  # noqa: E402
from cnn_model import ConfusionMatrixTracker  # noqa: E402
import predict_cnn  # noqa: E402
from common.runinfo import runinfo  # noqa: E402

FIXED_NORM = s1f.normalize_s1_band


def old_normalize_s1_band(band: np.ndarray) -> np.ndarray:
    """The rule that trained best_model.pth (origin/test/accuracy:sen1floods11.py:185-198)."""
    band = np.nan_to_num(band, nan=s1f.DB_MIN)
    band_db = 10.0 * np.log10(np.maximum(band, 1e-6)) if np.any(band > 1.0) else band
    return np.clip((band_db - s1f.DB_MIN) / (s1f.DB_MAX - s1f.DB_MIN), 0, 1).astype(np.float32)


NORMS = {"old": old_normalize_s1_band, "fixed": FIXED_NORM}


def _get(url: str, dest: str) -> None:
    if not os.path.exists(dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        urllib.request.urlretrieve(url, dest + ".part")
        os.replace(dest + ".part", dest)


def download_test_split(data_dir: str) -> None:
    """Fetch only the test split CSV and its 90 chips from the official bucket."""
    base = s1f.GCS_BASE_URL
    rel = s1f.SPLIT_FILES["test"]
    _get(f"{base}/{rel}", os.path.join(data_dir, rel))
    for a, b in s1f.parse_split_csv(os.path.join(data_dir, rel)):
        _get(f"{base}/data/flood_events/HandLabeled/S1Hand/{a}",
             os.path.join(data_dir, "v1.1/data/flood_events/HandLabeled/S1Hand", a))
        _get(f"{base}/data/flood_events/HandLabeled/LabelHand/{b}",
             os.path.join(data_dir, "v1.1/data/flood_events/HandLabeled/LabelHand", b))


def _metrics(tp: int, fp: int, fn: int, tn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"iou": tp / (tp + fp + fn) if tp + fp + fn else 0.0,
            "f1": 2 * p * r / (p + r) if p + r else 0.0,
            "precision": p, "recall": r,
            "accuracy": (tp + tn) / (tp + tn + fp + fn) if tp + tn + fp + fn else 0.0,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}


@torch.no_grad()
def evaluate(model, data_dir: str, in_ch: int, norm: str, device, batch_size: int = 8):
    """Pooled metrics and per-chip counts for one normalisation rule."""
    s1f.normalize_s1_band = NORMS[norm]
    try:
        ds = s1f.Sen1Floods11Dataset(data_dir=data_dir, split="test", in_channels=in_ch)
        dl = torch.utils.data.DataLoader(ds, batch_size=batch_size)
        pooled = ConfusionMatrixTracker(threshold=0.5)
        per_chip, i = [], 0
        for x, y, m in dl:
            logits = model(x.to(device)).cpu()
            pooled.update(logits, y, mask=m)
            for j in range(x.shape[0]):
                t = ConfusionMatrixTracker(threshold=0.5)
                t.update(logits[j:j + 1], y[j:j + 1], mask=m[j:j + 1])
                c = t.compute()
                chip = os.path.basename(ds.samples[i][0]).replace("_S1Hand.tif", "")
                per_chip.append({"norm": norm, "chip": chip, "region": chip.split("_")[0],
                                 **{k: int(c[k]) for k in ("tp", "fp", "fn", "tn")}})
                i += 1
    finally:
        s1f.normalize_s1_band = FIXED_NORM
    c = pooled.compute()
    res = _metrics(*(int(c[k]) for k in ("tp", "fp", "fn", "tn")))
    res["n_chips"] = len(ds)
    return res, per_chip


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-dir", default="data/sen1floods11")
    ap.add_argument("--model", default=str(HERE / "best_model.pth"))
    ap.add_argument("--download", action="store_true", help="fetch the test split if missing")
    ap.add_argument("--out-dir", default=str(ROOT / "results" / "flood"))
    ap.add_argument("--norm", choices=["both", "old", "fixed"], default="both")
    args = ap.parse_args(argv)

    if args.download:
        download_test_split(args.data_dir)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model, arch, in_ch, _ = predict_cnn.load_model(args.model, device)
    model.eval()

    norms = ["old", "fixed"] if args.norm == "both" else [args.norm]
    pooled, chips = {}, []
    for n in norms:
        pooled[n], pc = evaluate(model, args.data_dir, in_ch, n, device)
        chips += pc
        print(n, json.dumps(pooled[n]), flush=True)
    if not pooled[norms[0]]["n_chips"]:
        sys.exit(f"No test chips under {args.data_dir}; run with --download")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cols = ["norm", "n_chips", "iou", "f1", "precision", "recall", "accuracy", "tp", "fp", "fn", "tn"]
    with open(out / "test_pooled.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for n in norms:
            w.writerow({"norm": n, **{k: pooled[n][k] for k in cols[1:]}})
    with open(out / "test_per_chip.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["norm", "chip", "region", "tp", "fp", "fn", "tn"])
        w.writeheader()
        w.writerows(chips)
    record = {"model": args.model, "arch": arch, "in_channels": in_ch, "pooled": pooled,
              "runinfo": runinfo(args)}
    with open(out / "test_pooled.json", "w") as f:
        json.dump(record, f, indent=2)
    print(f"Wrote {out}/test_pooled.csv, test_per_chip.csv, test_pooled.json")
    return pooled


if __name__ == "__main__":
    main()
