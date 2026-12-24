# Inputs of the Mac analyses (phase1d)

The maps the routing, town, tree-cover, relief and L-band analyses read, so they can be rerun
from a fresh clone. GeoTIFFs are losslessly compressed copies of the Colab outputs.

| file | what | made by |
|---|---|---|
| silchar2022_ne_prob.tif | flood probability, Silchar 28 June 2022, North-East ensemble (5 models, T, TTA) | notebooks/phase1c_lr_silchar.ipynb cell 6 |
| silchar2022_ne_disaster_map.tif | 0 dry, 1 flood, 2 permanent water, same scene | same |
| silchar2022_ne_prob_with_urban.tif | **layer withdrawn 23 Dec 2026, see ../phase1d/README.md** max(prob, 0.8 x town-flood flag) for the town routing runs | Mac, from the two files above and ../phase1d/urban_flood_silchar2022.tif |
| assam2024_ne_prob.tif | flood probability, Assam 6 July 2024, North-East ensemble | notebooks/phase1b_ne_finetune.ipynb |
| assam2024_ne_disaster_map.tif | 0 dry, 1 flood, 2 permanent water, same scene | same |
| alos2_index.json | every ALOS-2 PALSAR-2 ScanSAR image Earth Engine holds over both areas (Jan-Jul) | notebooks/phase1f_alos2_gee.ipynb |

Not stored here, and how to get them:
- ALOS-2 images (JAXA L2.2, 280 MB): Drive `savior-resubmission/results_flood_phase1f.zip`,
  or rerun notebooks/phase1f_alos2_gee.ipynb (needs an Earth Engine project). JAXA terms of use apply.
- FABDEM terrain (CC BY-NC-SA 4.0, not compatible with this repo's MIT licence): tiles N24E092, N24E093, N25E092,
  N25E093, N26E092, N26E093, N26E094, N27E094 from https://data.bris.ac.uk/data/dataset/25wfy0f9ukoge2gs7a5mqpq2j7
  into flood-management/data/fabdem/fabdem_<tile>.tif.
- Read over the network by the scripts, nothing to download: Meta HRSL population, Meta/WRI
  canopy height, ESA WorldCover, Sentinel-2 L2A, Copernicus GFM, Sentinel-1 RTC.
