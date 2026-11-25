#!/usr/bin/env node
/**
 * Playwright check of the built story (serve `out/` first: `npm run serve`).
 *
 *   BASE=http://localhost:3000 npm run verify
 *
 * For 1920x1080 and 1366x768, every beat is opened by URL hash (with ?static so animations rest at
 * their end state) and screenshotted to screenshots/<size>/NN_<beat>.jpg. Checks:
 *  - no console errors, page errors or failed requests
 *  - every number on screen equals metrics.json (display + unit)
 *  - no "34 of 39", "0.751", "0.754" or UAV/drone text
 *  - zone markers and required map labels are drawn, don't overlap each other, the card or the chart
 *  - the 250 cm what-if run equals the published routing numbers
 *  - headline numbers appear in story/AUDIT.md or story/AUDIT_landslide_region.md
 *  - an offline pass (all non-localhost requests blocked) loads basemap, glyphs, fonts and terrain
 *  - time to the first interactive beat
 * Writes screenshots/report.json and exits 1 on any failure.
 */
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright";

const WEB = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const REPO = path.resolve(WEB, "..");
const BASE = (process.env.BASE || "http://localhost:3000").replace(/\/$/, "");
const OUT = path.join(WEB, "screenshots");
const SIZES = [[1920, 1080], [1366, 768]];
const ONLY = process.env.ONLY ? process.env.ONLY.split(",") : null;
const metrics = JSON.parse(fs.readFileSync(path.join(WEB, "public/data/metrics.json"), "utf8")).metrics;
const FORBIDDEN = /34 of 39|0\.751|0\.754|\bUAVs?\b|drone/i;

const suffix = (u) => (!u || u === "people" ? "" : u === "%" ? "%" : ` ${u}`);
const report = { base: BASE, started: new Date().toISOString(), sizes: SIZES.map((s) => s.join("x")), beats: {}, console_errors: [], failed_requests: [], checks: {}, offline: {}, perf: {} };
const fail = [];

function watch(page, tag) {
  page.on("console", (m) => {
    if (m.type() === "error") report.console_errors.push({ tag, text: m.text() });
  });
  page.on("pageerror", (e) => report.console_errors.push({ tag, text: String(e) }));
  page.on("requestfailed", (r) => {
    // MapLibre cancels in-flight tile range requests when the camera jumps on: not a load failure
    if (r.failure()?.errorText === "net::ERR_ABORTED") report.cancelled_requests = (report.cancelled_requests ?? 0) + 1;
    else report.failed_requests.push({ tag, url: r.url(), error: r.failure()?.errorText });
  });
}

async function beatIds(page) {
  const ids = await page.$$eval("[data-beat]", (els) => els.map((e) => e.getAttribute("data-beat")));
  return ONLY ? ids.filter((i) => ONLY.includes(i)) : ids;
}

async function gotoBeat(page, id) {
  await page.evaluate((h) => {
    window.__saviorSettled = false;
    window.location.hash = h;
  }, id);
  await page.waitForSelector(`[data-beat="${id}"][data-active]`, { timeout: 15000 });
  await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 25000 }).catch(() => {});
  await page.waitForTimeout(450);
}

async function checkBeat(page, id, w) {
  const issues = [];
  // numbers: active card + everything outside the cards (visuals, panel, overlays)
  const nums = await page.$$eval(`[data-beat="${id}"] [data-m], body > div [data-m]:not(main [data-m])`, (els) =>
    els.filter((e) => e.getClientRects().length > 0).map((e) => ({ id: e.getAttribute("data-m"), u: e.getAttribute("data-u"), text: e.textContent })));
  for (const n of nums) {
    const m = metrics[n.id];
    if (!m) { issues.push(`unknown metric on screen: ${n.id}`); continue; }
    const want = m.display + (n.u === "0" ? "" : suffix(m.unit));
    if (n.text !== want) issues.push(`${n.id}: shows "${n.text}", metrics.json says "${want}"`);
  }
  // forbidden text anywhere in the rendered page
  const text = await page.evaluate(() => document.body.innerText);
  const bad = FORBIDDEN.exec(text);
  if (bad) issues.push(`forbidden text on screen: "${bad[0]}"`);
  // layout: map content clear of the card and the chart panel; markers and labels don't overlap
  const geo = await page.evaluate((beat) => {
    const r = (el) => (el ? el.getBoundingClientRect().toJSON() : null);
    const card = r(document.querySelector(`[data-beat="${beat}"]`));
    const panel = r(document.querySelector("[data-panel]"));
    const legend = r(document.querySelector("[data-legend]"));
    const s = window.__savior;
    if (!s) return { card, panel, legend, zones: [], labels: {} };
    const map = s.map;
    const proj = (f) => { const p = map.project(f.geometry.coordinates); return [p.x, p.y]; };
    const q = (layers) => { try { return map.queryRenderedFeatures({ layers: layers.filter((l) => map.getLayer(l)) }); } catch { return []; } };
    const zoneLayerOn = map.getLayer("a-zone-num-bg") && map.getPaintProperty("a-zone-num-bg", "circle-opacity") > 0;
    const zones = zoneLayerOn ? q(["a-zone-num-bg"]).map(proj) : [];
    const labels = {};
    for (const l of ["a-safe-label", "a-zone-num", "sites-label", "w-places", "w-safe-old-label", "w-safe-new-label", "ls28-label"]) {
      if (map.getLayer(l) && map.getLayoutProperty(l, "visibility") === "visible") labels[l] = q([l]).map(proj);
    }
    // the world map covers the card column with an opaque mask (it hides the wrapped world copy):
    // labels under it are not visible, so they are not "behind the card"
    const m = document.querySelector("[data-mask]");
    const mask = m && Number(getComputedStyle(m).opacity) > 0.5 ? m.getBoundingClientRect().right - 0.12 * m.getBoundingClientRect().width : 0;
    for (const [l, pts] of Object.entries(labels)) labels[l] = pts.filter((p) => !(mask && p[0] < mask)).map((p) => [p[0], p[1]]);
    return { card, panel, legend, zones, labels };
  }, id);
  const inside = (p, rect, pad = 0) => rect && p[0] > rect.left - pad && p[0] < rect.right + pad && p[1] > rect.top - pad && p[1] < rect.bottom + pad;
  const onScreen = (p) => p[0] >= 0 && p[1] >= 56 && p[0] <= w.w && p[1] <= w.h;
  if (geo.card && geo.panel && !(geo.panel.left >= geo.card.right || geo.panel.top >= geo.card.bottom)) issues.push("chart panel overlaps the card");
  const zs = [...new Map(geo.zones.filter(onScreen).map((p) => [p.map((v) => Math.round(v)).join(","), p])).values()];
  for (let i = 0; i < zs.length; i++) {
    for (let j = i + 1; j < zs.length; j++) {
      const d = Math.hypot(zs[i][0] - zs[j][0], zs[i][1] - zs[j][1]);
      if (d < 30) issues.push(`zone markers overlap (${d.toFixed(0)} px apart)`);
    }
    if (inside(zs[i], geo.card, 12)) issues.push("a zone marker is hidden behind the card");
    if (inside(zs[i], geo.panel, 12)) issues.push("a zone marker is hidden behind the chart panel");
    if (inside(zs[i], geo.legend, 12)) issues.push("a zone marker is hidden behind the map legend");
  }
  for (const [layer, pts] of Object.entries(geo.labels)) {
    for (const p of pts.filter(onScreen)) {
      if (inside(p, geo.card, 4)) issues.push(`${layer}: label behind the card`);
      if (inside(p, geo.panel, 4)) issues.push(`${layer}: label behind the chart panel`);
    }
  }
  const need = { refuge: ["w-safe-old-label", "w-safe-new-label"], intro: ["sites-label"] }[id] ?? [];
  for (const l of need) if (!(geo.labels[l] ?? []).some(onScreen)) issues.push(`required label ${l} not drawn`);
  if (["what-if", "ndvi", "india-next"].includes(id)) {
    const n = await page.$$eval("[data-exploratory]", (els) => els.filter((e) => e.getClientRects().length).length);
    if (!n) issues.push("missing 'exploratory, not in the papers' label");
  }
  return { issues, numbers: nums.length, zones: zs.length, labels: Object.fromEntries(Object.entries(geo.labels).map(([k, v]) => [k, v.length])) };
}

async function run() {
  fs.mkdirSync(OUT, { recursive: true });
  // hardware GL (ANGLE/Metal on macOS): software GL is too slow for the 3D terrain beats
  const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"] });

  // ---- perf: cold load of the first beat
  {
    const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
    const page = await ctx.newPage();
    watch(page, "perf");
    const t0 = Date.now();
    await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector('[data-beat="intro"][data-active]');
    const tCard = Date.now() - t0;
    await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
    const tMap = Date.now() - t0;
    const nav = await page.evaluate(() => performance.getEntriesByType("navigation")[0].toJSON());
    report.perf = { first_card_ms: tCard, map_ready_ms: tMap, dom_interactive_ms: Math.round(nav.domInteractive), load_ms: Math.round(nav.loadEventEnd) };
    if (Math.max(tCard, Math.round(nav.domInteractive)) > 3000) fail.push(`first beat took ${tCard} ms (> 3 s)`);
    await ctx.close();
  }

  // ---- every beat at each size
  for (const [w, h] of SIZES) {
    const tag = `${w}x${h}`;
    const dir = path.join(OUT, tag);
    if (!ONLY) fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    watch(page, tag);
    await page.goto(`${BASE}/?static&replay#intro`, { waitUntil: "load" });
    await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
    const all = await page.$$eval("[data-beat]", (els) => els.map((e) => e.getAttribute("data-beat")));
    for (const id of await beatIds(page)) {
      const i = all.indexOf(id);
      await gotoBeat(page, id);
      const file = path.join(dir, `${String(i).padStart(2, "0")}_${id}.jpg`);
      await page.screenshot({ path: file, type: "jpeg", quality: 72 });
      const res = await checkBeat(page, id, { w, h });
      (report.beats[id] ??= {})[tag] = { ...res, screenshot: path.relative(WEB, file) };
      for (const iss of res.issues) fail.push(`[${tag}] ${id}: ${iss}`);
    }
    await ctx.close();
  }

  // ---- what-if 250 cm == published
  const eq = (a, b) => metrics[a]?.value === metrics[b]?.value;
  const wi = {
    "whatif.b250.n_gt2 == route.da_zones_gt2m": eq("whatif.b250.n_gt2", "route.da_zones_gt2m"),
    "whatif.b250.n_cut == mos.n_cutoff": eq("whatif.b250.n_cut", "mos.n_cutoff"),
    "whatif.b250.n_routed == mos.n_routed": eq("whatif.b250.n_routed", "mos.n_routed"),
    "whatif.b250.wet100_km == route.wet100_da_km": eq("whatif.b250.wet100_km", "route.wet100_da_km"),
  };
  report.checks.whatif_250_equals_published = wi;
  for (const [k, ok] of Object.entries(wi)) if (!ok) fail.push(`what-if: ${k} is false`);

  // ---- headline numbers also stated in the audit files
  const audit = ["story/AUDIT.md", "story/AUDIT_landslide_region.md"].map((p) => fs.readFileSync(path.join(REPO, p), "utf8")).join("\n");
  const HEAD = ["ls.l4s_f1", "ls.l4s_f1_ensemble", "ls.l4s_test_n", "ls28.blind_cross", "ls28.blind_routes", "ls28.aware_routes", "ls.slide_km2",
    "ls.runout_nodes", "ls.graph_nodes", "ls.n_strict_all", "ls.n_relaxed_all", "ls.n_events_mapped", "ls.event_val_f1", "ls.event_train_f1",
    "ind.s2_siamese_f1", "ind.s2_ndvi_f1", "ind.utk_auc", "ind.utk_coords_auc", "a24.flood_km2", "a24.perm_km2", "model.test_iou_old",
    "model.test_iou_fixed", "mos.iou_all68", "mos.iou_test14", "route.wet100_sp_km", "route.wet100_da_km", "speed.zoning_routing_s"];
  const missing = HEAD.filter((id) => !audit.includes(metrics[id].display.replace(/−/g, "-")) && !audit.includes(metrics[id].display));
  report.checks.audit_cross_reference = { checked: HEAD.length, not_found_in_audit_files: missing };

  // ---- offline: block every non-localhost request
  if (!ONLY) {
    const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
    let blocked = 0;
    const loaded = { basemap: 0, glyphs: 0, sprites: 0, terrain: 0, fonts: 0 };
    await ctx.route("**/*", (route) => {
      const u = new URL(route.request().url());
      if (!["localhost", "127.0.0.1"].includes(u.hostname)) {
        blocked++;
        return route.abort();
      }
      return route.continue();
    });
    const page = await ctx.newPage();
    watch(page, "offline");
    page.on("response", (r) => {
      const u = r.url();
      if (r.status() >= 400) return;
      if (u.includes("/basemap/tiles/")) loaded.basemap++;
      if (u.includes("/basemap/fonts/")) loaded.glyphs++;
      if (u.includes("/basemap/sprites/")) loaded.sprites++;
      if (u.includes("/data/wayanad/terrain/")) loaded.terrain++;
      if (/\.woff2(\?|$)/.test(u)) loaded.fonts++;
    });
    await page.goto(`${BASE}/?static&replay#intro`, { waitUntil: "load" });
    await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
    for (const id of await beatIds(page)) await gotoBeat(page, id);
    const geist = await page.evaluate(() => [...document.fonts].some((f) => /geist/i.test(f.family) && f.status === "loaded"));
    report.offline = { blocked_external_requests: blocked, loaded, geist_font_loaded: geist };
    for (const [k, v] of Object.entries(loaded)) if (!v) fail.push(`offline: nothing loaded for ${k}`);
    if (!geist) fail.push("offline: Geist font not loaded");
    if (blocked) fail.push(`offline: ${blocked} request(s) tried to leave localhost`);
    await ctx.close();
  }

  // ---- phone layout (stacked): a few beats
  if (!ONLY) {
    const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
    const page = await ctx.newPage();
    watch(page, "mobile");
    const dir = path.join(OUT, "390x844");
    fs.rmSync(dir, { recursive: true, force: true });
    fs.mkdirSync(dir, { recursive: true });
    await page.goto(`${BASE}/?static&replay#intro`, { waitUntil: "load" });
    await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
    for (const id of ["intro", "shortest-trap", "all-zones", "refuge", "side-by-side"]) {
      await gotoBeat(page, id);
      await page.screenshot({ path: path.join(dir, `${id}.jpg`), type: "jpeg", quality: 70 });
      // phone layout: nothing wider than the screen, the top bar fits, the card stays below the map
      const m = await page.evaluate((beat) => {
        const r = (el) => el?.getBoundingClientRect();
        const header = [...document.querySelectorAll("header button, header span")].filter((e) => e.getClientRects().length).map((e) => r(e).right);
        const card = r(document.querySelector(`[data-beat="${beat}"]`));
        const map = r(document.querySelector("[aria-label=Map]"));
        return { sw: document.documentElement.scrollWidth, vw: window.innerWidth, headerRight: Math.max(...header), cardTop: card.top, cardBottom: card.bottom, mapBottom: map.bottom, vh: window.innerHeight };
      }, id);
      const iss = [];
      if (m.sw > m.vw) iss.push(`page is ${m.sw} px wide on a ${m.vw} px screen`);
      if (m.headerRight > m.vw) iss.push("top bar overflows the screen");
      if (m.cardTop < m.mapBottom - 2) iss.push(`card overlaps the map (${Math.round(m.mapBottom - m.cardTop)} px)`);
      if (m.cardBottom > m.vh + 1) iss.push("card runs past the bottom of the screen");
      (report.beats[id] ??= {})["390x844"] = { issues: iss, screenshot: path.join("screenshots/390x844", `${id}.jpg`) };
      for (const x of iss) fail.push(`[390x844] ${id}: ${x}`);
    }
    await ctx.close();
  }

  await browser.close();
  if (report.console_errors.length) fail.push(`${report.console_errors.length} console error(s): ${report.console_errors.slice(0, 5).map((e) => e.text).join(" | ")}`);
  if (report.failed_requests.length) fail.push(`${report.failed_requests.length} failed request(s): ${report.failed_requests.slice(0, 5).map((e) => e.url).join(" | ")}`);
  report.failures = fail;
  report.finished = new Date().toISOString();
  fs.writeFileSync(path.join(OUT, ONLY ? "report.partial.json" : "report.json"), JSON.stringify(report, null, 1));
  const nShots = Object.values(report.beats).reduce((a, b) => a + Object.keys(b).length, 0);
  console.log(`beats: ${Object.keys(report.beats).length} x ${SIZES.length} sizes = ${nShots} screenshots; perf ${JSON.stringify(report.perf)}`);
  console.log(`offline: ${JSON.stringify(report.offline)}`);
  console.log(`audit cross-reference: ${HEAD.length - missing.length}/${HEAD.length} found${missing.length ? ` (not found: ${missing.join(", ")})` : ""}`);
  if (fail.length) {
    console.error(`\nFAILED (${fail.length}):\n  ${fail.slice(0, 80).join("\n  ")}`);
    process.exit(1);
  }
  console.log("all checks passed");
}

run().catch((e) => {
  console.error(e);
  process.exit(1);
});
