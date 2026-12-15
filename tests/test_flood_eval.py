"""Flood evaluation helpers (plan 1a): pooled vs per-chip scores, threshold baselines."""
import importlib

import numpy as np
import pytest

from test_normalize import _import_sen1floods11

_import_sen1floods11()
seg = importlib.import_module("seg_metrics")
baselines = importlib.import_module("baselines")


def test_pooled_and_chip_mean_differ():
    rows = [{"tp": 90, "fp": 10, "fn": 0, "tn": 900},     # big flooded chip, IoU 0.9
            {"tp": 1, "fp": 9, "fn": 0, "tn": 990}]       # almost dry chip, IoU 0.1
    s = seg.summarize(rows)
    assert s["iou"] == pytest.approx(91 / 110)            # pooled: dominated by the big chip
    assert s["chip_mean_iou"] == pytest.approx(0.5)       # per chip: (0.9 + 0.1) / 2
    assert s["n_chips"] == 2 and s["n_empty"] == 0


def test_empty_chip_left_out_of_mean():
    rows = [{"tp": 5, "fp": 5, "fn": 0, "tn": 90},
            {"tp": 0, "fp": 0, "fn": 0, "tn": 100}]       # no water anywhere: 0/0
    s = seg.summarize(rows)
    assert s["n_empty"] == 1
    assert s["chip_mean_iou"] == pytest.approx(0.5)
    assert s["chip_mean_f1"] == pytest.approx(2 * 0.5 / 1.5)
    assert seg.chip_iou(rows[1]) is None


def test_metrics_zero_safe():
    m = seg.metrics(0, 0, 0, 10)
    assert m["iou"] == 0.0 and m["accuracy"] == 1.0


def _chip(name, water_db, dry_db):
    v = np.concatenate([water_db, dry_db])
    gt = np.concatenate([np.ones(len(water_db), bool), np.zeros(len(dry_db), bool)])
    return {"chip": name, "gt": gt, "VV": v, "VH": v}


def test_fixed_db_threshold_separates_classes():
    rng = np.random.default_rng(0)
    chips = [_chip(f"c{i}", rng.uniform(-28, -22, 200), rng.uniform(-14, -8, 800)) for i in range(3)]
    t = baselines.fit_fixed_db(chips, "VH")
    assert -22 <= t <= -14                                 # anywhere in the gap is perfect
    s = baselines.score(chips, "VH", t)
    assert s["iou"] == pytest.approx(1.0) and s["chip_mean_iou"] == pytest.approx(1.0)


def test_otsu_finds_bimodal_gap():
    rng = np.random.default_rng(1)
    v = np.concatenate([rng.normal(-25, 1, 5000), rng.normal(-10, 1, 5000)])
    # any cut in the empty gap is equally good; this Otsu returns the bin centre
    # just above the water mode (as the audit's otsu_test90.py did)
    assert -22 < baselines.otsu(v) < -13


def test_per_chip_threshold_callable():
    rng = np.random.default_rng(2)
    chips = [_chip("a", rng.normal(-25, 0.5, 300), rng.normal(-10, 0.5, 300))]
    s = baselines.score(chips, "VV", baselines.otsu)
    assert s["iou"] > 0.99                   # bin-centre threshold may miss the top water pixel
