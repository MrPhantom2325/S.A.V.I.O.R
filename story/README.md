# S.A.V.I.O.R story page

A scrollytelling page that presents S.A.V.I.O.R through two disasters: the Assam floods
(July 2024) and the Wayanad landslide (30 July 2024). Each step on the left changes the
map or figure on the right. The page is plain HTML/CSS/JS with Leaflet vendored, has no
build step, and runs fully offline.

## Run the page

```bash
cd story
python3 -m http.server 8000
# open http://localhost:8000
```

Do not open `index.html` as a `file://` URL: the browser blocks the map data files that way.

### Presenter keys

| key | action |
|---|---|
| `→` / `PgDn` | next step (works with presentation clickers) |
| `←` / `PgUp` | previous step |
| `Home` / `End` | first / last step |
| `P` | show or hide the step counter (bottom right) |
| `F` | fullscreen |
| `B` | basemap tiles on/off (only when online) |

The chapter links in the top bar jump to a chapter. The bar's coloured line shows progress.
The walk-through has 26 steps; at about 30 s each it fits the 12–15 minute slot.

### Offline / projector

- Everything the page needs is in `story/`: Leaflet (`vendor/leaflet`), the data, and the
  imagery. No CDN is used.
- **Basemap tiles are optional.** At start the page tries one OpenStreetMap tile. If it
  loads, a dimmed basemap is shown; if not, there is no basemap and no broken tiles. The
  scene imagery and a Natural Earth coastline backdrop (`data/context/coast.geojson`)
  take its place.
- `prefers-reduced-motion` is respected: no fly-to, route drawing, swipe sweep or pulsing.

## Rebuild the data

All map layers, images and numbers come from one script. It imports the pipeline modules
in `Clustering/`, `flood-management/` and `landslide-management-landsat-col-2/`
read-only and writes `story/data/`:

```bash
# from the repo root
Clustering/.venv/bin/python story/build_story_data.py            # ~40 s; downloads on the first run
Clustering/.venv/bin/python story/build_story_data.py --offline  # reuse story/.cache, no network
Clustering/.venv/bin/python story/build_story_data.py --skip-unitbug
```

The script prints every file it wrote, the metrics still marked TODO, and the headline
results so they can be compared with the paper.

| output | what it is |
|---|---|
| `data/metrics.json` (+ `metrics.js`) | every number on the page, each with `source` (path, line, command or URL) and `status` |
| `data/assam/*` | Sen1Floods11-mosaic zones, routes (S.A.V.I.O.R and shortest path), danger stretches, safe points, roads, flood extent, depth grid; Sentinel-1 RTC display imagery for 19 May / 6 Jul 2024; the static July 2024 result panels |
| `data/unitbug/*` | one Sen1Floods11 India test chip predicted with the old and the fixed normalisation, plus all 14 chips' IoU in `chips.json` |
| `data/wayanad/*` | strict/relaxed slides, zones, both route sets, blocked roads, runout trace and excluded junctions, safe point with and without the runout guard, Landsat before/after and NDVI loss |
| `data/landslide_28_scenes.json` | debris-aware vs debris-blind routing over all 28 landslide scenes |
| `audit/sources/` | the CSV/JSON/TeX files `metrics.json` cites, copied out of the untracked report and journal zips |

Network sources used on the first run (cached in `story/.cache/`, which is git-ignored):
- Microsoft Planetary Computer STAC: `sentinel-1-rtc` and `landsat-c2-l2` (anonymous)
- the public Sen1Floods11 bucket
- Natural Earth on GitHub

The imagery is labelled **display imagery** on the page. It is not the model's input: the
flood model ran on calibrated GRD sigma0, and the landslide model ran on Earth Engine
composites.

### The numbers rule

Every number on the page is a `data-m="<id>"` element filled from `metrics.json`. Hover a
number to see its source. A missing or unverified value renders as an amber **TODO**
badge. To fill one, replace its `todo(...)` call in `build_story_data.py` with a
`metric(...)` call that carries a source, then rebuild.

TODO badges at the time of writing: none. The last four were resolved with cited sources
(guide name; Assam people affected via the PTI report of the ASDMA bulletin; Sen1Floods11 and
Landslide4Sense licences): see each metric's `source` and `note`.

### Data added for the Next.js story (`web/`)

| output | what it is |
|---|---|
| `data/assam/profiles.json` | depth (cm) along every shortest-path and S.A.V.I.O.R route, from `routing._node_depth` |
| `data/assam/whatif.json` | exploratory re-runs with `BLOCK_DEPTH_CM` = 150/200/250/300 cm; the build asserts the 250 cm run equals the published routes |
| `data/vehicles.json` | per-vertex timestamps at a nominal 30 km/h (illustration) and the "stop" point of each hazard-blind route |
| `data/assam/chips.geojson`, `sar_2016*.png` | footprints of the 68 Sen1Floods11 India chips and a VV backdrop built from their own S1 bands (2016) |
| `data/wayanad/profiles.json` | distance to the nearest relaxed debris along both Wayanad route sets |
| `data/wayanad/terrain/` | terrarium raster-dem tiles (z8-12) from the cached AWS Terrain Tiles, for MapLibre 3D terrain |
| `data/wayanad/ndvi_false_pos.geojson` | NDVI-loss patches touching no relaxed slide and no runout path |
| `audit/sources/branch_landslide-management/` | files read with `git show origin/landslide-management:<path>` (branch not merged) |

## Live demo ("Try it live")

```bash
# from the repo root
Clustering/.venv/bin/python story/live_server.py
# API: http://127.0.0.1:5001/api/flood   story: http://127.0.0.1:5001/story/
```

`live_server.py` imports `Clustering/app.py` unchanged. It adds a CORS header, so the page
on port 8000 may call the API, and it also serves the story at `/story/`. On the "Try it
live" step the page looks for the API on `127.0.0.1:5001`:
- **If it answers**, pick a scene and click a zone to get its route, computed live.
- **If it doesn't**, the page shows the start command and a recorded run
  (`data/live_fallback.jpg`).

## Verify (Playwright)

```bash
mkdir -p /tmp/pw && (cd /tmp/pw && npm i playwright@1.49.1 && npx playwright install chromium)
(cd story && python3 -m http.server 8765) &
Clustering/.venv/bin/python story/live_server.py &       # optional, for the live step
NODE_PATH=/tmp/pw/node_modules node story/tools/verify_story.cjs
```

The script steps through every beat at 1920×1080 and writes `screenshots/NN_<step>.jpg`
and `screenshots/report.json`. The report covers:
- console errors and failed requests;
- every rendered number checked against `metrics.json`;
- the TODO badges;
- a second walk with all non-localhost requests blocked (offline), and a third with
  reduced motion.

## Files

```
story/
  index.html  css/story.css  js/story.js  vendor/leaflet/   the page
  build_story_data.py                                      data export (Phase 1)
  live_server.py                                           live demo wrapper around app.py
  tools/verify_story.cjs                                   Playwright check (Phase 3)
  data/                                                    generated assets + metrics.json
  audit/                                                   AUDIT sources, reproduction scripts and logs
  AUDIT.md                                                 Phase 0 audit
  screenshots/                                             verification screenshots + report
```
