# Resubmission log: everything done, tried, not possible, and in progress

One place for the whole resubmission story, kept up to date after every step. A new session (or a
new teammate) should read this first. Details and full tables live in the files linked from each
section. Times are IST. Last updated: 18 Dec 2026, 23:10.

## 0. Ground rules

- Repo: `/Users/shriyansnayak/Integration/major-project-bmsce`, GitHub `MrPhantom2325/S.A.V.I.O.R`,
  branch `resubmission-v2`. All resubmission work happens here. **Never use `~/F.R.I.D.A.Y`.**
- Commits and pushes must **not** name Claude as co-author or contributor: no `Co-Authored-By`
  trailer, no "Generated with" line. (Checked 18 Dec: no commit in the history carries one.)
- Nothing is a paper number until it comes from a seeded run with a saved results file in `results/`.
- The papers: Paper 1 = flood (Sentinel-1 flood mapping + uncertainty-aware evacuation routing,
  Assam / Silchar). Paper 2 = landslide (Landsat / L4S). Both were rejected and are being revised for
  a different journal.
- Phases: **Phase 0** = repo clean-up and reproducibility. **Phase 1** = flood paper only.
  **Phase 2** = not started (landslide; no `results/landslide/` yet).

## 0.1 Current plan (23 Dec 2026; this replaces the order in FLOOD_IMPROVEMENT_PLAN.md)

Readable copy: Claude Doc "Phase 1 plan: flood paper", https://claude.ai/artifact/BA3pgoVproBt21Jm2n1nBq
- **SECOND PREDICTION ATTEMPT (Varun, 23 Dec 22:07): "i wanna add the prediction ... i want the route to analyze how much water can accumulate so the survivors don't get stuck".**
  Diagnosis done, nothing trained: results/flood/phase1i/README.md. A perfect build-up forecast gains +2.4 (30 cm) / +4.6 (60 cm) and cuts stuck trips 7.2% -> 1.6% at 60 cm; perfect
  everywhere +5.1 / +9.0. Most stuck routes cross a road that was open today and is cut later. Design: chance each open road is cut, with rain forecasts as issued (GEFS 2022 files
  exist), tested once on at least three NEW floods. Pass rule = the original 2-point bar at both limits. PILOT FIRST (go only if +1.2 at 30 cm and +2.3 at 60 cm, 3 of 5 floods); no Kaggle runs before a go. The first result still gets reported. Fallback paper unchanged.
  **PILOT RESULT, 23 Dec 22:55: NO-GO, final.** Needed +1.2 / +2.3; got -4.4 (30 cm) / -0.1 (60 cm). Too many false warnings (25-45% of roads that stayed open). No Kaggle runs.
  **BUG (mine), found 23 Dec 22:42:** next_pass_model.py measured distance to DRY ground, so dist_wet and above_water were 0 on most dry land. Fixed in 6d7e960. Pilot run 1 had it, run 2 did not.
  The FIRST forecast test (outcome below) also had it: corrected rerun is running (scratch log datasets_used/03_flood_maps/rerun1h.log); report both. Today's-map results are not affected.
  **CORRECTED RERUN DONE, 24 Dec 00:33: same verdict, both bars fail** (ours: -0.5 at 30 cm, +1.1 at 60 cm; full method vs safety margin 0.0 / +0.6). Tables in phase1h/README.md.
- **LINEUP, 24 Dec 17:05 (replaces any older wording):** 1 (Sen1Floods11 hand labels), 3 (NISAR) and the Silchar road-check test were started by Varun, each in its own thread. 2, 5 and 6 start after 1 and 3;
  2 also needs the labels; 6 is guided by the Silchar road-check result.
- **LABELS, 24 Dec 17:30:** persons 1 and 2 have returned complete main sheets (400 of 400 each, ids checked, answers not looked at or compared). They are in `datasets_used/03_flood_maps/label_answers/`, not in git, until person 3 is done.
  Missing: person 3 main sheet; all three extra road sheets (flood_labels_person21-23.csv); person 1's 100-point repeat, about a week after 24 Dec. When all three main sheets are in: copy to `results/flood/labels/` and run
  `score_labels.py settle`. Do not score before that (SCORING_RULES.md).
- **LABEL PROBLEM, 24 Dec 21:30:** persons 1 and 2 agree on only 59% of 190 shared clear points (kappa 0.17 [0.03, 0.31]; our rule calls anything under 0.6 weak). The pages are not at fault. Person 2 took a median 2.4 s per point.
- **LABELS, SECOND ROUND, 24 Dec 21:45 (agreed by Varun, due 31 Dec):** all three people label the main 400 again or for the first time on `labelling/round2_person{1,2,3}.html` (examples, 20 practice points, then the sheet), then the
  98 road points on `round2_roads_person{1,2,3}.html`. Rules: SCORING_RULES.md, "second labelling round". Files come back as `flood_labels_round2_person{1,2,3,21,22,23}.csv`; put them in a new folder and rename to
  `flood_labels_person*.csv` for the scoring scripts (score_labels.py --dir). First-round answers stay in label_answers/, never mixed. Then settling (one more short session), then scores: early January. Person 1's repeat: about a week after their round 2.
- **HEIGHTS PAST A TILE EDGE, checked everywhere 25 Dec 00:55:** (a) village check: wrong and corrected (see item 3). (b) Depth and routing: NOT affected. All five routing areas lie inside their tiles (0% of cells without height); the depth code
  also never used 0 for a missing height, it uses an estimate from the distance to dry ground. (c) Forecast model (next_pass_model.py): the 21 Barak valley pairs had only tile N24E092, so 28% of each pass got the median height. Fixed with four tiles
  (v3_features). All 41 routed pairs compared (01:20): Brier per flood moves by at most 0.0007, flood/dry flips on 0.5-2.4% of cells in the routing areas (most in Cachar May 2022); forecast still beats
  today's map in 5 of 5 floods. The routes were NOT rerun on these forecasts;
  the "prediction is not the headline" verdict stands on the earlier run and has to be read with that note.
- **SEALED FINAL TEST, 24 Dec 17:25:** `datasets_used/final_test/final_test_maps.zip` (Nagaon 2022, Tripura 2024; 36,564,426 bytes, SHA-256 998197385ae6f62fae4f1b6549d490cb7320524b27edc07f5f062fc3a0277376) and its notebook, not in git.
  NEVER unzip, list or preview it until the conditions in the project file final_test/lock_rules.md are met.
- **COPERNICUS SCORING REDONE, 24 Dec 01:37** (phase1h/README.md, last section). GFM never judged ~50% of road length and only ~24% of route length is judged; the old code counted the rest as dry. By the fixed rule
  (must hold with unjudged = dry AND = nearest judged): 60 cm: shortest beats ours (-29.0 / -13.5), ours beats expected depth (+3.7 / +2.0). 30 cm: cannot decide either (shortest -23.3 / -2.4; expected +5.7 / -3.2).
  Do NOT quote "17% vs 76%", "GFM wet on 2.7% of cut roads", or older router scores on GFM. Village check, calibration and own-map scores unaffected.
  **Label gap:** the 600 points lie only where GFM judged, so they cannot say who is right on the ~3/4 of route length it skips. An extra set of 147 points on skipped roads is PREPARED (24 Dec 02:00, results/flood/labels_roads/RULES.md, pages in labelling/),
  and AGREED (Varun, 24 Dec): the same three people label them after the main sheets. The 600-point sheets are unchanged. Also: on Barak 12 Jun 2025 GFM shipped no exclusion mask, so it looks as if it judged everything there.
- **OUTCOME, 23 Dec 20:35: the prediction headline FAILED the fixed rules** (all 41 pairs; results/flood/phase1h/README.md, last section). First bar: no router
  wins at both 30 and 60 cm (only the margin router wins, at 60 cm). Second bar: beats expected depth, not the safety margin. So the FALLBACK applies:
  map, trust, route, for Natural Hazards; the forecast is reported as a better map that did not give better routes. The flood-frequency baseline is no
  longer needed for the headline. What holds: routing with uncertainty beats depth-only and expected depth on today's map at both limits (+8 to +19
  points at 30 cm, +12 to +16 at 60 cm). Open weakness: see COPERNICUS SCORING REDONE above.
- **Paper:** map -> predict the next pass's flood map with uncertainty -> route on it. Varun, 23 Dec: prediction is part of
  the method. Calibrated probabilities and whole-route risk are supporting steps with citations.
- **Fallback** if the routing test does not win: map, trust, route, for Natural Hazards.
- **Win rule** (next_pass_route_summary.py, fixed before results): same router, forecast minus today's map, at both 30 and
  60 cm: score (reached - stuck) >= +2 points, 95% interval above 0, better in >= 4 of 5 floods.
- **Added 23 Dec 17:20 at Varun's request, before any summary was run** (9 of 41 pairs finished; only the first 3, Assam 2024, had been
  glanced at, forecast slightly worse there). All in next_pass_route_summary.py unless noted:
  (a) second bar: the full method on the forecast (router + setting chosen on the other four floods) must beat expected depth AND the safety
  margin, both on today's corrected map, by the same conditions; needed to aim above Natural Hazards;
  (b) the how-often-does-this-place-flood baseline comes BEFORE the headline decision; the forecast needs lower Brier in >= 4 of 5 floods;
  (c) the run WITHOUT towns decides. The town run is reported beside it; if towns remove the gain at 30 or 60 cm, prediction is not the headline;
  (d) use = planning routes and shelters for the coming days, not the first hours: gaps are 2-12 days, median 5 (2 d x16, 5 x5, 7 x3, 10 x14,
  12 x3); results split by gap 1-3 / 4-7 / 8+ days, descriptive;
  (e) the interval resamples zones within the five floods, so it does not cover a new flood; per-flood gains and a flood-resampling interval shown.
- **Steps:** (1) forecast model: done; (2) routing on today / recal / forecast maps, 41 pairs, own and GFM next-pass maps: running
  (tools/runs/next_pass_route.sh); (3) forecast vs GFM (next_pass_checks.py): running; (4) flood-frequency baseline: next; (5) decide the
  headline after 2, 3 and 4; (6) labels (Varun + 2); (7) score labels; (8) village check: done; town streets in routing: in progress; (9) large
  satellite model baseline (suggested); (10) rerunnable package; (11) write.
- **Ours vs expected depth:** the earlier "tie" was at the unrealistic 250 cm road limit; at 30 / 60 cm the same router with the same fixed tau 0.2 wins (+5.4 / +8.7).
  Paper uses 30 and 60 cm as main, 250 cm as sensitivity where the gain vanishes (results/flood/phase1h/README.md, last table).
- Routing test finished 23 Dec 20:35. town_layers.py (brightness, 15 of 46 passes) stopped: that layer is withdrawn.
- **Papers** Varun downloaded are in `paper/flood/references/` (not in git). Rule (Varun, 23 Dec): always move datasets and similar files from Downloads into the repo.
  Three he could not find: "Routing Optimization Framework for Exploring Time-Varying Urban Road Network Vulnerability under Floods", "Travel Route Planning
  Under Flood Inundation Conditions", "Quantitative flood risk evaluation to improve drivers' route choice decisions during disruptive precipitation".
- **Proposed cut, NOT confirmed by Varun:** lambda as a new idea. **Towns stay in** (Varun, 23 Dec: routing needs town data). Village check (8) worked, so it stays too.
  **TOWN LAYER WITHDRAWN 23 Dec 21:40.** The brightness layer flags 62% of the ASDMA roads on 16 June, before the town flooded, and 63% on 28 June: it reacts to
  wet days. Never quote the 63%. The Phase 1d town routing, hospital test (0.9% vs 5.6%) and the town part of the relief counts are void until redone.
  **Coherence: NOT ADOPTED (23 Dec 22:35).** Path 41: 6% before / 45% during. First repeat on path 77 failed (control overlapped the waterlogging from 18 June); clean second repeat passed
  (3.8% / 55.0%). But against the free 27 June 2022 Sentinel-2 image it does not mark the same places: AUC 0.68 (path 41) and 0.45 (path 77). Optical image is the stronger evidence: MNDWI marks
  74% of the listed roads, median 7%, max 42% on 26 other monsoon days (NDWI failed its control). A SECOND TOWN is handled in its own thread, not here. Town DEPTH was always an assumption.
  **Varun, 23 Dec: do BOTH (1) ASDMA road closures case study and (3) sharp images.** (1) done: 23 of 123 of our routes (60 cm) use a listed flooded road, as do all other
  routers; told about closures, 19 of 23 reroute for a median 0.12 km. (3): Sentinel-2 27 June 10 m free and clear over town; FORMOSAT-5 27 June 2 m covers Silchar, full data must
  be requested from TASA; NESAC/ASDMA/DDMA drone survey exists, not public. Details: results/flood/phase1d/README.md, end. Requests must be sent by Varun.
- ASDMA people-count ranking stays unclaimed; the village check is the match with the official documents (Varun wants that match kept).
- **Rule (Varun, 23 Dec):** check published work before building any new idea.
- **LINEUP DETAILS (Varun, 24 Dec 00:10; for what is running, see LINEUP, 24 Dec 17:05).** Numbers follow the technique table (claude.ai/artifact/2U2TPhFeVrYazr28LJ241b).
  First, together: (1) score our routes on Sen1Floods11 hand labels, only on images the model never trained on (one day each, so it checks the routing idea, not an evacuation);
  (3) compare our Upper Assam July 2026 map with NISAR (early-release data, one flood, weaker over rice). After those: (2) report the 600 labels with area weights, intervals and labeller
  agreement (rules and code ready); (5) a table of every rule fixed in advance, including the ones we failed; (6) the near-best rule for choosing road checks, only if road checks pass, tried on the unseen flood.
- **Second town: Sivasagar, done in its own thread** (results/flood/phase1d/town_sivasagar/). 23 of 57 of our 60 cm hospital routes use an ASDMA-listed flooded road, 19 still route once told.
  Coherence failed its fixed rule there on both paths (8% of listed road length, 30% needed).

## 1. Timeline

| Date | What happened |
|---|---|
| 15 Dec | Code audit of both papers (`~/audit/CODE_AUDIT.md`, also `code_audit.zip`). Phase 0 done on `resubmission-v2`. Phase 1 Colab training started. |
| 16 Dec | Phase 1 Colab results in; Assam 2024 vs Copernicus; Phase 1b North-East fine-tune; Phase 1c (learning rate, Silchar 2022, lambda up to 100, terrain error). Repo renamed to S.A.V.I.O.R. |
| 17 Dec | Phase 1d: town flood layer, FABDEM terrain, relief priority, tree-cover checks, L-band (ALOS-2), every-pass maps (Phase 1e), bootstrap intervals, next-pass test, gauge check, ASDMA circle and street-depth checks, EOS-RS check, safest-route fallback, stress test, over-marking analysis. Calibration run (limitation 6) cut off at ~21:20. |
| 18 Dec | This log written. Calibration run restarted 22:57 (23 remaining jobs). |

## 2. Phase 0: repository and reproducibility (done)

Full report: `docs/PHASE0_REPORT.md`. Summary:
- Tagged the submitted state (`paper-v1-submitted`), archived the other branches, documented them (`docs/BRANCHES.md`).
- MIT licence, root README, the paper's training command written down.
- L4S protocol made honest: block hold-out split instead of a random split.
- Every training run seeded and logged; resume from `last.pt` gives bit-identical weights.
- Python 3.12 everywhere, root `uv.lock`, pinned requirements; Colab pinned to runtime 2026.07 (`docs/ENVIRONMENT.md`).
- Paper analysis scripts brought into `paper/*/analysis/`, Makefile, pytest suite (20 tests) and CI.
- Reproduced: Table II (IoU 0.5756 fixed, 0.4413 old normalisation), Otsu baselines, every routing number in the audit.

Could not do in Phase 0: figures need a LaTeX install (none on the Mac); some figure inputs are not
produced by any script (`prev/*.png`, `flood_runs.json`) or live outside the repo (`report_materials_v2.zip`).

Needs the team: all co-authors to agree on the MIT licence before the repo is public.

## 3. Phase 1: flood paper

Run logs: `docs/PHASE1_RUNS.md` (1, 1b), `results/flood/phase1c/README.md`, `results/flood/phase1d/README.md`.

### 3.1 Done, and what it showed

**Model (1a)**
- Retrained 5 seeds with Bolivia held out of training: test pooled IoU 64.9 ± 1.0, Bolivia 64.1 ± 1.9;
  5-seed ensemble 65.7 / 65.0. Per-chip IoU reported everywhere.
- Baselines: VH < -23.25 dB 53.7, global Otsu 48.3, per-chip Otsu 23. The model beats the simple
  threshold by about 11 points. Global Otsu is strong on Bolivia (66.4): stated in the paper.
- The submitted weights scored 44.1 because of a normalisation bug; fixed, they score 57.6.
- Ablations: focal Tversky exponent 1.33 vs 0.75 makes no difference (keep 1.33). 2-channel U-Net is
  2.4 points worse on test and 7 worse on Bolivia. Learning rate 1e-4 / 3e-4 / 1e-3 moves IoU by at
  most 1.1 points (same as seed spread).

**Uncertainty (1b)**
- MC dropout gives almost no spread (0.001); the deep ensemble (0.025) is the uncertainty source.
- Ensemble temperature 0.92; ECE 0.038 raw, 0.031 calibrated. Reliability diagram made.
- Router: sampled flood maps, sampled depth, risk-aware cost (lambda), chance-constrained block (tau),
  scored on held-out samples. Four routers compared: shortest, depth-only, expected depth, ours.

**Real events (1c, 1b)**
- Assam 6 July 2024 and Silchar 28 June 2022 mapped; roads as of the event date from OSM.
- Copernicus GFM is the independent extent check. Phase 1 global model over-predicted on Assam
  (IoU 0.40). North-East fine-tune on 638 real chips: Assam 0.70, Silchar flood IoU 0.53 (vs 0.34),
  at the cost of global skill (Bolivia 64 -> 49). Both models are reported.

**Phase 1d checks (all on FABDEM bare-earth terrain unless said)**
- **[WITHDRAWN 23 Dec, see 0.1]** Town flood layer (backscatter rise in built-up areas, 3 dB fixed in advance): 63% of the ASDMA
  waterlogged Silchar roads flagged, 1.8% false alarms in Tezpur (where no one was affected).
- **[VOID, uses the withdrawn layer]** Town-to-hospital test (234 starts): with the town layer, ours stuck 0.9% vs 5.6% without.
- Error bars: zone bootstrap, and two honest measures (reached / stuck) instead of "fail share".
  Silchar: ours stuck 0.8% vs depth-only 14% vs shortest 61%.
- Next-pass test (plan on one pass, score on the next real pass, 15 pairs): Silchar ours vs depth-only
  reached +5.0 [+1.5, +8.8], stuck -5.0 [-8.7, -1.5]. Re-planning every pass matters (16% stuck on
  yesterday's map vs 0.8% same pass).
- Safest-route fallback for cut-off zones: same reach as the best baseline with about half the
  stuck trips; its stated odds are honest (Spearman 0.74, slightly cautious).
- Stress test (7 kinds of damaged maps): ours is the least stuck in all but one (patchy noise).
  Removing the probabilities makes it worse, so the uncertainty itself carries information.
- Terrain error up to 4 m: the router ordering holds.
- L-band (ALOS-2): confirmed flood agrees with Copernicus more often in 7 of 8 passes (p = 0.035).
  Added as a pipeline step that labels flood confirmed / unconfirmed / unchecked.
- EOS-RS ALOS-2 proxy map (third, independent reference): our maps contain 85-91% of its new flood,
  more than GFM. Report as a detection rate only.
- Gauge check: Barak gauge 20.39 m at the pass vs flood-edge height on FABDEM 20.39 m (3 km radius).
- People on flooded ground vs ASDMA per circle: Silchar within 3-14 points in well-covered circles.
- Tree-cover check: flood under trees relabelled "cannot judge"; Silchar IoU vs GFM 0.528 -> 0.572.

### 3.2 Tried and did not work (rejected, with the reason)

- **MC dropout** as uncertainty: no spread. Replaced by the ensemble.
- **Terrain filter** (height above nearest water) to remove over-marking: no gain on any pass; our
  extra flood is on the same low floodplain as GFM's.
- **Dropping flood under trees**: IoU +0.02-0.06 but removes 28% of Silchar flood (real villages) and
  halves people-on-flood against ASDMA. Rejected.
- **Green cover (NDVI) and 1 m canopy height** instead of the land-cover tree class: both flag less and
  help less. The WorldCover tree class stays.
- **Making lambda matter**: lambda 0 to 100 changes almost nothing (probabilities are near 0 or 1, and
  the road network has no drier alternatives). The gain comes from the tau block.
- **Old terrain tiles**: noisy on rivers; switched to FABDEM, which changes routing numbers a lot
  (Silchar ours 11.7% -> 2.2% failing).
- Adopted (small, safe): relabel our flood on WorldCover water as permanent water (IoU +0.01-0.04).

### 3.3 What we cannot prove (state openly in the paper)

- The lambda (risk) term does not change routes on these events.
- On Assam 2024 all depth-based routers tie; the advantage shows on Silchar.
- Over-marking: much of our extra flood is monsoon paddy and channels that GFM's definition excludes.
  It can't be filtered without losing villages. Tezpur stays about 4% wrong.
- Town street depth: FABDEM puts town streets at 21-24 m, above the river (20.4 m), so depths are
  near zero there while ASDMA reports up to 2 m. The weakest part of the depth model.
- Relief ranking can't be validated (only 3 circles per event); it stays a decision aid.
- Probabilities are over-confident against GFM (a pixel at p = 0.99 is GFM flood 28-39% of the time).
- At 50% missed flood every router fails about equally.
- 9 of 17 passes have no ALOS-2 image close enough for an L-band check.

### 3.4 In progress

- **Limitation 6, calibration: done 19 Dec** (`results/flood/phase1d/README.md`, last section). ECE
  Silchar 0.31 -> 0.05, Assam 0.10 -> 0.017 (leave-one-event-out). Scored on GFM's next pass: with
  calibrated p, depth-only collapses to shortest (6.1% stuck) while ours reaches 99.3% with 0.7% stuck
  (vs depth-only: stuck -5.4 [-10.9, -0.6]). GFM is a lenient truth (no town, no trees); Assam can't
  separate routers on it. lambda now changes 5-16 routes at lambda 10-100.
- **Limitation 5, missed flood under trees: done 19 Dec.** Widening (L-band water -> p >= 0.5, unchecked
  tree cover -> p >= 0.2) changes nothing measurable in routing (pooled ours 75.0/9.5 -> 74.9/10.0
  reached/stuck); adding L-band water to the scoring map changes nothing either. Missed canopy flood
  affects people counts, not routes, on these events. Recheck on 2026 with NISAR.
- **L1 lambda re-test: done 19 Dec.** lambda 0-100 changes some routes but not outcomes on either the
  original or the calibrated maps (stuck within 0.3 points). Ours at lambda 0 already beats depth-only.
  Decision for the paper: drop lambda as a contribution; present chance-constrained routing (tau).
- **L3.1 seasonal-water layer: done 19 Dec, negative.** June-July Sentinel-1 water frequency 2017-2025
  (event year out; Silchar 60 scenes, Assam 94). At the fixed setting (VH < -23 dB, wet >= 50%) only
  3-5% (Silchar) / 3-22% (Assam) of our extra flood is seasonal water; IoU +0.003 at most. Looser
  settings remove GFM-confirmed flood too. The over-marking is year-specific wetness, not normal
  monsoon water: kept as a definitional difference, judged by the labelled points. Not adopted.
- **District circle check (L5): done 20 Dec, corrected same day** (results/flood/phase1h/relief/). Same-day ASDMA
  reports found in the Wayback Machine (23 May 2022, 28 Jun 2022, 2 Jun 2025). Algapur IS reported by ASDMA
  (0 in Jun 2022, 3,664 in Jun 2025), so it stays in; the earlier 0.90 is withdrawn. Spearman: May 2022 0.50,
  Barak 2025 0.37, June 2022 district 0.37; pooled within-event 0.40 (p 0.08, n 17). Ours = 1.1x official in
  the big flood, 3-7x in moderate ones. Relief ranking stays unvalidated; do not claim it.
  Flood-edge height in Silchar town (21 Dec, town_water_level.py): the 2 m gap reported on 20 Dec is WITHDRAWN, it is
  a terrain artefact (2.08 m over all cells, smallest at the peak). The map calls the streets around all 5 ASDMA roads
  dry (p ~0.06), so no town level or street depth can come from our radar map; MAE 0.96 = always saying zero.
- **Wet-field filter with optical labels: done 21 Dec** (optical_filter.py, phase1h/optical_filter/). Held out by flood:
  keeping flood only where VH < about -16.5 dB improves IoU vs optical water on all 6 passes with radar (small floods
  0.14-0.23 -> 0.22-0.35, precision about doubles, recall -1 to -10 points); learned models no better. NOT adopted until
  the hand labels show it does not remove flooded paddy (rule: < 20% of removed labelled points flooded). Then
  check peak passes and routing. Also corrected: NDVI in the referee table lacked the S2 offset.
- **Item 5 change-from-normal rule: done 22 Dec, negative** (phase1h/normal_vh/). Worse than no rule on its own 2022
  training passes (optical IoU 0.32 -> 0.26 at best); normal monsoon already contains flood in this valley. Next: item 3
  (village-level ASDMA). Routing items: the journal-readiness thread runs route-level reliability and 30/60 cm limits
  (expected depth + margin baseline) on 41 pairs in the cloud; don't duplicate.
- **Item 3 village-level check: done 23 Dec, positive** (phase1h/village_check/, village_check_census.py). 583 census villages:
  ours AUC 0.764 [0.703, 0.816], Copernicus 0.718; ours - Copernicus +0.046 [0.024, 0.067] (5 km blocks). **CORRECTED 25 Dec: height only is 0.770, not 0.696; ours - height -0.006 [-0.037, 0.025].
  Never write that our map beats knowing which villages are low.** Cause: heights past the tile edge (93 E, 25 N) counted as 0.
  One flood, one district. Polygons cut to datasets_used/08_ground_truth_asdma/shrug_villages. Not a check of people or ranking.
- **Ideas for the five weak results (22 Dec; Varun said start in order):** claude.ai doc "Flood paper: how to fix
  the five weak results". Order: (5) change-from-normal reference: per-pixel June-July median VH of other years, same
  orbit, flag only drops of X dB (fixed on 2022 Cachar); (3) village-level ASDMA test (affected villages vs census
  villages, AUC); (1) risk frontier tau vs block depth, then a next-pass change model; (2) restore 4 Barak pairs from
  our own GRD + add Silchar 2022 / Assam 2024, claim pooled; (4) one try with S1 coherence (HyP3), else narrow the claim.
- **Blanket VH cut-off rejected 21 Dec** (phase1h/vh_cutoff/): agreement with GFM rises on all 40 passes with radar, but it
  removes ~85% of the people on flooded ground (28 Jun 2022: official 39%, ours 35% -> 5%) as houses and trees are bright.
  Candidate left: cropland-only rule (small floods IoU +0.02 to +0.05, big flood -0.02; 1-7% vs 51% of removed fields
  were open water). Labels decide, small and big floods separately. Routing on filtered maps (22 pairs): ours still beats shortest
  (+3.1 reached, -3.9 stuck) and depth-only (+2.1, -1.8), ties expected depth. Done 22 Dec: if the removed pixels were real flood,
  planning without them gets ours stuck 14.5% instead of 9.9%, reached unchanged, so routing keeps the unfiltered map. Jobs:
  tools/runs/vh_cutoff_next_pass.txt -> phase1h/next_pass_vh_filtfilt, next_pass_vh_filtorig.
- **Labelling sheet: made 21 Dec** (tools/labelling/, results/flood/labels/README.md). 600 points, 3 people x 400,
  two blind labels per point. Sent to Varun as one HTML file per person (v2, sharper pictures); waiting for the three returned CSVs.
  Varun, 23 Dec: labels will be back by the weekend (26-27 Dec); don't keep reminding. Scoring rules fixed before any answer (results/flood/labels/SCORING_RULES.md), code ready (tools/labelling/score_labels.py).
- **Sentinel-2 referee: done 20 Dec** (results/flood/phase1h/s2_referee/, s2_referee.py). 7 passes with a clear
  optical scene. Our extra water (ours only) is open water 15-40% in small/early floods (over-marking wet
  fields) but 58-80% in the big Barak-valley floods (GFM misses real water). GFM's water is 95-99% real.
  Algapur's extra flood is real water in big floods (ASDMA 0 likely undercount). Next: use optical pixels
  as labels to recalibrate wet-field false alarms, held out by event.
- **Next-pass routing on the new events: done 20 Dec** (results/flood/phase1h/next_pass/). 26 pairs, 100
  zones, 3 events never used to set anything. Ours (tau 0.2) minus depth-only: reached +7.1 [+4.2, +10.4],
  stuck -1.8 [-3.2, -0.3]; minus shortest: stuck -10.3 [-13.9, -7.1]. Replicates Phase 1d.
  Scenes: sar_upper_assam_2026_ne, sar_barak_2025_ne, sar_cachar_may2022_ne (Clustering/scenes/).
- **Kaggle runs done 20 Dec**: all 24 Cachar passes (Cachar May 2022 peak 23 May IoU 0.54, recall 0.94). All 21
  have GFM scores (the exclusion_mask fix was in). Barak 21 May identical on Colab and Kaggle. Cachar
  June 2022 district peak IoU 0.47 (recall 0.94); Barak 2025 peak 0.41 (recall 0.81). Barak 12 Jun
  re-scored with a neighbouring pass's exclusion area (IoU 0.24). Results in results/flood/phase1h/.
- **Phase 1h new events**: Upper Assam done 19 Dec, 13 passes (`results/flood/phase1h/`): peak 27 Jul flood IoU 0.47, recall 0.91 vs GFM; pre-peak 0.02-0.16. Same pattern as Phase 1e. Barak 21 May 2025 also done on Colab (IoU 0.17). Colab fetch failed once (transient; retries added); all three Cachar events on Kaggle
  (`notebooks/phase1h_new_events_kaggle.ipynb`, 24 passes, two 12 h runs) because Colab credits ran out.
- **L4 town terrain: building part done 19 Dec** (`paper/flood/analysis/town_terrain.py`, phase1d
  `town_terrain/`). FABDEM keeps part of the buildings (excess vs open ground rises with built fraction
  and height, rho +0.3-0.4, ~0.5-1 m). Correction lowers the 5 ASDMA roads' implied levels from median
  23.65 (spread 2.8 m) to 22.5 (spread 1.9 m) but they stay ~2 m above the gauge, so depth at the gauge
  is unchanged. Partial fix only.
  ICESat-2 check done 20 Dec (Varun signed in to SlideRule; icesat_ground.py, phase1d/town_terrain/icesat2/):
  10,069 dry-season ground points on 64 tracks. FABDEM is above true ground in built cells by only
  0.1-0.6 m (0.64 m at >50% built, CI [-1.29, +0.21]), not 2-3 m. Correction leaves road levels at 23.3 m
  and MAE unchanged. Conclusion: terrain is NOT the main cause of the town gap; water level (embankment
  breach) or point reports are. Town street depth stays unvalidated in the paper.
- **New events (L2/L5)**: `notebooks/phase1h_new_events.ipynb`, 37 passes on Colab T4 (Upper Assam
  2026 district box, orbits 143/4; Barak 2025, Cachar May 2022 and Cachar June 2022 on the Cachar
  district box, orbits 41/77). Scene footprints checked to cover each box fully. Smoke test on the Mac:
  S1D 17 Jul 2026 pass with S1A 12 Mar reference maps fine (27 km2 flood in a 10x8 km test window).
  Waiting for Varun to run it on Colab; results come back as `results_flood_phase1h.zip`.

### 3.5 Still to do in Phase 1

3. Land-cover-by-pass figure for the over-marking limitation (`landcover/landcover_passes.json`).
4. Paper text: loss exponent 1.33 (not 0.75); 2016 mosaic only as a secondary example (40 of 68 chips
   were training data); EOS-RS as a detection rate only; the limitations above stated plainly.

### 3.6 Needs the team

- Which model the paper leads with: the Phase 1 global ensemble or the North-East fine-tune.
- ~~Where the 3e-4 learning rate came from~~ Resolved 18 Dec: origin not recorded; the paper states it is a common untuned Adam setting and cites the 1e-4/3e-4/1e-3 check (results/flood/phase1c).
- The ~500-point hand-labelled accuracy sheet. It doesn't exist yet and is the strongest answer to the
  over-marking criticism, because it doesn't rely on Copernicus.
- Optional: a second North-East event with less certain water, to give lambda a chance to matter.

### 3.6b Improvement plan

Varun (18 Dec): compute and storage are not limits, a month is set aside for flood and we are ahead.
Full plan to resolve each limitation: `docs/FLOOD_IMPROVEMENT_PLAN.md` (new events incl. Upper Assam
2026 with NISAR L-band, seasonal-water baseline, labelled points, district-level relief check, town
terrain fix, fine-tune without forgetting, foundation-model baseline).
Decided 18 Dec: all three new events yes; no NRSC email; Varun labels the ~600 points (see plan).

### 3.7 Quality verdict (18 Dec)

Worth publishing once 3.5 is done, at an applied remote-sensing / disaster journal (JSTARS, Natural
Hazards, IJDRR level), framed as a validated pipeline whose routes get stuck far less, with honest
limits. Don't frame it as a new risk-aware routing method: lambda doesn't matter, and the routing
win is significant only on Silchar. To reach a higher tier: a second event where uncertainty changes
routes, plus the hand-labelled accuracy points.

## 4. Phase 2: landslide paper

Not started. Phase 0 already made the L4S split honest (block hold-out) and seeded the trainers.

## 5. Uncommitted right now

`paper/flood/analysis/calibrate_prob.py`, `paper/flood/analysis/widen_uncertainty.py`,
`results/flood/inputs/calib/`, `results/flood/phase1d/calibration/`, `tools/runs/`, this file.
They get committed with the calibration write-up.
