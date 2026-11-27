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
npm run basemap      # once, while online: Protomaps extracts + glyphs + sprites (~45 MB, git-ignored)
npm run present      # build + serve out/ on http://localhost:3000
```

Open <http://localhost:3000>. **Do not use `python -m http.server` or open `out/index.html` as a
`file://` URL**: the PMTiles basemap needs HTTP range requests, and `file://` blocks the data
files. `npm run present` / `npm run serve` use `serve`, which answers range requests (206).

`npm run dev` runs the dev server on port 3000 (it syncs the data first).

## Presenter keys

| key | action |
|---|---|
| wheel / swipe | one beat per gesture (scroll down = next) |
| `→` / `↓` / `PageDown` / Space | next beat (works with presentation clickers) |
| `←` / `↑` / `PageUp` | previous beat |
| `Home` / `End` | first / last beat |
| `S` | skip the optional beats that follow (for a short slot) |
| `P` | step counter on/off (also marks optional beats) |
| `M` | sound on/off (speaker icon in the top bar; see [SOUND.md](SOUND.md)) |
| `B` | background music on/off (note icon in the top bar) |
| `F` | fullscreen |

The top bar has chapter links (Intro, Assam, Routing, Wayanad, Close) and a progress line. Every
beat has a URL hash for jumping straight to it during Q&A, for example `#cut-off`, `#what-if`,
`#refuge`. There are 31 beats (two are chapter title cards, Assam and Wayanad); at about 30 s each the
walk-through fits a 15-minute slot. Four are
marked optional (`problem`, `what-if`, `wayanad-landsat`, `india-next`): press `S` on the beat
before one to jump past it.
`?static` freezes all animations at their end state; `prefers-reduced-motion` does the same.
`?mute=1` turns the sound off (Playwright uses it). `?debug=1` shows a small overlay with the
active beat, the map's beat, input locks and the last input (for "scrolling is stuck" reports).

Scrolling never moves the page freely between beats: a wheel or swipe gesture accumulates to
60 px and steps exactly one beat, then input is ignored for 700 ms (the only lock, time-based);
a card or table that can still scroll in that direction keeps the wheel. The map ignores the wheel
except on the live beat, where Ctrl/⌘ + wheel zooms it.

Motion follows one grammar: outgoing layers fade first, the camera flies (one easing curve,
about 1.6 s within a chapter and 3.2 s for Assam to Wayanad), incoming layers arrive in the last 40 % of
the flight. Charts and map keys live in the card; every map label is an HTML mark (zone badges,
safe-point pins, stop marks, event dots), and vehicles are HTML pucks.

One card is on screen at a time: the outgoing card fades out in 150 ms, then the incoming one
enters; DOM visuals, the date ticker and chapter titles appear once the map has taken the beat.
Big numbers count up once per session. Entering the 3D Wayanad chapter, the camera lands flat,
waits for the Landsat drape and the basemap, then raises the terrain while it tilts; the whole
chapter keeps one bearing and a pitch of 45-55°. The basemap never leaves a flight black: the
world and India land and water stay under every zoom, two mid-zoom extracts surround the
detailed ones, over-zoomed tiles are not re-cut per zoom level (`zoomLevelsToOverscale`), and the
world/India tiles a later flight needs are loaded into MapLibre's tile cache at idle.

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

Picking a scene only selects it; Run runs it (one API call per press). In replay mode on this
laptop, Run first looks for the API again, so starting the server after the page loaded works
without a reload. If a live call fails (server stopped, an error status, a malformed response), the
card says so and draws the recorded response instead.

Each run arrives with a vehicle driving every returned route from its zone to the safe point (the
trail lights up behind it, at the story's nominal vehicle speed, sped up); the full route styling
fades in once they arrive.

## Intro (loader, start page, Enter)

`src/intro/` puts the team's logo in front of the story. `IntroGate` runs `loading -> start ->
entering -> app`, with the story mounted underneath from the start (hidden), so the map and data
load behind the loader.

- **Loader:** `LogoMotion` builds the logo from 13 layers in `public/intro/`, placed from
  `layers.json`. The loading bar follows `public/data/intro-manifest.json`, written by
  `scripts/sync-data.mjs` and weighted by bytes. It covers:
  - the intro layers;
  - the Assam rasters of the first beats;
  - the routing data;
  - the map's first idle at the hero camera;
  - fonts and sound.

  The loader leaves when both the animation (about 3.9 s) and the manifest are done. After 20 s a
  "Continue anyway" link appears. Esc skips the animation, but the loader still waits for the
  manifest.
- **Start page:** Enter, Space or the button enters; `M` toggles sound, `B` music and `F` fullscreen. A
  reload in the same tab shows it without the loader animation. "Replay intro" in the `P` overlay
  plays everything again.
- **Enter transition:** the four brackets fly to the corners of the map frame and the emblem
  dives into the reticle. The story then resolves out of a blur while the map flies to the hero
  camera.
- **Reduced motion:** a fade-in, then a 400 ms cross-fade.
- **Skipping the intro:** `?intro=0` (and `?static`) goes straight to the story. The test scripts
  use `?mute=1&intro=0`.

## Logo and colours

The logo is `S.A.V.I.O.R. Strategic Rescue Logo.png`. `scripts/brand-assets.sh` cuts the page's
images from it into `public/brand/` (full logo, emblem, letters) and `src/app/icon.png`. The
interface follows its colours: near-black, white and neutral silver greys, and one red (`brand`)
for the wordmark, progress bar, controls and kickers. Map data keeps its own colours by role
(S.A.V.I.O.R routes teal, hazard-blind violet, flood blue, landslide orange, danger red-pink);
the brand red never encodes data.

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
`exploratory: true` in `metrics.json` (shown in each number's hover card).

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
- on the Wayanad beats, an HTML mark (zone badge, safe-point pin, puck, stop mark) more than 6 px
  from where the GPU draws its ground point, or a ground point hidden behind a ridge. A small
  coloured square is drawn on the terrain at each mark's true location and the frame's pixels are
  read back, so the check does not reuse `map.project()`, which places the marks itself;
- on the refuge beat, an arrowhead more than 6 px from the Puthumala pin (the head is recoloured
  for one frame and its pixels read back from WebGL);
- on the Wayanad and Assam routing beats, any zone's trail (or the vehicle run a trail is drawn
  from) more than 3 px from the base route drawn for that zone, for both route kinds;
- an animated pass (keyboard steps from what-if through debris-routes, terrain rising, refuge
  arrow) that fails any of the checks above;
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

`node scripts/scroll.mjs` drives the page in a headed browser with real wheel input (trackpad
streams and fast flicks, over the card and over the map, during camera flights, after key
steps) and checks that every gesture settles within 1.5 s on exactly one active beat, fully in
view, one step in the scroll direction. It also scrolls up through the whole Wayanad chapter,
scrolls during the chapter-2 flight (the map must still land in 3D on the Wayanad camera), and
swipes through the first beats on a 390×844 touch screen (a tall card scrolling its own content
first counts as correct). For `--perf`, `PERF_HEADED=1` uses a real window and
`PERF_UNCAPPED=1` removes the vsync/frame-rate cap, so frame times are real costs rather than
16.7 ms ticks.

`node scripts/record.mjs` records six 1920×1080 videos (sound muted) into `screenshots/videos/`
and renders every sound cue into `screenshots/audio/cue_sheet.wav` and one cycle of the background
music into `music.wav` (`--audio` for only the audio).
Video f is a cold load of `#refuge` followed by the end of the Wayanad chapter. Each video gets a
beat timeline (`<name>.timeline.json`), and `scripts/framescan.mjs` then flags every frame after
the first 1.5 s where more than 80 % of the map area is near-black (no channel more than 6 above
#0A0D12): a blank map. Frames of dimmed beats are skipped and frames under the cold-load loader are
counted separately. `node scripts/framescan.mjs` rescans existing videos.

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
