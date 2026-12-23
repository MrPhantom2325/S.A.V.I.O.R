# Second town: Sivasagar, July 2026. Rules fixed before results

Written 23 Dec 2026. At this point no flood map, radar value or route had been read for the town. Two free images
(6 and 21 July) had been checked for cloud, and the 21 July picture had been looked at.

## Why Sivasagar
- It is in the middle of the project's existing "Upper Assam 2026" area, so flood maps for every pass, roads and FABDEM already exist.
- Radar was taken during the town flood: 22 July (path 70), 27 July (path 143), 29 July (path 4).
- Press reports date the town's street flooding to about 21-23 July. The district gives 18-26 July for the wider flood.

## Known gaps
- Official road list: NOT yet in hand. Press names BG Road, Station Chariali, Dolmukh Chariali and Jenganikatia Chariali; one article credits ASDMA.
  Press names alone will not be called an official list.
- Clear image: 21 July (10:00 local) shows floodwater around the town, but looks to be before most streets went under.
  22 July onwards is cloudy. So the Silchar image test cannot be repeated here as a "during flood" test.

## Test 1: road closures (main)
- Closures: only roads or junctions named in ASDMA, district or municipal documents dated 21-29 July 2026, matched to one OSM road.
  Names that cannot be matched are reported, not guessed. The list is frozen before any route is run.
- Planning map: 27 July 2026. Depth limits 30 and 60 cm. Router settings unchanged from Silchar (margin 0.4, tau 0.1, 50 draws, seed 0).
- Report: share of routes using a listed road; share still routed once told; extra distance (median, maximum).
- No pass mark: this is descriptive, as in Silchar. Fewer than 3 matched roads means the test is not run.

## Test 2: radar coherence town layer
- Silchar cut-off and road rule unchanged.
- Path 70: control 28 June to 10 July, flood 10 to 22 July. Path 143: control 3 to 15 July, flood 15 to 27 July.
- Pass, on each path: at least 30% of listed road length marked in the flood pair and at most 15% in the control pair.
  Both paths must pass to say the Silchar signal holds elsewhere. One pass out of two is reported as mixed.
- Before scoring, ASDMA reports must show no waterlogging in the town up to 15 July. If they do, the pair is replaced
  by an earlier dry pair chosen from dates only, and the change is recorded.

## Fallback
Dibrugarh, 1 July 2024: ASDMA's urban flood report lists 31 localities and all 22 wards; radar on 1 and 6 July; no clear image;
outside the area already mapped, so new flood maps would be needed.

## Addendum 1, 23 Dec 2026, before any route was run
- Official list found: ASDMA daily flood reports, sdrf.assam.gov.in/dfr (type "flood"), road tables of 25 July 2026 (52 roads in Sivsagar circle)
  and 26 July 2026 (24), "road overtopped by flood water", with coordinates. The reports of 15 to 20 July list no road in Sivsagar circle.
- Town box: 94.605-94.660 E, 26.965-27.003 N. All 23 entries with coordinates inside it are used. AT Road (24 July, wards 10 and 12) and
  Lachit Nagar Road (latitude missing) have no usable coordinates and are left out, so the closures are incomplete.
- Matching: each point goes to the nearest OSM road way, at most 40 m away; farther ones are reported as unmatched.
  Main closure: the part of that way within 100 m of the point; the whole way when the OSM name is the listed name
  (Punjan, East Jamuna, Temple, Boarding, Dhai Ali = "Dhali Ali Road"). Wider closure: the whole matched way for every entry.
- Hospitals: OSM amenity=hospital in the scene, as in Silchar (7). Starts: 0.0049 x 0.0045 degree grid over the box, as in Silchar.
- The planning map (27 July) is one to two days after the reports. The 27 July report lists no new road in the circle, so some streets may have drained.

## Addendum 2, 23 Dec 2026, radar jobs ordered, no coherence value read
- The control test needs an earlier pair to compare with, which was missing above. Baseline pairs, chosen from dates only:
  path 70: 16 to 28 June; path 143: 14 to 26 June.
- Control = baseline minus control pair (at most 15% of road length). Flood = control pair minus flood pair (at least 30%).
- Roads scored: the main closure stretches of Test 1 (22 roads). Code: town_coherence_sivasagar.py, written before the data arrived.
- Noted before any result: the path 143 baseline pair is Sentinel-1A, the other five pairs are Sentinel-1D, so the path 143 control is the weaker one.
  Path 70 shares the 28 June image between baseline and control. The pass rule does not change.
- Also before any result: coherence was not adopted for Silchar, because it does not match the 27 June 2022 image by place. So here it is reported
  as a test only. Even if both paths pass, it is not a validated town flood layer, and it is not used in routing.
