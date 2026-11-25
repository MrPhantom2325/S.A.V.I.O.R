#!/usr/bin/env node
/**
 * Scrolling with real wheel input, in a headed browser (serve `out/` first: `npm run serve`).
 *
 *   node scripts/scroll.mjs              # headed (default); SCROLL_HEADLESS=1 for CI
 *
 * Gestures, through the whole story and back: trackpad-like streams (many 4-12 px deltas) and
 * fast flicks (deltaY 800), with the cursor over the card and over the map; wheel input during a
 * camera flight; a keyboard step immediately followed by wheel input. After each gesture the page
 * must settle within 1.5 s with exactly one active beat, its card fully in view, and the active
 * beat moved in the direction of the scroll. Results -> screenshots/report.json ("scroll").
 */
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const WEB = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const BASE = (process.env.BASE || "http://localhost:3000").replace(/\/$/, "");
const OUT = path.join(WEB, "screenshots");
const TAG = process.env.SCROLL_TAG || "current";
const W = 1920, H = 1080;
const OVER = { card: [300, 540], map: [1500, 600] };

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function state(page) {
  return page.evaluate(() => {
    const act = [...document.querySelectorAll("[data-beat][data-active]")];
    const ids = [...document.querySelectorAll("[data-beat]")].map((e) => e.getAttribute("data-beat"));
    const a = act[0];
    const r = a?.getBoundingClientRect();
    const hidden = a ? getComputedStyle(a).visibility === "hidden" : false; // chapter title card (drawn full width instead)
    const inView = !!r && (hidden || (r.top >= 54 && r.bottom <= window.innerHeight + 1));
    return { n: act.length, id: a?.getAttribute("data-beat") ?? null, i: a ? ids.indexOf(a.getAttribute("data-beat")) : -1, inView, y: Math.round(window.scrollY), last: ids.length - 1 };
  });
}

/** Wait until the page is still (same beat, same scroll) for 300 ms; give up 1.5 s after the gesture. */
async function settle(page) {
  const t0 = Date.now();
  // stillness is measured on the clock: a poll can take 200 ms while the page is busy
  let prev = await state(page), since = Date.now();
  while (Date.now() - t0 < 1500) {
    await sleep(50);
    const s = await state(page);
    if (!(s.i === prev.i && Math.abs(s.y - prev.y) < 2)) since = Date.now();
    prev = s;
    if (Date.now() - since >= 300 && s.inView && s.n === 1) return { ...s, ms: since - t0 };
  }
  return { ...prev, ms: Date.now() - t0, timeout: true };
}

// Wheel input goes through CDP with hardware-like timestamps (16 ms apart) and without waiting for
// the page to handle each event: Playwright's mouse.wheel waits for every event, which stretches
// a trackpad stream into separate gestures whenever the page is busy, unlike a real trackpad.
let cdp = null;
async function wheel(page, x, y, deltas) {
  const t0 = Date.now() / 1000;
  await Promise.all(deltas.map((dy, k) => cdp.send("Input.dispatchMouseEvent", { type: "mouseWheel", x, y, deltaX: 0, deltaY: dy, timestamp: t0 + k * 0.016 })));
}
async function trackpad(page, where, dir) {
  await page.mouse.move(...OVER[where]);
  await wheel(page, ...OVER[where], Array.from({ length: 28 }, (_, k) => dir * (4 + ((k * 7) % 9))));
}
async function flick(page, where, dir) {
  await page.mouse.move(...OVER[where]);
  await wheel(page, ...OVER[where], [dir * 800]);
}

async function run() {
  const headless = process.env.SCROLL_HEADLESS === "1";
  const browser = await chromium.launch({ headless, args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist", `--window-size=${W},${H + 90}`,
    "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-background-timer-throttling"] });
  const ctx = await browser.newContext({ viewport: { width: W, height: H } });
  const page = await ctx.newPage();
  cdp = await ctx.newCDPSession(page);
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`${BASE}/?mute=1#intro`, { waitUntil: "load" });
  await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
  await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 30000 }).catch(() => {});
  await sleep(800);
  const rows = [];
  const kinds = [["trackpad", "map"], ["trackpad", "card"], ["flick", "map"], ["flick", "card"], ["flight", "map"], ["key+wheel", "map"]];
  const test = async (kind, where, dir) => {
    const before = await state(page);
    await page.evaluate(() => (window.__saviorSettled = false));
    if (kind === "trackpad") await trackpad(page, where, dir);
    else if (kind === "flick") await flick(page, where, dir);
    else if (kind === "flight") {
      // a step, then wheel input while the camera is still flying (~400 ms in)
      await flick(page, where, dir);
      await sleep(400);
      await trackpad(page, where, dir);
    } else {
      await page.keyboard.press(dir > 0 ? "ArrowRight" : "ArrowLeft");
      await trackpad(page, where, dir);
    }
    const after = await settle(page);
    const moved = dir > 0 ? after.i > before.i : after.i < before.i;
    const atEdge = dir > 0 ? before.i === before.last : before.i === 0;
    const ok = !after.timeout && after.n === 1 && after.inView && (moved || atEdge);
    rows.push({ kind, where, dir: dir > 0 ? "down" : "up", from: before.id, to: after.id, steps: after.i - before.i, settle_ms: after.ms, one_active: after.n === 1, in_view: after.inView, ok });
    process.stdout.write(`${ok ? "ok  " : "FAIL"} ${kind.padEnd(9)} over ${where.padEnd(4)} ${dir > 0 ? "down" : "up  "} ${before.id} -> ${after.id} (${after.i - before.i} step${Math.abs(after.i - before.i) === 1 ? "" : "s"}, ${after.ms} ms${after.timeout ? ", did not settle" : ""}${after.inView ? "" : ", card not in view"})\n`);
    // let the beat's camera and animations finish before the next gesture
    await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 12000 }).catch(() => {});
    await sleep(250);
  };
  // down through the whole story, cycling gesture kinds; then back up a few beats
  for (let k = 0; ; k++) {
    const s = await state(page);
    if (s.i >= s.last || k > 60) break;
    const [kind, where] = kinds[k % kinds.length];
    await test(kind, where, 1);
  }
  for (const [kind, where] of [["trackpad", "map"], ["flick", "card"], ["flick", "map"], ["trackpad", "card"]]) await test(kind, where, -1);
  await browser.close();
  const failed = rows.filter((r) => !r.ok);
  const file = path.join(OUT, "report.json");
  let rep = {};
  try { rep = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* first run */ }
  rep.scroll ??= {};
  rep.scroll[TAG] = { measured: new Date().toISOString(), headless, gestures: rows.length, failed: failed.length, rows, page_errors: errors };
  fs.writeFileSync(file, JSON.stringify(rep, null, 1));
  console.log(`\n${rows.length - failed.length}/${rows.length} gestures settled correctly${errors.length ? `; page errors: ${errors.join(" | ")}` : ""}`);
  if (failed.length || errors.length) process.exit(1);
}

run().catch((e) => {
  console.error(e);
  process.exit(1);
});
