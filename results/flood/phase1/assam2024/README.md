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

Threshold sweep on the saved ensemble probability (prob_geo.tif from Drive), our water = p >= t
vs GFM observed water, same 566 km2 (GFM water 153 km2). Median p over that area is 0.974.
  t     IoU    precision recall  our water km2
  0.50  0.395  0.40      0.96    366
  0.80  0.447  0.46      0.94    315
  0.90  0.474  0.49      0.93    292
  0.95  0.499  0.52      0.93    273
  0.98  0.537  0.57      0.91    246
  0.99  0.636  0.71      0.86    185
  VV < -15 dB  0.571  0.65  0.83  194
  VV < -18 dB  0.573  0.77  0.69  136
The normalisation and the 3-channel input match training (sen1floods11.normalize_s1_band, same
(VH - VV + 1)/2 channel), so the gap is the model's over-confidence on this scene, not a pipeline bug
found so far.
