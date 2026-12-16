# Phase 1 (flood paper): what is in the repo, and the Colab runs still to do

All code changes are on `resubmission-v2`. Nothing below is a paper number until it comes from
the seeded Colab runs and a saved results file.

## Done on the Mac

| Plan item | Where |
|---|---|
| 1a Bolivia held out of training, scored as the out-of-region test | `train_cnn.py --bolivia holdout` (default) |
| 1a Pooled and per-chip mean IoU everywhere | `seg_metrics.py`, `eval_test.py --split test\|bolivia\|val`, `test_results.json` |
| 1a Baselines: per-chip Otsu, global Otsu, fixed dB (fitted on validation) | `baselines.py` |
| 1a Focal Tversky parameters as flags (default exponent 1.33, as submitted) | `train_cnn.py --ft-alpha --ft-beta --ft-gamma` |
| 1b Temperature scaling, ECE, reliability table, ensemble and MC dropout | `calibration.py`, `calibrate.py` |
| 1b Ensemble / MC-dropout scene probability and spread GeoTIFFs | `test_custom_s1.py --model a b c --temperature T --mc K --save-prob` |
| 1b Sampled flood maps, uncertain depth, risk-aware cost, scenario scoring | `Clustering/uncertain_routing.py` |
| 1b Four routers and the lambda / tau / penalty / block-depth sweeps on a scene | `paper/flood/analysis/uncertain_routing_eval.py` |
| 1c Sentinel-1 scenes from Planetary Computer, no account; window-only reads | `fetch_s1_pc.py --remote`, `test_custom_s1.py --bbox` |
| 1c OpenStreetMap roads as of the event date | `sar_scenes.py ingest --roads-date 2024-07-06T00:00:00Z` |

Tests: `pytest` covers the metrics, baselines, calibration and the router (including that the
risk-aware router with lambda 0 and agreeing samples is exactly today's router).

## Numbers measured on the Mac (CPU), for orientation only

On the 90 test chips (thresholds fitted on the 89 validation chips):

| Method | Pooled IoU | Per-chip mean IoU |
|---|---|---|
| Submitted model (`best_model.pth`, fixed normalisation) | 0.576 | 0.337 |
| Fixed threshold, VH < -23.25 dB | 0.537 | 0.287 |
| Global Otsu, VH (-20.8 dB) | 0.483 | 0.279 |
| Fixed threshold, VV < -16.75 dB | 0.464 | 0.266 |
| Per-chip Otsu, VH / VV | 0.230 / 0.210 | 0.222 / 0.210 |

The simple VH threshold comes within 4 IoU points of the submitted model on pooled IoU. The
retrained, seeded models need to beat it clearly, and the paper should show this table.

MC dropout on the submitted model (5 passes, ASPP dropout 0.2): the member spread is almost zero
(mean standard deviation 0.0001), so MC dropout gives no useful uncertainty here. The deep
ensemble of seeds is the method to use. Its fitted temperature was 1.49 (the model is
over-confident); temperature scaling lowered NLL and Brier on test but not ECE.

Assam preview with the old weights (CPU, MC dropout x3), first submission's 30 km window: the
6 July 2024 scene and the 19 May 2024 scene were read from Planetary Computer (window only, tens
of MB), giving 276 km2 of new flood and 277 km2 of permanent water. Some slope-masked (no-data)
patches sit on the river, where the coarse terrain tiles are noisy: check them in the real run.

## Colab results (15 Dec 2026, T4, Bolivia held out of training)

Per-run values in `results/flood/phase1/runs_summary.csv` (copied from each run's
`test_results.json` on Drive); calibration and baselines in `results/flood/phase1/`.
Mean ± standard deviation over seeds:

| Model | Seeds | Test pooled IoU | Test per-chip IoU | Bolivia pooled IoU | Bolivia per-chip IoU |
|---|---|---|---|---|---|
| ResNet-34 U-Net, focal Tversky gamma 1.33 (paper) | 5 | 64.9 ± 1.0 | 39.2 ± 1.0 | 64.1 ± 1.9 | 40.6 ± 1.3 |
| 5-seed ensemble of the above | - | 65.7 | 40.0 | 65.0 | 41.4 |
| Same, gamma 0.75 (the cited value) | 3 | 65.2 ± 1.2 | 38.7 ± 1.9 | 64.8 ± 0.7 | 40.5 ± 1.3 |
| 2-channel U-Net, BCE + Dice | 3 | 62.5 ± 0.5 | 34.2 ± 0.6 | 56.9 ± 0.9 | 32.7 ± 1.4 |
| Submitted weights, fixed normalisation | 1 | 57.6 | 33.7 | (trained on Bolivia) | |
| Submitted weights, old normalisation (as in the first submission) | 1 | 44.1 | 23.9 | | |
| VH < -23.25 dB (fitted on validation) | - | 53.7 | 28.7 | 56.3 | 34.6 |
| Global Otsu, VH | - | 48.3 | 27.9 | 66.4 | 44.2 |

- The focal Tversky exponent makes no measurable difference (1.33 vs 0.75 within one standard
  deviation): keep 1.33 and report 0.75 as the ablation.
- The 2-channel U-Net is 2.4 points behind on test but 7 points behind on Bolivia: the
  ResNet-34 model generalises better out of region.
- Global Otsu does well on Bolivia (66.4 pooled), where water is bimodal and abundant; the
  per-chip numbers show it is less consistent.
- Calibration: the ensemble's fitted temperature is 0.92 (close to 1, slightly under-confident);
  test ECE 0.038 raw, 0.031 calibrated. MC dropout x20 on one model gives a spread of 0.001
  versus 0.025 for the ensemble, so the ensemble is the uncertainty source for routing.
- Seeds 0 and 1 ran on Colab's own Python 3.12.13 (runtime 2026.07); the rest on the uv
  Python 3.12.3 environment, same pinned packages and torch 2.15.0+cu132.
- Submitted weights scored on the Mac (they are not in git): `results/flood/phase1/submitted_weights/`. Not run yet: cell 7 (Assam 2024).

## Colab runs: `notebooks/phase1_flood.ipynb`

T4 GPU, any runtime version (cell 4 builds its own Python 3.12 with uv). Run all cells; finished runs are skipped and an interrupted run resumes
from `last.pt`, so after a disconnect just run all cells again.

| Cell | What it does | Approx. T4 time |
|---|---|---|
| 5 | 5 seeded ResNet-34 paper models (Bolivia held out), 3-seed 2-channel U-Net, 3-seed loss exponent 0.75 | about 4 h |
| 6 | threshold baselines, 5-model ensemble calibration, MC dropout x20 on seed 0, old weights old vs fixed | 30 min |
| 7 | Assam 6 July 2024: ensemble map, scene with roads as of the event, four routers and sweeps | 30-60 min |
| 8 | zips every result file to `MyDrive/savior-resubmission/results_flood_phase1.zip` | 1 min |

Unzip that file into the repo's `results/flood/` on the Mac and Claude checks it.

## Phase 1b: North-East fine-tune (16 Dec 2026, `notebooks/phase1b_ne_finetune.ipynb`)

The Phase 1 ensemble over-predicted water on the Assam 6 July 2024 scene (water IoU 0.40 against
Copernicus GFM, `results/flood/phase1/assam2024/README.md`). Each member was fine-tuned on 638
real North-East chips labelled with GFM observed water (`flood-management/build_ne_chips.py`,
release `ne_chips_v1`). Full numbers: `results/flood/phase1b/README.md`.

| | Phase 1 ensemble members | Fine-tuned members |
|---|---|---|
| North-East 2022 test IoU (unseen year) | 47.1 | 62.7 |
| Sen1Floods11 test IoU | 64.9 | 59.9 |
| Bolivia IoU | 64.1 | 49.3 |
| Assam 2024 water IoU vs GFM | 0.395 | 0.701 |
| Assam 2024 flood km2 in the case-study box | 317 | 102 |

The regional gain costs global skill (Bolivia most); the paper reports both models. Routing on the
fine-tuned map (17 zones, safe points on both banks): on the 7 zones every router reaches, the
shortest route fails in 22% of held-out scenarios, the depth-aware routers in 2.4-4.4%.
lambda has no effect on this scene (mean probability on wet pixels 0.95), so the risk-aware and
expected-depth routers tie; tau trades failures for reach. See the routing notes in
`results/flood/phase1b/README.md`.

## Plan check (16 Dec 2026)

| Plan item | State |
|---|---|
| 1a retrain, Bolivia held out, pooled + per-chip IoU, four baselines, 0.75 ablation | done |
| 1a loss exponent and learning-rate source in the paper text | open (learning rate: team to confirm) |
| 1b ensemble vs MC dropout, temperature scaling, ECE | done; reliability diagram `results/flood/figures/fig_reliability.pdf` (`figures.py reliability`) |
| 1b sampled depth, risk-aware cost, scenario scoring, four routers and sweeps | done; lambda shows no effect on Assam 2024 (see above) |
| 1c 6 July 2024 map, 19 May permanent water, roads as of the event | done |
| 1c independent extent check | done: GFM (Sentinel-2 cloudy 26 Jun-19 Jul) |
| 1c ASDMA relief camps and affected circles | done, circle level: `results/flood/phase1b/assam2024/ASDMA_2024-07-07.md` |
| 1c per-zone routing table, disconnected apart from cut off | done: `uncertain_routing_<key>_zones.csv`, `n_disconnected` / `n_flood_cut` |
| 1c 2016 mosaic as secondary example, 40 of 68 chips in training | open (paper text) |

## Still open in Phase 1

- Show the lambda term mattering, or reframe the method around the chance-constrained block:
  a second North-East event with less certain water would test it and add zones.
- Which model the paper leads with (Phase 1 ensemble or North-East fine-tuned).
- The paper text: focal Tversky exponent (1.33, not 0.75) and where the learning rate came from.
- Keep the 2016 mosaic only as a secondary example, saying 40 of 68 chips were training data.
