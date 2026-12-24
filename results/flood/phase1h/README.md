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

## Cachar box (92.45-93.15 E, 24.45-25.05 N), Kaggle runs 1-2 (24 passes)

Reproducibility: Barak 21 May 2025 was mapped on both Colab and Kaggle; the two maps are identical
pixel for pixel (1 499 986 flood pixels each).

| event | passes | flood IoU | precision | recall | ours / GFM km2 |
|---|---|---|---|---|---|
| Cachar Jun-Jul 2022 (district) | 8 | 0.09-0.47 (peak 28 Jun **0.47**, 30 Jun 0.46) | 0.09-0.49 | **0.80-0.94** | 375-837 / 37-428 |
| Barak 2025 | 10 | 0.02-0.41 (peak 2 Jun **0.41**, 31 May 0.27) | 0.02-0.45 | 0.41-0.81 | 119-712 / 8-393 |
| Cachar May 2022 | 6 | 0.03-0.54 (peak 23 May **0.54**, 25 May 0.52) | 0.03-0.56 | 0.33-0.94 | 59-788 / 3-466 |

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

## Next-pass routing test on the new events (`next_pass/`, `summary.txt`)
Same protocol as phase1d `next_pass/` (fixed beforehand, nothing retuned): routes planned on pass t
(its probability and permanent water), scored on 200 maps drawn from pass t+1; tau 0.2; FABDEM;
95% intervals resample zones. One routable 30 km scene per event, at its peak pass (auto window with
the most flood; OpenStreetMap roads as of that date; `tools/runs/ingest_phase1h.sh`): Upper Assam
27 Jul 2026, Barak 2 Jun 2025, Cachar 23 May 2022. FABDEM N26E094 / N27E094 added from the official
Bristol archive (V1-2). Jobs: `tools/runs/phase1h_next_pass.txt`.

| reached / stuck % | Upper Assam 2026 (12 pairs, 43 zones) | Barak 2025 (9, 30) | Cachar May 2022 (5, 27) | pooled (26, 100) |
|---|---|---|---|---|
| shortest | 88.1 / 7.3 | 47.5 / 45.8 | 60.7 / 31.9 | 72.2 / 22.2 |
| depth-only | 82.0 / 3.2 | 48.1 / 26.7 | 54.9 / 27.3 | 68.1 / 13.6 |
| expected depth | 91.2 / 4.1 | 56.2 / 24.5 | 62.1 / 25.3 | 76.7 / 13.2 |
| **ours (tau 0.2)** | 90.8 / 3.8 | 52.8 / 21.6 | 60.4 / 23.3 | 75.2 / 11.9 |

Ours minus depth-only: pooled reached **+7.1 [+4.2, +10.4]**, stuck **-1.8 [-3.2, -0.3]** (better on
both); Barak +4.7 [+2.3, +7.1] / -5.1 [-8.1, -2.6]; Cachar May +5.5 [+2.0, +10.1] / -4.0 [-8.3, -0.4];
Upper Assam +8.7 [+3.9, +14.7] / +0.6 [-0.7, +2.1] (stuck ties, few zones get stuck at all).
Ours minus shortest: stuck -10.3 [-13.9, -7.1] pooled (-24.2 Barak). Ours minus expected depth: stuck
-1.3 [-2.3, -0.6], reached -1.5 [-2.6, -0.5] (the same trade-off as in Phase 1d).

Reading: the Phase 1d next-pass result replicates on three events never used to set anything
(one of them a 2026 event on a different satellite): routes planned on today's map get stuck far
less on the next pass than shortest routes, and beat depth-only routing on both reached and stuck.

## People on flooded ground vs official counts per revenue circle (`relief/`)
`circle_check.py` unchanged (rates: our people on flooded ground / people in the mapped part, vs official
"population affected" / circle people, both HRSL). The district-scale June 2022 passes cover 95-100% of
each Cachar circle, against 18-70% for the Phase 1d map, so this is the first check where coverage is not
the limiting factor.

Official figures: 28 Jun 2022 ASDMA daily report (same file as phase1d); May 2022 = Cachar district
"Cumulative Flood Scenario 14-25 May 2022" (FRIMS, cachar.assam.gov.in), population table, so it is a
cumulative count over 12 days, not a same-day count. ASDMA's own site (asdma.gov.in) currently fails TLS,
so no Barak 2025 circle figures could be fetched.

Algapur is left out of the ranks: it is a Hailakandi-district circle, so the Cachar reports simply do not
list it, and the 0 in the input means "not reported here", not "nobody affected" (our map puts 46-63% of
its people on flooded ground). This exclusion was decided after seeing the numbers; with Algapur kept the
correlations are 0.37 (June) and -0.09 (May).

| map | circles | Spearman (ours vs official rate) | p |
|---|---|---|---|
| June 2022 district, 28 Jun (same day as ASDMA) | 5 | **0.90** | 0.037 |
| May 2022, 23 May / 25 May vs 14-25 May cumulative | 5 | 0.10 | 0.87 |
| Phase 1d Silchar map, 28 Jun (for reference) | 3 | 0.50 | 0.67 |

June rates (ours / ASDMA): Lakhipur 14/9%, Udarbond 16/29%, Sonai 33/32%, Silchar 33/58%, Katigora 65/58%.
May: our rates are 2-7x the official ones everywhere (Silchar 33% vs 5%), and the order disagrees.
Reading: with a same-day report and full coverage, our map orders the circles as ASDMA does (one swap,
Sonai/Silchar, 0.1 points apart in our rates). The May comparison fails, but it is against a cumulative
district count whose Silchar figure (37,000 people, 5% of the circle) is far below the 437,145 reported a
month later; this cannot tell a map error from an undercount. Five circles is a small sample: treat the
June result as supporting, not as proof.

### Update 20 Dec: same-day official counts, and a correction on Algapur
The ASDMA daily reports for 23 May 2022, 28 Jun 2022 and 2 Jun 2025 are in the Wayback Machine
(asdma.gov.in itself fails TLS). Inputs: `asdma_circles_cachar_2022-05-23.json`,
`asdma_circles_barak_2025-06-02.json` (Cachar circles + Algapur, Hailakandi), outputs `circles_*_sameday.json`.

**Correction.** The 28 Jun 2022 report lists Algapur (Hailakandi) as an affected circle with population
affected 0, and the 2 Jun 2025 report gives Algapur 3,664. So Algapur's 0 is ASDMA's own figure, not a
missing entry, and the reason given above for leaving it out does not hold. **Algapur stays in.**
June 2022 district: Spearman **0.37** (6 circles, p 0.47); the 0.90 above is withdrawn.

| map vs same-day ASDMA | circles | Spearman | p | ours / official (median ratio) |
|---|---|---|---|---|
| 23 May 2022 (and 25 May) | 5 (Algapur listed affected, no count) | 0.50 | 0.39 | 3.1 |
| 2 Jun 2025 Barak | 6 | 0.37 | 0.47 | 7.4 |
| 28 Jun 2022 district | 6 | 0.37 | 0.47 | 1.1 |
| pooled, ranks within event | 17 | 0.40 | 0.08 (permutation within events) | |

Pre-flood baseline (29 Apr / 1 May 2022, 21 May 2025, 4 Jun 2022): our people-on-water rates are
0-5% per circle, so subtracting them changes nothing (May 2022 stays 0.50).

Reading: our circle ranking agrees with ASDMA weakly and not significantly (pooled 0.40, p 0.08).
Our counts match ASDMA's in the big June 2022 flood (ratio 1.1) but are 3-7x higher in the moderate
floods, the same pattern as the low IoU vs Copernicus on small floods. Algapur is where we disagree
most every time (46-63% of its people on flooded ground vs 0-3% official). The relief ranking stays
unvalidated; the paper must not claim it.

### Exploratory: is the water in Silchar town higher than outside? (28 Jun 2022 district map)
**Withdrawn 21 Dec: the 2 m gap is a terrain artefact, see "Town water level" below.**

Flood-edge cells (wet next to dry) and their FABDEM height: open ground (<5% built) median 19.8 m
(3,999 cells), built 15-50% 21.8 m (434), dense >=50% 21.3 m (49). The water edge inside town sits ~2 m
above the edge outside (river gauge 20.39 m), which fits water ponded in the town bowl after the
Bethukandi breach rather than a terrain error. Not fixed beforehand; urban SAR edges are noisy.

## Sentinel-2 referee: who is right where we and GFM disagree? (`s2_referee/`, `s2_referee.py`)
Every pass with a Sentinel-2 L2A scene < 40% cloud within 2 days (7 of 37). Share of cloud-free pixels
that are open water in Sentinel-2 (MNDWI > 0), per agreement class; rules fixed before looking.

| pass (S2 date) | GFM IoU | clear share | both | **ours only** | GFM only | neither | NDVI ours only |
|---|---|---|---|---|---|---|---|
| Cachar 29 Apr 2022 (28 Apr) | 0.03 | 0.99 | 0.96 | **0.29** | 0.96 | 0.03 | 0.19 |
| Upper Assam 4 Jun 2026 (6 Jun) | 0.05 | 0.85 | 0.96 | **0.37** | 0.99 | 0.13 | 0.26 |
| Upper Assam 3 Jul 2026 (same day) | 0.08 | 0.21 | 0.96 | **0.40** | 0.97 | 0.15 | 0.14 |
| Upper Assam 5 Jul 2026 (3/6 Jul) | 0.09 | 0.82 | 0.80 | **0.15** | 0.95 | 0.18 | 0.25 |
| Upper Assam 10 Aug 2026 (same day) | 0.36 | 0.22 | 0.96 | **0.30** | 0.97 | 0.17 | 0.22 |
| Barak 12 Jun 2025 (11 Jun) | 0.18 | 0.58 | 0.99 | **0.58** | 0.99 | 0.09 | 0.01 |
| Cachar 12 Jul 2022 (same day) | 0.23 | 0.73 | 0.99 | **0.80** | 0.96 | 0.40 | -0.13 |

Reading:
- GFM's water is almost always real (GFM-only and both: 95-99% open water). GFM rarely over-marks.
- **Small / early floods: most of our extra water is not open water** (15-40%, about the background
  rate in the monsoon scenes). This is over-marking and is
  why the IoU is 0.03-0.15 there.
- **Big floods in the Barak valley: most of our extra water is real** (58-80%, NDVI ~0). GFM misses a
  large share of the flood there, so our lower precision against GFM partly counts true water as error.
- Algapur: in the big floods 80% (Jul 2022) and 57% (Jun 2025) of our extra flood there is open water
  in Sentinel-2, so Algapur really is under water; ASDMA's 0 on 28 Jun 2022 is likely an undercount
  (or seasonal wetland water it does not count). In Apr 2022 only 28%.
Limits: 7 passes; MNDWI misses water under emergent rice and canopy (so "not water" is an upper bound
on our errors); monsoon scenes are partly cloudy (clear share 0.21-0.99).
**Correction 21 Dec:** the NDVI column was computed without removing the Sentinel-2 reflectance offset
(-1000, processing baseline >= 04.00), which shrinks NDVI. Corrected medians for "ours only": Apr 2022 0.32, Upper
Assam 0.42 / 0.38 / 0.50 / 0.47, Barak 2025 0.02, Jul 2022 -0.64, against 0.45-0.62 for "neither" (0.35 in Jul 2022).
So the over-marked ground in small floods carries growing plants (fields, grass), not bare wet soil. The water
shares are not affected (the sign of a normalised difference does not change).

Next: these optical pixels are thousands of free labels. Use them to recalibrate the wet-field
false alarms (fit on some events, test on the others) and as a second reference next to GFM.

## Town water level from the flood edge: does not work (`town_level/`, `town_water_level.py`, 21 Dec)
Control for the exploratory check above. Silchar's built land simply stands higher: over ALL cells the
built-minus-open height gap is 2.08 m. The gap at the flood edge is 1.5-3.4 m on the other passes and
**smallest at the 28 June peak (1.32 m)**. So the edge heights carry no sign of ponding behind the breach;
that explanation for the depth gap is untested, not supported.

Street depths on the 5 ASDMA roads: the gauge level and the built-edge level both give 0 m on every road, so
their error (MAE 0.96 m) is exactly that of always answering "no water". A local level cannot be formed: there
is no usable flood edge within 1 km of any of the five roads. **The radar map calls the streets around all five
roads dry (median flood probability 0.06) where ASDMA reported 0.5-1.5 m of water.** Radar does not see the
water between the buildings here, so no level or depth can be read from our map in the town centre. This is
the main limitation, ahead of the terrain error (0.1-0.6 m).

## Cutting wet-field false alarms with optical labels, held out by flood (`optical_filter/`, `optical_filter.py`, 21 Dec)
A filter that may only turn our flood pixels to dry, learned on some floods and tested on a flood it never saw.
Label: open water in Sentinel-2 (MNDWI and NDWI both > 0). Rules fixed beforehand, except the plain VH cut-off,
added after the first run as a check. IoU / precision / recall against optical water:

| held-out pass | our map | plain VH cut-off (-16.4 / -17.2 dB) | IoU change, 95% interval | IoU vs GFM |
|---|---|---|---|---|
| Cachar 29 Apr 2022 | 0.14 / 0.21 / 0.28 | 0.23 / 0.59 / 0.27 | [+0.06, +0.12] | 0.03 -> 0.08 |
| Upper Assam 4 Jun 2026 | 0.16 / 0.18 / 0.54 | 0.32 / 0.55 / 0.44 | [+0.13, +0.21] | 0.05 -> 0.13 |
| Upper Assam 3 Jul 2026 | 0.21 / 0.29 / 0.42 | 0.28 / 0.55 / 0.36 | [+0.04, +0.11] | 0.06 -> 0.11 |
| Upper Assam 5 Jul 2026 | 0.17 / 0.24 / 0.36 | 0.22 / 0.44 / 0.30 | [+0.03, +0.07] | 0.09 -> 0.17 |
| Upper Assam 10 Aug 2026 | 0.23 / 0.29 / 0.52 | 0.35 / 0.63 / 0.45 | [+0.05, +0.19] | 0.17 -> 0.33 |
| Cachar 12 Jul 2022 (big) | 0.50 / 0.66 / 0.67 | 0.55 / 0.90 / 0.58 | [+0.04, +0.06] | 0.20 -> 0.24 |

- **Better on all 6 passes with radar data**: precision about doubles in the small floods, for 1-10 points of recall.
- **The learned models do no better than the plain cut-off** (logistic 0.22 / 0.32 / 0.28 / 0.22 / 0.36 / 0.54), so
  the simple rule is the one to use: keep a flood pixel only if its 5-pixel mean VH is below about -16.5 dB.
- A higher probability threshold does not help (IoU change -0.014 to +0.006): the model is confidently wrong there.
- Without radar backscatter (map, terrain and land cover only) the logistic filter still gains on all 7 passes
  (+0.01 to +0.10), including Barak 12 Jun 2025, which has no RTC scene: 0.55 -> 0.65.

**Not adopted; see the next section (it removes flooding where people live).** Sentinel-2 calls water under standing plants "dry", so the filter may also remove real flooded paddy.
The hand labels have a separate class for that (flooded, plants showing). Rule fixed now, before any label is in:
adopt the VH cut-off if, over the labelled "ours only" points it would remove, fewer than 20% are flood or flooded with
plants. Still to do: the 2022-2026 peak passes and the effect on routing. Small floods stay weak in absolute terms
(IoU 0.22-0.35).

## The VH cut-off on every pass, and why it must not be applied everywhere (`vh_cutoff/`, 21 Dec)
Fixed at -16.5 dB (`vh_cutoff_passes.py`, `tools/runs/vh_cutoff_passes.sh`; table in `vh_cutoff/summary.txt`).
- **Against GFM, all 40 passes with an RTC scene** (Barak 31 May and 12 Jun 2025 have none): IoU rises on every one, e.g.
  Cachar 23 May 2022 0.55 -> 0.68, 28 Jun 2022 0.47 -> 0.57, Upper Assam 27 Jul 2026 0.49 -> 0.58. 87-99% of the flood
  both maps agree on is kept, 35-82% of our extra flood. GFM is itself made from dark radar pixels, so this is partly
  built in and is not independent proof.
- **Against ASDMA same-day counts (independent), it removes the people.** Share of people on flooded ground, population
  weighted over the circles (`relief/circles_vhcut_*.json`):

| date | official | our map | with the cut-off | mean error per circle, before -> after |
|---|---|---|---|---|
| 28 Jun 2022 (big) | 0.39 | 0.35 | 0.05 | 0.19 -> 0.28 |
| 23 May 2022 | 0.10 | 0.32 | 0.04 | 0.21 -> 0.06 |
| 2 Jun 2025 | 0.04 | 0.26 | 0.04 | 0.25 -> 0.02 |

  It drops 35-39% of the flood area but about 85% of the people on it, because houses and trees are bright in VH whether
  or not there is water below. The better totals in the two moderate floods can therefore not be read as a better map.
- **By land cover (`vh_cutoff_landcover.py`, post hoc).** Share of removed cropland pixels that were optical open water: 1-7%
  in the five small or early passes, but 51% on 12 Jul 2022 (big flood). Tree and built land: Sentinel-2 cannot see water
  there either, so the optical score above credits those removals without evidence.
  Cropland-only rule, IoU against optical water: 0.14 -> 0.18, 0.16 -> 0.21, 0.21 -> 0.24, 0.17 -> 0.19, 0.23 -> 0.27 in
  the small passes, 0.50 -> 0.48 in the big one.

**Decision:** the blanket cut-off is rejected for anything that counts people or streets, whatever the labels say.
The only candidate left is the cropland-only rule. The < 20% test above is applied to it with the hand labels, separately
for small and big floods; if it fails for big floods it is not used there.

### Does the routing result depend on those pixels? (`next_pass_vh_filtfilt/`)
Next-pass routing rerun with the blanket cut-off applied to both the planning map and the scoring map; 22 of the 26 pairs
(4 Barak pairs need a pass without an RTC scene), same 100 zones, nothing retuned. Pooled reached / stuck %:

| | original maps, same 22 pairs | maps with the cut-off |
|---|---|---|
| shortest | 75.7 / 18.8 | 84.7 / 9.8 |
| depth-only | 71.6 / 10.9 | 85.8 / 7.7 |
| expected depth | 80.0 / 11.0 | 87.9 / 6.0 |
| ours (tau 0.2) | 79.2 / 9.9 | 87.8 / 5.9 |
| ours - shortest | +3.4 [+1.0, +6.0] / -8.9 [-12.1, -6.1] | +3.1 [+1.4, +5.3] / -3.9 [-6.1, -2.1] |
| ours - depth-only | +7.6 [+4.3, +11.3] / -1.1 [-2.5, +0.3] | +2.1 [+0.9, +3.4] / -1.8 [-3.0, -0.8] |
| ours - expected | -0.9 [-1.8, -0.1] / -1.1 [-2.0, -0.5] | -0.1 [-0.5, +0.3] / -0.1 [-0.4, +0.3] |

Ours still beats shortest and depth-only on both counts when the disputed pixels are gone, by smaller margins; it is then
the same as expected-depth routing. In Upper Assam the routers become nearly identical (little flood left on roads).
The higher levels are not an improvement in routing: the filtered scoring map simply has less flood. Scoring the
filtered plans on the unfiltered next pass (`next_pass_vh_filtorig/`) gives the cost if those pixels were real flood.

**Second half (22 Dec): plans from the filtered map, scored on the unfiltered next pass** (same 22 pairs, `summary.txt` there),
i.e. the cost if the removed pixels were real flood. Ours: stuck 9.9 -> 14.5 % (+4.7 [+3.0, +6.6]), reached 79.2 -> 79.2
(+0.1 [-1.5, +1.7]). Expected depth: stuck +3.7 [+2.2, +5.3]; depth-only: stuck +5.0 [+2.9, +7.3], reached +6.0.
So planning on the filtered map risks more stuck trips and gains ours nothing in reached trips: **routing keeps the unfiltered map.**
Ours still beats shortest (+3.5 [+2.0, +5.4] / -4.3 [-6.4, -2.5]) and depth-only (+1.7 [+0.4, +3.0] / -1.4 [-2.5, -0.3]), pooled,
and ties expected depth (0.0 / -0.1). In Barak alone it does not beat depth-only (-2.1 [-6.2, +2.1] / +1.5 [-2.6, +5.5]).
Not run: plans from the original map scored on the filtered one (the cost if the pixels were dry).

## Flood = darker than normal for the place and season: rejected (`normal_vh/`, `normal_vh.py`, 22 Dec)
Plan item 5 (small floods). Normal = per 50 m cell, median VH of Sentinel-1A passes from other years, same orbit, within
30 days of the pass's day of year (Cachar/Barak box: 219 dates 2017-2026, 26-42 per pass). Our flood on open land was
kept only if today's VH <= normal - X dB; tree and built land untouched; cells whose normal is itself water-dark
(<= -23 dB) untouched (amendment after one code test, recorded in the script). X chosen on the 2022 Cachar optical passes.

- **Fails on the floods it was set on.** Optical IoU, mean of 29 Apr and 12 Jul 2022: no rule 0.32; X = 1, 2, 3, 4, 5 dB:
  0.26, 0.21, 0.17, 0.14, 0.12. 12 Jul 2022 alone: 0.50 -> 0.38 at X = 1; 29 Apr: 0.14 -> 0.15.
- On Barak 2025 (not used to set it) X = 1 keeps only 52-91% of the flood GFM also maps.
- Why: in this valley the same fields flood in most monsoons, so the June-July "normal" already contains flood water
  (flooded open land on 12 Jul 2022: normal -17.9 dB, today -21.1, dry cropland -15.7). Real flood in a big year is often
  no darker than in other wet years. This is also a reason Copernicus GFM, which uses a reference of this kind, misses
  real water in the big floods (s2_referee: GFM recall low where ours is high).
- Upper Assam and Assam 2024 not run: a rule that loses on its own training floods is not tested further.

## Next-pass routing, all five floods pooled (`next_pass_all5/summary.txt`, 22 Dec)
Phase 1d (Silchar 2022, Assam 2024) and phase1h (Cachar May 2022, Barak 2025, Upper Assam 2026) next-pass runs together,
original maps, 250 cm closure (the realistic 30/60 cm limits are being run in a separate thread): 41 pairs, 139 zones.
Ours (tau 0.2) minus depth-only, reached / stuck: pooled +5.9 [+3.6, +8.7] / -2.0 [-3.2, -0.8]; per flood
Silchar 2022 +5.0 / -5.0, Cachar May 2022 +5.5 / -4.0, Barak 2025 +4.7 / -5.1, Upper Assam 2026 +8.7 / +0.6,
Assam 2024 -0.7 [-4.4, +2.2] / 0.0 (all depth-based routers tie there). Against expected depth: reached -2.0 [-3.1, -1.1],
stuck -1.8 [-2.7, -1.0]: fewer stuck trips at the price of fewer reached ones, not a clear win.
Claim to write: better than depth-only pooled and in four of five floods; a tie in Assam 2024.

## Village-level ASDMA check, May 2022 (`village_check/`, `village_check.py`, 23 Dec): inconclusive, too few located villages
The Cachar district site publishes the affected villages by name (cumulative FRIMS reports; 14-25 May, 18-30 Jun and all
of 2022: about 460 names once numbered parts are merged). Villages listed in May were compared with villages listed only
later in 2022, on the flood mapped around them on 23/25 May. Rules were fixed in the script before scoring (500 m main).

- Only 50 names match an OpenStreetMap place inside Cachar, 36 of them unique: 20 listed in May, 16 only later.
- 500 m: ours AUC 0.66 [0.47, 0.83], land flooded 47% vs 26%; Copernicus 0.66 [0.48, 0.82], 18% vs 9%.
  250 m: 0.61 / 0.55. 1 km: 0.74 [0.55, 0.90] / 0.70 [0.52, 0.87]. The main radius does not exclude chance, and ours and
  Copernicus cannot be told apart. Do not quote the 1 km figure alone.
- Limits: a village is listed for damage to crops, roads or people anywhere in it over 12 days; OSM gives a point, and
  the matched villages are the bigger, better-known ones.
- What would settle it: 2011 census village polygons (SHRUG; free, non-commercial, needs a registration), which could
  place most of the ~460 names. June cannot be tested this way: nearly every village is listed.

## Village-level ASDMA check with census polygons, May 2022: better than Copernicus, no better than village height (corrected 25 Dec) (`village_check/census_may2022.*`, `village_check_census.py`, 23 Dec)
Replaces the 36-village version above. SHRUG 2.2 census village polygons (Cachar, 1,001 unique names) matched to the
district's 2022 lists on name and part number: 603 villages, 583 with enough judged pixels. Villages listed in May (422)
against villages listed only later in 2022 (161); measure = flooded share of the village on 23 or 25 May. Name, class and
measure rules were fixed before scoring; the interval was widened afterwards from single villages to 5 km blocks (103).

| | AUC [95%] | flooded share, listed in May | listed only later |
|---|---|---|---|
| Ours | 0.764 [0.703, 0.816] | 64% | 23% |
| Copernicus GFM | 0.718 [0.659, 0.772] | 38% | 13% |
| Village height only (FABDEM), corrected | 0.770 [0.712, 0.820] | | |
| Village height only, as first reported 23 Dec (wrong) | 0.696 [0.623, 0.762] | | |

Ours - Copernicus +0.046 [0.024, 0.067]; ours - height **-0.006 [-0.037, 0.025]** (first reported as +0.068 [0.009, 0.140]). With every other
matched-or-not census village as the comparison (475): ours 0.768, Copernicus 0.739, height 0.784 (first reported as 0.601); ours - height -0.016 [-0.039, 0.004].
**What was wrong:** the script read one height tile (N24E092), which ends at 93 E and 25 N. Villages past it got a mean height of 0 m, so they looked like the lowest. 65 of the 603 matched villages were hit fully, 75 by more than 1 m.
Fixed with the three neighbouring tiles; the script now stops if a scored village has no height. Scores for our map and Copernicus did not change. Old files: `census_may2022_height_bug_23dec.*`. Found by the human impact thread (their value: 0.769).
- Claim to write: against named official lists, our map separates affected villages better than Copernicus does. **Withdrawn 25 Dec:
  "better than knowing which villages are low". Village height alone does as well, and the paper must say so.** It says which villages were affected; it does not validate depth, people counts or ranking.
- Limits: one flood, one district; "listed" covers crops, roads or people over 12 days; polygon borders are 0-1 km out.
- Licence: CC BY-NC-SA 4.0, cite SHRUG (Asher et al. 2021); village rows must be published with SHRUG identifiers.

## Does predicting the next flood map give better routes? No, not by the fixed rule (`next_pass_model/`, 23 Dec)
41 pairs of passes, 5 floods, 139 zones. Code: next_pass_model.py, next_pass_route.py, next_pass_route_summary.py (rules in the docstring).
Score = trips reached minus trips stuck, on our own map of the next pass; settings chosen on the other four floods.

**First bar (forecast vs today's map, same router, both limits, >= 2 points, interval above 0, >= 4 of 5 floods): failed by every router.**

| router | 30 cm | 60 cm |
|---|---|---|
| depth only | -0.1 [-2.1, 1.8] | +0.2 [-2.0, 2.5] |
| expected depth | +2.6 [0.1, 5.1], 3 of 5 floods | +1.7 [-1.1, 4.6] |
| safety margin | -0.6 [-2.0, 0.7] | **+3.8 [1.7, 6.2], passes** |
| ours (tau) | +0.6 [-0.8, 1.9] | +1.0 [-1.0, 3.1] |
| whole route | -0.5 [-2.0, 1.0] | +0.6 [-1.2, 2.3] |

**Second bar (full method vs simple methods on today's corrected map): failed.** Beats expected depth (+6.7 [4.4, 9.0]; +15.6 [11.9, 19.7]) but not
the safety margin (+1.0 [-0.5, 2.5]; +1.7 [-0.4, 4.0]).
On Copernicus next maps: forecast vs today is not a win at both limits for any router either (ours: +0.7 at 30 cm, +10.0 at 60 cm).
The forecast MAP is better on our own maps (Brier 0.044 vs 0.063 today, 0.054 corrected), but on GFM its average precision is lower (0.210 vs
0.228, 0.230) although AUC is higher (0.770 vs 0.722, 0.760). So: a better map of our own next output, mixed against an independent one.
By gap, the forecast looks best at 4-7 days, but almost all of those pairs are Assam 2024: descriptive only, not a finding.

**Corrected rerun, 24 Dec 00:33: same verdict, both bars still fail** (`next_pass/route_summary_v2.txt`, `forecast_scores_v2.json`). The run above used two broken inputs (distance to water and height above water
measured the wrong way round, fixed in 6d7e960). Same rules, 41 pairs. The table above is the old run; this is the corrected one:

| forecast - today's map | 30 cm | 60 cm |
|---|---|---|
| depth only | -0.1 [-2.2, 2.0] | +1.1 [-1.1, 3.2] |
| expected depth | +3.3 [0.8, 5.8], 3 of 5 floods | +0.4 [-2.4, 3.3] |
| safety margin | -1.2 [-2.7, 0.2] | **+4.0 [1.9, 6.3], passes** |
| ours (tau) | -0.5 [-1.9, 0.9] | +1.1 [-1.0, 3.0] |
| whole route | -1.5 [-2.9, -0.2] | -0.8 [-2.9, 1.2] |

Second bar: beats expected depth (+5.7 [2.8, 8.6]; +14.5 [11.0, 18.3]), not the safety margin (0.0 [-1.5, 1.5]; +0.6 [-1.7, 3.0]). Quote the corrected numbers and mention the first run.
**Heights past the tile edge, 25 Dec 01:20** (`next_pass/forecast_scores_v3.json`): the 21 Barak valley pairs had read only tile N24E092, so 28% of each pass got the median height. Rebuilt with four tiles and retrained, all 41 routed pairs compared.
Forecast Brier per held-out flood moved by at most 0.0007 (0.0287 to 0.0289, 0.0418 to 0.0423, 0.0839 to 0.0843, 0.0447 to 0.0452, 0.0315 to 0.0308); still below today's map in all 5 floods and below the corrected map in 4 of 5.
In the routing areas 0.5-2.4% of cells switch between flooded and dry (mean over pairs, per event). The routes above were NOT rerun on these maps, so their gains carry this small input fault; say so if they are quoted.
**Everything here scored on Copernicus counted unjudged roads as dry. It is replaced by the next section.**

**What holds, on today's map with no forecast (next_pass_route_fallback.py; checked after the test above, so not pre-registered here):**

| on today's map | 30 cm | 60 cm |
|---|---|---|
| ours - depth only | +18.9 [15.3, 22.7] | +15.9 [11.8, 20.2] |
| ours - expected depth | +7.7 [5.2, 10.3] | +12.1 [8.5, 15.8] |
| whole route - expected depth | +9.1 [6.5, 11.8] | +13.5 [10.2, 17.0] |
| whole route - safety margin | +1.3 [0.1, 2.5] | +3.4 [1.5, 5.4] |
| ours - expected depth, scored on Copernicus | +5.7 [3.8, 7.7] | +3.7 [2.4, 5.1] |

Each of the first three rows is better in 4 or 5 of 5 floods. The gain is fewer trips stuck; slightly fewer are reached (ours vs expected 30 cm: -13.3 stuck,
-5.6 reached). The simple safety margin does nearly as well as our router.
**REPLACED, see the re-scoring section at the end; do not quote the next paragraph or the Copernicus row above.** Old text: scored on Copernicus maps, the plain SHORTEST route scores best (30 cm: 61.7 vs 42.5 for whole route), because Copernicus
shows far less water: 17% of shortest routes flooded, against 76% on ours. How much flood-aware routing helps therefore depends on which map
is right. The Sentinel-2 check says Copernicus misses real water in big floods and ours over-marks in small ones; the hand labels decide.

**Why "ours vs expected depth" is a clear win here and was a tie before: the road limit.** Same router, same uncorrected maps, same 41 pairs, tau fixed at
the old 0.2, nothing tuned (reached / stuck / score, ours minus expected):

| road limit | reached | stuck | score |
|---|---|---|---|
| 250 cm (all earlier runs) | -2.0 [-3.1, -1.1] | -1.8 [-2.7, -1.0] | -0.2 [-1.1, 0.8] |
| 100 cm | -3.5 | -8.1 | +4.6 [2.6, 6.8] |
| 60 cm (emergency vehicles) | -3.2 | -11.8 | +8.7 [5.8, 11.7] |
| 30 cm (cars) | -2.3 | -7.7 | +5.4 [3.6, 7.5] |

The 250 cm row equals the earlier five-flood result exactly; the earlier -0.9 / -1.1 was the same limit on three floods. Tuning tau on the other floods adds
about 2-3 points at 30 and 60 cm. Calibration plays no part: these are today's uncorrected maps. Likely reason: at 250 cm few roads are near the limit, so
planners agree; near 30-60 cm the spread of possible depths decides whether a road is open.
For the paper: main table at 30 and 60 cm (published vehicle limits), tau chosen on the other floods, reached and stuck shown separately beside the
score; 100 and 250 cm as sensitivity, saying plainly that the gain disappears at 250 cm; the fixed-0.2 row as a check that tuning is not the cause.
Say also: Assam 2024 goes against us (tuned -1.9 at 30 cm, -16.5 at 60 cm), and the score counts one trip reached the same as one trip stuck.

## Scoring routes on Copernicus without counting unjudged roads as dry (`gfm_rescore.py`, `.json`, `.txt`, `gfm_unjudged.py`, 24 Dec)
Copernicus GFM does not judge every cell. 47-57% of the road length (flood averages) has both ends in unjudged cells, 65-79% at least one end. next_pass_route.py set those cells to dry. Rule fixed before any new score
(b1575c4): a statement about the best router on Copernicus needs a 95% interval clear of 0 both with unjudged = dry (old) and unjudged = nearest judged cell. Today's map, 41 pairs, settings from the other floods.

**First finding: Copernicus can hardly score a route at all.** It judges about 24% of the length of the routes, and for 86-100% of routes it cannot tell whether the whole route was open.

| ours minus | limit | on our own next map | unjudged = dry (old) | unjudged = nearest judged | allowed statement |
|---|---|---|---|---|---|
| shortest route | 30 cm | +64.0 [57.9, 70.0] | -23.3 [-28.4, -18.6] | -2.4 [-7.9, 2.8] | cannot decide |
| shortest route | 60 cm | +52.1 [43.9, 60.0] | -29.0 [-34.1, -23.9] | -13.5 [-18.8, -8.6] | **shortest is better on Copernicus** |
| expected depth | 30 cm | +7.7 [5.3, 10.1] | +5.7 [4.1, 7.5] | -3.2 [-5.0, -1.4] | cannot decide (the two disagree) |
| expected depth | 60 cm | +12.1 [9.1, 15.2] | +3.7 [2.5, 5.1] | +2.0 [0.9, 3.3] | **ours is better on Copernicus too** |

Share of the shortest routes that are flooded at 30 cm: 80% on our map; on Copernicus 18% if unjudged is dry, 38% with the nearest judged cell. (80% is a share of routed zones; the older 76% and 17% were shares of all zones.) So "17% against 76%" compared unlike things, but Copernicus still shows clearly less flooding, also where it is filled in.
With unjudged = our own map (favours us, not evidence) ours loses slightly to expected depth: -2.2 [-3.6, -0.8] and -1.4 [-2.8, 0.0]. So the win over expected depth is clear only when our own map is the truth everywhere.
Part of the loss to the shortest route is that ours offers no route for about 40-60% of zones, and a zone without a route scores 0.
Our own map also has cells without data (about 16-22% of the unjudged road ends outside Upper Assam); those count as dry in every version.
**For the paper:** the routing result holds on our own next map; the independent check supports it against expected depth at 60 cm, not at 30 cm, and goes against it for the shortest route at 60 cm.
