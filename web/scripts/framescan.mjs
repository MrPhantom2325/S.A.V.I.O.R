#!/usr/bin/env node
/**
 * Blank-map frame scan for the screen recordings.
 *
 *   node scripts/framescan.mjs [video.webm ...]   # default: every screenshots/videos/*.webm
 *
 * Decodes each video with ffmpeg (5 frames per second, scaled to 480x270) and flags every frame,
 * after the first 1.5 s, where more than 80 % of the map area (the viewport below the 54 px top bar)
 * is near-black: no channel more than 6 above #0A0D12 (the ±6 band, plus anything darker: the
 * unlit terrain of a missing drape renders at ~#07090A, below the band). That covers the page
 * background (#06080C), an undrawn map, and flat basemap land with nothing on it (#0C1016), all of
 * which read as a blank map.
 * When record.mjs left a beat timeline next to the video (<name>.timeline.json), each flagged frame
 * is labelled with its beat; frames of dimmed beats (the map at 35 % brightness under a full DOM
 * visual, by design) and the 0.8 s after them are skipped and counted; frames while the cold-load
 * loader (wordmark + progress bar) is up are counted separately with the time it went away.
 * Results -> screenshots/report.json ("framescan"); exits 1 when a frame is flagged.
 */
import fs from "node:fs";
import path from "node:path";
import { spawn } from "node:child_process";

const WEB = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const OUT = path.join(WEB, "screenshots");
const FPS = 5, W = 480, H = 270, TOP = Math.round((54 / 1080) * H);
const REF = [0x0a, 0x0d, 0x12], TOL = 6, LIMIT = 0.8, SKIP_S = 1.5;

/** Scan one video; returns { video, frames, flagged, flagged_frames: [{ t, black }], worst }. */
export function scanVideo(file) {
  const tlFile = file.replace(/\.webm$/, ".timeline.json");
  const timeline = fs.existsSync(tlFile) ? JSON.parse(fs.readFileSync(tlFile, "utf8")) : null;
  const at = (t) => (timeline ? [...timeline].reverse().find((e) => e.t <= t) ?? timeline[0] : null);
  // a dimmed beat (its map dims ~0.3 s after it becomes active) and the 0.8 s after one
  const dimBeats = new Set((timeline ?? []).filter((e) => e.dim).map((e) => e.beat));
  const dimNear = (t) => !!timeline && (dimBeats.has(at(t)?.beat) || timeline.some((e) => e.dim && e.t <= t && e.t >= t - 0.8));
  // cold load: the branded loader is up (reported separately, not as a blank map)
  const loaderAt = (t) => !!timeline && !!at(t)?.loader;
  let skipped = 0, loader = 0;
  return new Promise((resolve, reject) => {
    const ff = spawn("ffmpeg", ["-loglevel", "error", "-i", file, "-vf", `fps=${FPS},scale=${W}:${H}`, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]);
    const size = W * H * 3;
    let buf = Buffer.alloc(0), n = 0;
    const flagged = [], series = [];
    ff.stdout.on("data", (chunk) => {
      buf = Buffer.concat([buf, chunk]);
      while (buf.length >= size) {
        const f = buf.subarray(0, size);
        buf = buf.subarray(size);
        const t = n++ / FPS;
        let black = 0, all = 0;
        for (let y = TOP; y < H; y++) {
          for (let x = 0; x < W; x++) {
            const i = (y * W + x) * 3;
            all++;
            if (f[i] <= REF[0] + TOL && f[i + 1] <= REF[1] + TOL && f[i + 2] <= REF[2] + TOL) black++;
          }
        }
        const share = black / all;
        series.push(Math.round(share * 1000) / 1000);
        if (t >= SKIP_S && share > LIMIT) {
          if (loaderAt(t)) loader++;
          else if (dimNear(t)) skipped++;
          else flagged.push({ t: Math.round(t * 10) / 10, black: Math.round(share * 1000) / 1000, ...(timeline ? { beat: at(t)?.beat, map: at(t)?.map } : {}) });
        }
      }
    });
    let err = "";
    ff.stderr.on("data", (d) => (err += d));
    ff.on("close", (code) => {
      if (code !== 0) return reject(new Error(`ffmpeg ${code}: ${err}`));
      resolve({ video: path.basename(file), fps: FPS, frames: n, timeline: !!timeline, skipped_dimmed: skipped, loader_frames: loader, loader_until_s: timeline ? (timeline.filter((e) => e.loader).at(-1)?.t ?? 0) : null, flagged: flagged.length, flagged_frames: flagged, worst: Math.max(0, ...series.slice(Math.ceil(SKIP_S * FPS))) });
    });
  });
}

/** Scan videos and merge the results into report.json under framescan[tag]. */
export async function scanAll(files, tag = "current") {
  const rows = [];
  for (const f of files) rows.push(await scanVideo(f));
  const file = path.join(OUT, "report.json");
  let rep = {};
  try { rep = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* first run */ }
  rep.framescan ??= {};
  rep.framescan[tag] = { measured: new Date().toISOString(), rule: `> ${LIMIT * 100}% of the map area within ${TOL} of #0A0D12, after ${SKIP_S} s, ${FPS} fps`, videos: Object.fromEntries(rows.map((r) => [r.video, r])) };
  fs.writeFileSync(file, JSON.stringify(rep, null, 1));
  for (const r of rows) {
    const spans = r.flagged_frames.map((q) => `${q.t.toFixed(1)}${q.beat ? ` (${q.beat})` : ""}`).join(", ");
    console.log(`${r.flagged ? "FAIL" : "ok  "} ${r.video}: ${r.flagged}/${r.frames} frames flagged${r.flagged ? ` at ${spans} s` : ""}; cold-load loader until ${r.loader_until_s ?? "?"} s; ${r.skipped_dimmed} dimmed frames skipped`);
  }
  return rows;
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const args = process.argv.slice(2).filter((a) => !a.startsWith("--"));
  const tag = process.env.SCAN_TAG || "current";
  const dir = path.join(OUT, "videos");
  const files = args.length ? args : fs.readdirSync(dir).filter((f) => f.endsWith(".webm")).sort().map((f) => path.join(dir, f));
  scanAll(files, tag).then((rows) => process.exit(rows.some((r) => r.flagged) ? 1 : 0), (e) => {
    console.error(e);
    process.exit(1);
  });
}
