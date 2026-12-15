# Phase 0 report: repository and Colab set-up for the resubmission

Branch `resubmission-v2`, created from `feature/story-page` at `f2a1328`. Local only: nothing has
been pushed, and no other branch was touched. Finding ids refer to `~/audit/CODE_AUDIT.md`.

## Commits

| Commit | Task |
|---|---|
| `bac745e` | phase0(T0): tag submitted state, archive other branches, document branches (B2, G12) |
| `5a6fbd0` | phase0(T1): MIT licence, root README, paper training command in flood README (F6, F7, C4, D7, G5) |
| `902f582` | phase0(T2): honest L4S protocol with a block hold-out split (A1, A2, A3, A4, G2) |
| `90e8483` | phase0(T3): seed and log every training run, resume from last.pt (C1, C2, C4) |
| `e7ad056` | phase0(T4): record Colab's Python version; stop T4, Colab is on 3.13 not 3.12 (C3) |
| `b3000fa` | phase0(T5): paper analysis scripts, Table II evaluation, Makefile (C5, C7, C8) |
| `8ec2f3c` | phase0(T6): pytest suite and CI workflow (B3, E8, F8) |
| `8e33f83` | phase0(T7): Colab runner notebook for the three trainers |
| `4436faa` | phase0: report |
| `497e75e` | phase0(T4): Python 3.12 everywhere, root uv lock, pinned requirements (C3) |
| `d95c256` | phase0: report updated after T4 (Python 3.12, uv lock) |

Local annotated tags: `paper-v1-submitted` (on `f2a1328`), `archive/test-accuracy`,
`archive/flood-management-uav` and `archive/landslide-management` (on the three `origin/` branches).

## Test results

All runs on CPU, macOS (Apple silicon), Python 3.12.12, torch 2.15.0.

- **pytest:** 20 passed in 13 s (`python -m pytest -q`). Also 20 passed in an environment
  without torch (the CI fallback: `Clustering/requirements.txt` + pytest).
  - `test_normalize.py` (6): a dB band with one positive pixel stays dB; a linear band is converted;
    all-NaN goes to the floor; Mekong-like and Spain-like dB chips are kept by the fixed rule and
    blanked by the old one.
  - `test_routing_toy.py` (10): depth penalty 0.09/cm, block above 250 cm, landslide blocked and
    risky x3, disconnected zone unreachable, multiple sources.
  - `test_golden.py` (4): Assam 7 zones, 2.77 -> 1.47 km and 17.54 -> 28.43 km; landslides
    25/65, 5.95 km -> 0, 13.97 vs 28.79 km; Wayanad 451 of 2,470 nodes.
- **Table II re-run** (`flood-management/eval_test.py`, 90 test chips, `best_model.pth`):
  fixed IoU 0.575615, TP 2,123,621, FP 1,123,207, FN 442,480; old IoU 0.441312. Identical to the
  audit and the paper.
- **Otsu baseline** (`flood-management/baselines_otsu.py`): VV IoU 0.210, VH IoU 0.230, as in the audit.
- **Routing repro scripts on Python 3.12** (`make repro-routing`): every number in audit section 1
  matches (the Assam per-zone table, 25/65 and 5.95 km -> 0, 13.97 vs 28.79 km, 451 of 2,470).
- **Paper analysis scripts:** `ablate_routing.py`, `sens_zoning.py` and `ls_ablate.py` regenerate their
  JSONs identically; `ls_runs.py` differs only in the timing fields; `tables_ls.py` and
  `ls_mapdump.py` run.
- **L4S smoke test (T2):** 40 random `.h5` patches in a temporary folder, 1 epoch, CPU. Both
  `--split random3way` (28/6/6) and `--split block --block-size 8` (24/8/8, contiguous) run end to
  end and write `l4s_split.json`, `l4s_norm.json` and `l4s_val_metrics.json`. The fake data was not
  committed.
- **Resume (T3):** for all three trainers, a run stopped after epoch 1 and resumed from `last.pt`
  ends with weights bit-identical to an uninterrupted 2-epoch run (flood: 4 real chips, `unet`;
  L4S: fake patches; Landsat trainer: mocked dataset, as the Landsat composites are not on this Mac).

## CANNOT DO / stopped

- **T4 (one Python version, uv lock):** first stopped because Colab's newest runtime (2026.10) ships
  Python 3.13.18. The team then chose Python 3.12 with Colab pinned to runtime 2026.07 (3.12.13),
  and T4 was completed: root `pyproject.toml`, `uv.lock`, pinned `requirements.txt` exports. In the
  locked environment the 20 tests pass, `make repro-routing` matches audit section 1 with no
  differences, and Table II reproduces. See `docs/ENVIRONMENT.md`.
- **Figures:** `paper/*/analysis/figures*.py` need a LaTeX install (`text.usetex`); none on this Mac.
  Some figure inputs are not produced by any script (`prev/*.png`, `flood_runs.json`) or live outside
  the repo (`report_materials_v2.zip`). `make paper1` / `make paper2` print a TODO line for each.
- **Tests that need weights:** none of the 20 need weights. The weight-dependent check is
  `eval_test.py` (run by `make paper1` when the weights and chips are present), not a pytest.
- **Colab notebook:** written and syntax-checked, not run on Colab from here.

## Other changes worth knowing

- `flood-management/train_cnn.py`: the initial best IoU is -1 instead of 0, so `best_model.pth` is
  always written (it was missing when validation IoU stayed at 0). No default hyper-parameter changed.
- `landslide-management-landsat-col-2/main.py train` and `main.py l4s` now take CLI options
  (`--help`); with no options they behave as before. The Landsat trainer now also writes
  `train_record.json` (events, best epoch, run record) next to the unchanged `history.json`.
- `--resume` should use the same `--epochs` as the original run (the cosine schedule depends on it).

## Needs the team

1. **MIT licence:** `LICENSE` names "the S.A.V.I.O.R authors". All co-authors should agree before the
   branch is pushed to the public repository.
2. **Colab runtime:** decided, Python 3.12 with runtime 2026.07. It stays selectable until about
   mid-2027, so revisit before then.
3. **Pushing the branch and tags.** `origin` is SSH and this Mac's key is rejected, so push over HTTPS:

```bash
git push -u https://github.com/priyams179/major-project-bmsce.git resubmission-v2
git push https://github.com/priyams179/major-project-bmsce.git paper-v1-submitted archive/test-accuracy archive/flood-management-uav archive/landslide-management
```
