# Phase 1h: new events mapped at district scale, checked against Copernicus GFM

Notebook `notebooks/phase1h_new_events.ipynb` (Colab T4; Cachar events on Kaggle,
`phase1h_new_events_kaggle.ipynb`). Same pipeline as Phase 1e: North-East 5-member ensemble, T = 1.275,
TTA, tiles of ~0.3 x 0.25 deg mosaicked. Maps, probabilities and GFM agreement rasters are in
`datasets_used/03_flood_maps/phase1h_passes/` (not in git, 208 MB); per-pass scores here
(`gfm_comparison_*.json`, `gfm_summary.csv`).

## Upper Assam, June-August 2026 (never used in training), 13 passes, box 94.0-95.0 E, 26.6-27.2 N

| date | flood IoU | precision | recall | ours km2 | GFM km2 |
|---|---|---|---|---|---|
| 4-28 Jun (5 passes) | 0.02-0.16 | 0.03-0.19 | 0.09-0.52 | 67-207 | 23-74 |
| 3-5 Jul | 0.08-0.09 | 0.09-0.11 | 0.31-0.38 | 111-186 | 40-41 |
| 15 Jul | 0.27 | 0.30 | 0.71 | 410 | 175 |
| 17 Jul | 0.18 | 0.21 | 0.57 | 277 | 100 |
| **27 Jul (peak)** | **0.47** | 0.49 | **0.91** | 552 | 298 |
| 29 Jul | 0.39 | 0.43 | 0.83 | 463 | 240 |
| 8 Aug | 0.42 | 0.47 | 0.82 | 492 | 279 |
| 10 Aug | 0.36 | 0.39 | 0.85 | 369 | 169 |

Compared on 37-47% of the box (GFM excludes ~52%: its exclusion mask covers hills, towns and dense
vegetation). All-water IoU 0.62-0.74 on most passes, 0.27-0.32 on four early passes (14, 16, 28 Jun,
5 Jul; not looked into yet).

Reading: the same pattern as Silchar 2022 and Assam 2024 (Phase 1e). When the flood is large, ours
finds 82-91% of GFM's flood and agreement is 0.36-0.47; on small pre-peak floods agreement is low
because our map marks ~2-4x GFM's area (waterlogged fields GFM leaves out, see phase1d seasonal/ and
landcover/). The pipeline carries over to an unseen 2026 event mapped by a different satellite
(Sentinel-1D from July) with no retuning.

## Cachar (Barak 2025, May 2022, June-July 2022 district): in progress
Barak 21 May 2025 (Colab): flood IoU 0.17, recall 0.40, compared on 33% of the box. The rest runs on Kaggle.

**To do:** passes whose Copernicus check failed on Kaggle (missing `exclusion_mask`, e.g. Barak 12 Jun 2025)
must be re-scored with the fixed `compare_gfm.py` once the Kaggle output is in.
