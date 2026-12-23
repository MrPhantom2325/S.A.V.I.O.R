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
- **Pass rule (draft, to be fixed before training):** on the new floods, same router, 60 cm: stuck falls by at least 2 points against today's map AND against the tuned margin, reached
  falls by at most 1 point, 95% interval of the stuck change below 0, better in every new flood but one; at 30 cm stuck must not rise. On Copernicus maps the change must not be a significant loss.
- **Order:** labels first (is our map or Copernicus right?), then new floods, then a small model (minutes on the Mac), then one single test.
