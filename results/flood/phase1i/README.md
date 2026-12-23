# Phase 1i: second attempt at prediction (asked for by Varun, 23 Dec 2026)
The first attempt failed its fixed rules and is reported as it is (`../phase1h/README.md`). This folder starts with a diagnosis, before any training.

## 1. How much could any forecast help? (`forecast_ceiling.py`, 41 pairs, our router tau 0.1, score = reached minus stuck, change vs today's map)
| planning map | 30 cm | 60 cm |
|---|---|---|
| first forecast model | -0.7 [-1.8, 0.4] | -0.5 [-2.8, 1.5] |
| perfect on roads open today ("build-up" only) | +2.4 [0.7, 4.9] | +4.6 [1.9, 8.4] |
| perfect on roads already risky today | +1.4 [-0.6, 3.0] | +2.1 [-0.3, 4.4] |
| perfect everywhere | +5.1 [3.4, 7.3] | +9.0 [5.8, 12.8] |

Stuck trips, build-up perfect: 6.1% -> 2.4% (30 cm), 7.2% -> 1.6% (60 cm); reached falls about 1 point. Of our stuck routes, 37 of 56 (30 cm) and 58 of 76
(60 cm) cross a road that was open today and is cut at the next pass. So build-up is the main cause of stuck trips, and it is what the first model missed:
it warned of 54-60% of those roads but also raised false warnings on 7-13% of roads that stay open, which are far more numerous.
Intervals resample pairs within floods (rough). Scored on samples of the next map not used for planning. The first forecast's numbers differ slightly from phase1h because tau is fixed here.
**Gate (2 points): passed, but with little room at 30 cm:** a real model would need over 80% of the perfect gain there; at 60 cm about 43%.

## 2. Is the build-up real? (`forecast_surprises.txt`, 60 cm)
4.7% of open road length is cut by the next pass; 7.3% when the mapped flood grew, 2.2% when it shrank. 22% of it was already cut one pass earlier (partly our map flickering).
It is mostly real change: Copernicus's next map has water on 1.7% of the roads we say are newly cut, against 0.02% of roads that stay
open, about 80 times as often. But Copernicus has water on only 2.7% even of roads we call cut at both passes, so it sees very little of the road flooding we map.
Which map is right decides how far our maps can be the truth here; that is what the hand labels are for.

## 3. Design (nothing trained yet)
- **Question:** for each road open today, the chance it is cut by the next pass. Not depth in cm: FABDEM errors (over 1 m in places) are larger than a 30 cm limit.
- **Inputs, all known on the day:** today's and the previous map, height above nearest water, distance to it, low spots, upslope area, embankments (OSM), past rain and soil wetness, and
  the rain FORECAST as issued. Checked: NOAA GEFS files for 18 June 2022 exist on AWS with 48 h ensemble-mean rain and soil wetness (also 2019, 2020 folders). River flow: GloFAS
  forecast from July 2023, reforecast before (label as hindcast). Rain that fell after the pass is never used.
- **New floods:** the five floods are now all used. Sentinel-1 has 16-31 monsoon pass days a year over each of our three areas for 2017-2026, so unseen years can be mapped with our model
  (GPU, Kaggle). At least three new floods are kept aside, untouched, as the only test.
- **Baselines:** today's map, corrected map, tuned safety margin, and "close low roads near water".
- **Pass rule for the real test: the original bar, unchanged.** Same router, forecast beats today's map by at least 2 points at BOTH 30 and 60 cm, 95% interval above 0, better in all new floods
  but one at most; and the full method beats expected depth and the tuned safety margin on today's corrected map by the same rule. A softer draft (stuck only, 60 cm only) was written here at 22:15 after the
  ceilings were seen and is withdrawn. Stuck and reached are always shown separately.
- **Order:** pilot (section 4), then labels and new floods only if it is a go, then one single test.

## 4. Pilot on the five old floods: go / no-go only, never evidence for the paper (rule written 23 Dec 22:25, before the pilot was built)
A road-level model trained on four floods plans routes for the fifth. **GO only if, against today's map with the same tuning, our router gains at least half of the build-up ceiling at both
limits (+1.2 points at 30 cm and +2.3 at 60 cm) and gains in at least 3 of 5 floods at each limit.** Otherwise NO-GO: no Kaggle runs, no new floods, and Varun is told. One model with
fixed settings, one run of the rule; the model without rain forecast and low spots is shown only to describe what they add. It is an easy test: the Barak floods share roads, so a pass is no proof.

**Run 1 (22:41): NO-GO, but on a broken input.** Our router: -3.7 points at 30 cm, -1.1 at 60 cm (`pilot_run1_bug.txt`). Checking why the "close low roads near water" baseline shut almost every road
showed a bug in `next_pass_model.py`: distance to water was measured from wet ground to the nearest dry cell, so "distance to water" and "height above water" were 0 on 51-98% of roads. The same
two columns went into the first forecast (phase 1h), so its failed result also used them. **Run 2 fixes only this; the model, its settings and the go/no-go rule stay the same, and run 2 is final whatever it
says (committed 6d7e960, before run 2).** Phase 1h is rerun with the fix afterwards and both versions are reported.

**Run 2 (22:55), final: NO-GO** (`pilot.json`, `pilot_run2.txt`). Change in reached minus stuck against today's map, same router and tuning, 41 pairs:

| | 30 cm | needed | 60 cm | needed |
|---|---|---|---|---|
| full model | -4.4 [-6.3, -2.6], better in 2 of 5 floods | +1.2, 3 of 5 | -0.1 [-1.7, +1.7], 3 of 5 | +2.3, 3 of 5 |
| without forecast rain, hollows, height above permanent water (description only) | -2.3 [-4.3, -0.2] | | +1.7 [+0.2, +3.2] | |
| "close low roads near water" | -1.8 [-3.4, -0.5] | | -6.3 [-8.9, -3.7] | |

The forecast of roads is better than today's map as a forecast (squared error 0.050 against 0.066 at 30 cm, 0.034 against 0.047 at 60 cm), and it warned of 74-80% of the road length cut later.
But it also warned about 25-45% of the roads that stayed open (at a 10% chance), and closing those costs more trips than it saves. The issued rain forecast did not help: with five floods there are only 41 different
rain values to learn from. So no new floods are mapped and no Kaggle runs are asked for. The simpler model's +1.7 at 60 cm is below the bar and was never the test.
