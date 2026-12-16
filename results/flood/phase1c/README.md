# Phase 1c, flood: learning-rate check, Silchar 2022, large-lambda check

From `notebooks/phase1c_lr_silchar.ipynb` (Colab T4, 16 Dec 2026) plus one Mac run.

## Learning rate (`runs/`)
Phase 1 seed 0, everything else the paper setting (Bolivia held out), pooled IoU:

| lr | test | Bolivia |
|---|---|---|
| 1e-4 | 64.64 | 66.84 |
| 3e-4 (paper, `results/flood/phase1/runs/flood_seed0`) | 64.4 | 66.0 |
| 1e-3 | 63.36 | 64.80 |

A 3x change either way moves test IoU by at most 1.1 points, the size of the seed spread
(64.9 +- 1.0). 3e-4 is a common, untuned Adam setting; the results do not depend on it.

## Silchar, 28 June 2022 (`silchar2022_ne/`, `silchar2022_global/`)
POST S1A 20220628T115646 (ascending, orbit 41), PRE 20220312, box 92.65-92.95 E, 24.70-24.95 N.
2022 was held out of the North-East fine-tuning. Copernicus GFM at 2022-06-28T11:56:46Z;
GFM excludes 42% of the box, including Silchar town.

| vs GFM (471 km2 compared) | NE fine-tuned | Phase 1 global |
|---|---|---|
| water IoU | 0.643 | 0.591 |
| flood IoU | 0.528 | 0.338 |
| flood precision / recall | 0.55 / 0.92 | 0.50 / 0.51 |
| our flood vs GFM km2 | 334 vs 201 | 204 vs 201 |

`silchar2022_gfm_agreement.png` maps the agreement. Routing (roads as of 2022-06-28,
`silchar2022/roads_sar_silchar_2022.json.gz`), failure share on zones all four routers reach:

| | zones | shortest | depth_aware | expected | risk_aware |
|---|---|---|---|---|---|
| NE map | 6 of 22 | 42.1% | 11.7% | 11.7% | 11.7% |
| global map | 21 of 75 | 27.4% | 9.6% | 10.6% | 8.5% |

No zone is disconnected on the NE map (1 on the global map); all other cut-off zones are
cut by flood. tau trades failures for reach (NE map: 0.01 -> 0% failing, 22 cut;
0.5 -> 52%, 5 cut). lambda 0-5 changes nothing.

## lambda up to 100 (`assam2024_lambda/`, Mac)
Assam 2024 NE map, risk_aware with lambda 0, 1, 5, 10, 20, 50, 100: failure share
6.2-6.4%, wet km 2.14-2.15, the same 8 zones cut off. The lambda term is lam * len * P(wet);
on these maps P(wet) is near 0 or 1 (mean 0.95 on wet pixels), so it adds a cost to wet roads
that the depth term already adds, and the network offers no drier alternative routes.
The uncertainty acts only through the tau block.
