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

## Still open in Phase 1

- Comparison of the 2024 flood extent with an independent map (Copernicus Global Flood
  Monitoring, or a clear Sentinel-2 image if one exists) and with ASDMA relief-camp reports.
- The paper text: focal Tversky exponent (1.33, not 0.75) and where the learning rate came from.
- Keep the 2016 mosaic only as a secondary example, saying 40 of 68 chips were training data.
