#!/usr/bin/env node
/**
 * Screen recordings and the audio check (serve `out/` first: `npm run serve`).
 *
 *   node scripts/record.mjs            # four videos, 1920x1080, sound muted (?mute=1), + audio
 *   node scripts/record.mjs --audio    # only the cue sheet WAV
 *
 * Videos (screenshots/videos/*.webm):
 *   a  zones -> shortest-trap -> savior-route -> all-zones
 *   b  what-if -> chapter-2 -> wayanad -> wayanad-model
 *   c  runout -> refuge -> debris-routes
 *   d  the live beat switching Assam -> Wayanad (needs story/live_server.py; else the replay)
 *   e  a wheel scroll through the whole page, cursor over the map, trackpad streams and fast flicks
 *   f  a cold load of #refuge, then refuge -> debris-routes -> 28-events -> honest-wayanad -> side-by-side
 *   g  the intro: cold load -> loader -> start page -> Enter -> the first 3 s of the story
 * `--only b,c,e` records a subset. Each video gets a beat timeline (<name>.timeline.json: active
 * beat, the map's beat, dimmed or not, every 100 ms) and the blank-map frame scan
 * (scripts/framescan.mjs) runs on every recorded video; results -> report.json ("framescan").
 * Audio (screenshots/audio/cue_sheet.wav + .json): every cue in sequence, rendered offline; and
 * music.wav + .json: one 32 s cycle of the background music at its playing level.
 */
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";
import { scanAll } from "./framescan.mjs";

const WEB = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const BASE = (process.env.BASE || "http://localhost:3000").replace(/\/$/, "");
const OUT = path.join(WEB, "screenshots");
const ARGS = ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"];

async function settle(page, extra = 1200) {
  await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(extra);
}

async function step(page, id, key = "ArrowRight") {
  await page.evaluate(() => (window.__saviorSettled = false));
  await page.keyboard.press(key);
  await page.waitForSelector(`[data-beat="${id}"][data-active]`, { state: "attached", timeout: 15000 });
  await settle(page);
}

async function audio(browser) {
  const page = await browser.newPage();
  await page.goto(`${BASE}/?mute=1&intro=0#intro`, { waitUntil: "load" });
  await page.waitForFunction(() => !!window.__saviorSound, null, { timeout: 20000 });
  const { wav, cues } = await page.evaluate(() => window.__saviorSound.renderCueSheet());
  const dir = path.join(OUT, "audio");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "cue_sheet.wav"), Buffer.from(wav, "base64"));
  fs.writeFileSync(path.join(dir, "cue_sheet.json"), JSON.stringify({ sample_rate: 44100, master_gain: 0.25, cues }, null, 1));
  // one cycle of the background music at its playing level
  const music = await page.evaluate(() => window.__saviorSound.renderMusic());
  fs.writeFileSync(path.join(dir, "music.wav"), Buffer.from(music.wav, "base64"));
  fs.writeFileSync(path.join(dir, "music.json"), JSON.stringify({ seconds: music.seconds, peak: music.peak, rms: music.rms }, null, 1));
  await page.close();
  console.log(`audio: ${cues.length} cues -> screenshots/audio/cue_sheet.wav; music ${music.seconds} s, peak ${music.peak}, rms ${music.rms} -> music.wav`);
}

async function record(browser, name, start, fn, query = "") {
  const dir = path.join(OUT, "videos", `.tmp-${name}`);
  fs.mkdirSync(dir, { recursive: true });
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, recordVideo: { dir, size: { width: 1920, height: 1080 } } });
  // beat timeline, sampled in the page on the wall clock (the video starts with the page)
  await ctx.addInitScript(() => {
    window.__timeline = [];
    setInterval(() => {
      const a = document.querySelector("[data-beat][data-active]");
      const map = document.querySelector("[data-map]");
      window.__timeline.push({ at: Date.now(), beat: a?.getAttribute("data-beat") ?? null, map: window.__savior?.ctx?.scene?.camera ?? null, dim: !!map?.className.includes("brightness"), loader: !!document.querySelector("[data-loader]") });
    }, 100);
  });
  const t0 = Date.now();
  const page = await ctx.newPage();
  // the intro is skipped (intro=0) unless the video asks for it (query "&intro=1")
  const q = query.includes("intro=") ? query : `&intro=0${query}`;
  await page.goto(`${BASE}/?mute=1${q}#${start}`, { waitUntil: "load" });
  await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
  await settle(page, 1500);
  await fn(page);
  const tl = await page.evaluate(() => window.__timeline).catch(() => []);
  const video = page.video();
  await ctx.close();
  const src = await video.path();
  const dst = path.join(OUT, "videos", `${name}.webm`);
  fs.renameSync(src, dst);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.writeFileSync(dst.replace(/\.webm$/, ".timeline.json"), JSON.stringify(tl.map((e) => ({ t: +((e.at - t0) / 1000).toFixed(2), beat: e.beat, map: e.map, dim: e.dim, loader: e.loader }))));
  console.log(`video: screenshots/videos/${name}.webm`);
  recorded.push(dst);
}

const ONLY = (() => {
  const i = process.argv.indexOf("--only");
  return i > 0 ? process.argv[i + 1].split(",") : null;
})();
const want = (k) => !ONLY || ONLY.includes(k);
const recorded = [];

async function run() {
  const browser = await chromium.launch({ args: ARGS });
  if (!ONLY) await audio(browser);
  if (!process.argv.includes("--audio")) {
    fs.mkdirSync(path.join(OUT, "videos"), { recursive: true });
    if (want("a")) await record(browser, "a_zones-to-all-zones", "zones", async (p) => {
      for (const id of ["shortest-trap", "savior-route", "all-zones"]) await step(p, id);
    });
    if (want("b")) await record(browser, "b_what-if-to-wayanad-model", "what-if", async (p) => {
      await step(p, "chapter-2");
      await step(p, "wayanad");
      await step(p, "wayanad-model", "s"); // S skips the optional Landsat swipe, as a presenter would
    });
    if (want("c")) await record(browser, "c_runout-to-debris-routes", "runout", async (p) => {
      for (const id of ["refuge", "debris-routes"]) await step(p, id);
    });
    if (want("e")) await record(browser, "e_wheel-scroll-whole-page", "intro", async (p) => {
      // real wheel input with hardware-like timing (CDP), cursor over the map, alternating a
      // trackpad stream (28 x 4-12 px) and a fast flick (deltaY 800); then a few flicks back up
      const cdp = await p.context().newCDPSession(p);
      const wheel = (deltas) => {
        const t0 = Date.now() / 1000;
        return Promise.all(deltas.map((dy, k) => cdp.send("Input.dispatchMouseEvent", { type: "mouseWheel", x: 1500, y: 600, deltaX: 0, deltaY: dy, timestamp: t0 + k * 0.016 })));
      };
      await p.mouse.move(1500, 600);
      const last = await p.$$eval("[data-beat]", (els) => els.length - 1);
      for (let k = 0; k < 40; k++) {
        const i = await p.evaluate(() => [...document.querySelectorAll("[data-beat]")].findIndex((e) => e.hasAttribute("data-active")));
        if (i >= last) break;
        await wheel(k % 2 ? [800] : Array.from({ length: 28 }, (_, j) => 4 + ((j * 7) % 9)));
        await p.waitForTimeout(1700);
      }
      for (let k = 0; k < 3; k++) {
        await wheel([-800]);
        await p.waitForTimeout(1500);
      }
    });
    if (want("f")) await record(browser, "f_cold-refuge-to-side-by-side", "refuge", async (p) => {
      for (const id of ["debris-routes", "28-events", "honest-wayanad", "side-by-side"]) await step(p, id);
    });
    if (want("g")) await record(browser, "g_intro-cold-to-story", "intro", async (p) => {
      await p.waitForSelector('[data-gate="start"]', { timeout: 30000 });
      await p.waitForTimeout(1800);
      await p.keyboard.press("Enter");
      await p.waitForFunction(() => document.querySelector("[data-intro-app]")?.getAttribute("data-intro-app") === "app", null, { timeout: 8000 });
      await p.waitForTimeout(3000);
    }, "&intro=1");
    const live = await fetch("http://127.0.0.1:5001/").then((r) => r.ok).catch(() => false);
    if (want("d")) await record(browser, `d_live-assam-to-wayanad${live ? "" : "-replay"}`, "live", async (p) => {
      await p.waitForSelector("[data-live-scene]", { timeout: 20000 });
      if (live) {
        await p.click("[data-live-run]");
        await p.waitForSelector('[data-live-done="sar_assam_model"]', { timeout: 30000 });
      }
      await settle(p, 2500);
      await p.evaluate(() => (window.__saviorSettled = false));
      await p.selectOption("[data-live-scene]", "ls_wayanad_in_2024");
      await p.click("[data-live-run]"); // picking a scene only selects it; Run runs it
      await p.waitForSelector('[data-live-done="ls_wayanad_in_2024"]', { timeout: 30000 });
      await settle(p, 2500);
    });
  }
  await browser.close();
  if (recorded.length) {
    const rows = await scanAll(recorded);
    if (rows.some((r) => r.flagged)) process.exitCode = 1;
  }
}

run().catch((e) => {
  console.error(e);
  process.exit(1);
});
