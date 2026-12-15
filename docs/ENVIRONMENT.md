# Environment

## Python version: open question (Phase 0, T4 stopped)

The plan was one Python version, 3.12, for everything: the landslide `pyproject.toml` already needs
Python >= 3.12, and Colab was expected to run 3.12.

Checked on 2026-12-15 against Google's
[Colab runtime version FAQ](https://research.google.com/colaboratory/runtime-version-faq.html):

| Colab runtime | Python | PyTorch | Ubuntu |
|---|---|---|---|
| **2026.10 (newest; notebooks use the latest runtime by default)** | **3.13.18** | 2.11.0 | 24.04.5 |
| 2026.07 | 3.12.13 | 2.11.0 | 22.04.5 |
| 2026.04 | 3.12.13 | | |
| 2026.01 | 3.12.12 | | |

Past runtimes can be pinned for one year after their release.

**Colab now ships Python 3.13, not 3.12**, so T4 (root `pyproject.toml`, `uv.lock`, pinned
`requirements.txt` exports, the 3.12 re-run of the routing repro scripts) was stopped here, as the
Phase 0 plan asks. The team has to choose one of:

1. Keep 3.12 and pin Colab to runtime 2026.07 (available until about mid-2027).
2. Move everything to 3.13 (check that `rasterio`, `geopandas`, `torch` and the rest have 3.13 wheels).

Until then, use the existing per-folder environments described in `SETUP.md`.

## What was used for the Phase 0 checks

The Phase 0 smoke tests and the pytest suite were run locally on macOS (Apple silicon) with
Python 3.12.12 (installed by uv) and torch 2.15.0, CPU only, in a throwaway virtual environment.
