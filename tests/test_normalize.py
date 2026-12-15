"""normalize_s1_band: the dB-versus-linear unit test (audit B1, B3, B5).

The fixed rule (flood-management/sen1floods11.py) calls a band linear power only
if it has no negative value. The old rule, which trained best_model.pth, called
it linear whenever any pixel exceeded 1.0 after NaN -> -35 dB, so dB chips with
one bright pixel were log-transformed a second time and blanked.
"""
import importlib
import sys
import types

import numpy as np
import pytest


def _import_sen1floods11():
    """Import sen1floods11 even where torch or rasterio is not installed (CI routing env).

    normalize_s1_band needs only NumPy; stand-ins are used for the two heavy
    imports and removed again afterwards.
    """
    stubs = {}
    try:
        import torch  # noqa: F401
    except ImportError:
        torch = types.ModuleType("torch")
        utils = types.ModuleType("torch.utils")
        data = types.ModuleType("torch.utils.data")
        data.Dataset = object
        data.DataLoader = object
        torch.utils, utils.data = utils, data
        stubs.update({"torch": torch, "torch.utils": utils, "torch.utils.data": data})
    try:
        import rasterio  # noqa: F401
    except ImportError:
        stubs["rasterio"] = types.ModuleType("rasterio")
    sys.modules.update(stubs)
    try:
        return importlib.import_module("sen1floods11")
    finally:
        for k in stubs:
            sys.modules.pop(k, None)


s1f = _import_sen1floods11()
DB_MIN, DB_MAX = s1f.DB_MIN, s1f.DB_MAX


def old_normalize(band):
    """The rule on origin/test/accuracy:flood-management/sen1floods11.py:185-198."""
    band = np.nan_to_num(band, nan=DB_MIN)
    band_db = 10.0 * np.log10(np.maximum(band, 1e-6)) if np.any(band > 1.0) else band
    return np.clip((band_db - DB_MIN) / (DB_MAX - DB_MIN), 0, 1).astype(np.float32)


def expected_db(band_db):
    return np.clip((np.nan_to_num(band_db, nan=DB_MIN) - DB_MIN) / (DB_MAX - DB_MIN), 0, 1)


def make_db_band(rng, water_frac, bright):
    """A 64x64 dB chip: land near -12 dB, water near -22 dB, plus bright pixels in dB."""
    band = rng.normal(-12.0, 2.0, (64, 64))
    water = rng.random((64, 64)) < water_frac
    band[water] = rng.normal(-22.0, 1.5, water.sum())
    for (i, j), v in bright.items():
        band[i, j] = v
    return band.astype(np.float32)


def test_db_band_with_one_positive_pixel_stays_db():
    rng = np.random.default_rng(0)
    band = make_db_band(rng, 0.3, {(10, 10): 0.4})
    out = s1f.normalize_s1_band(band)
    np.testing.assert_allclose(out, expected_db(band), atol=1e-6)


def test_linear_band_is_converted_to_db():
    rng = np.random.default_rng(1)
    band_db = make_db_band(rng, 0.3, {})
    linear = (10.0 ** (band_db / 10.0)).astype(np.float32)   # all positive, all < 1
    out = s1f.normalize_s1_band(linear)
    np.testing.assert_allclose(out, expected_db(band_db), atol=1e-4)


def test_all_nan_band_maps_to_floor():
    out = s1f.normalize_s1_band(np.full((8, 8), np.nan, np.float32))
    assert out.dtype == np.float32
    assert np.all(out == 0.0)


@pytest.mark.parametrize("name, water_frac, bright", [
    # Mekong-like: mostly open water, one bright scatterer above 1 dB
    ("mekong", 0.7, {(5, 5): 2.5}),
    # Spain-like: urban bright returns several dB above 1
    ("spain", 0.2, {(3, 4): 6.0, (30, 31): 4.2, (50, 12): 1.8}),
])
def test_failure_chips_fixed_vs_old(name, water_frac, bright):
    rng = np.random.default_rng(42)
    band = make_db_band(rng, water_frac, bright)
    band[0, :4] = np.nan                          # nodata, as in real chips
    assert np.nanmax(band) > 1.0 and np.nanmin(band) < 0

    fixed = s1f.normalize_s1_band(band)
    np.testing.assert_allclose(fixed, expected_db(band), atol=1e-6)
    water = band < -18
    assert fixed[water].mean() < fixed[~water & np.isfinite(band)].mean()

    old = old_normalize(band)
    # the old rule logs the dB values again: every non-positive pixel becomes 1e-6 -> -60 dB -> 0
    assert np.mean(old == 0.0) > 0.95
    assert not np.allclose(old, fixed)
