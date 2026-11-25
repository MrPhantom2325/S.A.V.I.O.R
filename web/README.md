# S.A.V.I.O.R story (Next.js)

A scrollytelling presentation of S.A.V.I.O.R: the Assam floods and the Wayanad landslide, from
satellite map to priority zones to hazard-aware routes. It is a static Next.js export
(App Router, TypeScript, Tailwind, Radix/shadcn-style components, Framer Motion, MapLibre via
react-map-gl, visx charts). It runs **fully offline** on a laptop: basemap tiles, glyphs, sprites,
fonts, terrain and data are all served from `out/`.

The older single-page version in `../story/` stays in place; both read the same audited data.

## Quick start (presentation laptop)

```bash
# from the repo root, once: build the data (needs network on the very first run, then cached)
Clustering/.venv/bin/python story/build_story_data.py          # or --offline to reuse story/.cache

cd web
npm install
npm run basemap      # once, while online: Protomaps extracts + glyphs + sprites (~33 MB, git-ignored)
npm run present      # build + serve out/ on http://localhost:3000
```

Open <http://localhost:3000>. **Do not use `python -m http.server` or open `out/index.html` as a
`file://` URL**: the PMTiles basemap needs HTTP range requests, and `file://` blocks the data
files. `npm run present` / `npm run serve` use `serve`, which answers range requests (206).

`npm run dev` runs the dev server on port 3000 (it syncs the data first).

## Presenter keys

| key | action |
|---|---|
| `→` / `PageDown` | next beat (works with presentation clickers) |
| `←` / `PageUp` | previous beat |
| `Home` / `End` | first / last beat |
| `S` | skip the optional beats that follow (for a short slot) |
| `P` | step counter on/off (also marks optional beats) |
| `M` | sound on/off (speaker icon in the top bar; see [SOUND.md](SOUND.md)) |
| `F` | fullscreen |

The top bar has chapter links (Intro, Assam, Routing, Wayanad, Close) and a progress line. Every
beat has a URL hash for jumping straight to it during Q&A, for example `#cut-off`, `#what-if`,
`#refuge`. There are 31 beats (one is the chapter-2 title card); at about 30 s each the
walk-through fits a 15-minute slot. Four are
marked optional (`problem`, `what-if`, `wayanad-landsat`, `india-next`): press `S` on the beat
before one to jump past it.
`?static` freezes all animations at their end state; `prefers-reduced-motion` does the same.
`?mute=1` turns the sound off (Playwright uses it).

Motion follows one grammar: outgoing layers fade first, the camera flies (one easing curve,
about 1.6 s within a chapter and 3.2 s for Assam to Wayanad), incoming layers arrive in the last 40 % of
the flight. Charts and map keys live in the card; every map label is an HTML mark (zone badges,
safe-point pins, stop marks, event dots), and vehicles are HTML pucks.

## Try it live

```bash
# from the repo root, in a second terminal
Clustering/.venv/bin/python story/live_server.py      # API on http://127.0.0.1:5001
```

On the "Try it live" beat the page calls `NEXT_PUBLIC_API_URL` (default
`http://127.0.0.1:5001`): pick a scene (Assam or Wayanad) and press Run. The response goes through
`liveToScene()` (`src/lib/live.ts`, zod-validated) and is drawn with the same layers and marks as
the recorded beats; switching scene uses the chapter flight. The API does not return the blocked
road edges, the debris runout path or the refuge the runout guard rejected, so for Wayanad those
come from the recorded scene data (the card says so). If the API is not reachable, and always on a
deployed build or with `?replay`, the beat replays the API's recorded responses
(`tests/fixtures/live_*.json`, copied to `public/data/live/`) through the same path.

## Data and the numbers rule

`npm run data` (run automatically by `dev` and `build`) copies `../story/data/` into
`public/data/` and rewrites `metrics.json`:

- statuses `verified` → **REPRODUCED**, `sourced` → **SOURCED**;
- the zod schema in `scripts/metrics-schema.mjs` must pass, every metric needs a source (repo
  path, URL or command), every cited repo file must exist and every cited line must be inside it;
  anything else (for example a `TODO`) **fails the build**.

Every number on the page is an `<M>` or `<Stat>` element bound to a metric id; hover it for its
label, status and source (file paths sit behind the ⓘ). New outputs that are not published
results (what-if block depths, vehicle timings, NDVI patch counts, the India experiments) carry
`exploratory: true` and are labelled "exploratory, not in the papers" on the page.

To change a number, change `story/build_story_data.py` and rebuild; never edit `public/data`.

## Verify

```bash
npm run build && npm run serve &          # out/ on :3000
npx playwright install chromium           # once
npm run verify
```

`scripts/verify.mjs` opens every beat by URL hash at 1920×1080 and 1366×768 and writes
`screenshots/<size>/NN_<beat>.jpg` plus `screenshots/report.json`. It fails on:

- console errors or failed requests;
- any on-screen number that differs from `metrics.json`;
- "34 of 39", "0.751", "0.754" or UAV/drone text;
- overlapping zone markers, or markers/labels hidden behind the card, the chart panel or the map
  legend (on the world map the card column is masked, so labels under the mask don't count);
- a 250 cm what-if run that differs from the published routing;
- an offline pass (every non-localhost request blocked) that fails to load the basemap, glyphs,
  sprites, fonts or terrain.

Two more modes merge their results into `report.json`:

- `node scripts/verify.mjs --perf` steps through the story with the arrow key (animations on) and
  records requestAnimationFrame deltas per transition: p50, p95, max and frames over 33 ms. It
  fails when a transition's p95 exceeds 33 ms. `PERF_START=<beat>` and `PERF_STEPS=<n>` run a
  part of the story.
- `node scripts/verify.mjs --live` (with `story/live_server.py` running) checks that the live API
  reproduces the recorded scenes (same zone ids, routes within 1 m, same cut-off zones, same safe
  points) and that the live beat draws the Wayanad and Assam scenes completely, live and replayed.

`node scripts/record.mjs` records four 1920×1080 videos (sound muted) into `screenshots/videos/`
and renders every sound cue into `screenshots/audio/cue_sheet.wav` (`--audio` for only the WAV).

It also times the first beat and checks five beats at 390×844 (no horizontal overflow, top bar fits,
card below the map and within the screen). Tile requests that MapLibre itself cancels when the
camera jumps (`net::ERR_ABORTED`) are counted, not failed. It launches Chromium
with hardware GL (`--use-angle=metal`); software GL is too slow for the 3D terrain beats.

## Deploy (optional)

The export is static, so it can go to Vercel or GitHub Pages:

- **Vercel:** framework preset Next.js, root directory `web`, build command `npm run build`. The
  basemap is fetched during the build if `public/basemap` is missing; Vercel builds have network
  access. The data step reads `../story/data`, so deploy from the whole repository.
- **GitHub Pages under a sub-path:** set `NEXT_PUBLIC_BASE_PATH=/<repo-name>` at build time.

On any deployed host the live demo shows the recorded replay; the Flask API is laptop-only.

## Layout

```
web/
  src/app/            layout (self-hosted Geist fonts), page, global styles and tokens
  src/story/beats.tsx the 30 beats: card text, map scene, visual or chart panel
  src/components/     Story (layout, navigation), StoryMap (MapLibre + animations),
                      visuals (charts, swipes, tables, live demo), ui (numbers, tooltip, wordmark)
  src/lib/            metrics + data loading, zone helpers
  scripts/            sync-data (zod-validated metrics), fetch-basemap, verify (Playwright)
  public/             generated: data/, basemap/, vendor/ (all git-ignored)
  screenshots/        verification screenshots and report.json
```

Colours by role: flood water blue, landslide earth orange, S.A.V.I.O.R routes teal, hazard-blind
routes violet. Hazard-blind routes are also always dashed, so they read without colour.

Map data © OpenStreetMap contributors (ODbL); basemap tiles and assets by Protomaps; terrain from
AWS Terrain Tiles. The credits beat lists every source and licence.
