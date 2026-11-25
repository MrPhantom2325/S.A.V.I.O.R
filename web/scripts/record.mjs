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
 * Audio (screenshots/audio/cue_sheet.wav + .json): every cue in sequence, rendered offline.
 */
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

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
  await page.goto(`${BASE}/?mute=1#intro`, { waitUntil: "load" });
  await page.waitForFunction(() => !!window.__saviorSound, null, { timeout: 20000 });
  const { wav, cues } = await page.evaluate(() => window.__saviorSound.renderCueSheet());
  const dir = path.join(OUT, "audio");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "cue_sheet.wav"), Buffer.from(wav, "base64"));
  fs.writeFileSync(path.join(dir, "cue_sheet.json"), JSON.stringify({ sample_rate: 44100, master_gain: 0.25, cues }, null, 1));
  await page.close();
  console.log(`audio: ${cues.length} cues -> screenshots/audio/cue_sheet.wav`);
}

async function record(browser, name, start, fn, query = "") {
  const dir = path.join(OUT, "videos", `.tmp-${name}`);
  fs.mkdirSync(dir, { recursive: true });
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, recordVideo: { dir, size: { width: 1920, height: 1080 } } });
  const page = await ctx.newPage();
  await page.goto(`${BASE}/?mute=1${query}#${start}`, { waitUntil: "load" });
  await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
  await settle(page, 1500);
  await fn(page);
  const video = page.video();
  await ctx.close();
  const src = await video.path();
  const dst = path.join(OUT, "videos", `${name}.webm`);
  fs.renameSync(src, dst);
  fs.rmSync(dir, { recursive: true, force: true });
  console.log(`video: screenshots/videos/${name}.webm`);
}

async function run() {
  const browser = await chromium.launch({ args: ARGS });
  await audio(browser);
  if (!process.argv.includes("--audio")) {
    fs.mkdirSync(path.join(OUT, "videos"), { recursive: true });
    await record(browser, "a_zones-to-all-zones", "zones", async (p) => {
      for (const id of ["shortest-trap", "savior-route", "all-zones"]) await step(p, id);
    });
    await record(browser, "b_what-if-to-wayanad-model", "what-if", async (p) => {
      await step(p, "chapter-2");
      await step(p, "wayanad");
      await step(p, "wayanad-model", "s"); // S skips the optional Landsat swipe, as a presenter would
    });
    await record(browser, "c_runout-to-debris-routes", "runout", async (p) => {
      for (const id of ["refuge", "debris-routes"]) await step(p, id);
    });
    const live = await fetch("http://127.0.0.1:5001/").then((r) => r.ok).catch(() => false);
    await record(browser, `d_live-assam-to-wayanad${live ? "" : "-replay"}`, "live", async (p) => {
      await p.waitForSelector("[data-live-scene]", { timeout: 20000 });
      if (live) {
        await p.click("[data-live-run]");
        await p.waitForSelector('[data-live-done="sar_assam_model"]', { timeout: 30000 });
      }
      await settle(p, 2500);
      await p.evaluate(() => (window.__saviorSettled = false));
      await p.selectOption("[data-live-scene]", "ls_wayanad_in_2024");
      await p.waitForSelector('[data-live-done="ls_wayanad_in_2024"]', { timeout: 30000 });
      await settle(p, 2500);
    });
  }
  await browser.close();
}

run().catch((e) => {
  console.error(e);
  process.exit(1);
});
