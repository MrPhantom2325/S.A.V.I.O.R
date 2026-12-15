"""Temperature scaling and calibration error (plan 1b, flood-management/calibration.py)."""
import numpy as np
import pytest

import calibration as cal


def _overconfident(n=200_000, true_t=2.0, seed=0):
    rng = np.random.default_rng(seed)
    z = rng.normal(0, 4, n)                      # the model's logits
    gt = rng.random(n) < cal.sigmoid(z / true_t)  # truth is softer than the model claims
    return z, gt


def test_temperature_recovers_overconfidence():
    z, gt = _overconfident()
    t = cal.fit_temperature(z[None, :], gt)
    assert t == pytest.approx(2.0, rel=0.05)
    raw, fixed = cal.ensemble_prob(z[None], 1.0), cal.ensemble_prob(z[None], t)
    assert cal.ece(fixed, gt) < 0.01 < cal.ece(raw, gt)
    assert cal.nll(fixed, gt) < cal.nll(raw, gt)


def test_ensemble_prob_is_mean_of_member_probs():
    lg = np.array([[0.0, 2.0], [0.0, -2.0]])
    assert np.allclose(cal.ensemble_prob(lg), [0.5, 0.5])


def test_accumulator_matches_one_shot():
    z, gt = _overconfident(20_000, seed=1)
    p = cal.sigmoid(z)
    acc = cal.Accumulator()
    for chunk in np.array_split(np.arange(len(p)), 7):
        acc.update(p[chunk], gt[chunk])
    r = acc.result()
    assert r["ece"] == pytest.approx(cal.ece(p, gt))
    assert r["brier"] == pytest.approx(cal.brier(p, gt))
    assert r["nll"] == pytest.approx(cal.nll(p, gt))
    assert sum(b["count"] for b in r["reliability"]) == len(p)
