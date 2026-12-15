"""Segmentation scores shared by the flood evaluation scripts.

Two ways to average over a set of chips, both reported (plan 1a):

* pooled: TP/FP/FN/TN summed over every valid pixel of every chip, then one IoU.
  This is what train_cnn.evaluate and the first submission report.
* per-chip mean: IoU computed on each chip, then averaged. This is how most
  Sen1Floods11 papers report (e.g. Bonafilia et al. 2020), so it is the number
  to compare with them. A chip with no water in the label and none predicted has
  no IoU (0/0); it is left out of the mean and counted in n_empty.
"""

from __future__ import annotations

from typing import Iterable, Mapping


def metrics(tp: int, fp: int, fn: int, tn: int) -> dict:
    """Pooled scores from confusion counts; 0.0 where a ratio is undefined."""
    tp, fp, fn, tn = int(tp), int(fp), int(fn), int(tn)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"iou": tp / (tp + fp + fn) if tp + fp + fn else 0.0,
            "f1": 2 * p * r / (p + r) if p + r else 0.0,
            "precision": p, "recall": r,
            "accuracy": (tp + tn) / (tp + tn + fp + fn) if tp + tn + fp + fn else 0.0,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def chip_iou(row: Mapping) -> float | None:
    """IoU of one chip, or None when the chip has no water in label or prediction."""
    u = row["tp"] + row["fp"] + row["fn"]
    return row["tp"] / u if u else None


def summarize(rows: Iterable[Mapping]) -> dict:
    """Pooled scores plus per-chip mean IoU and F1 over rows of tp/fp/fn/tn."""
    rows = list(rows)
    tot = {k: sum(int(r[k]) for r in rows) for k in ("tp", "fp", "fn", "tn")}
    out = metrics(**tot)
    ious, f1s = [], []
    for r in rows:
        i = chip_iou(r)
        if i is not None:
            ious.append(i)
            f1s.append(2 * i / (1 + i))          # F1 = 2 IoU / (1 + IoU) on one chip
    out["n_chips"] = len(rows)
    out["n_empty"] = len(rows) - len(ious)
    out["chip_mean_iou"] = sum(ious) / len(ious) if ious else 0.0
    out["chip_mean_f1"] = sum(f1s) / len(f1s) if f1s else 0.0
    return out
