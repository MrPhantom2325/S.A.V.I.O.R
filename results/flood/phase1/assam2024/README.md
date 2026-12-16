Assam, 6 July 2024 (Colab, 16 Dec 2026, git 91722da): 5-model ensemble, temperature 0.915, TTA,
first submission's window, OpenStreetMap roads as of 2024-07-06, 61 zones, 8 safe points (all on
the north bank). 50 sampled flood maps for the costs, 200 held-out samples for scoring.
Copied from Drive (results_flood_phase1/assam2024); the full JSON with every sweep's common-zone
subset stays on Drive as uncertain_routing_sar_assam_2024.json.
Full results incl. each sweep's common-zone subset: uncertain_routing_sar_assam_2024.json.
roads_sar_assam_2024.json is the Overpass response for the event date; the scene is Clustering/scenes/sar_assam_2024.json.gz.

GFM check (paper/flood/analysis/compare_gfm.py, 16 Dec 2026): gfm_comparison_assam2024.json.
On the 566 km2 both maps classify, our flood class has IoU 0.12 with GFM flood (precision 0.12,
recall 0.80) and our water (flood + permanent) IoU 0.40 with GFM observed water (precision 0.40,
recall 0.96). Geolocation is not the cause: the scene's VV < -18 dB geocoded with our code matches
GFM water at IoU 0.58, best shift 50 m. Our flood pixels have VV median -12.5 dB (Sen1Floods11
Assam land: -8.2, water: -19.8); on Sen1Floods11 India test chips the same model has precision
0.82. Sentinel-2 is >75% cloud from 26 Jun to 19 Jul 2024, so no optical check.
