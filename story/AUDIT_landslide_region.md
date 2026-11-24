# Audit: the region-specific landslide branch

Read-only audit, 23 Nov 2026. No code, `metrics.json` or page file was changed.
Compared: `origin/landslide-management` @ `16482b3` vs `integration/landslide-uav` @ `3dcc133`
(and `feature/story-page` @ `ea07be0`).

**Short answer**
- The region-specific work is on **one branch, `origin/landslide-management`** (remote only, no
  local branch). There, 14 commits (10 Nov to 22 Nov 2026, by priyamsarkar) add **six new
  models**, each a separate add-on.
- None of these models replaces the Landsat 8/9 event model that feeds zoning and routing.
- **Nothing on the story page changes.** The three files `Clustering/` reads are byte-identical
  on both branches. Re-running the Wayanad scene and the 28-scene ablation gives identical
  output.
- The branch merges cleanly into `integration/landslide-uav` and into `feature/story-page`.
- **It is not ready to merge as-is**:
  - several of its headline numbers are chosen on the test set;
  - one results file contains placeholder zeros;
  - none of the checkpoints or reports behind the deep-learning numbers is committed.

Status key used below:
- **REPRODUCED**: recomputed here, either by re-running code or from committed per-run rows.
- **SOURCED**: stated in a committed file, but the artifact behind it (checkpoint, report JSON,
  data) is not in git or on this machine.
- **MISSING**: cannot be determined from anything available.
- **CONFLICT**: two sources disagree, or the code contradicts the claim.

---

## 1. Branches

`git fetch --all` failed over SSH (`Permission denied (publickey)`). I fetched over HTTPS
with the `gh` credential instead, which updated two remote-tracking refs:
- `landslide-management` moved `af216b5 → 16482b3`;
- `flood-management-uav` moved `5959f0f → 630f8b4`.

| last commit | branch | head | message |
|---|---|---|---|
| 2026-11-23 | feature/story-page (local) | ea07be0 | story: Playwright verification, screenshots and README (Phase 3) |
| **2026-11-22** | **origin/landslide-management** | **16482b3** | **feat(landsentry): add bitemporal S2 cross-event detection pipeline** |
| 2026-11-01 | origin/flood-management-uav | 630f8b4 | updated |
| 2026-10-30 | integration/landslide-uav (local) | 3dcc133 | Add 28 landslide event scenes; fix collinear zone hulls, zone table width |
| 2026-10-18 | main, origin/main | 0e23f9a | Integrated the routing with floods |
| 2026-09-13 | origin/test/accuracy | 802b1bf | feat: upgrade flood segmentation pipeline and reorganize project into flood-management directory |

I searched branch names and all commit messages for landslide, region, india, kerala,
himalaya, ghats and finetune. No branch name matches, and every matching commit is on
`origin/landslide-management`. That makes it the **only candidate**. It holds several
region-specific pieces, not one:

| commit | date | what |
|---|---|---|
| 94fe716 | 11-10 | DeepUNet, PatchClassifier, Focal-Tversky loss, TTA |
| 8a7f6db | 11-10 | fix(l4s): honest 3-way split, train-derived norm |
| 9617660 | 11-10 | L4S tile-level presence classifier |
| 3356853 | 11-10 | **HR-GLDD "Indian-region" segmentation** (real 3 m masks) |
| 055dd05 | 11-10 | run-on-your-own-scene inference (`run_scene.py`) |
| b07a8ec | 11-10 | Prithvi-EO fine-tune (tested, not adopted) |
| dcb211e | 11-10 | **Landsat-5 historical India model (Himalaya/NE)** |
| 586669e | 11-10 | **Sentinel-1 SAR Western Ghats model + Kodagu 2018 real ground truth** |
| e18a7c4, f1f8a40 | 11-10 | CLI wiring, docs |
| 8662455 | 11-16 | **Uttarakhand (Rudraprayag) susceptibility (Random Forest)** |
| 5fca69f, 47e5f22 | 11-16 | Two-Stream Attention U-Net, 3-model L4S ensemble, REPORT |
| 16482b3 | 11-22 | **LandSentry: Sentinel-2 Kodagu ↔ Wayanad cross-event** |

## 2. Comparison with integration

- The merge-base is `af216b5` (23 Oct). Integration merged exactly that commit in `cd9010d`, so
  the branch's **14 commits are all new** to integration.
- The other direction, `landslide-management..integration`, has 7 commits: the integration
  merges, routing, the runout guard, the 28 scenes and UAV.
- The branch changes **84 files (+39,528 / −194), all inside `landslide-management-landsat-col-2/`**.
  It touches nothing in `Clustering/`, `story/` or `flood-*`, and the repo has no `web/`
  directory.

Files that existed before and were **modified** (everything else is new):

| file | change | effect on integration |
|---|---|---|
| `src/model.py` | adds DeepUNet, CBAM, TwoStreamAttentionUNet, PatchClassifier, TTA, two losses | none. `SiameseUNet` (the event model) is **unchanged** |
| `src/l4s.py` | 80/20 split → 70/15/15; train-split normalisation; threshold frozen on val; copy-paste augmentation | changes the **L4S benchmark protocol** (see §4) |
| `src/dataset.py` | docstring only | none |
| `main.py` | new subcommands (`l4s_*`, `hrgldd`, `l5_*`, `s1_*`, `uk_*`) | none |
| `README.md`, `REPORT.md` | rewritten results (REPORT +885 lines) | the line numbers the old REPORT citations point to will shift |
| `.gitignore`, `pyproject.toml`, `uv.lock` | Prithvi weights ignored; new deps | none (`Clustering/` has its own venv) |

**What `Clustering/` reads from the landslide package** (`Clustering/landslides.py:50-56`):
`results/landslides.geojson`, `results/landslides_relaxed.geojson` and `landslide_events.csv`.
These three blobs are identical on integration, on the branch and in the working tree:

| file | blob (all three) |
|---|---|
| results/landslides.geojson | 9b01e6f88b |
| results/landslides_relaxed.geojson | 1aec928c9e |
| landslide_events.csv | e7f8dce3ce |

None of the new models writes into these files. `landsentry/` and `run_scene.py` write under
their own `--out` or `results/landsentry/` paths.

## 3. What "region-specific" means here

There is **no single region-specific model**. The branch adds region-scoped *side* models next
to the unchanged global Landsat 8/9 event model:

| model | region and how it is defined | training data | split; is it region-held-out? | init | arch / input | threshold |
|---|---|---|---|---|---|---|
| **HR-GLDD seg** (`src/hrgldd.py`) | **Not India-only.** HR-GLDD's global 10-site set, which includes Kodagu. The REPORT admits Kodagu tiles "aren't separately tagged" (REPORT §4.3a) | 1,758 PlanetScope 3 m patches, real masks: 1,119 / 284 / 355 | author split. Region held-out: **unknown** (patches carry no coordinates) | scratch | DeepUNet, 5 ch (RGBN + NDVI) | val sweep, frozen (0.60) |
| **Landsat-5 India** (`src/landsat5.py`) | Indian GLC events 2007–2012, by **lat/lon box** (`_region()`, :43-52). Western Ghats/Sahyadri dropped (`DROP_REGIONS`, :40) | 108 pairs downloaded, 92 kept (74 train / 18 test); pseudo-labels | **event-held-out** (random by event, seed 42). The test events also choose the best epoch (`:110-153`) | scratch | SiameseUNet 9 ch | fixed 0.5 |
| **Sentinel-1 Western Ghats** (`src/sentinel1_wg.py`) | `WG_BOX` lat 8–16.5, lon 73.5–78 (`download_sentinel1_wg.py:63`). GLC 2015–17 plus a hand list of 2018–24 events, incl. `wayanad_2024` at 11.4646, 76.1348 (:54) | 30 pairs, SAR pseudo-labels (ΔVV/ΔVH on slopes > 8°, 3×3 median) | event-held-out (7 test). The test events also choose the epoch (:181-226) | scratch | SiameseUNet 6 ch | fixed 0.5 |
| **S1 Kodagu real-GT** (`train_real`, `train_cls_real`) | one Kodagu 2018 mosaic | Achaiah et al. (2024) inventory, 217 polygons | **spatial**: left 70% columns train, right 30% test. **But the epoch and threshold are both chosen on the test block** (see §4) | warm-start from the S1 pseudo model, whose events include `kodagu_madikeri_2018` | SiameseUNet 6 ch; PatchClassifier 7 ch | best on test |
| **Uttarakhand susceptibility** (`src/uttarakhand.py`) | Rudraprayag district | 38 hand-confirmed scars + 38 matched stable points | **spatial** 5-fold leave-one-group-out on k-means blocks, 20 background draws | n/a | 20 × RandomForest(100), 5 terrain features | High/Very-High classes |
| **LandSentry S2** (`landsentry/`) | two bboxes in `landsentry/config.py`: Kodagu (75.452, 12.376, 75.843, 12.700), Wayanad (76.05, 11.40, 76.25, 11.56) | S2 L1C dry-season composites, Dec–Mar one year apart. Kodagu: real inventory (5.12 km²). Wayanad: **NDVI-seeded reference (0.70 km²), not ground truth** | **spatial block split** within each event plus **cross-event** zero-shot tests | scratch | SiameseCNN (1.93 M) / BIT (0.69 M), 8 ch | frozen on the *source* event's val |

Unchanged by the branch: the event model, its pseudo-labels (≥ 2 of 4 index votes on slopes
> 10°), the strict/relaxed ensemble rules (strict `P>0.30 ∧ index`, relaxed
`P>0.25 ∧ (index ∨ P>0.55)`), the 180-day composite window and the scene centring.

- **None of the new models is fine-tuned from the L4S weights.** All are trained from scratch.
  The only exceptions are the Kodagu real-GT SAR fine-tune (warm-started from the S1 pseudo
  model) and the rejected Prithvi experiment (from IBM-NASA weights).
- **Wayanad centring** is already slide-centred in integration: `landslide_events.csv:37` gives
  11.4646, 76.1348, the same Mundakkai placemark that LandSentry and the S1 list use.

## 4. Results

### 4a. The current story-page numbers

| number | value here | status | notes |
|---|---|---|---|
| L4S F1 (page `ls.l4s_f1`) | 0.7507 (thr 0.5, epoch 43) | REPRODUCED from local `checkpoints/l4s_val_metrics.json` | **CONFLICT with the branch protocol.** The epoch and the old 0.754 threshold were both chosen on the *same* 20% split that is reported. The branch replaces this (`src/l4s.py:6-19` names 0.754 as leaky). The JSON is **untracked**, so it exists only on this machine |
| Event model train / val F1 | 0.827 / 0.440 | REPRODUCED from local `checkpoints/history.json` (untracked) | unchanged on the branch (REPORT §4.4: 0.440) |
| Events with ≥ 1 polygon | **30 of 39** | REPRODUCED from both GeoJSONs and `results/event_summary*.csv` | **CONFLICT:** REPORT §4.5 says **34/39** on both branches (integration `REPORT.md:125`, branch `REPORT.md:678`). The data says 30, and the journal also says 30 |
| Polygons strict / relaxed | 141 / 237; 65.0 / 113.5 km² | REPRODUCED | unchanged |
| Wayanad slides | 4 strict, 0.183 km² (relaxed 4, 0.187 km²) | REPRODUCED | unchanged |
| Indian event table (8 events, 6 detected) | as in branch REPORT §4.3b | REPRODUCED from `event_summary.csv` | unchanged; not new work |
| 28-scene routing | blind 25 of 65 cross → aware 0 of 64 (4 cut) | REPRODUCED. Re-run of `story/audit/landslide_ablation_repro.py`: JSON identical to `story/audit/ls_ablation_local.json` | unchanged |

### 4b. New numbers on the branch

I could not cheaply re-run any branch *model*. All `checkpoints/*.pt` and `*_report.json`
files are git-ignored and not committed. Locally there is no `data/` folder (no L4S, HR-GLDD,
S1, L5 or LandSentry data), and the data needs Zenodo (TLS failed from this machine earlier)
or Earth Engine auth. Training is GPU-sized (A5000). So only the analyses with committed
per-run rows were recomputed.

**L4S, 3-way split (test n = 569, threshold frozen on val):** REPORT §4.2, `REPORT.md:418-422`

| model | F1 | IoU | status |
|---|---|---|---|
| SingleUNet baseline | 0.759 | 0.611 | SOURCED |
| DeepUNet improved | 0.755 | 0.606 | SOURCED |
| Two-Stream Attention U-Net | 0.754 | 0.606 | SOURCED |
| 2-model ensemble | 0.760 | 0.613 | SOURCED |
| **3-model ensemble (branch headline)** | **0.762** | **0.615** | SOURCED |
| Prithvi-EO-100M (rejected) | 0.669 | 0.502 | SOURCED |

The protocol in the code is sound. It is **still a random patch split, not region-held-out**:
L4S has no coordinates, and the docstring says so (`src/l4s.py:14-18`).

**L4S patch classifier (test n = 570, thr 0.35 val-frozen):** accuracy 0.907, F1 0.922,
P 0.910, R 0.934, balanced accuracy 0.901, AUC 0.967. SOURCED (`REPORT.md:393-400`). The
protocol is sound (`src/l4s_classify.py:202-212`).

**HR-GLDD (test n = 355, thr 0.60 val-frozen):** F1 0.748, IoU 0.598, P 0.723, R 0.776,
pixel accuracy 0.943. SOURCED (`REPORT.md:460-466`). The protocol is sound
(`src/hrgldd.py:195-216`). Calling it "Indian-region" overstates it: it is a **global**
HR-GLDD score on a set that happens to include Kodagu.

**Landsat-5 India (18 held-out Himalaya/NE events):**
- detected within 3 km: ~40–53%;
- within 5 km: ~56–63%;
- any detection: ~55%;
- median distance: ~2.3 km;
- Western Ghats: 0/6.

SOURCED (`REPORT.md:524-543`), text only (`landsat5_test.json` not committed). The "53%" comes
from "a prior split" that has no artifact. The test events also chose the epoch.

**Sentinel-1 Western Ghats, pseudo-labels (7 held-out events):**
- 57% (4/7) within 3 km;
- the 4 hits within 2 km (median 1.2 km; Taliye 0.42 km);
- pseudo-F1 0.15 → 0.26.

SOURCED (`REPORT.md:559-578`), text only. **Whether Wayanad 2024 is a train or a test event
is MISSING.** The split is a seeded permutation of whatever downloaded, and the checkpoint
that records it is not committed. The README's "detects Wayanad, Kodagu, Kavalappara, Taliye"
cannot be checked.

**S1 Kodagu real ground truth (right 30% block):** **CONFLICT**

| | F1 | IoU | P | R |
|---|---|---|---|---|
| pseudo-trained | 0.284 | 0.165 | 0.215 | 0.415 |
| fine-tuned on real masks | 0.554 | 0.383 | 0.477 | 0.660 |
| tile classifier | acc 92.9%, balanced acc 90.9%, AUC 0.952, F1 82.2% | | | |

These are SOURCED (`REPORT.md:592-617`) but **test-selected**:
- `train_real` keeps the epoch with the best F1 on the test block, at the best threshold swept
  on that same block (`src/sentinel1_wg.py:407-436`).
- `train_cls_real` does the same for the classifier (`:519-533`).
- `eval_real` reports the best of a threshold sweep (`:349-350`).
- The REPORT and README call this "no leakage". In fact these are oracle (best-case) numbers.
  The warm-start model was also trained on `kodagu_madikeri_2018` pseudo-labels.

**Uttarakhand (Rudraprayag):**

| claim | value | status |
|---|---|---|
| terrain AUC, 20-draw mean [2.5–97.5 percentile] | 0.744 [0.5155–0.8502] | **REPRODUCED** from `results/uttarakhand/auc_across_draws.csv` |
| coordinates-only AUC | 0.585 [0.485–0.685] | REPRODUCED |
| slope-matched AUC | 0.694 [0.467–0.862] | REPRODUCED |
| terrain − coordinates margin | +0.159; terrain wins 18/20 draws (90%) | REPRODUCED |
| held-out scars in High/Very High | 87% (33/38) vs 49% stable; Very High 61% vs 23% | SOURCED (`metrics.json`, `REPORT.md:647-649`) |
| JJAS rainfall | 1,336 mm; 2010 1,924 mm; 2009 813 mm | SOURCED (`REPORT.md:650-652`) |

Defects:
- `results/uttarakhand/metrics.json` has **all `feature_importances` = 0.0**, a placeholder.
- It labels a 20-draw percentile range as `spatial_cv_auc_95_ci`, which is not a confidence
  interval.

**LandSentry (3 seeds, mean ± std):** every cell below is **REPRODUCED**. I aggregated the 56
rows of `results/landsentry/runs.csv` and they match `cross_event.json` and REPORT §4.8 to
3 dp. The rows themselves are SOURCED: checkpoints are not committed, and the imagery needs
GEE.

| test set | best / key result |
|---|---|
| Kodagu test (real GT) | Siamese both 0.694 ± 0.008; Siamese Kodagu 0.686 ± 0.009; NDVI baseline 0.672 |
| Kodagu, zero-shot from Wayanad | Siamese 0.514 ± 0.069; BIT 0.413 ± 0.133 (the reverse transfer fails) |
| Wayanad test (reference mask) | Siamese from Kodagu, zero-shot 0.894 ± 0.012; NDVI 0.835 |
| Wayanad whole scene, zero-shot | NDVI 0.774 vs Siamese 0.766 ± 0.042 |

The Wayanad scores are **circular**. The reference mask *is* an NDVI-change rule, and the
REPORT says so itself (§4.8 finding 3). One Wayanad-trained seed froze its threshold at 0.003
(visible in `runs.csv`).

## 5. Wayanad

**The branch does not change the Wayanad polygons, area, blocked roads, runout trace or safe
point.** The three inputs are byte-identical (§2), and `Clustering/` is untouched. I re-ran
both reproductions anyway, in the current tree, which equals the merged state for these files:

| | result | vs committed log |
|---|---|---|
| `story/audit/wayanad_safepoint_repro.py` | 4 strict / 4 relaxed, 0.183 km², 2 roads cut, 24 edges blocked; runout 451 of 2,470 junctions; without guard Chooralmala (11.500589, 76.161919) → with guard Puthumala (11.503994, 76.146133) | identical |
| `story/audit/landslide_ablation_repro.py` | Wayanad aware r2 cross0 / blind r2 cross1; 28 scenes aware 64 routes, 0 cross, 4 cut / blind 65, 25 cross | JSON identical |

Context only, for a decision later (nothing on the page changes):
- LandSentry's Wayanad reference outline is **0.70 km²**, a 5.2 km track from the crown down
  through Chooralmala. That supports the page's statement that the 4 slides (0.183 km²)
  underestimate the event.
- But that outline is index-derived, not an independent inventory.
- No branch model writes Wayanad polygons that routing could use.

## 6. Merge status

- **Not merged.** Integration contains only `af216b5`. The 14 commits are on the remote only.
- **Conflicts: none.** `git merge-tree --write-tree` gives exit 0 both for integration +
  branch and for `feature/story-page` + branch. No file overlaps: the branch touches only
  `landslide-management-landsat-col-2/`, and neither integration nor `story/` changed anything
  there since the merge-base. There is no `web/` directory.

**Ready to merge? Technically yes, but I would fix these first:**
1. The S1 Kodagu real-GT numbers (0.554 F1; 92.9% / 90.9% tile) select the epoch and threshold
   on the test block, yet the docs say "no leakage". Either re-run with a val strip, or label
   them as best-case.
2. L5 and S1 pseudo models select the epoch on their held-out test events.
3. `results/uttarakhand/metrics.json`: the feature importances are all 0.0, and the "95_ci"
   is mislabelled.
4. REPORT §4.5 "34/39" should be 30/39. It is wrong on integration too.
5. REPORT §4.3c says the Western Ghats is covered by "Sentinel-2 models (HR-GLDD…)", but
   HR-GLDD is PlanetScope.
6. No checkpoints or `*_report.json` are committed, so no deep-learning number on the branch
   can be re-checked from git.
7. The branch adds ~38.6 MB of blobs (19 binaries, incl. a 6.2 MB PNG committed twice, a 5.9 MB PNG and a
   2.6 MB PDF, with duplicate figure copies under `uttarakhand_risk_mapping/{figures,outputs}` and
   `results/uttarakhand/`) plus two ~9.6k-line Folium HTML maps.

**What a merge would mean for the story page (not acted on):**
- `ls.l4s_f1` = 0.751 would be superseded. The branch's own README drops it in favour of the
  3-way-split numbers (0.759 single / 0.762 ensemble). This change is the one that matters for
  the page.
- `ls.l4s_f1`, `ls.event_*_f1` cite untracked local JSONs. That is already a provenance gap,
  merge or not.
- All other page numbers are unaffected.
