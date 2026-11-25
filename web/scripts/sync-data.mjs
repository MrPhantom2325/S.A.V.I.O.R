#!/usr/bin/env node
/**
 * story/data (output of story/build_story_data.py) -> web/public/data.
 *
 * - copies the map layers, images and JSON the story reads
 * - rewrites metrics.json with page statuses (verified -> REPRODUCED, sourced -> SOURCED)
 * - validates it with the zod schema; FAILS on a missing source, a TODO value, a cited repo
 *   file that does not exist, or a cited line beyond the end of that file
 * - makes sure the offline basemap exists (fetches it once if missing and online)
 */
import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { MetricsFileSchema, STATUS_MAP } from "./metrics-schema.mjs";

const WEB = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const REPO = path.resolve(WEB, "..");
const SRC = path.join(REPO, "story", "data");
const OUT = path.join(WEB, "public", "data");

function fail(msg) {
  console.error(`\n[sync-data] FAILED: ${msg}\n`);
  process.exit(1);
}

if (!fs.existsSync(path.join(SRC, "metrics.json"))) {
  fail("story/data/metrics.json not found - run `Clustering/.venv/bin/python story/build_story_data.py` first");
}

// 1. files
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
const COPY = ["assam", "wayanad", "unitbug", "landslide_28_scenes.json", "vehicles.json"];
for (const item of COPY) {
  const from = path.join(SRC, item);
  if (!fs.existsSync(from)) fail(`story/data/${item} missing`);
  fs.cpSync(from, path.join(OUT, item), { recursive: true });
}

// MapLibre 6 runs its tile parsing in a module worker; vendor it next to the page
fs.mkdirSync(path.join(WEB, "public", "vendor"), { recursive: true });
// recorded /api/flood responses (tests/fixtures, saved from story/live_server.py): the live beat's replay
fs.mkdirSync(path.join(OUT, "live"), { recursive: true });
for (const n of ["assam", "wayanad"]) fs.copyFileSync(path.join(WEB, "tests", "fixtures", `live_${n}.json`), path.join(OUT, "live", `live_${n}.json`));
fs.copyFileSync(path.join(WEB, "node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs"), path.join(WEB, "public/vendor/maplibre-gl-worker.mjs"));

// 2. metrics
const raw = JSON.parse(fs.readFileSync(path.join(SRC, "metrics.json"), "utf8"));
const problems = [];
const lineCount = new Map();
for (const [id, m] of Object.entries(raw.metrics)) {
  if (!(m.status in STATUS_MAP)) {
    problems.push(`${id}: status "${m.status}" (value ${JSON.stringify(m.value)})`);
    continue;
  }
  m.status = STATUS_MAP[m.status];
  const p = m.source?.path;
  if (p) {
    const full = path.join(REPO, p);
    if (!fs.existsSync(full)) {
      problems.push(`${id}: cited file ${p} does not exist`);
    } else if (m.source.line != null) {
      if (!lineCount.has(full)) lineCount.set(full, fs.readFileSync(full, "utf8").split("\n").length);
      if (m.source.line > lineCount.get(full)) problems.push(`${id}: ${p}:${m.source.line} is past the end of the file`);
    }
  }
}
if (problems.length) fail(`metrics.json:\n  ${problems.join("\n  ")}`);
const out = { ...raw, synced: new Date().toISOString() };
const parsed = MetricsFileSchema.safeParse(out);
if (!parsed.success) {
  fail(`metrics.json does not match the schema:\n${parsed.error.issues.map((i) => `  ${i.path.join(".")}: ${i.message}`).join("\n")}`);
}
fs.writeFileSync(path.join(OUT, "metrics.json"), JSON.stringify(parsed.data));

// 3. offline basemap
const tiles = ["world", "india", "assam", "wayanad"].map((n) => path.join(WEB, "public", "basemap", "tiles", `${n}.pmtiles`));
if (!tiles.every((t) => fs.existsSync(t)) && !process.env.SKIP_BASEMAP) {
  console.log("[sync-data] offline basemap missing - fetching it once (npm run basemap)");
  const r = spawnSync(process.execPath, [path.join(WEB, "scripts", "fetch-basemap.mjs")], { stdio: "inherit" });
  if (r.status !== 0) fail("basemap download failed; run `npm run basemap` while online");
}

const n = Object.keys(parsed.data.metrics).length;
const counts = Object.values(parsed.data.metrics).reduce((a, m) => ((a[m.status] = (a[m.status] || 0) + 1), a), {});
console.log(`[sync-data] ${n} metrics valid (${Object.entries(counts).map(([k, v]) => `${v} ${k}`).join(", ")}); data -> public/data`);
