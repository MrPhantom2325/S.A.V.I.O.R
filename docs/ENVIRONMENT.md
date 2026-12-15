# Environment

## Python version: 3.12 everywhere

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

**Colab now ships PyColab's newest runtime ships Python 3.13, so T4 was first stopped. On 2026-12-15 the team chose to
**keep Python 3.12** and **pin Colab to runtime 2026.07** (Python 3.12.13). Past runtimes stay
selectable for one year after release, so this holds until about mid-2027; revisit before then.

In Colab: Runtime > Change runtime type > Runtime version: **2026.07**, hardware accelerator **T4 GPU**.
`notebooks/colab_runner.ipynb` warns when the runtime is not Python 3.12.

## Locked environment

The root `pyproject.toml` (managed by [uv](https://docs.astral.sh/uv/), `requires-python = "==3.12.*"`)
holds four dependency groups, merged from the old requirement lists; `uv.lock` pins every package.

| Group | For | Merged from |
|---|---|---|
| `flood` | `flood-management/` | `flood-management/requirements.txt` |
| `routing` | `Clustering/`, `story/audit/*_repro.py`, `paper/*/analysis` | `Clustering/requirements.txt` |
| `landslide` | `landslide-management-landsat-col-2/` | its `pyproject.toml` |
| `dev` | pytest | |

Where the lists disagreed, the stricter lower bound was kept (e.g. numpy >= 2.5.4, torch >= 2.14.1).

```bash
uv sync --group dev --group routing              # tests and routing
uv sync --all-groups                             # everything
uv lock                                          # after editing pyproject.toml
```

The `requirements.txt` files are pinned exports of the same lock, for `pip install -r` on Colab:

```bash
uv export --only-group flood     --no-hashes -o flood-management/requirements.txt
uv export --only-group routing   --no-hashes -o Clustering/requirements.txt
uv export --only-group landslide --no-hashes -o landslide-management-landsat-col-2/requirements.txt
```

`landslide-management-landsat-col-2/pyproject.toml` and its own `uv.lock` are kept for now;
the root lock is the one the resubmission uses.

## Python 3.12 check of the routing code

With `uv sync --all-groups` (Python 3.12.12, torch 2.15.0, numpy 2.5.5, scikit-learn 1.10.0,
rasterio 1.5.2), `make repro-routing` reproduces every number in audit section 1: Assam 7 zones,
per-zone km and depth, >200 cm zones 3 vs 0 (2.77 -> 1.47 km, 17.54 -> 28.43 km); 28 landslide
scenes 25/65 crossings, 5.95 km -> 0, 13.97 vs 28.79 km; Wayanad 451 of 2,470 nodes. No differences.
`flood-management/eval_test.py` gives IoU 0.575615 (fixed) and 0.441312 (old) in the same environment.

 the Phase 0 checks

The Phase 0 smoke tests and the pytest suite were run locally on macOS (Apple silicon) with
Python 3.12.12 and torch 2.15.0, CPU only: first in a throwaway virtual environment, then again in
the locked `.venv` from `uv sync --all-groups` (20 passed).
