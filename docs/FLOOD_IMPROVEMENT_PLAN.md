# Flood paper: plan to resolve every limitation and strengthen what is done

**Superseded 23 Dec 2026 by section 0.1 of `docs/RESUBMISSION_CONTEXT.md`; kept for the reasoning.**

Written 18 Dec 2026, after the Phase 1 runs (see `docs/RESUBMISSION_CONTEXT.md` for what each finding
is based on). Storage and compute are not a constraint; about a month is set aside for the flood
paper and we are ahead of plan. Each item gives the problem, the fix, how we would know it worked,
and a rough time. Priority: **A** = needed to defend the paper, **B** = clearly raises the tier,
**C** = nice to have.

## Part 1: the limitations, one by one

### L1. The risk weight (lambda) never changes a route  — A
Why: our probabilities are almost all near 0 or 1 (mean 0.95 on wet pixels), so lambda x P(wet) only
repeats the depth cost, and the road network has no drier alternatives.
Fixes, in order:
1. Re-run the lambda sweep on the **calibrated** probabilities (the calibration run in progress
   spreads them out: a pixel at 0.99 becomes ~0.3-0.4). This is the most likely fix and costs nothing.
2. Put the uncertainty where it matters: risk term on P(depth > passable depth) per edge, with terrain
   error (already in the sampler) included, instead of P(wet).
3. Test on events with genuinely uncertain water: the receding phase of each event (passes after the
   peak), and the new events in L2.
How we know: routes change between lambda 0 and lambda > 0, and the changed routes are stuck less on
held-out scenarios and on the next real pass. If lambda still does nothing after all three, the paper
drops the claim and presents the method as the tau (chance-constrained) router, which already works.
Time: 2-3 days.

### L2. On Assam 2024 all depth-based routers tie; the win is only on Silchar  — A
Why: one event where it matters is too little; Assam's box has shallow water and few zones.
Fixes:
1. Add events. Candidates, all with free Sentinel-1 and ASDMA daily reports:
   - **Upper Assam, July 2026** (Sivasagar, Charaideo, Jorhat; ~94% of affected people at the peak):
     a new year and region, never used in training, and the first event with free **NISAR L-band**
     (public from acquisitions after 17 Jun 2026), which sees water under canopy.
   - **Barak valley, June 2025** (Silchar 415.8 mm in 24 h on 1 June 2025): same town, a different
     year, Sentinel-1A + 1C (more passes).
   - **Silchar / Cachar, May 2022** (the first wave before June).
2. More zones per event: map whole districts, not a 30 km box (also needed for L5).
How we know: pooled over 4-5 events and 100+ zones, ours vs depth-only stays significant on
stuck trips, with a per-event table that shows where it ties.
Time: 5-7 days (mostly runs; the pipeline already handles new events).

### L3. Over-marking against Copernicus GFM  — A
Why: much of our extra flood is monsoon paddy and channels that GFM counts as reference water.
Fixes:
1. **Seasonal-water baseline**: build a "normal monsoon" water layer from Sentinel-1 over the same
   weeks of non-flood years (2017-2025), and label water inside it "seasonal", not "flood" (GFM does
   the same with its reference water). This is a definition fix, not a filter, and it is fixed
   before scoring.
2. **Hand-labelled accuracy points** (~600, stratified: ours-only, GFM-only, both, neither, per
   event), each labelled blind by two people from Sentinel-2 near the pass date plus high-resolution
   imagery, with agreement (Cohen's kappa) reported. This answers "is the map right?" without
   trusting any other map. We can build the sampling sheet and labelling tool; the team labels.
3. **Fourth reference: NRSC / NDEM flood maps** (Indian government, from RISAT-1A and Sentinel-1,
   e.g. the 28 June 2022 Cachar analysis). Georeference their published maps or request the GIS layers
   from NRSC.
How we know: precision vs GFM rises with the seasonal layer, and the labelled points give an
independent accuracy with confidence intervals for our map and for GFM.
Time: 4-5 days (+ team labelling, ~1-2 days for two people).

### L4. Town street depth (terrain puts Silchar's streets above the river)  — B
Why: FABDEM removes buildings only partly in dense towns, so street level comes out 1-3 m too high.
Fixes:
1. Correct the town terrain with **ICESat-2 ATL08 ground heights** (free lidar tracks) over Silchar:
   measure FABDEM's bias in the built-up area and remove it.
2. Use the **Open Buildings 2.5D heights** (Phase 1g notebook already saves them) to remove the
   remaining building height from the town DEM.
3. Check against the 13 ASDMA-reported street depths and the news reports, held out (fit on half the
   roads, test on the other half).
How we know: reported depths (0.5-2.0 m) are recovered within ~0.5 m, and the implied water levels
stop disagreeing by 3 m.
Time: 3 days.

### L5. The relief-priority ranking can't be validated  — B
Why: our box covers only 3 revenue circles well per event.
Fixes:
1. Map whole districts (Cachar 2022 and 2025, Sonitpur/Nagaon 2024, Upper Assam 2026) and use every
   ASDMA daily report: circle x date pairs give a proper rank correlation for the people counts.
2. For the "no safe route" half: collect geolocated rescue and relief-camp reports (ASDMA camp lists,
   NDRF/SDRF press releases, news) and test whether zones we rank as cut off had more rescues.
How we know: Spearman between our affected rate and ASDMA's across circles and dates, with an
interval; rescue counts higher in zones we call cut off.
Time: 4 days (+ manual geocoding of rescue reports).

### L6. Probabilities are over-confident  — A (in progress)
Fix: leave-one-event-out calibration against GFM (running now). Next: also calibrate against the
hand-labelled points (L3.2), so calibration doesn't depend on GFM's definition. Report reliability
before/after for every event.
Time: 1 day after the run.

### L7. Missed flood under trees  — B
Fixes: run the widening step (`widen_uncertainty.py`), then **validate it with NISAR L-band** on the
2026 event: does flood under canopy show up where we widened the probability? This turns a stated
weakness into a measured one.
Time: 2 days.

### L8. When half the flood is missed, every router fails  — C
This is a property of any map-based router; the fix is to say so and show the stress test. One
improvement: re-plan at every pass (Sentinel-1A + 1C gives a pass every few days in 2025-26) and
show how fast stuck trips drop after a fresh pass.
Time: 1 day.

## Part 2: improving what is already done

Model
- **Fine-tune without forgetting**: mix Sen1Floods11 with the North-East chips during fine-tuning
  (currently NE-only, which drops Bolivia from 64 to 49). Goal: keep the NE gain, recover global skill,
  so the paper leads with one model.
- **More NE training data**: chips from 2019-2025 floods, with leave-one-year-out testing.
- **Foundation-model comparison**: fine-tune a public geospatial foundation model (e.g. Prithvi-EO-2.0)
  on the same splits as a strong baseline. Reviewers will ask.
- **Pre + post input** (change detection) as an ablation, since the method already uses a pre scene.

Routing
- Compare against a stronger outside baseline: routing on Copernicus GFM's map with the same router,
  scored on independent truth. Shows the value of our map, not only our router.
- Time-dependent re-planning across consecutive passes (the next-pass test, turned into a feature).
- Report reached/stuck everywhere (already the measure), with multiple-testing correction across
  the comparisons.

Validation and reporting
- One table per event: four references (GFM, L-band, EOS-RS / NISAR, NRSC) plus the labelled points.
- Release code, results and the labelled points with a DOI (Zenodo), and a single command that
  reproduces every paper number.

## Suggested order (about 3.5 weeks)

| Week | Work |
|---|---|
| 1 | Finish L6 (calibration) and L7 (widening); L1 lambda re-test on calibrated maps; start L3 seasonal-water layer; build the labelling sheet and send it to the team |
| 2 | L2 new events (Upper Assam 2026 with NISAR, Barak 2025), whole-district maps; fine-tune-without-forgetting run on Colab |
| 3 | L5 district-level relief check and rescue reports; L4 town terrain fix; NRSC reference; GFM-input routing baseline |
| 4 | Foundation-model baseline; final tables and figures; paper text; reproducibility release |

## Decisions (Varun, 18 Dec 2026)

- Add all three new events: Upper Assam July 2026, Barak valley June 2025, Cachar May 2022. **Yes.**
- Email NRSC for GIS layers: **no.** L3.3 uses only NRSC's published maps (georeferenced), or is dropped.
- Labelled points (updated 18 Dec): Varun plus **two more people**. Every point gets two independent,
  blind labels (Cohen's kappa reported); a third person settles disagreements. Varun also relabels
  100 points a week later (self-agreement).
