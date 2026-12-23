# Extra hand labels on roads Copernicus skipped: rules (24 Dec 2026, before any point was drawn)
Why: Copernicus judges only about 24% of the length of our routes, and the 600 points of `../labels/` lie only where it judged. These points ask what was really there on the roads it skipped.
Status: prepared in case they are wanted. Varun decides whether anyone labels them. The 600-point sheets are not changed.

## Drawing (`tools/labelling/make_road_points.py`, seed 1)
- Same seven passes and the same Sentinel-2 rules as the 600 points: scene under 40% cloud within 2 days, the point's own pixel clear, at least 70% of the 640 m around it clear, points of one pass at least 300 m apart.
- Frame: OpenStreetMap roads of our routing areas, sampled evenly by length, on pixels where Copernicus gave no judgement and our map says flood or dry. Permanent water and places our map has no data are left out.
- Per pass 12 points where we say flood and 9 where we say dry: 7 x 21 = 147. If a class has too few usable places, the number falls short and is reported; nothing is moved to another class.
- `road_km` = length of road in that class and pass, clouds ignored; it is the weight. `nearest` = what the nearest judged Copernicus pixel shows. The key is not shown to labellers.

**Changed 24 Dec 01:45, after the first draw had shown only the road lengths; no picture had been made and nothing labelled.** On Barak 12 Jun 2025 Copernicus shipped no exclusion mask, so almost no road counts as skipped (2 km).
Passes with under 5 km of skipped road are left out, and their 21 points go to the other big flood, Cachar 12 Jul 2022 (24 flood, 18 dry). So the big-flood result here rests on one flood. The total stays 147.
The dry-season picture may come from a neighbouring Sentinel-2 tile when the point's own tile has none.

## Labelling
As for the 600: three people, two blind answers per point (98 each), the third person settles. Truth as in `../labels/SCORING_RULES.md`: "flood" and "wet_veg" = flooded; "dry" and "always" = not flooded.

## Scoring (`tools/labelling/score_road_points.py`)
Weighted by road length. Big floods = Cachar 12 Jul 2022 (Barak 12 Jun 2025 has no skipped roads to draw from, see above); small = the other five; and all. 95% intervals from 4,000 draws (Dirichlet, total prior weight 1 per class and pass).
1. **Is our map right there?** Flooded share of the roads we call flooded, and of the roads we call dry. "Our flood on skipped roads is mostly real" may be written for a group only if the first interval is above 50%.
2. **Which way of filling the gap is closest to the ground?** Share of road length wrong when skipped roads are counted as dry, as the nearest judged pixel, or as our own map. One is called closer than another only if
   the interval of the difference is clear of 0 and the sign holds with every "cannot tell" set to flooded and to not flooded.
3. **What it changes.** If "our own map" is closer than both others in a group, the routing table that fills with our map may be shown as supported for that group. Otherwise the rule stays: a result counts only if it holds as dry and as nearest.
4. If more than a third of the points in a group end as "cannot tell", we say these roads cannot be judged from 10 m pictures and draw no conclusion there.

## Limits known now
A road is often narrower than a 10 m pixel and may stand on a bank above the water, so a point can be flooded beside a dry road. Water under trees or between houses is hard to see, and that is where Copernicus skips most.
Only cloud-free places; the picture is up to 2 days from the radar pass; the points say wet or not, never how deep.

## Files and steps
Pages: `labelling/flood_labelling_roads_person{21,22,23}.html` (person 1, 2, 3; 98 points each; not in git). **Labellers must not open `points_key.csv`.** Returned `flood_labels_person2x.csv` go in this folder, then
`score_road_points.py settle`, `make_page.py --dir datasets_used/03_flood_maps/labelling_roads --out-dir labelling --roads --settle results/flood/labels_roads/settle.json`, and `score_road_points.py score`.
Tested on made-up answers only. Size warning: 24 and 18 points in the big flood give wide intervals (about +/- 20 points on a share), so "not decided" is a likely outcome there.
