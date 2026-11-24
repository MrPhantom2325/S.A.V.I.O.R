# S.A.V.I.O.R story page — Phase 0 audit

Branch: `feature/story-page`, created from `integration/landslide-uav` @ `3dcc133`.
Audit date: 2026-11-23. UAV/drone files, figures and numbers were deliberately ignored.

Source abbreviations (these files are **not** tracked in the repo):

| tag | file |
|---|---|
| `RM` | `../report_materials_v2.zip` → `report_materials/…` (v1 zip differs only in the guide/READMEs) |
| `FJ` | `Claude outputs/flood_journal_latex.zip` → `flood_journal_latex/…` (untracked) |
| `LJ` | `Claude outputs/landslide_journal_latex.zip` → `landslide_journal_latex/…` (untracked) |

Status legend:
- **REPRODUCED**: re-run on this laptop from repo code and data; log in `story/audit/`.
- **SOURCED**: stated in a file or computed from a stored log, not re-run.
- **CONFLICT**: files disagree.
- **MISSING**: no source found.
- **CAVEAT**: true, but needs qualifying wording on the page.

---

## 1. Decisions needed before Phase 1 (blockers)

1. **The Assam zones and routes are not from the July 2024 scene.** Every Assam
   zone, route and the "3 of 7 vs 0" result comes from scene `sar_assam_model`. That
   scene is a mosaic of the **68 Sen1Floods11 India-event chips** (Silghat–Kaliabor,
   30 km window), run through the model
   (`Clustering/scenes/sar_assam_model.json.gz` meta: `raster: assam_s1_mosaic_disaster_map.tif`;
   `FJ main.tex:131,313`). The 6 Jul 2024 / 19 May 2024 Sentinel-1 pair was only
   used for the full-scene flood map (84 s inference, 8,546.6 km² flood). That map
   was **never zoned or routed**. The Sen1Floods11 India event date is not recorded
   anywhere in the repo. Chapter 1 cannot honestly say "zones/routes for the July 2024
   flood" as things stand.
2. **None of the source rasters are on this machine.** A disk-wide search found no
   GeoTIFFs other than DEM tiles. Missing:
   - Sentinel-1 GRD/SAFE (6 Jul 2024, 19 May 2024)
   - `*_disaster_map.tif` and `*_flood_prob.tif` (both the 2024 scene and the mosaic)
   - the Sen1Floods11 chips
   - the Landsat PRE/POST composites (exported by `download_dataset.py` to Google
     Drive via Earth Engine, `PROJECT_ID = "major-project-512310"`)

   Usable locally today:
   - the georeferenced flood-extent PNG `Clustering/scenes/sar_assam_model.png`
     (1117×984, bounds = scene `meta.bbox`)
   - 2,437 flood marks with DEM depth (`depth_cm`, ~150 m spacing), enough to grid a
     depth layer
   - the landslide polygons (strict and relaxed)
   - all road graphs
   - static, non-georeferenced figure PNGs (`flood-management/figures/assam_2024_*.png`,
     4-panel VV/VH/prob/map)
3. **Team and guide:** the journal author list (`FJ main.tex:22-28`) is Shriyans Nayak,
   Priyam Sarkar, Riya Kumari, Renganayaki Murugesh and Chethana V (Dept. of Machine
   Learning, B.M.S. College of Engineering). Nothing marks who the guide is. Hero shows
   TODO until told.

---

## 2. Branches

| branch | flood model | landslide model | `flood_zones.py` | `landslides.py` | `routing.py` / `roads.py` | `app.py` | notes |
|---|---|---|---|---|---|---|---|
| `origin/test/accuracy` (802b1bf) | old (no block-wise inference, no normalisation fix) | – | – | – | – | – | flood module only |
| `main` = `origin/main` (0e23f9a) | latest *except* the README normalisation note | – | yes (no collinear-hull fix) | – | flood-only routing | flood-only | |
| `origin/landslide-management` (af216b5) | old | **final** Landsat v2 (`landslide-management-landsat-col-2/`) | – | – | – | – | identical landslide dir to integration |
| `origin/flood-management-uav` (5959f0f) | old | an *older* landslide-management dir | – | – | – | – | UAV: ignored |
| **`integration/landslide-uav` (3dcc133)** | **final** | **final** | **final** (+11 lines: QJ hull fallback) | **only here** | **final** (+ debris blocking / risk) | **final** | 28 landslide scenes + caches; also has UAV code (ignored) |

The integration branch is a strict superset of the others for every in-scope file.
`git diff main integration/landslide-uav` touches `routing.py` (+46), `sar_scenes.py`
(+161), `app.py` (+184), `flood_zones.py` (+11), `roads.py` (+1) and the viewer.
The working tree was clean apart from the untracked `Claude outputs/`.

UAV contamination in in-scope code (to keep off the page):
- `app.py:101-126` `_attach_assets`
- `sar_scenes.py:433-452,500,573-608`
- `static/app.js:22,159-171,235-237,290,314-316`
- `templates/index.html:100,122-124`
- `Clustering/README.md:133-148`

For satellite scenes the API returns an empty `assets` collection. **The live-demo
section will call `/api/flood` and draw the result in our own Leaflet map, not iframe
the app UI.**

---

## 3. Existing outputs (Assam and Wayanad)

| asset | location | georef? | status |
|---|---|---|---|
| Assam flood extent overlay | `Clustering/scenes/sar_assam_model.png` + `meta.bbox` [92.729404, 26.497426, 93.030519, 26.762699] | yes (bbox; block-trimmed by <1 px-block) | present, **mosaic not 2024** |
| Assam flood marks + DEM depth | `Clustering/scenes/sar_assam_model.json.gz` (2,437 marks, 170 exposed) | points | present |
| Assam zones / routes / safe points | computed by `app.run_flood('sar_assam_model', …)` (not stored) | GeoJSON at runtime | reproducible |
| Assam road graph | `Clustering/cache/graph_sar_assam_model.npz`, `roads_sar_assam_model.json` | yes | present |
| Assam 2024 SAR before/after GeoTIFF | – | – | **MISSING** |
| Assam 2024 flood-mask / prob GeoTIFF | – | – | **MISSING** |
| Assam depth raster | – (only per-mark depth) | – | **MISSING** (derivable from marks) |
| Assam 2024 figures | `flood-management/figures/assam_2024_resnet34_response.png`, `qgis_assam_geocoded_overlay.png` | no | present (static only) |
| Unit-bug chip before/after | – (only aggregate CSV `RM 02_flood_satellite_model/normalisation_fix_evaluation.csv`) | – | **MISSING**; reproducible if one India chip is downloaded from the public Sen1Floods11 bucket (`best_model.pth` + torch 2.8 present) |
| Landslide polygons | `landslide-management-landsat-col-2/results/landslides.geojson` (strict), `landslides_relaxed.geojson` | EPSG:4326 | present; Wayanad 4 strict / 4 relaxed |
| Wayanad scene | `Clustering/scenes/ls_wayanad_in_2024.json.gz` (safe point, places, bbox) | yes | present |
| Wayanad road graph | `Clustering/cache/graph_ls_wayanad_in_2024.npz` | yes | present |
| Wayanad runout trace | computed by `landslides._not_in_runout` (not stored) | grid | reproducible (DEM tiles cached) |
| Wayanad old safe point | not stored | – | **REPRODUCED**: Chooralmala 11.500589, 76.161919 |
| Wayanad runout figure | `RM 05_integration_routing/figures/wayanad_runout_guard.png` | no | present (static) |
| Landsat PRE/POST, NDVI loss | – (Google Drive export) | – | **MISSING** |
| Flood training log | `flood-management/training_history.json` (25 epochs) | – | present |
| Landslide training logs | `landslide-management-landsat-col-2/checkpoints/history.json` (50 ep), `history_l4s.json` (60 ep), `l4s_val_metrics.json`, `l4s_sweep.json` | – | present |

---

## 4. Headline numbers

### Flood

| # | number | value found | source (file:line) | status |
|---|---|---|---|---|
| F1 | Sen1Floods11 test IoU (90 chips, pooled) | **44.13 %** as trained/reported; **57.56 %** same weights with normalisation fix | `flood-management/Project_Report.md:290`; `RM …/global_test_set_evaluation.csv:2-3`; `FJ main.tex:235,251` | SOURCED. **Pick one headline** (see §5) |
| F2 | Assam IoU ("report says 0.33") | 68 chips: **0.398 → 0.523**; 14 unseen test chips: **0.678 → 0.706**; 40 train chips: 0.161 → **0.332** | `Clustering/README.md:100-101`; `flood-management/README.md:88`; `RM …/normalisation_fix_evaluation.csv:2-5`; `FJ main.tex:274-288` | **CONFLICT**: 0.33 is only the train-split figure |
| F3 | Shortest path enters >2 m water in 3 of 7 zones; depth-aware in 0 | SP max depth: zone 1 264 cm, zone 4 312 cm, zone 5 312 cm → **3/7**; DA max 184 cm → **0** | `story/audit/assam_routing_repro.log`; `FJ analysis/ablation_routing.json`; `FJ main.tex:344,355-366` | **REPRODUCED** + CAVEAT: DA gets "0" partly because zone 1 (Silghat, the river channel) is **cut off**, not routed. Mosaic scene, not July 2024 |
| F4 | Depth-aware cuts >1 m water distance | 2.77 → 1.47 km (−47 %), routes +62 % longer (17.5 → 28.4 km), 6 zones | `FJ main.tex:39,344`; numbers in the log above | REPRODUCED (per-zone km match) |
| F5 | Zone count and tiers | 7 zones: 2 Critical (Silghat 0.757, S sector 0.508), 2 High, 2 Moderate, 1 Low; 47 noise; 170 exposed of 2,437 marks; 6 routed, 1 cut off | `story/audit/assam_routing_repro.log`; `FJ main.tex:324-338`; `RM …/assam_flood_zones.csv` | **REPRODUCED** |
| F6 | Impassable depth | **250 cm** hard block (not 2 m); stat F3 counts >200 cm | `Clustering/routing.py:37`; `FJ main.tex:213-215` | CAVEAT: label as "block >2.5 m; routes into >2 m water" |
| F7 | Request / inference time "0.1–0.6 s" | 0.1–0.6 s = API response for **city** scenes after graph load; Assam zoning+routing **0.28 s** (journal CPU); **0.05 s** warm on this laptop; full 2024 scene inference **84 s** (RTX A5000, TTA); mosaic **3 min** (8 GB M-series) | `Clustering/README.md:225-226`; `FJ main.tex:215,303,313`; `flood-management/Project_Report.md:339`; `story/audit/assam_routing_repro.log` | CAVEAT: "0.1–0.6 s" is not inference time |
| F8 | Assam 2024 flood area | 8,546.6 km² flood, 1,385.3 km² permanent water | `FJ main.tex:303`; `flood-management/Project_Report.md:342` | SOURCED (not validated against a reference map, says `FJ:303`) |
| F9 | Assam mosaic flood in window | 52.3 km² | scene meta `flood_km2`; `FJ main.tex:313` | SOURCED |
| F10 | Best val IoU / epoch | 49.18 % at epoch 24 of 25 | `flood-management/training_history.json` (computed) | SOURCED |
| F11 | Dates | post 6 Jul 2024, pre 19 May 2024 (S1A, rel. orbit 143, frame 81, ASF) | `FJ main.tex:131`; product id `S1A_IW_GRDH_1SDV_20240706T114908…` `Project_Report.md:426` | SOURCED. Applies to the 2024 map only |

### Landslide

| # | number | value found | source (file:line) | status |
|---|---|---|---|---|
| L1 | L4S score "0.75" | F1 **0.751** (thr 0.5, epoch 43); **0.754** at thr 0.65 (sweep, epoch-60 weights) | `landslide-management-landsat-col-2/checkpoints/l4s_val_metrics.json`; `…/checkpoints/l4s_sweep.json`; `…/REPORT.md:95` | **SUPERSEDED** (2026-11-24): epoch and threshold chosen on the reported split. Was SOURCED (recomputed from JSON; random patch split, possible spatial leakage, `REPORT.md:105-106`). The page now shows **0.759** (single U-Net, 70/15/15 split, threshold frozen on val, test n = 569) and **0.762** (3-model ensemble) from `origin/landslide-management` `REPORT.md:418-422`, copied to `story/audit/sources/branch_landslide-management/REPORT.md`; see `AUDIT_landslide_region.md` §4 |
| L2 | Event model train / val F1 "0.83 / 0.44" | val **0.440** (epoch 36, P 0.305 R 0.789); train **0.827** at epoch 50 (train was 0.796 at epoch 36) | `…/checkpoints/history.json` (computed); `LJ main.tex:275` | CAVEAT: different epochs; val is vs **pseudo-labels** |
| L3 | 28 scenes, debris-blind router sends 38 % through debris | **25 / 65 = 38.5 %** blind routes within 25 m of relaxed debris; aware 0 / 64; 4 aware cut off vs 3 blind; length +3.3 % | `story/audit/landslide_ablation_repro.log`, `story/audit/ls_ablation_local.json`; `LJ analysis/ls_ablation.json`; `LJ main.tex:404` | **REPRODUCED** (0 differences vs journal JSON) |
| L4 | Wayanad runout guard moves safe point | without guard: **Chooralmala** (11.500589, 76.161919); with guard: **Puthumala** (11.503994, 76.146133); 451 of 2,470 road nodes on runout path | `story/audit/wayanad_safepoint_repro.log`; `Clustering/README.md:126-131`; `Clustering/landslides.py:375-400` | **REPRODUCED** |
| L5 | Wayanad detections | 4 strict / 4 relaxed slides, 0.183 km², 2 cut a road, 24 road segments blocked, 2 zones, 2 routes (aware), 1 of 2 blind routes crosses debris | `story/audit/wayanad_safepoint_repro.log`, `landslide_ablation_repro.log`; `results/event_summary.csv` | REPRODUCED |
| L6 | Wayanad date | 2024-07-30 | `landslide-management-landsat-col-2/landslide_events.csv` | SOURCED |
| L7 | Mapped output overall | 141 strict / 237 relaxed polygons in 30 of 39 events | `RM 00_REPORT_GUIDE.md` §3; `LJ main.tex:40` | SOURCED |

### Context (external)

| number | status |
|---|---|
| People affected / deaths, Assam July 2024 | **MISSING**: nothing in repo; needs a cited URL in Phase 1 or stays TODO |
| Deaths / missing, Wayanad 30 Jul 2024 | **MISSING**: same |
| Sen1Floods11 India event date | **MISSING** in repo (needed if the mosaic is shown) |
| Dataset licences | partial: acknowledgements only (`FJ main.tex:440`, `LJ main.tex:483`: ESA/Copernicus, Cloud to Street, OSM ODbL, Terrain Tiles, USGS, SRTM, L4S "open licence"). Exact licence names need citing in Phase 1 |

---

## 5. Known conflicts: findings

| conflict | finding | recommendation |
|---|---|---|
| Optimiser **AdamW 3e-4 vs Adam 5e-4** | Code: `flood-management/train_cnn.py:79` default `--lr 3e-4`, `:148` `torch.optim.AdamW`. Report: `Project_Report.md:233` "Adam lr 5e-4". README example uses `--lr 1e-3` (`README.md:50`) for the baseline. The journal adopts AdamW 3e-4 and says the run logs that would settle it were not preserved (`FJ main.tex:191,424`) | Show **AdamW, 3e-4 (code default)** with a footnote that the run log was not kept |
| Permanent-water chips **486 vs 814** | Both are right but count different things. **814** = the whole Sen1Floods11 perm-water set, all splits (`sen1floods11.py:10`, `Project_Report.md:125`). **486** = its *train* split, the part actually used: 252 + 15 Bolivia + 486 = **753** training chips (`FJ main.tex:107,120`). Not verifiable locally: the split CSVs are not on disk | Use "**486** permanent-water training chips (of 814)"; total pool 753 |
| Assam IoU 0.33 vs 0.52 | see F2 | Headline **0.52** (all 68 chips) with **0.71** on unseen chips. 0.33 only as the train-split figure, if at all |
| Sen1Floods11 test IoU 44.1 vs 57.6 % | Same weights; 57.6 % only after the inference-time unit fix | Show both as the "unit bug" story beat: **44.1 % → 57.6 %** |
| Landslide event P/R | REPORT.md:112 gives P 0.297 R 0.784 IoU 0.275; history.json epoch 36 gives P 0.305 R 0.789 IoU 0.282 (F1 0.440 both) | Not a headline; use history.json if shown |

---

## 6. Naive shortest-path routes

- **Flood:** a naive route is the same Dijkstra with `WADE_PENALTY = 0` and
  `BLOCK_DEPTH_CM = 1e12` (plain edge length, same graph, same zones and safe points).
  That is how `FJ analysis/ablate_routing.py:35` computes it. Only metrics were saved,
  **no geometries**. Phase 1 will re-run it and export both route sets as GeoJSON.
- **Landslide:** a naive route is the same run with `blocked`, `risky` and
  `node_in_debris` zeroed (`LJ analysis/ls_ablate.py:7-11`). Again only metrics were
  saved. Phase 1 will export geometries for Wayanad, plus the 28-scene totals for the
  chart.
- Both ablations reproduce exactly on this laptop, so the exported geometries will be
  the ones behind the published numbers.

---

## 7. Proposed Phase 1 plan (pending your decisions)

| need | proposal |
|---|---|
| Ch.1 data | **Option A (recommended):** two clearly labelled layers. (1) The July 2024 full-scene result as "what the satellite saw". (2) The zones and routes on the Sen1Floods11 Assam mosaic (Silghat–Kaliabor) as "how S.A.V.I.O.R plans the response", with a visible note that it is a different acquisition. **Option B:** re-acquire the 2024 GRDs, re-run inference → ingest → routing on a 2024 window. This gives new numbers, the 3-of-7 result would no longer apply, and it needs an Earthdata login plus ~2 h compute. **Option C:** drop "July 2024" and present the mosaic only |
| SAR swipe (19 May vs 6 Jul) | Re-download from an open source (e.g. Sentinel-1 RTC on Microsoft Planetary Computer, anonymous read) or ASF (Earthdata login), clipped to the AOI. Fallback: swipe between the static VV panels of the existing figure, outside the map, or a TODO badge |
| Flood mask | Existing `sar_assam_model.png` + bbox (mosaic). For 2024, it needs re-running the model (Option B) |
| Depth layer | Grid the 2,437 mark depths (150 m cells) to a PNG with a sequential colour scale, labelled "DEM-estimated depth" |
| Landsat before/after + NDVI loss | Re-download Landsat C2 L2 for the Wayanad AOI from an open STAC (Planetary Computer / USGS), or re-export via Earth Engine (needs your GEE login). Otherwise TODO |
| Unit-bug beat | Download one Sen1Floods11 India chip (public bucket), run `predict_cnn.py` with old and fixed normalisation, export both PNGs |
| External context | Web search for one figure per event from an authoritative source (ASDMA / NDMA / Kerala govt / ReliefWeb), cited in metrics.json; TODO if unverifiable |

Nothing in the core pipeline needs changing. All exports run by importing the modules
from `story/build_story_data.py`.

---

## 8. Resolutions (Phase 1, after the go-ahead)

| item | resolution |
|---|---|
| Ch.1 data | Option A: the July 2024 full-scene result is shown as static panels (model estimate, unvalidated); zones and routes are labelled as the Sen1Floods11 India-event mosaic. |
| Sen1Floods11 India event date | **2016-08-12** (`s1_date`, ISO_CC = IND) in `audit/sources/Sen1Floods11_Metadata.geojson`, downloaded from the public bucket |
| Assam IoU | 0.52 (68 chips) / 0.71 (14 unseen); 0.33 not shown. Re-running the 14 unseen chips here reproduced 0.678 → 0.706 exactly (`data/unitbug/chips.json`). |
| Test IoU | shown as the unit-bug beat, 44.1 % → 57.6 % |
| Optimiser / chips | AdamW 3e-4 with a footnote; "486 permanent-water training chips (of 814), 753-chip pool" |
| Speed | "zoning + routing 0.28 s; full-scene inference 84 s (GPU)"; 0.1–0.6 s not used |
| Wayanad context | Kerala SDMA memorandum p. 18: 231 bodies found, 128 missing as on 15-8-2024 (`audit/sources/kerala_sdma_memorandum_p18.txt`) |
| Assam context | **TODO**: ASDMA fails TLS verification, ReliefWeb returns 403 to automated clients (and its API needs a registered appname), and the MHA situation reports found are dated 23 Jul 2024 or later |
| Imagery | Planetary Computer `sentinel-1-rtc` (the same S1A products: `…20240519T114910…`, `…20240706T114908…`) and `landsat-c2-l2` (`LC09_L2SP_145052_20240206`, `LC09_L2SP_145052_20250224`, 0 % cloud in the AOI) |
| Licences | verified: Copernicus Sentinel legal notice, PC sentinel-1-rtc CC BY 4.0, USGS public domain, OSM ODbL, Terrain Tiles attribution, Natural Earth public domain, Leaflet BSD-2. **TODO**: Sen1Floods11 (no licence stated in its repo) and Landslide4Sense (Zenodo licence not confirmed) |
| Naive routes | exported as geometries (`data/*/routes.geojson`, `kind = naive`) from the same graph with the hazard terms switched off |
