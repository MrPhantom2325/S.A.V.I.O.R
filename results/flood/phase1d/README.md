# Phase 1d, flood: flooded streets in towns (option 4)

> **WITHDRAWN 23 Dec 2026: the brightness town layer (VV rise >= 3 dB) does not detect town flooding.** Compared with the same dry scene (12 Mar 2022) it
> flags 62% of the seven ASDMA roads on 16 June, before the town flooded (night of 19-20 June), and 63% on 28 June. With other dry scenes the
> 28 June figure runs from 28% to 65%. It mostly reacts to wet surfaces. Do not quote the 63%. Everything below that uses the layer
> (`silchar_urban_routing/`, `town_hospitals/`, the "town" part of the relief counts) must be redone or dropped.
> Radar coherence passes the same control: 6% of the roads before, 45% after. See the last section.


`paper/flood/analysis/urban_flood.py`: built-up pixels (ESA WorldCover 2021, class 50) whose
Sentinel-1 RTC VV backscatter rises by at least T dB from the dry to the flood scene (5x5 mean
in linear power), and that our map does not already call wet. T = 3 dB was fixed before any
validation; 2, 4 and 5 dB are the sensitivity check. Same scene pairs as the flood maps.

## Validation
Truth: ASDMA daily reports, 26-28 June 2022, list roads in Silchar town waterlogged
(Public School Road 1.5 m deep on 30 June). Seven are named in OpenStreetMap as of 28 June 2022:
Public School Road, Vivekananda Road, Asram Road, Church Road, NS Avenue, Ambika Patty,
Panchayat Road - Das Colony (`osm_named_roads_silchar_2022-06-28.json`, sampled every ~5 m,
a hit = flagged within one pixel). Control: Tezpur town (92.77-92.82 E, 26.61-26.65 N) on
6 July 2024, where ASDMA reported no one affected in Tezpur circle.

| | T = 2 dB | **3 dB** | 4 dB | 5 dB |
|---|---|---|---|---|
| ASDMA-flooded Silchar roads flagged (length share) | 79% | **63%** | 45% | 24% |
| NE flood map on the same roads (before this layer) | 0% | 0% | 0% | 0% |
| Tezpur town built-up flagged (false alarms) | 8.3% | **1.8%** | 0.4% | 0.2% |
| Silchar town core built-up flagged | 42% | 25% | 13% | 7% |

Median VV change on built-up pixels: Silchar +1.45 dB, Assam box +0.33 dB, the seven
ASDMA roads +2.88 dB.

## Routing with the town layer (`silchar_urban_routing/`, Mac)
Silchar NE map, FABDEM bare-earth terrain (`--dem`), town pixels flagged at 3 dB added to the
flood map at probability 0.8 (`prob_..._with_urban`, built in a scratch step) with their water
level drawn per sample from 20.0-21.5 m (`--urban-level`), the Barak stage at Silchar that week
as reported in the news (21.5 m on 22 June, 19.95 m on 5 July; the gauge datum against FABDEM
is not known, hence a range). With that, the seven ASDMA roads come out at a median 0.9 m deep
at 21.5 m (ASDMA: 0.9-1.5 m).

| run (all 22 zones) | routes planned on | scored against | shortest | depth_aware | expected | risk_aware |
|---|---|---|---|---|---|---|
| base | map | map | 60.9% fail | 30.0% | 29.2% | 2.2% (14 cut off) |
| blind | map | map + towns | 60.5% | 31.4% | 26.3% | 6.1% (13 cut off) |
| aware | map + towns | map + towns | 60.5% | 32.0% | 27.2% | 7.8% (13 cut off) |

Wet road on the uncertainty-aware routes: 2.20 km planned, 2.81 km once town flooding is
counted (+28%), 2.75 km when the router knows about the towns. In Silchar the evacuation routes
to the eight safe points mostly skirt the town core, so the town layer changes the routes little;
its value is the map itself (who is flooded in town) and the honest exposure count.
Switching the terrain model from the default tiles to FABDEM changes the routing numbers a lot
(risk_aware 11.7% -> 2.2% failing on Silchar); see `../phase1c` for the old-terrain runs.

## Both events on FABDEM terrain (`fabdem/`, Mac, full sweeps)
FABDEM V1-0 (bare earth, buildings and forest removed; CC BY-NC-SA 4.0, not redistributed here:
tiles N24E092, N26E092, N26E093 read from the Bristol archive into flood-management/data/fabdem/).

| all zones | shortest | depth_aware | expected | risk_aware |
|---|---|---|---|---|
| Assam 2024 (17 zones) | 10.1% fail, 0 cut | 1.4%, 1 cut | 1.4%, 1 cut | 1.4%, 1 cut |
| Silchar 2022 (22 zones) | 60.9%, 0 cut | 30.0%, 12 cut | 29.2%, 6 cut | 2.2%, 14 cut |

Assam on bare earth is shallow (one zone cut off) and the routers agree. On Silchar the
uncertainty-aware router does what the depth-only router cannot: it marks as having no safe
route the zones where the single map's route is a gamble (Chandrapur x2 80% failing,
SE sector 80%, Amjurghat 42% under depth_aware) and finds routes for the two Gonirgram
Part-IV zones the depth-only router calls cut off (7% and 4.5% failing). The gain comes from
blocking on P(depth > 250 cm) > tau; lambda still changes nothing (0-5 identical).

## Where to send relief first (`relief/`, `paper/flood/analysis/relief_priority.py`)
Priority = people on flooded ground in the zone (HRSL 30 m population x flooded share of each
cell, flood map + town layer; each cell counted once) x p_strand (1 if the uncertainty-aware
router finds no safe route on FABDEM, else its route failure share).

| | Silchar 2022 | Assam 2024 |
|---|---|---|
| people on flooded ground in the box | 404,172 | 35,000 |
| ... in flood zones | 391,302 | 16,243 |
| in zones with no safe route | 287,083 | 381 |
| expected people without a safe way out | 290,088 | 457 |
| top-5 zones also top-5 by people alone / access alone / app severity tier | 4 / 4 / 2 | 2 / 4 / 2 |

Silchar top five: E sector (186,581 people, cut off), Alambag (91,275, cut off), SW sector,
Amjurghat (41,512, routed, 7% failing), Chandrapur. The app's severity tiers (depth and area
only) agree on 2 of the 5; Chandrapur ranks 19th there.

Cross-check against ASDMA (circle totals, no camp locations are published):
- Silchar: ASDMA reported 725,306 people affected in Silchar circle on 29 June 2022; the circle
  is larger than our 30 x 28 km box. Same order as our 404,172 on flooded ground.
- Assam: our people on flooded ground split 22,653 north bank / 12,348 south bank. ASDMA on
  7 July 2024: Tezpur circle (north) 0 affected, Kaliabor circle (south) 53,010 with 8 camps.
  The north bank disagrees, as in the earlier ASDMA check.

## Tree-cover check (`canopy/`, `paper/flood/analysis/canopy_check.py`)
Radar cannot see water under a canopy, so flood the model marks on ESA WorldCover 2021 tree
cover (10) or mangroves (95) is relabelled class 3, "flood the radar cannot judge" (not dry),
after the model and before zoning, routing and people counts. One fixed rule, as Copernicus
GFM does with its exclusion mask.

| flood IoU vs Copernicus GFM | before | after |
|---|---|---|
| Silchar 2022, whole box | 0.528 | 0.572 (precision 0.554 -> 0.608, recall 0.918 -> 0.906) |
| Assam 2024, whole box | 0.274 | 0.283 (precision 0.323 -> 0.340, recall 0.645 -> 0.630) |
| Assam 2024, north bank | 0.286 | 0.298 |

People on flood (HRSL), judged flood / flood under trees the radar cannot judge:
- Silchar: 152,359 / 251,834 (before the check all 404,172 counted as flooded). ASDMA reported
  725,306 affected in the larger Silchar circle, so much of the flood under trees was real:
  the check makes the count conservative, it does not make it more correct.
- Assam north bank: 10,624 / 8,051 (before: 18,675). Copernicus puts about 500 there and
  ASDMA reported 0 affected in Tezpur circle; the check halves the gap but does not close it.

### Green cover instead of the land-cover map (`canopy/ndvi_*`, `--veg ndvi`)
Median Sentinel-2 NDVI of the low-cloud pre-monsoon scenes (Silchar Feb-mid May 2022, 7 scenes;
Assam Feb-May 2024, 18 scenes), canopy where NDVI >= 0.6 (fixed before looking).

| flood IoU vs GFM | no check | tree map (WorldCover) | green cover (NDVI >= 0.6) | NDVI 0.5 / 0.7 |
|---|---|---|---|---|
| Silchar 2022 | 0.528 | **0.572** | 0.536 | 0.542 / 0.529 |
| Assam 2024 | 0.274 | **0.283** | 0.271 | 0.246 / 0.274 |

Green cover flags much less (Silchar 60 km2 vs 125 km2; Assam 2.3 km2 vs 13 km2) and does not
improve the match on Assam: village groves are mixed 10 m pixels whose dry-season NDVI stays
below 0.6. The tree map stays the method; NDVI is reported as a tested alternative.
Neither check changes routing: it applies to the map labels and people counts only.

## Town test: Silchar town to hospitals (`town_hospitals/`)
234 start points on a ~500 m grid over Silchar town (24.77-24.85 N, 92.77-92.83 E) routed to the
nearest of the 13 OSM hospitals (as of 28 June 2022), FABDEM, town water level 20-21.5 m.
"blind" plans on the flood map alone, "aware" plans with the town flood layer; both are scored
on the same held-out scenarios that include the town layer, and on the ASDMA-reported roads.

| risk_aware router | blind | aware |
|---|---|---|
| routes failing (starts both can route: 176 / 172) | 7.3% | **1.1%** |
| wet road per route, km | 0.50 | 0.40 |
| routes using an ASDMA-reported flooded road | 29 of 177 (14.8 km) | **16 of 173 (3.2 km)** |
| starts with no safe route | 57 | 61 |

Depth-aware routing shows the same: 7.2% -> 1.2% failing. Knowing about the flooded streets
steers routes off the roads ASDMA reported under water, an independent check.

### 1 m canopy height instead (`canopy/chm_*`, `--veg chm`)
Meta/WRI 1 m canopy height (from Maxar imagery): canopy where trees >= 5 m cover > 50% of the
10 m pixel (fixed before looking; 25% / 75% as sensitivity).

| flood IoU vs GFM | no check | tree map (WorldCover) | 1 m canopy height | 25% / 75% |
|---|---|---|---|---|
| Silchar 2022 | 0.528 | **0.572** | 0.532 | 0.534 / 0.530 |
| Assam 2024 | 0.274 | **0.283** | 0.277 | 0.279 / 0.276 |

Sharper canopy data flags far less (Silchar 23 km2, Assam 4 km2) and helps less than the
10 m land-cover class. WorldCover's tree class also covers groves and bamboo under 5 m, where
the radar is just as blind. The tree map stays the method.

## Terrain error on FABDEM (`fabdem_dem_error/`)
Same test as phase1c/dem_error (correlated terrain-height error, 500 m), on FABDEM.
Share of routes failing over all zones, with zones cut off in brackets:

| event, error | shortest | depth_aware | expected | risk_aware |
|---|---|---|---|---|
| Silchar, 0 m | 60.9% | 30.0% (12) | 29.2% (6) | 2.2% (14) |
| Silchar, 1 m | 62.3% | 28.7% (12) | 30.2% (7) | 8.2% (13) |
| Silchar, 2 m | 66.3% | 31.6% (12) | 35.3% (7) | 2.2% (16) |
| Silchar, 4 m | 72.8% | 39.5% (12) | 46.2% (7) | 6.7% (17) |
| Assam, 0 m | 10.1% | 1.4% (1) | 1.4% (1) | 1.4% (1) |
| Assam, 1 m | 10.2% | 1.6% (1) | 1.6% (1) | 0.8% (2) |
| Assam, 2 m | 11.9% | 1.8% (1) | 1.8% (1) | 1.0% (2) |
| Assam, 4 m | 16.6% | 4.1% (1) | 4.3% (1) | 3.3% (2) |

The ordering holds at every error level: on Silchar uncertainty-aware routing fails 4-14x less
than depth-only routing (at the cost of 1-5 more zones marked "no safe route"); on Assam the
three depth-based routers stay close and all beat shortest-path by 4-12x.

## L-band radar check (`lband/`, `paper/flood/analysis/lband_check.py`)
ALOS-2 PALSAR-2 ScanSAR (JAXA L2.2 via Earth Engine, notebooks/phase1f_alos2_gee.ipynb).
Silchar 22 June 2022 (flood peak) vs median of five Jan-Mar 2022 passes, path 43; Assam
8 July 2024 vs median of Feb-Apr 2024, path 44. dHH >= +3 dB "brighter" (water under
vegetation or buildings), <= -3 dB "darker" (open water), else "no change" (fixed beforehand).

Calibration on pixels Copernicus GFM and we both call flood: L-band calls 45% (Silchar) and
60% (Assam) of them darker. On pixels only we call flood: 20% and 24% darker; Assam north
bank only-ours: 19%. So L-band independently sides with Copernicus on most of the disputed
flood, roughly 40% of our extra flood looks real, and on the Tezpur north bank about a third.
Under trees (our class 3, cannot judge): brighter on 10% (Silchar) and 12% (Assam) against 5%
and 8% on dry tree cover, so little flooded-forest signal beyond noise.

### L-band as a pipeline step (`lband/pipeline_*`, `lband_check.py --index --s1-date`)
The pipeline picks the ALOS-2 pass nearest the Sentinel-1 date within +-3 days (all frames of
that pass mosaicked) and the same-path Jan-Apr passes as reference, and labels every flood
pixel confirmed / unconfirmed / unchecked (`*_confidence.tif`). L-band labels, it never deletes.

| | Assam 2024 (ALOS-2 8 July, 2 days after) | Silchar 2022 |
|---|---|---|
| flood pixels confirmed / unconfirmed / unchecked | 36% / 64% / 0% | all unchecked: nearest pass 22 June, 6 days before |
| people on confirmed / unconfirmed flood | 4,333 / 24,944 | - |
| share Copernicus also calls flood: confirmed / unconfirmed | **48% / 22%** | - |
| ... north bank / south bank | 48% / 25%, 48% / 16% | - |

Confirmed flood is about twice as likely to be confirmed by Copernicus too, so the label
carries real information. (The 22 June Silchar check above was run by hand, outside the 3-day rule.)
The Assam numbers in the section above used one of the two frames of the 8 July pass.

### Error bars and a fairer routing measure (`bootstrap/`, `bootstrap_ci.py`)
Reruns of the FABDEM and town runs from `results/flood/inputs/` (same numbers as before), now with
`reachable_share` per zone: the share of the 200 held-out flood maps in which ANY road gets
through (an oracle). 95% intervals come from resampling zones 2,000 times; differences are paired.

"Fail share among routed zones" (2.2% vs 30%) flatters a router that refuses more zones, so the
paper should use two per-zone measures: **reached** (trip gets through) and **stuck** (trip sent and
blocked); a cut-off zone counts as neither. About half of the zones risk_aware calls cut off had an
open road in the held-out maps.

| Silchar 2022, 22 zones | reached | stuck |
|---|---|---|
| shortest | 39% | 61% |
| depth-only | 32% | 14% |
| expected depth | 52% | 21% |
| ours, tau 0.1 (default) | 36% | 0.8% |
| ours, tau 0.2 | 45% | 5% |
| ours, tau 0.5 | 52% | 26% |

Paired differences, ours minus depth-only: tau 0.1 stuck -12.8 points [-26, -2.6], reached +3.7 [-8, +18];
tau 0.2 reached +12.8 [+0.8, +27.7], stuck -8.3 [-22, +3]. So against depth-only routing ours is
significantly better on one measure and no worse on the other, depending on tau. Against shortest
path, stuck is lower at every tau (-35 to -61 points, all significant). Expected-depth routing
reaches more zones than ours at tau <= 0.3 but gets stuck 3-25x as often; at tau 0.5 the two match.
Assam 2024: all three depth-based routers tie (reached 93%, stuck 1.4%); all beat shortest on stuck
(-8.8 [-19, -1.1]).

Town-to-hospital test (234 starts): with the town layer, ours is stuck 0.9% [0.5, 1.3] vs 5.6%
[3.4, 8.0] without it; depth-only 2.0% vs 6.5%.

Figure: `bootstrap/reach_vs_stuck.png`.

### Next-pass test (`next_pass/`, `next_pass_summary.py`)
Routes planned on one Sentinel-1 pass (its flood probability and its own permanent water), then
scored on 200 flood maps drawn from the NEXT real pass: 7 pairs for Silchar 2022 (4 Jun - 22 Jul),
8 for Assam 2024 (17 Jun - 30 Jul). Inputs: `results/flood/inputs/passes/` (Phase 1e maps on each
event's grid, prob stored as p x 250 in uint8). 95% intervals resample zones (each zone with all
its pairs), 2,000 times. tau 0.2 was fixed from the single-scene curve before this test.

| pooled, 15 pairs, 39 zones | reached | stuck |
|---|---|---|
| shortest | 73.3% | 26.7% |
| depth-only | 72.7% | 12.2% |
| expected depth | 78.6% | 12.8% |
| ours, tau 0.1 | 71.8% | 9.2% |
| ours, tau 0.2 | 74.9% | 9.5% |

Ours minus depth-only: Silchar tau 0.2 reached **+5.0 [+1.5, +8.8]** and stuck **-5.0 [-8.7, -1.5]**
(better on both); tau 0.1 stuck -5.6 [-9.1, -2.5], reached -0.2 [-3.8, +3.5]. Pooled tau 0.2:
stuck -2.6 [-4.9, -0.7], reached +2.3 [-0.3, +4.8]. Ours minus shortest: stuck -17.6 [-27, -9.5]
pooled, -25.8 [-40, -13] Silchar. Expected-depth reaches a few more zones than ours but gets stuck
more (ours tau 0.2 minus expected: stuck -3.3 [-5.2, -1.5]). Assam: the depth-based routers tie.
Planning on yesterday's map costs safety: Silchar ours stuck 16% on the next pass vs 0.8% on the
same pass, which argues for re-planning at every pass.

### Town water level: gauge vs flood edge (`water_level/`, `water_level_check.py`)
The flooded-streets depth needs a water level. Barak gauge at Annapurna Ghat, 28 June 2022
(Assam Water Resources Department hourly readings, relayed by way2barak.com): 20.62 m at 1 AM,
20.46 m at 2 PM, falling ~2 cm/h, so ~20.39 m at the Sentinel-1 pass (5:26 PM IST). Independent
estimate from our own map: FABDEM height where flood meets dry ground near the gauge.

| radius | edge pixels | median edge height | IQR |
|---|---|---|---|
| 3 km | 13,232 | 20.39 m | 18.8-21.4 m |
| 5 km | 18,599 | 20.31 m | 19.0-21.4 m |
| 8 km | 24,370 | 20.32 m | 19.0-21.5 m |

The satellite flood edge and the gauge agree to within 0.1 m (the spread reflects terrain error
and embankments). The 20.0-21.5 m range used in the town runs contains both.

### L-band step on every pass (`lband/passes/`)
`lband_check.py --index` run on all 17 Phase 1e passes (picker now only considers ALOS-2 images
actually saved). 8 passes have an ALOS-2 image within 3 days and a same-path dry reference.

| pass | ALOS-2 | flood confirmed / unconfirmed / unchecked | Copernicus agrees: confirmed vs unconfirmed |
|---|---|---|---|
| Silchar 16 Jun 2022 | 13 Jun | 31 / 69 / 0% | 32% vs 14% |
| Silchar 12 Jul 2022 | 11 Jul | 49 / 51 / 0% | 41% vs 13% |
| Silchar 22 Jul 2022 | 20 Jul | 29 / 71 / 0% | 18% vs 4% |
| Assam 17 Jun 2024 | 15 Jun | 2 / 7 / 91% | 9% vs 11% |
| Assam 19 Jun 2024 | 19 Jun | 24 / 76 / 0% | 45% vs 34% |
| Assam 6 Jul 2024 | 8 Jul | 36 / 64 / 0% | 48% vs 22% |
| Assam 11 Jul 2024 | 13 Jul | 3 / 6 / 91% | 20% vs 5% |
| Assam 18 Jul 2024 | 17 Jul | 32 / 68 / 0% | 26% vs 6% |

Confirmed flood agrees with Copernicus more often than unconfirmed flood in 7 of 8 passes
(one-sided sign test p = 0.035); the exception is a pass where the ALOS-2 frame covers only 9% of
our flood. The other 9 passes have no ALOS-2 image close enough and stay unchecked.

### People on flooded ground vs ASDMA per revenue circle (`relief/circles_*`, `circle_check.py`)
Revenue circles = census sub-districts, geoBoundaries IND ADM3 (ODbL; `results/flood/inputs/
subdistricts_study_areas.geojson`). Our map covers only part of each circle, so rates are compared:
our people on flooded ground / people in the mapped part, vs ASDMA "population affected" / circle
people (both HRSL). ASDMA reports: Silchar 28 Jun 2022, Assam 7 Jul 2024.

| circle | share of its people inside our map | ours | ASDMA |
|---|---|---|---|
| Silchar | 70% | 44% | 58% |
| Udarbond | 65% | 26% | 29% |
| Sonai | 32% | 53% | 32% |
| Katigora | 18% | 71% | 58% |
| Tezpur (2024) | 91% | 6% | 0% |
| Kaliabor (2024) | 64% | 4% | 18% |
| Na-Duar (2024) | 32% | 6% | 0% |

Silchar 2022: in the well-covered circles our rate is within 3-14 points of ASDMA's (Sonai, a third
covered, 21 points). Assam 2024 does not agree: we put ~6% of Tezpur and Na-Duar on flood where
ASDMA reports none (the north-bank over-calling seen elsewhere), and 4% of Kaliabor against ASDMA's
18%. Too few circles for a rank correlation (3 per event with >= 20% cover), so the relief ranking
stays a decision aid; this table is a consistency check of the people counts behind it. ASDMA's
"affected" also counts people in affected villages, not only those on flooded ground.

### Reported street depths vs ours (`road_depth/`, `road_depth_check.py`)
ASDMA's 30 June 2022 report lists 13 Silchar roads under water on 29 June with length and depth
(PWRD road division): e.g. Old Lakhipur Road 4.7 km at 2.0 m, Public School Road 0.8 km at 1.5 m.
Only 5 are named in OpenStreetMap (as of 28 June 2022): Public School, Jail, Shiv (Shib) Colony,
Sasan (Shamshan) and Radha Madhab roads.

| road | ASDMA depth | our map wet (share of length) | FABDEM ground (median) | level the reported depth implies |
|---|---|---|---|---|
| Public School Road | 1.5 m | 31% | 22.5 m | 24.0 m |
| Jail Road | 0.8 m | 0% | 23.9 m | 24.7 m |
| Shiv Colony Road | 0.5 m | 14% | 21.2 m | 21.7 m |
| Sasan Road | 1.0 m | 26% | 21.5 m | 22.5 m |
| Radha Madhab Road | 1.0 m | 32% | 22.7 m | 23.7 m |

Our map marks 23% of these roads' length wet, and where wet puts the water at the 10 cm floor:
FABDEM puts the town's street level at 21-24 m, above the river gauge (20.4 m) and above the flood
edge outside town (20.3 m), so the gauge level gives almost no depth on town streets. The reported
depths imply water levels of 21.7-24.7 m, which disagree with each other by 3 m, so FABDEM's height
in the dense town (buildings only partly removed) is the likely problem, not the gauge. Town street
depth is therefore the weakest part of the depth model and should be stated as such; none of these
reported depths reaches the 2.5 m blocking depth the routing uses.

### Third reference: Sentinel Asia EOS-RS ALOS-2 flood proxy map (`eosrs/`, `eosrs_check.py`)
EOS-RS Flood Proxy Map v0.4 (Earth Observatory of Singapore, Sentinel Asia activation of 21 June
2022): ALOS-2 L-band, 22 June vs 11 May 2022. Made by a different team from a different radar, so
it checks both our maps and Copernicus GFM. Scored on GFM's valid area of each pass.

| our pass | EOS-RS flood found by ours | found by GFM | IoU ours | IoU GFM |
|---|---|---|---|---|
| 16 Jun | 52% | 17% | 0.12 | 0.09 |
| 18 Jun | 85% | 16% | 0.12 | 0.07 |
| 28 Jun | 90% | 78% | 0.09 | 0.12 |
| 30 Jun | 91% | 70% | 0.10 | 0.12 |

The EOS-RS map is a change map against 11 May, when the May flood already covered Silchar, so it
shows only new water (31-33 km2 in the box) and both maps look imprecise against it (9-17%): that
part says little. What it does show: our maps contain 85-91% of the independently mapped new flood
from 18 June on, more than GFM on every pass, and our IoU with it is level with GFM's (0.09-0.12
vs 0.07-0.12). The Sentinel-1 proxy map of 21 June does not reach Silchar.

How to use it in the paper: report only the share of EOS-RS flood each map contains (a detection
rate against an independent L-band map), in the validation section, with its limits stated. Do not
quote the IoU or precision above as accuracy: they are low because EOS-RS leaves out water already
present on 11 May, and would contradict the Copernicus IoU (0.51-0.53 at the peak) for that reason
only. Each reference answers one question: Copernicus = extent and over-calling; L-band confidence
= which flood pixels to trust; EOS-RS = do we miss independently mapped new flood.

### Safest-route fallback (`safest_routes()`, `bootstrap/ci_fallback_*.json`, `next_pass/summary_with_fallback.txt`)
Where the risk-aware router calls a zone cut off, the fallback still sends the route least likely
to hit a blocked road (edge cost -log(1 - P(blocked)), from the planning samples) and states its
predicted chance of getting through. "+fb" always sends it; "+fb50" only when that chance is at
least 50%. Same runs as above, 95% zone-bootstrap intervals.

Silchar, same pass (22 zones; oracle: 69% of trips have some passable path):

| router | reached | stuck |
|---|---|---|
| shortest | 39% | 61% |
| depth only | 32% | 14% |
| expected depth | 52% | 21% |
| ours (risk-aware) | 36% | 0.8% |
| **ours + fallback when >= 50%** | **50%** | **8.9%** |
| ours + fallback always | 58% | 42% |

Ours+fb50 minus depth-only: reached +18 points [+5, +34], stuck -4.7 [-20, +10]. Minus expected
depth: reached -1.3 [-5, +2], stuck -12 [-26, -2]: the same reach as the best baseline with about
half the trips stuck. Assam: all depth-aware routers tie (93% reached, 1.4% stuck).

Next pass (plan on one pass, score on the next), Silchar 7 pairs:
ours+fb50 reached 59%, stuck 16.8%; minus depth-only reached +7.3 [+4.0, +10.9], stuck -4.7
[-8.2, -1.4]; minus expected depth reached -3.2 [-6.1, -0.6], stuck -5.9 [-8.8, -3.1].
Pooled over both events (15 pairs): ours+fb50 77% reached / 9.7% stuck vs depth-only 73% / 12.2%
and expected 79% / 12.8%.

The predicted chance is honest and on the cautious side (`bootstrap/fallback_calibration.txt`,
70 fallback routes): routes predicted 0-25% got through 25% of the time, 25-50% -> 58%,
50-75% -> 80%, 75-100% -> 99%; Spearman 0.74. So a responder can be told "about a 60% chance",
and the true rate is a little better.

### Stress test: routing on deliberately damaged flood maps (`stress/`, `corrupt_map.py`)
Silchar 28 June 2022. Seven damaged copies of the flood probability map (`results/flood/inputs/
stress_silchar2022/`, damage in ~1 km patches), routes planned on the damaged map, scored on 200
samples of the original. Full table and intervals: `stress/summary.txt`. Reached / stuck, %:

| damage | shortest | depth only | expected depth | ours | ours + fallback >= 50% |
|---|---|---|---|---|---|
| none | 39 / 61 | 32 / 14 | 52 / 21 | 36 / 0.8 | 50 / 8.9 |
| 25% of flood missed | 39 / 61 | 45 / 28 | 47 / 35 | 40 / 15 | 43 / 25 |
| 50% of flood missed | 39 / 61 | 40 / 38 | 42 / 40 | 42 / 31 | 44 / 42 |
| false flood = 25% of flood | 39 / 61 | 38 / 8 | 52 / 34 | 41 / 5 | 47 / 8 |
| false flood = 50% of flood | 39 / 61 | 30 / 20 | 53 / 33 | 29 / 3 | 43 / 7 |
| map shifted 100 m | 39 / 61 | 47 / 12 | 50 / 41 | 45 / 5 | 45 / 9 |
| uncertainty removed (p -> 0.02/0.98) | 39 / 61 | 32 / 14 | 45 / 28 | 39 / 7 | 41 / 14 |
| patchy noise +-0.3 on p | 39 / 61 | 45 / 14 | 51 / 35 | 43 / 20 | 44 / 24 |

Findings:
- Ours stays the least-stuck router under every damage except patchy noise, and is fewer stuck
  than expected depth in all eight runs (by 9-36 points; the 95% interval excludes zero in seven).
- Missed flood hurts every router; at 50% missed all depth-aware routers converge (31-42% stuck)
  and the advantage is gone (vs depth-only -6.4 [-17.5, +0.5]). The fallback's stated odds come
  from the map, so on a map that misses flood they are too optimistic (fb50: 25% stuck at 25% missed).
- False flood and a 100 m shift barely move ours (3-5% stuck).
- Removing the probabilities (same flood extent, hard 0/1) raises ours from 0.8% to 7% stuck and
  the fallback from 8.9% to 14%: the map's uncertainty itself carries information.
- Patchy probability noise is the one case where ours is worse than depth-only (20% vs 14% stuck,
  +6.6 [-3.2, +17.3]): it trusts probabilities, so badly calibrated probabilities hurt it.

### Trying to remove the over-marking (limitations 1-2): terrain and land cover (`landcover/`, `landcover_filter.py`)
1. Height above the nearest permanent water (FABDEM), flood removed above 2/3/5/8/10 m: no gain on
   any pass (`landcover/terrain_filter.txt`). GFM already excludes high ground; our extra flood is on
   the same low floodplain as GFM's flood. Rejected.
2. Where our extra flood (ours, not GFM) sits, ESA WorldCover 2021 (`landcover/landcover_passes.json`):
   cropland 33-74%, mapped open water 7-42%, trees 5-21%, grass 6-21%; where both agree, 82-100% is
   cropland. So the extra flood is mostly on the same farmland at other times (monsoon paddy holds
   standing water) plus rivers and wetlands GFM counts as reference water, not flood.
3. Relabelling our flood on WorldCover water as permanent water (still wet for routing): IoU +0.01 to
   +0.04 on every pass, area ratio down 10-40%, recall unchanged. Small, safe, adopted for reporting.
   Also dropping flood under trees: IoU +0.02 to +0.06 more, but it removes 28% of the Silchar flood,
   mostly villages under homestead trees, and halves our people-on-flood against ASDMA (Silchar
   circle 44% -> 17%, ASDMA 58%). Rejected.
4. Tezpur (no one affected per ASDMA): 5.7% -> 3.7% on flood even with trees dropped. Not fixed.

Conclusion for the paper: the off-peak over-marking is mostly standing water on farmland and
channels, which GFM's definition of "flood" excludes; terrain and land-cover rules cannot remove it
without removing real flooded villages. State it as a difference of definition plus the Tezpur case.

How to present limitations 1-2 so they read as explained, not hidden (for the write-up):
- Show it: a figure of our extra flood (ours, not GFM) broken down by WorldCover class per pass,
  from `landcover/landcover_passes.json`, so "mostly monsoon paddy and river channels that GFM
  classes as reference water" is evidence, not a claim. Peak overlap with GFM 0.54 after the
  water relabel.
- Tezpur as a stated case: about 4% of the circle's people on flood where ASDMA reports none; a
  known C-band weakness over village groves and homestead trees, small and local, reported openly.
- Independent accuracy: the ~500-point labelled sheet answers "is the map right?" without relying
  on Copernicus; it is the strongest defence for limitation 1.

### Probability calibration against Copernicus (limitation 6) (`calibration/`, `calibrate_prob.py`)
Our probabilities rank well but are over-confident: against GFM, a pixel at p = 0.99 is GFM flood
39% of the time (Silchar) and 28% (Assam). Reliability curves per event (pixels outside our permanent
water, inside GFM's valid area), and each pass recalibrated with the curve fitted on the **other** event
(leave-one-event-out, monotone piecewise-linear), so no pass is calibrated with its own reference.

| ECE against GFM | before | after (other event's curve) |
|---|---|---|
| Silchar 2022 | 0.309 | 0.052 |
| Assam 2024 | 0.102 | 0.017 |

Routing test: plan on pass t with the original or the calibrated probabilities, score on **GFM's flood
on pass t+1** (as a 0.98 / 0.02 probability map), 15 pairs, 39 zones, zone bootstrap
(`summary_orig.txt`, `summary_cal.txt`; same-pass run 28 Jun -> 28 Jun also in the folder).

| reached / stuck, % | Silchar, original p | Silchar, calibrated p | Assam, original | Assam, calibrated |
|---|---|---|---|---|
| shortest | 93.9 / 6.1 | 93.9 / 6.1 | 100 / 0 | 100 / 0 |
| depth only | 73.3 / 0.1 | 93.9 / 6.1 | 97.8 / 0 | 100 / 0 |
| expected depth | 84.5 / 0.6 | 99.3 / 0.7 | 98.5 / 0 | 100 / 0 |
| ours (tau 0.2) | 73.3 / 0.0 | **99.3 / 0.7** | 97.1 / 0 | 100 / 0 |

Silchar, calibrated, ours minus depth-only: reached +5.4 [+0.6, +10.9], stuck -5.4 [-10.9, -0.6].

Findings:
- GFM is a lenient truth for routing: it leaves out Silchar town and flood under trees, so even the
  shortest path is rarely stuck (6.1% Silchar, 0% Assam). Assam cannot separate the routers here.
- With the original probabilities, ours and depth-only refuse 20-27% of Silchar trips that GFM's next
  map lets through: over-confident probabilities make the routers over-cautious.
- With calibrated probabilities, no pixel reaches p = 0.5, so the depth-only router (which routes on the
  p > 0.5 map) sees no flood at all and becomes the shortest path (6.1% stuck). Ours keeps the
  information in the probabilities: it reaches as many zones as the shortest path (99.3%) and is stuck
  as rarely as the best router (0.7%). This is the clearest case yet for routing on probabilities
  rather than on a thresholded map.
- lambda now changes routes (both inputs): at lambda 10, 1-11 of the zones' routes change; at 100,
  5-16 (`routes_changed_vs_lam0` in each log). Whether those changes reduce stuck trips is the
  lambda re-test (plan L1).
- Caveat: the curves are fitted on GFM and scored on GFM (other event and next pass, but the same
  definition of flood). The hand-labelled points (plan L3) are the independent check.

### Flood the radar can miss under trees (limitation 5) (`widened/`, `widen_uncertainty.py`)
Dry-looking pixels (p < 0.5, not permanent water) get some chance of water: where an ALOS-2 L-band
pass near the date says water (brighter under trees, darker on open land), p >= 0.5; under tree cover
(WorldCover) with no L-band call, p >= 0.2. Maps for all 17 passes in `results/flood/inputs/widened/`.
The L-band rule touches 0.5-6.6% of pixels on the 8 passes with an ALOS-2 image; the tree floor
18-36% on passes without one.

Test: plan on pass t with the original or the widened map, score on pass t+1 with that pass's L-band
water added where it has an ALOS-2 image (`*_lbonly.tif`); 15 pairs, zone bootstrap
(`summary_orig.txt`, `summary_wid.txt`).

| pooled, reached / stuck % | original map | widened map |
|---|---|---|
| shortest | 73.3 / 26.7 | 73.3 / 26.7 |
| depth only | 72.7 / 12.1 | 72.9 / 12.3 |
| expected depth | 78.6 / 12.8 | 79.1 / 12.6 |
| ours, tau 0.2 | 75.0 / 9.5 | 74.9 / 10.0 |

Result: widening changes nothing measurable in routing, and adding L-band water to the scoring map
changes nothing either (the original-map numbers equal the plain next-pass test). The share of road
edges with uncertain water is unchanged (Silchar 0.81-0.82, Assam 0.42-0.43). Likely reason (not
checked pixel by pixel): tree-covered and L-band-only pixels sit on slightly higher ground than the
flood level, so the sampled depth there is near zero and never blocks a road.

For the paper: missed flood under canopy matters for the **people counts** (the tree-cover check
already reports "flood the radar cannot judge"), not for the **routes**, on these two events.
State it as tested. The 2026 event with NISAR L-band is the place to check it again.

### Does lambda matter? Re-test on original and calibrated maps (plan L1) (`lambda/`)
New option `--zone-lams` writes per-zone results for each lambda (tau 0.2). 15 next-pass pairs, plan on
pass t, score on pass t+1 (original map scored on the original next pass, calibrated on the calibrated
next pass), lambda 0, 1, 3, 10, 30, 100, zone bootstrap (`summary_orig.txt`, `summary_cal.txt`).

| pooled, reached / stuck % | original p | calibrated p |
|---|---|---|
| shortest | 73.3 / 26.7 | 95.1 / 4.9 |
| depth only | 72.7 / 12.2 | 95.1 / 4.9 |
| ours, lambda 0 | 74.8 / 9.6 | 97.1 / 2.9 |
| ours, lambda 1 | 74.9 / 9.5 | 97.1 / 2.9 |
| ours, lambda 10 | 74.8 / 9.7 | 97.0 / 3.0 |
| ours, lambda 100 | 74.7 / 9.8 | 97.1 / 2.9 |

Result: lambda changes some routes (5-16 per scene at lambda 10-100) but not the outcome, on either
map: stuck stays within 0.3 points from lambda 0 to 100. Ours at lambda 0 already beats depth-only
(original: stuck -2.5 [-4.8, -0.7]; calibrated: stuck -2.0 [-4.6, -0.1], reached +2.0 [+0.1, +4.6]),
so the gain comes from the sampled-depth block (tau), not from the lambda risk term.

For the paper: drop lambda as a contribution. Present the router as chance-constrained routing on
sampled flood depth (block a road when P(depth > 2.5 m) > tau), keep lambda = 0 (or mention that a
risk term on P(wet) adds nothing measurable, with this table as evidence).

### Is our extra flood just normal-monsoon water? (plan L3.1) (`seasonal/`)
`paper/flood/analysis/seasonal_water.py`: water frequency from every June-July Sentinel-1 RTC scene of
2017-2025 over each box, event year left out (Silchar 60 scenes, Assam 94; >= 58 looks per pixel),
water = VH < T dB, "seasonal" = wet in >= f of looks. Our flood on seasonal water is relabelled
seasonal, on top of the WorldCover-water relabel, and every Phase 1e pass is re-scored against GFM.
Fixed setting T = -23 dB, f = 0.5; sensitivity T -21/-25, f 0.3/0.7 (`seasonal_*.json`).

- Fixed setting: only 3-5% of our ours-only flood (Silchar) and 3-22% (Assam) sits on seasonal water.
  IoU moves by at most +0.003 beyond the WorldCover relabel (Silchar 0.528 -> 0.547 on 28 Jun, of which
  +0.016 is WorldCover); recall drops 1-2 points.
- Looser settings (T -21 or f 0.3) catch 15-57% of the extra flood but also remove GFM-confirmed flood
  (recall Silchar 0.82 -> 0.57 on 4 Jun), so IoU falls on most passes.

Result: negative. Our over-marking is not water that is wet every monsoon; it is wet in that year
only (waterlogged paddy and short-lived inundation that GFM's stricter rules leave out). The extra area
stays a definitional difference with GFM, to be judged by the labelled points (week 3), not removed by a
mask. Not adopted; the WorldCover-water relabel stays the only post-processing.

### Town terrain: does FABDEM keep Silchar's buildings? (plan L4) (`town_terrain/`)
`paper/flood/analysis/town_terrain.py`, Google Open Buildings 2.5D Temporal 2022 (4 m presence and
height, Phase 1g notebook). Per FABDEM cell: built fraction; open-ground reference = 25th percentile
of FABDEM over open cells (built < 15%) within 400 m (fixed beforehand; 10/50th and 250/800 m as
sensitivity). Built cells get ground = min(FABDEM, reference). Nothing is fitted to the reported depths.

- Built cells sit above nearby open ground, and more so where buildings are taller: Spearman of the
  excess with built fraction and with building height +0.29 to +0.41 in every setting; median excess
  of built cells over open cells ~0.3-0.6 m (median reference, 250-400 m) to ~1 m (25th percentile).
  So FABDEM keeps part of the town's buildings, as suspected.
- Correcting it lowers the five ASDMA roads' ground by 0.1-1.1 m (Public School 22.5 -> 21.6 m,
  Radha Madhab 22.7 -> 21.5 m). The levels the reported depths imply move from 21.7-24.5 m (median
  23.65, spread 2.8 m) to 21.6-23.5 m (median 22.5, spread 1.9 m).
- It does not close the gap: the implied levels stay ~2 m above the gauge (20.39 m) and the flood
  edge outside town (20.3 m), so at the gauge level these streets still get no depth (mean error vs
  reported depths unchanged at 0.96 m). Only the widest, lowest reference (10th percentile, 800 m)
  gets to 21.1 m (spread 1.0 m, error 0.63 m), but that mostly pulls in floodplain beyond the town.

Result: buildings explain about 1 m of the ~3 m. The rest is not a datum problem (the flood edge in
FABDEM matches the gauge) and is either FABDEM error at 30 m in a dense town or local water levels
above the river during the breach. Town street depth remains the weakest part of the depth model;
the corrected ground (`silchar_town_ground_p25_r400.tif`) is an improvement to offer, not a fix.
An independent ground check (ICESat-2 lidar over the town) would tell the two apart.

### Town ground from ICESat-2 lidar (`town_terrain/icesat2/`, `icesat_ground.py`)
SlideRule ATL08 ground segments (40 m, every 20 m; high-confidence land photons; Oct 2018 - Nov 2026) over
92.70-92.90 E, 24.72-24.90 N: 75,787 fetched, 66,751 pass quality, 28,518 dry season (Nov-Apr),
**10,069 inside the town window on 64 ground tracks**. Datum offset (lidar - FABDEM over open ground,
built fraction < 5%) = -52.0 m, i.e. the geoid height; cancelled per point. 95% intervals resample tracks.

| built fraction | points | lidar - FABDEM (m) | 95% interval |
|---|---|---|---|
| 5-15% | 680 | -0.18 | [-0.36, -0.01] |
| 15-30% | 540 | -0.12 | [-0.37, +0.05] |
| 30-50% | 244 | -0.33 | [-0.67, +0.05] |
| > 50% | 78 | -0.64 | [-1.29, +0.21] |

Correcting the built cells by these amounts: implied levels on the 5 ASDMA roads median 23.65 -> 23.34 m,
spread 2.8 -> 2.9 m, depth MAE at the gauge level unchanged (0.96 m).

Reading: FABDEM does sit a little above the true ground in built-up Silchar, rising with building density,
but by 0.1-0.6 m, not the 2-3 m needed to bring the streets below the river gauge. The building-height
reference above (excess ~1-1.4 m) overstates it, because the open-ground reference also picks up real
low ground. **So leftover buildings in the terrain explain only a small part of the 3 m gap.** The rest
must come from the water level or the reports: in June 2022 Silchar flooded through the Bethukandi
embankment breach, so water in the town bowl need not match the river gauge, and reported street depths
are point reports, likely at the lowest spots. Paper: report town street depth as unvalidated, with this
lidar check as the evidence that the terrain is not the main cause. Limits: few lidar points in the
densest cells (78), and lidar ground under dense buildings is itself sparse.

## Radar coherence as a town flood signal: not adopted (`town_coherence.json`, `town_coherence.py`, `town_coherence_jobs.py`, 23 Dec)
HyP3 burst coherence (20 m, 12-day pairs, 5x5 mean). Silchar before 4-16 Jun, during 16-28 Jun 2022; Tezpur 12-24 Jun and
24 Jun - 6 Jul 2024 as the town with nobody affected. Rules written before the data arrived. Median coherence on built-up land fell
from 0.65 to 0.47 in Silchar and stayed at 0.88 in Tezpur, so the signal is real. Length share of the seven ASDMA roads flagged:

| Tezpur false alarms | brightness rise (present layer) | coherence drop | either |
|---|---|---|---|
| 1.7% (the fixed test) | **63%** (3 dB) | 45% | |
| 1.0% | 56% | 40% | 59% |
| 1.7%, thresholds re-set | 62% | 46% | 66% |
| 3.4% | 71% | 60% | 75% |
| 5.0% | 75% | 66% | 80% |

The last four rows were added after the fixed test. "Either" gains 3-6 points at equal false alarms, but every interval over the seven roads
includes zero (1.7%: -10 to +11), so the simpler 3 dB layer stays. One town, one flood, seven roads.
A first scoring run used every named road in the OSM file by mistake; it was corrected to the seven listed roads.

**Correction, same evening: coherence is the better signal, and the test above chose the wrong one.** The table compares detection at equal Tezpur false alarms, but
Tezpur was not a wet town. The control that matters is Silchar itself before the town flooded (`town_layer_dates.json`, `town_layer_reference.json`,
`town_coherence_control.json`):

| Share of the seven ASDMA roads flagged | before the town flooded | during |
|---|---|---|
| Brightness rise vs 12 Mar dry scene | 62% (16 Jun) | 63% (28 Jun) |
| Brightness rise vs 24 Mar dry scene | 21% (16 Jun) | 35% (28 Jun) |
| Brightness rise vs median dry scene | 48% (16 Jun) | 53% (28 Jun) |
| **Coherence drop** (cut-off 0.29 from Tezpur) | **6%** (dry pair vs 4-16 Jun) | **45%** (vs 16-28 Jun) |

Built-up land in the town core flagged by coherence: 4% before, 23% during; Tezpur 1.7% both times. Coherence still misses three of the seven roads
(Public School Road, Church Road, Ambika Patty). This control was added after seeing the first test. A repeat from the other orbit, with its rule written beforehand, is
ordered (town_coherence_jobs.py, REPEAT).

**Repeat from the other orbit (path 77): FAILED its fixed rule, so there is no confirmed town flood layer** (`town_coherence_repeat.json`, rule in town_coherence_jobs.py).

| Coherence drop, same cut-off | ASDMA road share | built-up town core |
|---|---|---|
| control: dry (14-26 Mar) to before (6-18 Jun); had to be <= 15% | **60%** | 36% |
| flood: before (6-18 Jun) to during (18-30 Jun); had to be >= 30% | **19%** | 4% |
| after: before to after (30 Jun - 12 Jul) | 1% | 0.5% |

On this orbit most of the drop happens before the town flooded, so the 6% / 45% result on path 41 does not repeat and must not be quoted alone. A possible
partial excuse, not tested: the last "before" scene is 05:17 local time on 19 June, after very heavy rain and hours before the breach water came, so
streets may already have been waterlogged. It was not in the rule and does not change the verdict. Neither brightness nor coherence is used for towns.

**The repeat above was not a fair test.** ASDMA's reports of 28-30 June say water stood in Silchar "from 18.06.2022"; the last "before" scene is 05:17 local on 19 June. The rule
still counts as failed, but it cannot show that coherence fires without flooding. A clean control (25 May - 6 June) is ordered; rule in town_coherence_jobs.py, SECOND REPEAT.
Until it is scored, quote no coherence number.

**Clean second repeat (23 Dec, `town_coherence_repeat2.json`): passed**, 3.8% before / 55.0% during at the unchanged cut-off. It is a second attempt after a failed one, so weaker evidence, and heavy rain on
18 June is a possible other cause.

**Same places as the optical image? Not well (`town_agreement.json`, `town_agreement.py`).** Town core, clear built-up pixels, against the 27 June 2022 Sentinel-2 image: path 41 AUC 0.68 (69% wet where radar
flags, 42% elsewhere; correlation over 250 m blocks 0.45); path 77 AUC 0.45 (block correlation -0.16). The path 77 pair ends on 19 June, eight days before the image, so the two may show different phases.
Coherence is therefore still not adopted as a street layer.

## Free optical image of flooded Silchar, 27 June 2022 (`town_optical.py`, `town_optical_control.py`)
Sentinel-2, 10 m, town almost cloud-free. Share of the ASDMA-listed road length marked wet, against 26 clear days in other monsoon seasons (rule fixed first: median control day at most 15% and 27 June above every
control day): **MNDWI passes** (74%, against median 7%, maximum 42%); **NDWI fails** (77%, against median 23%). It shows where water stood, not how deep.

## Reported closures in Silchar, 28 June 2022 (`town_reported_closures.json`, `town_reported_closures.py`)
234 town points to the nearest of 13 hospitals. The router plans on our map only; the seven ASDMA-listed roads (5.6 km) are then checked.

| router | routes found, 60 cm | of these, use a listed flooded road | 30 cm: found / use |
|---|---|---|---|
| shortest | 234 | 26 (11%) | 234 / 26 (11%) |
| depth only | 144 | 25 (17%) | 125 / 22 (18%) |
| expected depth | 145 | 26 (18%) | 124 / 23 (19%) |
| safety margin | 100 | 23 (23%) | 72 / 17 (24%) |
| ours | 123 | 23 (19%) | 79 / 21 (27%) |

**No flood-aware router avoids the listed roads: our map does not see that water.** The counts are nearly equal; shares differ because the number of routes found differs.
Told about the closures, 19 of the 23 (ours, 60 cm) still get a route, for a median 0.12 km more, at most 0.75 km. A wider list with likely spelling
variants (9.0 km) gives the same counts and 14 of 23 still routed. Limits: one town, one day, incomplete list, the depth of water on these roads is not used, and a
route that avoids a road it was told about is not evidence of skill.

## Sharp images of the flooded town
- **Sentinel-2, 27 June 2022, 04:15 UTC, 10 m, free:** town almost cloud-free, brown water visible between houses in the south-west. 22 June, 2 and 7 July: clouded.
- **FORMOSAT-5, 27 June 2022, 04:30 UTC, 2 m pan-sharpened** (Sentinel Asia, article20220615IN): preview is centred on Silchar and the town is mostly clear. Only the
  preview is public; full data must be requested from the Taiwan Space Agency (TASA).
- THEOS-1 25 and 26 June: heavy cloud, not identified as Silchar.
- **Drone survey of the 2022 Silchar flood by NESAC, ASDMA and DDMA Cachar** ("Flood Management 2022", cachar.assam.gov.in, page 5; page 31 says for a flood map of the
  town). No public copy found.
