Phase 1b: North-East fine-tune (Colab, 16 Dec 2026, notebooks/phase1b_ne_finetune.ipynb).
Copied from Drive (results_flood_phase1b.zip).

Data: 638 North-East India chips built by flood-management/build_ne_chips.py from real
Sentinel-1 GRD scenes (Planetary Computer) labelled with Copernicus GFM observed water
(ensemble_water_extent). Brahmaputra and Barak valleys, monsoon and dry season, the Assam 2024
case-study box excluded. Splits by year: test = 2022 (131 chips), train 443, val 64.
The dataset is published as the GitHub release ne_chips_v1 (see the main README).

Fine-tune: each Phase 1 member (flood_seed0-4) further trained 10 epochs at lr 1e-4 on
Sen1Floods11 train + North-East train x2, validation on both (train_cnn.py --init --ne-chips
--ne-repeat 2). Runs in runs/ne_ft_seed0-4.

IoU (%) per member, before -> after:
  North-East 2022 test   47.1 mean (42.3-51.7)  ->  62.7 (62.2-63.4)   ne_test_old_models.json, runs/*/test_results.json
  North-East precision   ~50                    ->  ~69
  Sen1Floods11 test      64.9 +/- 1.0           ->  59.9
  Bolivia (held out)     64.1 +/- 1.9           ->  49.3 (38.2-56.4)
The regional gain costs global skill, most on Bolivia; reported as a trade-off.

Ensemble calibration (calibration_ne_ens5.json): temperature 1.27. Sen1Floods11 test ECE
0.035 -> 0.032, Bolivia 0.054 -> 0.037. Member spread (mean std) 0.018 test, 0.037 Bolivia.

Assam 2024 rerun (assam2024/), same scene and window as results/flood/phase1/assam2024:
GFM check (gfm_comparison_assam2024_ne.json), same 566 km2 compared area:
                    Phase 1   fine-tuned
  water IoU         0.395     0.701
  water precision   0.40      0.76
  water recall      0.96      0.91
  our water km2     406       204       (GFM 170)
  flood IoU         0.115     0.274
  our flood km2     263       78        (GFM 39)
Scene (sar_assam_2024_ne.json.gz): flood 101.8 km2 in the AOI (Phase 1: 317), 17 zones near
roads (Phase 1: 61), 8 safe points now on both banks. Roads: the saved 2024-07-06 Overpass
response (results/flood/phase1/assam2024/roads_sar_assam_2024.json); the live fetch failed.

Routing (uncertain_routing_sar_assam_2024_ne.*), 50 cost / 200 scoring samples, defaults
a=0.09, block 250 cm, lam 1, tau 0.1. All 17 zones, fail share (cut off):
  shortest 37.3% (0), depth_aware 10.7% (5), expected 14.3% (2), risk_aware 6.2% (8)
On the 7 zones every router reaches: shortest 22.3%, depth_aware 2.4%, expected 4.4%,
risk_aware 4.4%. lam has no effect; tau trades failures for reach (0.01: 0.1% fail, 12 cut
off; 0.5: 14.3%, 2 cut off). Block depth 350 cm: shortest 19.9%, depth-aware routers 2.3-5.2%.
Seven common zones is a small sample; a second North-East event would firm these up.
Per-zone table (uncertain_routing_sar_assam_2024_ne_zones.csv, rerun on the Mac 16 Dec 2026 with the
same seeds; the summary CSV matched the Colab run exactly and now also has n_flood_cut and
n_disconnected): no zone is disconnected, so all unrouted zones are cut off by flood.
ASDMA check: assam2024/ASDMA_2024-07-07.md.
