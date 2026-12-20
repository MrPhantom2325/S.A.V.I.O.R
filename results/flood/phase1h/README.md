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

## Cachar box (92.45-93.15 E, 24.45-25.05 N), Kaggle run 1 (21 passes; 3 Cachar May 2022 passes in run 2)

Reproducibility: Barak 21 May 2025 was mapped on both Colab and Kaggle; the two maps are identical
pixel for pixel (1 499 986 flood pixels each).

| event | passes | flood IoU | precision | recall | ours / GFM km2 |
|---|---|---|---|---|---|
| Cachar Jun-Jul 2022 (district) | 8 | 0.09-0.47 (peak 28 Jun **0.47**, 30 Jun 0.46) | 0.09-0.49 | **0.80-0.94** | 375-837 / 37-428 |
| Barak 2025 | 10 | 0.02-0.41 (peak 2 Jun **0.41**, 31 May 0.27) | 0.02-0.45 | 0.41-0.81 | 119-712 / 8-393 |
| Cachar May 2022 (first 3) | 3 | 0.03-0.15 | 0.03-0.18 | 0.33-0.71 | 59-129 / 3-49 |

Compared on ~33% of the box (GFM excludes the hills south and east and the towns).

- The district-scale June 2022 result matches the Phase 1e town-box result (28 Jun: 0.47 here,
  0.53 on the small box): the pipeline holds at 5-8x the area.
- Barak 2025: agreement peaks with the 1-2 June flood and falls as GFM's flood shrinks to 8-60 km2
  in July while ours stays at 140-380 km2 (wet paddy; see phase1d seasonal/ and landcover/).
- Recall stays high (0.80-0.94) on every large-flood pass: we miss little of what GFM maps.

**Barak 12 Jun 2025**: three of its five GFM items ship without an exclusion mask, so the check
counted GFM-excluded ground as comparable (compared share 0.65 instead of 0.33; IoU 0.18). Re-scored
on the area also comparable on the neighbouring same-orbit passes (31 May or 24 Jun exclusion):
IoU 0.24, precision 0.25, recall 0.81. Use the re-scored value; `no_exclusion_info_share_of_compared`
in the JSON flags such passes.
