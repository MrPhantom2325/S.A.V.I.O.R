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
 *  - the intro (src/intro), cold, at 1920x1080, 1366x768 and 390x844: screenshots intro-loader,
 *    intro-start, intro-entering; every logo layer inside the logo frame; nothing on the start page
 *    overlaps (and it fits the screen); after Enter the story opens with exactly one active beat
 *    (intro) within 3 s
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
  await page.waitForSelector(`[data-beat="${id}"][data-active]`, { state: "attached", timeout: 15000 });
  await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 25000 }).catch(() => {});
  await page.waitForTimeout(450);
}

/** Page-side: every zone's trail (or, when no trail is drawn for it, the vehicle run a trail would
 *  be drawn from) against the base route drawn for that zone, 10 samples each, screen distance to
 *  the base polyline with the terrain (both projected the same way). Installed as an init script. */
function installRouteCheck() {
  window.__saviorRouteCheck = async (src, region) => {
    const { map, ctx } = window.__savior;
    const data = (sid) => { const dd = map.getSource(sid)?.serialize?.().data; return typeof dd === "object" && dd ? dd.features ?? [] : []; };
    const base = data(src), trail = data("veh-trail");
    const segDist = (p, a, b) => {
      const dx = b.x - a.x, dy = b.y - a.y, L = dx * dx + dy * dy;
      const t = L ? Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / L)) : 0;
      return Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
    };
    const rows = [];
    for (const [z, runs] of Object.entries(ctx.vehicles[region] ?? {})) {
      for (const kind of ["savior", "naive"]) {
        const run = runs[kind];
        const b = run && base.find((f) => f.properties.kind === kind && String(f.properties.zone) === String(z));
        if (!b) continue;
        const lines = b.geometry.type === "MultiLineString" ? b.geometry.coordinates : [b.geometry.coordinates];
        const bp = lines.map((l) => l.map((c) => map.project(c)));
        const key = (c) => `${c[0].toFixed(7)},${c[1].toFixed(7)}`;
        const own = new Set(run.coords.map(key));
        const segs = trail.filter((f) => !!f.properties.dashed === (kind === "naive") && own.has(key(f.geometry.coordinates[0])) && own.has(key(f.geometry.coordinates[1])));
        const pts = segs.length ? segs.map((f) => f.geometry.coordinates[0]) : run.coords;
        let worst = 0, n = 0;
        for (let k = 0; k < 10 && pts.length; k++) {
          const q = map.project(pts[Math.floor((k / 10) * pts.length)]);
          let d = Infinity;
          for (const l of bp) for (let i = 1; i < l.length; i++) d = Math.min(d, segDist(q, l[i - 1], l[i]));
          worst = Math.max(worst, d);
          n++;
        }
        rows.push({ zone: z, kind, from: segs.length ? "trail" : "run", samples: n, worst_px: +worst.toFixed(1) });
      }
    }
    return rows;
  };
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
  // layout: map marks (zone badges, pins, pills) clear of the card; badges and pills don't overlap
  const geo = await page.evaluate((beat) => {
    const r = (el) => (el ? el.getBoundingClientRect().toJSON() : null);
    const card = r(document.querySelector(`[data-beat="${beat}"]`));
    const vis = (el) => !el.closest(".mk[data-hidden]") && el.getClientRects().length > 0 && Number(getComputedStyle(el.closest(".mk") ?? el).opacity) > 0.1;
    const zones = [...document.querySelectorAll(".mk [data-zone-badge] > .zb-dot")].filter(vis).map((el) => {
      const b = el.getBoundingClientRect();
      return [b.left + b.width / 2, b.top + b.height / 2];
    });
    const pills = [...document.querySelectorAll(".mk [data-pill]")].filter(vis).map((el) => ({ text: el.textContent.trim(), ...el.getBoundingClientRect().toJSON() }));
    const stray = document.querySelectorAll("body > div.fixed [data-panel], [data-legend]:not(article [data-legend])").length;
    return { card, zones, pills, stray };
  }, id);
  const inside = (p, rect, pad = 0) => rect && p[0] > rect.left - pad && p[0] < rect.right + pad && p[1] > rect.top - pad && p[1] < rect.bottom + pad;
  const onScreen = (p) => p[0] >= 0 && p[1] >= 56 && p[0] <= w.w && p[1] <= w.h;
  if (geo.stray) issues.push("a chart panel or map key floats outside the card");
  const zs = geo.zones.filter(onScreen);
  for (let i = 0; i < zs.length; i++) {
    for (let j = i + 1; j < zs.length; j++) {
      const d = Math.hypot(zs[i][0] - zs[j][0], zs[i][1] - zs[j][1]);
      if (d < 30) issues.push(`zone badges overlap (${d.toFixed(0)} px apart)`);
    }
    if (inside(zs[i], geo.card, 12)) issues.push("a zone badge is hidden behind the card");
  }
  const pills = geo.pills.filter((p) => onScreen([p.left + p.width / 2, p.top + p.height / 2]));
  for (const p of pills) if (inside([p.left + p.width / 2, p.top + p.height / 2], geo.card, 4)) issues.push(`map label "${p.text}" behind the card`);
  for (let i = 0; i < pills.length; i++) {
    for (let j = i + 1; j < pills.length; j++) {
      const a = pills[i], b = pills[j];
      const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ox > 0 && oy > 0 && ox * oy > 0.5 * Math.min(a.width * a.height, b.width * b.height)) issues.push(`map labels overlap: "${a.text}" / "${b.text}"`);
    }
  }
  const need = { refuge: ["Without the guard", "Safe point"], intro: ["Assam", "Wayanad"], "shortest-trap": ["stopped"], "debris-routes": ["starts on debris"], "cut-off": ["boat / air rescue"] }[id] ?? [];
  for (const t of need) if (!pills.some((p) => p.text.includes(t))) issues.push(`required map label "${t}" not drawn`);
  // Wayanad beats: every HTML mark must sit where the GPU draws its ground point. Not via
  // map.project() (markers are placed with it, so comparing the two proves nothing): a small
  // coloured square is drawn on the terrain at each mark's true location (badge = route start,
  // Puthumala pin = route end, pucks and stop marks at their own points), the HTML marks and the
  // layers drawn above the terrain are hidden, and the frame's pixels are read back from WebGL.
  // A square that cannot be seen means the point is behind a ridge from this camera: a failure.
  // The animated trail is checked against the draped base route at 10 samples (3 px).
  if (["wayanad", "wayanad-model", "ndvi", "runout", "refuge", "debris-routes", "honest-wayanad"].includes(id)) {
    const geoW = await page.evaluate(async () => {
      const { map, ctx } = window.__savior;
      const V = ctx.vehicles.wayanad;
      const wz = Object.keys(V).find((z) => V[z].naive?.stop) ?? Object.keys(V)[0];
      const COLS = [[255, 0, 255], [0, 255, 255], [255, 255, 0], [255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 128, 0], [128, 0, 255]];
      const items = [];
      const anchorPx = (el, anchor, off) => {
        const r = el.getBoundingClientRect();
        return [r.left + r.width / 2 - off.x, (anchor === "bottom" ? r.bottom : r.top + r.height / 2) - off.y];
      };
      for (const m of ctx.marks) {
        if (m.el.dataset.hidden !== undefined) continue;
        let ll = null, anchor = "center";
        const zm = /^wzone-(\d+)$/.exec(m.id);
        if (zm && V[zm[1]]?.savior) ll = V[zm[1]].savior.coords[0];
        if (m.id === "w-safe-new") { ll = V[wz].savior.coords.at(-1); anchor = "bottom"; }
        if (m.id === "w-safe-old") { ll = m.ll; anchor = "bottom"; }
        if (ll) items.push({ id: m.id, ll, dom: anchorPx(m.el, anchor, m.marker.getOffset()) });
      }
      for (const t of ctx.temp) {
        const el = t.getElement();
        const ll = t.getLngLat();
        items.push({ id: el.className.includes("puck") ? "puck" : "stop mark", ll: [ll.lng, ll.lat], dom: anchorPx(el, "center", t.getOffset()) });
      }
      const marks = [];
      // one square per distinct ground point (several marks can share one: badge, blind puck and
      // stop mark at the debris start), about 10 px across at this zoom
      const pts = [];
      for (const it of items) {
        let k = pts.findIndex((q) => Math.abs(q[0] - it.ll[0]) < 2e-6 && Math.abs(q[1] - it.ll[1]) < 2e-6);
        if (k < 0) k = pts.push(it.ll) - 1;
        it.k = k;
      }
      if (pts.length) {
        const mpp = (156543.03 * Math.cos((map.getCenter().lat * Math.PI) / 180)) / 2 ** map.getZoom();
        const d = (5 * mpp) / 111320;
        map.addSource("probe", { type: "geojson", data: { type: "FeatureCollection", features: pts.map((ll, k) => ({ type: "Feature", properties: { k },
          geometry: { type: "Polygon", coordinates: [[[ll[0] - d, ll[1] - d], [ll[0] + d, ll[1] - d], [ll[0] + d, ll[1] + d], [ll[0] - d, ll[1] + d], [ll[0] - d, ll[1] - d]]] } })) } });
        map.addLayer({ id: "probe", type: "fill", source: "probe", paint: { "fill-color": ["match", ["get", "k"], ...COLS.flatMap((c, k) => [k, `rgb(${c.join(",")})`]), "#ffffff"], "fill-opacity": 1 } });
        const hidden = map.getStyle().layers.filter((l) => ["heatmap", "circle", "symbol"].includes(l.type) && map.getLayoutProperty(l.id, "visibility") !== "none").map((l) => l.id);
        hidden.forEach((l) => map.setLayoutProperty(l, "visibility", "none"));
        const markerEls = [...document.querySelectorAll(".maplibregl-marker")];
        markerEls.forEach((e) => (e.style.visibility = "hidden"));
        await new Promise((r) => { map.once("idle", r); map.triggerRepaint(); setTimeout(r, 4000); });
        const found = await new Promise((res) => {
          map.once("render", () => {
            const gl = map.painter.context.gl;
            const ratio = map.getPixelRatio(), H = gl.drawingBufferHeight;
            res(pts.map((ll, k) => {
              const p = map.project(ll), R = 60;
              const x0 = Math.round((p.x - R) * ratio), y0 = Math.round(H - (p.y + R) * ratio), w = Math.round(2 * R * ratio);
              const buf = new Uint8Array(w * w * 4);
              gl.readPixels(x0, y0, w, w, gl.RGBA, gl.UNSIGNED_BYTE, buf);
              const c = COLS[k % COLS.length];
              let sx = 0, sy = 0, n = 0;
              for (let j = 0; j < w; j++) for (let i = 0; i < w; i++) {
                const o = (j * w + i) * 4;
                if (Math.abs(buf[o] - c[0]) + Math.abs(buf[o + 1] - c[1]) + Math.abs(buf[o + 2] - c[2]) < 60) { sx += i; sy += j; n++; }
              }
              return n >= 4 ? [(x0 + sx / n) / ratio, (H - (y0 + sy / n)) / ratio] : null;
            }));
          });
          map.triggerRepaint();
        });
        markerEls.forEach((e) => (e.style.visibility = ""));
        hidden.forEach((l) => map.setLayoutProperty(l, "visibility", "visible"));
        map.removeLayer("probe");
        map.removeSource("probe");
        items.forEach((it) => {
          const g = found[it.k];
          const onScreen = it.dom[0] > 0 && it.dom[1] > 56 && it.dom[0] < window.innerWidth && it.dom[1] < window.innerHeight;
          marks.push({ id: it.id, gpu: g ? g.map(Math.round) : null, dpx: g ? +Math.hypot(it.dom[0] - g[0], it.dom[1] - g[1]).toFixed(1) : null, x: Math.round(it.dom[0]), y: Math.round(it.dom[1]), onScreen });
        });
      }
      // the refuge arrow: its head (recoloured for one frame) must touch the new safe point's pin
      let arrow = null;
      const pin = ctx.marks.find((m) => m.id === "w-safe-new" && m.el.dataset.hidden === undefined);
      if (map.getLayer("w-move-head") && map.getPaintProperty("w-move-head", "fill-opacity") > 0 && pin) {
        const at = anchorPx(pin.el, "bottom", pin.marker.getOffset());
        const col = map.getPaintProperty("w-move-head", "fill-color");
        // no paint transition: the draped terrain texture is refreshed on a change, not during a transition
        map.setPaintProperty("w-move-head", "fill-color-transition", { duration: 0, delay: 0 });
        map.setPaintProperty("w-move-head", "fill-color", "rgb(255,0,128)");
        const markerEls = [...document.querySelectorAll(".maplibregl-marker")];
        markerEls.forEach((e) => (e.style.visibility = "hidden"));
        await new Promise((r) => { map.once("idle", r); map.triggerRepaint(); setTimeout(r, 4000); });
        arrow = await new Promise((res) => {
          map.once("render", () => {
            const gl = map.painter.context.gl;
            const ratio = map.getPixelRatio(), H = gl.drawingBufferHeight, R = 80;
            const x0 = Math.round((at[0] - R) * ratio), y0 = Math.round(H - (at[1] + R) * ratio), w = Math.round(2 * R * ratio);
            const buf = new Uint8Array(w * w * 4);
            gl.readPixels(x0, y0, w, w, gl.RGBA, gl.UNSIGNED_BYTE, buf);
            let best = null, n = 0;
            for (let j = 0; j < w; j++) for (let i = 0; i < w; i++) {
              const o = (j * w + i) * 4;
              if (Math.abs(buf[o] - 255) + buf[o + 1] + Math.abs(buf[o + 2] - 128) < 60) {
                n++;
                const d = Math.hypot((x0 + i) / ratio - at[0], (H - (y0 + j)) / ratio - at[1]);
                if (best == null || d < best) best = d;
              }
            }
            res({ head_px: n, tip_to_pin_px: best == null ? null : +best.toFixed(1), pin: at.map(Math.round) });
          });
          map.triggerRepaint();
        });
        markerEls.forEach((e) => (e.style.visibility = ""));
        map.setPaintProperty("w-move-head", "fill-color", col);
      }
      // trail (or the vehicle run a trail is drawn from) vs the draped base route, every zone
      const routes = await window.__saviorRouteCheck("w-routes", "wayanad");
      return { marks, routes, arrow };
    });
    for (const m of geoW.marks) {
      if (!m.onScreen) continue;
      if (m.dpx == null) issues.push(`${m.id}: its ground point is not visible (behind a ridge from this camera)`);
      else if (m.dpx > 6) issues.push(`${m.id} is ${m.dpx} px from where its point is drawn (> 6 px)`);
    }
    for (const r of geoW.routes) if (r.worst_px > 3) issues.push(`zone ${r.zone} ${r.kind}: ${r.from} ${r.worst_px} px off the draped route (> 3 px)`);
    if (id === "refuge") {
      if (!geoW.arrow) issues.push("refuge: the arrowhead is not drawn");
      else if (geoW.arrow.tip_to_pin_px == null || geoW.arrow.tip_to_pin_px > 6) issues.push(`refuge: arrowhead ${geoW.arrow.tip_to_pin_px} px from the Puthumala pin (> 6 px)`);
      for (const need of ["w-safe-old", "w-safe-new"]) {
        const m = geoW.marks.find((x) => x.id === need);
        if (!m || !(m.x > (geo.card?.right ?? 0) && m.y > 56 && m.x < w.w && m.y < w.h)) issues.push(`refuge: ${need} not in the frame clear of the card`);
      }
    }
    (report.checks.wayanad_geometry ??= {})[`${id}@${w.tag ?? w.w}`] = geoW;
  }
  // Assam routing beats: the same trail/base check for every zone
  if (["shortest-trap", "savior-route", "all-zones", "trade-off"].includes(id)) {
    const routes = await page.evaluate(() => window.__saviorRouteCheck("a-routes", "assam"));
    for (const r of routes) if (r.worst_px > 3) issues.push(`zone ${r.zone} ${r.kind}: ${r.from} ${r.worst_px} px off the drawn route (> 3 px)`);
    (report.checks.route_geometry ??= {})[`${id}@${w.tag ?? w.w}`] = routes;
  }
  return { issues, numbers: nums.length, zones: zs.length, labels: pills.length };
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
    await ctx.addInitScript(installRouteCheck);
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

  // ---- animated pass (what a viewer sees: flights, the terrain rising, the refuge arrow): step
  // with the keyboard from what-if through the Wayanad chapter; marks, arrow and routes on the GPU
  if (!ONLY) {
    const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
    await ctx.addInitScript(installRouteCheck);
    const page = await ctx.newPage();
    watch(page, "animated");
    await page.goto(`${BASE}/?mute=1&intro=0#what-if`, { waitUntil: "load" });
    await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 30000 }).catch(() => {});
    const all = await page.$$eval("[data-beat]", (els) => els.map((e) => e.getAttribute("data-beat")));
    const anim = {};
    for (let i = all.indexOf("what-if") + 1; i <= all.indexOf("debris-routes"); i++) {
      const id = all[i];
      await page.evaluate(() => (window.__saviorSettled = false));
      await page.keyboard.press("ArrowRight");
      await page.waitForSelector(`[data-beat="${id}"][data-active]`, { state: "attached", timeout: 15000 });
      await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 30000 }).catch(() => {});
      await page.waitForTimeout(600);
      const res = await checkBeat(page, id, { w: 1920, h: 1080, tag: "animated" });
      anim[id] = res.issues;
      for (const msg of res.issues) fail.push(`animated ${id}: ${msg}`);
    }
    report.checks.animated_wayanad = anim;
    await ctx.close();
  }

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
  // ---- the intro: loader -> start page -> Enter, cold, at three sizes
  if (!ONLY) {
    report.checks.intro = {};
    for (const [w, h, mobile] of [[1920, 1080, false], [1366, 768, false], [390, 844, true]]) {
      const tag = `${w}x${h}`;
      const dir = path.join(OUT, tag);
      fs.mkdirSync(dir, { recursive: true });
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, ...(mobile ? { deviceScaleFactor: 2, isMobile: true, hasTouch: true } : { deviceScaleFactor: 1 }) });
      const page = await ctx.newPage();
      watch(page, `intro ${tag}`);
      const issues = [];
      await page.goto(`${BASE}/?mute=1`, { waitUntil: "load" });
      await page.waitForTimeout(2200);
      await page.screenshot({ path: path.join(dir, "intro-loader.jpg"), quality: 80, type: "jpeg" });
      await page.waitForSelector('[data-gate="start"]', { timeout: 30000 }).catch(() => issues.push("the start page did not appear within 30 s"));
      await page.waitForTimeout(1800); // the start page's staggered entrance
      const geo = await page.evaluate(() => {
        const R = (el) => el.getBoundingClientRect();
        const frame = R(document.querySelector("[data-logo-frame]"));
        const outside = [...document.querySelectorAll("[data-layer]")].filter((el) => {
          const r = R(el);
          return r.left < frame.left - 1 || r.top < frame.top - 1 || r.right > frame.right + 1 || r.bottom > frame.bottom + 1;
        }).map((el) => el.getAttribute("data-layer"));
        const items = [...document.querySelectorAll("[data-start-page] > .S")].map((el) => ({ cls: el.className, r: R(el).toJSON() }));
        const overlaps = [];
        const all = [{ cls: "logo", r: frame.toJSON() }, ...items];
        for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
          const a = all[i].r, b = all[j].r;
          const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          if (ox > 1 && oy > 1) overlaps.push(`${all[i].cls} / ${all[j].cls}`);
        }
        const off = items.filter((it) => it.r.top < 0 || it.r.bottom > window.innerHeight + 1 || it.r.left < 0 || it.r.right > window.innerWidth + 1).map((it) => it.cls);
        return { layers: document.querySelectorAll("[data-layer]").length, outside, overlaps, off, logo_w: Math.round(frame.width) };
      });
      if (geo.layers !== 13) issues.push(`${geo.layers} logo layers drawn (13 expected)`);
      for (const k of geo.outside) issues.push(`logo layer ${k} outside the logo frame`);
      for (const o of geo.overlaps) issues.push(`start page overlap: ${o}`);
      for (const o of geo.off) issues.push(`start page item off screen: ${o}`);
      await page.screenshot({ path: path.join(dir, "intro-start.jpg"), quality: 80, type: "jpeg" });
      const t0 = Date.now();
      await page.keyboard.press("Enter");
      await page.waitForTimeout(700);
      await page.screenshot({ path: path.join(dir, "intro-entering.jpg"), quality: 80, type: "jpeg" });
      const open = await page.waitForFunction(() => document.querySelector("[data-intro-app]")?.getAttribute("data-intro-app") === "app"
        && document.querySelectorAll("[data-beat][data-active]").length === 1 && !!document.querySelector('[data-beat="intro"][data-active]'), null, { timeout: Math.max(100, 3000 - (Date.now() - t0)) })
        .then(() => Date.now() - t0).catch(() => null);
      if (open == null) issues.push("after Enter the story did not open on the intro beat within 3 s");
      report.checks.intro[tag] = { ...geo, open_ms: open, issues };
      for (const msg of issues) fail.push(`intro ${tag}: ${msg}`);
      console.log(`intro ${tag}: ${issues.length ? issues.join("; ") : `ok (story open ${open} ms after Enter)`}`);
      await ctx.close();
    }
  }



  await browser.close();
  if (report.console_errors.length) fail.push(`${report.console_errors.length} console error(s): ${report.console_errors.slice(0, 5).map((e) => e.text).join(" | ")}`);
  if (report.failed_requests.length) fail.push(`${report.failed_requests.length} failed request(s): ${report.failed_requests.slice(0, 5).map((e) => e.url).join(" | ")}`);
  report.failures = fail;
  report.finished = new Date().toISOString();
  // keep the sections written by --perf and --live
  try {
    const prev = JSON.parse(fs.readFileSync(path.join(OUT, "report.json"), "utf8"));
    if (!ONLY) for (const k of ["perf_transitions", "live", "scroll", "framescan"]) if (prev[k]) report[k] = prev[k];
  } catch { /* no earlier report */ }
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

// ------------------------------------------------------------------ --perf
/**
 * Step through the story with the arrow key (animations on, sound muted) and record
 * requestAnimationFrame deltas from the key press until the scene settles. Per transition:
 * p50 / p95 / max frame time and frames over 33 ms. Merged into screenshots/report.json.
 * Fails when any transition's p95 exceeds 33 ms.
 */
async function runPerf() {
  const tag = process.env.PERF_TAG || "current";
  // PERF_HEADED=1: a real window on this machine's GPU. PERF_UNCAPPED=1: no vsync / frame-rate cap,
  // so a frame's delta is its real cost (capped runs report 16.7 ms for every frame that makes vsync).
  const headed = process.env.PERF_HEADED === "1", uncapped = process.env.PERF_UNCAPPED === "1";
  const browser = await chromium.launch({
    headless: !headed,
    // a covered or unfocused window is throttled by Chrome on macOS: keep it rendering at full rate
    args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist", "--window-size=1920,1170",
      "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
      ...(uncapped ? ["--disable-gpu-vsync", "--disable-frame-rate-limit"] : [])],
  });
  const rows = [];
  // the intro's Enter transition (start page -> story), on a fresh page with the intro on
  if ((process.env.PERF_START || "intro") === "intro") {
    const ictx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
    const ip = await ictx.newPage();
    watch(ip, "perf intro");
    await ip.goto(`${BASE}/?mute=1`, { waitUntil: "load" });
    await ip.waitForSelector('[data-gate="start"]', { timeout: 30000 });
    await ip.waitForTimeout(2500);
    await ip.evaluate(() => {
      const d = (window.__perf = { t: [], last: performance.now(), on: true });
      const tick = (now) => {
        if (!d.on) return;
        d.t.push(now - d.last);
        d.last = now;
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    const t0 = Date.now();
    await ip.keyboard.press("Enter");
    await ip.waitForFunction(() => !document.querySelector(".intro"), null, { timeout: 10000 }).catch(() => {});
    const t = await ip.evaluate(() => {
      window.__perf.on = false;
      return window.__perf.t.slice(1);
    });
    const sorted = [...t].sort((a, b) => a - b);
    const q = (f) => (sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(f * sorted.length))] : 0);
    rows.push({ from: "start-page", to: "intro (Enter transition)", frames: t.length, ms: Date.now() - t0, p50: +q(0.5).toFixed(1), p95: +q(0.95).toFixed(1),
      max: +(sorted.at(-1) ?? 0).toFixed(1), dropped: t.filter((x) => x > 33).length, over50: t.filter((x) => x > 50).length });
    process.stdout.write(`Enter transition: p95 ${rows[0].p95} ms, max ${rows[0].max} ms, dropped ${rows[0].dropped}/${rows[0].frames}\n`);
    await ictx.close();
  }
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  const page = await ctx.newPage();
  watch(page, "perf");
  const start = process.env.PERF_START || "intro";
  await page.goto(`${BASE}/?mute=1&intro=0&replay#${start}`, { waitUntil: "load" });
  await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
  await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(1500);
  const ids = await page.$$eval("[data-beat]", (els) => els.map((e) => e.getAttribute("data-beat")));
  const i0 = Math.max(0, ids.indexOf(start));
  const iEnd = process.env.PERF_STEPS ? Math.min(ids.length - 1, i0 + Number(process.env.PERF_STEPS)) : ids.length - 1;
  for (let i = i0; i < iEnd; i++) {
    await page.evaluate(() => {
      window.__saviorSettled = false;
      const d = (window.__perf = { t: [], last: performance.now(), on: true });
      const tick = (now) => {
        if (!d.on) return;
        d.t.push(now - d.last);
        d.last = now;
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
    await page.keyboard.press("ArrowRight");
    const t0 = Date.now();
    await page.waitForSelector(`[data-beat="${ids[i + 1]}"][data-active]`, { state: "attached", timeout: 15000 });
    await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 20000 }).catch(() => {});
    await page.waitForTimeout(300);
    const t = await page.evaluate(() => {
      window.__perf.on = false;
      return window.__perf.t.slice(1);
    });
    const sorted = [...t].sort((a, b) => a - b);
    const q = (f) => (sorted.length ? sorted[Math.min(sorted.length - 1, Math.floor(f * sorted.length))] : 0);
    rows.push({
      from: ids[i], to: ids[i + 1], frames: t.length, ms: Date.now() - t0,
      p50: +q(0.5).toFixed(1), p95: +q(0.95).toFixed(1), max: +(sorted.at(-1) ?? 0).toFixed(1),
      dropped: t.filter((x) => x > 33).length, over50: t.filter((x) => x > 50).length,
    });
    process.stdout.write(`${ids[i]} -> ${ids[i + 1]}: p95 ${rows.at(-1).p95} ms, max ${rows.at(-1).max} ms, dropped ${rows.at(-1).dropped}\n`);
  }
  await browser.close();
  const file = path.join(OUT, "report.json");
  let rep = {};
  try { rep = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* first run */ }
  rep.perf_transitions ??= {};
  rep.perf_transitions[tag] = { measured: new Date().toISOString(), viewport: "1920x1080", headed, uncapped, base: BASE, rows,
    slowest: [...rows].sort((a, b) => b.p95 - a.p95).slice(0, 5) };
  fs.mkdirSync(OUT, { recursive: true });
  fs.writeFileSync(file, JSON.stringify(rep, null, 1));
  const bad = rows.filter((r) => r.p95 > 33);
  console.log(`\nslowest 5 (p95):\n${rep.perf_transitions[tag].slowest.map((r) => `  ${r.from} -> ${r.to}: p95 ${r.p95}, max ${r.max}, dropped ${r.dropped}/${r.frames}`).join("\n")}`);
  if (report.console_errors.length) console.error(`console errors: ${report.console_errors.map((e) => e.text).join(" | ")}`);
  if (bad.length) {
    console.error(`FAILED: p95 > 33 ms on ${bad.length} transition(s)`);
    process.exit(1);
  }
  console.log("perf: all transitions p95 <= 33 ms");
}

// ------------------------------------------------------------------ --live
/**
 * With story/live_server.py running: the live API must reproduce the recorded scenes (same zone ids,
 * routes within 1 m, same cut-off zones, same safe points), and the live beat must draw everything
 * the recorded beats show, in live mode and in the replay. Merged into screenshots/report.json.
 */
async function runLive() {
  const API = (process.env.API_URL || "http://127.0.0.1:5001").replace(/\/$/, "");
  const rec = (p) => JSON.parse(fs.readFileSync(path.join(REPO, "story", "data", p), "utf8"));
  const hav = (a, b) => {
    const r = Math.PI / 180, dl = (b[1] - a[1]) * r, dn = (b[0] - a[0]) * r;
    const h = Math.sin(dl / 2) ** 2 + Math.cos(a[1] * r) * Math.cos(b[1] * r) * Math.sin(dn / 2) ** 2;
    return 2 * 6371000 * Math.asin(Math.sqrt(h));
  };
  const out = { api: API, parity: {}, browser: {} };
  const scenes = [["sar_assam_model", "assam"], ["ls_wayanad_in_2024", "wayanad"]];
  const api = {};
  for (const [key, kind] of scenes) {
    const r = await fetch(`${API}/api/flood?city=${key}`).catch((e) => ({ ok: false, statusText: String(e) }));
    if (!r.ok) {
      fail.push(`live: API not reachable for ${key} (${r.statusText}); start story/live_server.py`);
      continue;
    }
    const a = (api[kind] = await r.json());
    const zones = rec(`${kind}/zones.geojson`).features;
    const routes = rec(`${kind}/routes.geojson`).features.filter((f) => f.properties.kind === "savior");
    const ids = (fs_) => fs_.map((f) => Number(f.properties.zone)).sort((x, y) => x - y);
    const zSame = JSON.stringify(ids(a.zones.features)) === JSON.stringify(ids(zones));
    let maxM = 0, nRoutes = 0, routeMismatch = [];
    for (const f of a.routes.features) {
      const z = Number(f.properties.zone);
      const g = routes.find((x) => Number(x.properties.zone) === z);
      if (!g || g.geometry.coordinates.length !== f.geometry.coordinates.length) { routeMismatch.push(z); continue; }
      nRoutes++;
      f.geometry.coordinates.forEach((c, i) => (maxM = Math.max(maxM, hav(c, g.geometry.coordinates[i]))));
    }
    if (a.routes.features.length !== routes.length) routeMismatch.push(`count ${a.routes.features.length} vs ${routes.length}`);
    const cutApi = a.summary.filter((s) => s.route && s.route.reachable === false).map((s) => s.zone).sort();
    const cutRec = zones.filter((f) => f.properties.cut_off).map((f) => f.properties.zone).sort();
    const usedNames = new Set(a.routes.features.map((f) => f.properties.safe_name));
    const safeApi = a.city.safe_points.filter((p) => usedNames.has(p.name));
    const safeRec = rec(`${kind}/safe_points.geojson`).features.filter((f) => (kind === "assam" ? f.properties.used : f.properties.role === "with_guard"));
    const safeOk = safeApi.length === safeRec.length && safeApi.every((p) => safeRec.some((f) => hav([p.lon, p.lat], f.geometry.coordinates) < 1));
    out.parity[kind] = { zone_ids_equal: zSame, routes_compared: nRoutes, route_max_offset_m: +maxM.toFixed(3), route_mismatch: routeMismatch,
      cut_off_api: cutApi, cut_off_recorded: cutRec, safe_points_equal: safeOk };
    if (!zSame) fail.push(`live ${kind}: zone ids differ from the recorded scene`);
    if (routeMismatch.length || maxM > 1) fail.push(`live ${kind}: routes differ from the recorded scene (max ${maxM.toFixed(2)} m, ${routeMismatch.join(", ")})`);
    if (JSON.stringify(cutApi) !== JSON.stringify(cutRec)) fail.push(`live ${kind}: cut-off zones differ`);
    if (!safeOk) fail.push(`live ${kind}: safe points differ`);
  }
  // browser: the live beat draws the Wayanad and Assam scenes completely, live and replayed
  const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"] });
  const dir = path.join(OUT, "live");
  fs.mkdirSync(dir, { recursive: true });
  for (const mode of ["live", "replay"]) {
    const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
    const page = await ctx.newPage();
    watch(page, `live-${mode}`);
    await page.goto(`${BASE}/?static&mute=1${mode === "replay" ? "&replay" : ""}#live`, { waitUntil: "load" });
    await page.waitForFunction(() => !!window.__savior, null, { timeout: 20000 });
    await page.waitForSelector(`[data-live="${mode}"]`, { timeout: 15000 }).catch(() => fail.push(`live ${mode}: the beat did not reach ${mode} mode`));
    for (const [key, kind] of [scenes[1], scenes[0]]) {
      await page.evaluate(() => (window.__saviorSettled = false));
      await page.selectOption("[data-live-scene]", key);
      await page.click("[data-live-run]").catch(() => {}); // picking a scene only selects it; Run runs it
      await page.waitForSelector(`[data-live-done="${key}"]`, { timeout: 30000 }).catch(() => {});
      await page.waitForFunction(() => window.__saviorSettled === true, null, { timeout: 30000 }).catch(() => {});
      await page.waitForTimeout(800);
      const st = await page.evaluate((k) => {
        const { map } = window.__savior;
        const op = (id, prop) => (map.getLayer(id) ? Number(map.getPaintProperty(id, prop)) : 0);
        const vis = (sel) => [...document.querySelectorAll(sel)].filter((el) => !el.closest(".mk[data-hidden]") && el.getClientRects().length).length;
        return {
          badges: vis(".mk [data-zone-badge]"), cut_badges: vis(".mk .zb-cut"), safe_pins: vis(".mk .pin:not(.pin-old)"), old_pin: vis(".mk .pin-old"),
          terrain: !!map.getTerrain(),
          slides: op("w-slides-strict", "fill-opacity"), blocked: op("w-blocked", "line-opacity"), runout: op("w-runout-cells-0", "circle-opacity"),
          w_routes: op("w-route-core", "line-opacity"), a_routes: op("a-route-core", "line-opacity"), water: op("a-water", "raster-opacity"),
          done: !!document.querySelector(`[data-live-done="${k}"]`),
        };
      }, key);
      await page.screenshot({ path: path.join(dir, `${mode}_${kind}.jpg`), type: "jpeg", quality: 72 });
      const need = kind === "wayanad"
        ? { done: st.done, badges: st.badges >= 2, safe_pin: st.safe_pins >= 1, old_pin: st.old_pin >= 1, terrain: st.terrain, slides: st.slides > 0, blocked: st.blocked > 0, runout: st.runout > 0, routes: st.w_routes > 0 }
        : { done: st.done, badges: st.badges >= 7, cut_badge: st.cut_badges >= 1, safe_pin: st.safe_pins >= 1, routes: st.a_routes > 0, water: st.water > 0, flat: !st.terrain };
      out.browser[`${mode}_${kind}`] = { ...st, checks: need };
      for (const [k, ok] of Object.entries(need)) if (!ok) fail.push(`live ${mode} ${kind}: ${k} missing`);
    }
    await ctx.close();
  }
  await browser.close();
  const file = path.join(OUT, "report.json");
  let rep = {};
  try { rep = JSON.parse(fs.readFileSync(file, "utf8")); } catch { /* first run */ }
  rep.live = { ...out, console_errors: report.console_errors, failed_requests: report.failed_requests, failures: fail, measured: new Date().toISOString() };
  fs.writeFileSync(file, JSON.stringify(rep, null, 1));
  console.log(JSON.stringify(out, null, 1));
  if (report.console_errors.length) fail.push(`${report.console_errors.length} console error(s): ${report.console_errors.slice(0, 3).map((e) => e.text).join(" | ")}`);
  if (fail.length) {
    console.error(`\nFAILED (${fail.length}):\n  ${fail.join("\n  ")}`);
    process.exit(1);
  }
  console.log("live: API parity and live/replay drawing passed");
}

const MODE = process.argv.includes("--perf") ? runPerf : process.argv.includes("--live") ? runLive : run;
MODE().catch((e) => {
  console.error(e);
  process.exit(1);
});
