#!/usr/bin/env node
/*
 * verify_story.cjs - Phase 3 check of the S.A.V.I.O.R story page with Playwright.
 *
 *   cd story && python -m http.server 8765 &                         # the page
 *   (optional) Clustering/.venv/bin/python story/live_server.py &    # live demo on :5001
 *   NODE_PATH=/path/to/node_modules node story/tools/verify_story.cjs [--base http://127.0.0.1:8765] [--live-only]
 *
 * Steps through every beat at 1920x1080 and saves story/screenshots/NN_<step>.jpg, then
 *  - collects console errors, page errors and failed requests,
 *  - cross-checks every rendered [data-m] number against data/metrics.json,
 *  - lists TODO badges and searches the visible text for out-of-scope words,
 *  - repeats the walk with all non-localhost requests blocked (offline) and with
 *    prefers-reduced-motion, and writes story/screenshots/report.json.
 * If the live server answers on :5001, the live step is captured with a clicked zone and
 * also saved as data/live_fallback.jpg (the recorded run shown when the server is down).
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const STORY = path.resolve(__dirname, '..');
const OUT = path.join(STORY, 'screenshots');
const args = process.argv.slice(2);
const bi = args.indexOf('--base');
const BASE = bi >= 0 && args[bi + 1] ? args[bi + 1] : 'http://127.0.0.1:8765';
const LIVE_ONLY = args.includes('--live-only');
const METRICS = JSON.parse(fs.readFileSync(path.join(STORY, 'data', 'metrics.json'), 'utf8')).metrics;
const VIEW = { width: 1920, height: 1080 };
const SLOW = { w6: 4200, a2: 2600, w2: 2600, pipeline: 2600 };
const sleep = ms => new Promise(r => setTimeout(r, ms));

function expected(id, withUnit) {
  const m = METRICS[id];
  if (!m || m.status === 'TODO' || m.value === null) return 'TODO';
  let s = m.display != null ? m.display : String(m.value);
  if (withUnit && m.unit) s += (m.unit === '%' ? '' : ' ') + m.unit;
  return s;
}

async function walk(browser, { label, offline = false, reduced = false, shots = false, subset = null, prefix = '' }) {
  const ctx = await browser.newContext({ viewport: VIEW, deviceScaleFactor: 1, reducedMotion: reduced ? 'reduce' : 'no-preference' });
  const errors = [], failed = [], external = new Set();
  if (offline) {
    await ctx.route(url => !/^https?:\/\/(127\.0\.0\.1|localhost)(:|\/)/.test(url.toString()), r => r.abort('internetdisconnected'));
  }
  const page = await ctx.newPage();
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push(`pageerror: ${e.message}`));
  page.on('requestfailed', r => failed.push(`${r.url()} (${r.failure() && r.failure().errorText})`));
  page.on('request', r => { const u = r.url(); if (!u.startsWith(BASE) && !u.startsWith('data:')) external.add(u.split('?')[0]); });

  const t0 = Date.now();
  await page.goto(`${BASE}/index.html`, { waitUntil: 'load' });
  await page.waitForFunction(() => window.STORY && window.STORY.current === 0, null, { timeout: 15000 });
  const tReady = Date.now() - t0;
  const nav = await page.evaluate(() => {
    const n = performance.getEntriesByType('navigation')[0];
    return { domContentLoaded: Math.round(n.domContentLoadedEventEnd), load: Math.round(n.loadEventEnd) };
  });

  const ids = await page.evaluate(() => window.STORY.steps.map(s => s.dataset.step));
  const stepsOut = [];
  for (let i = 0; i < ids.length; i++) {
    if (LIVE_ONLY && ids[i] !== 'live') continue;
    await page.evaluate(k => window.STORY.go(k), i);
    await sleep(reduced ? 700 : (SLOW[ids[i]] || 2300));
    if (ids[i] === 'live') await sleep(reduced ? 1500 : 3000);
    const st = { i, id: ids[i] };
    if (ids[i] === 'live') st.live = await page.evaluate(() => document.querySelector('#live-status').textContent);
    if (subset && subset.includes(ids[i])) {
      const f = `${prefix}${String(i).padStart(2, '0')}_${ids[i]}.jpg`;
      await page.screenshot({ path: path.join(OUT, f), type: 'jpeg', quality: 82 });
      st.file = `story/screenshots/${f}`;
    }
    if (shots) {
      const off = ids[i] === 'live' && !/Connected/.test(st.live) ? '_server_off' : '';
      const f = `${String(i).padStart(2, '0')}_${ids[i]}${off}.jpg`;
      if (ids[i] === 'live' && /Connected/.test(st.live)) {
        await page.evaluate(() => {                     // click the first zone to draw its live route
          const routed = new Set((window.STORY.live.routes.features || []).map(f => f.properties.zone));
          let done = false;
          window.STORY.LY.live.layer.eachLayer(l => {
            if (done || !l.eachLayer) return;
            l.eachLayer(z => {
              const p = z.feature && z.feature.properties;
              if (!done && p && p.tier && routed.has(p.zone)) { z.fire('click'); done = true; }
            });
          });
        });
        await sleep(2200);
        st.live_info = await page.evaluate(() => document.querySelector('#live-info').textContent);
        await page.screenshot({ path: path.join(STORY, 'data', 'live_fallback.jpg'), type: 'jpeg', quality: 80 });
      }
      await page.screenshot({ path: path.join(OUT, f), type: 'jpeg', quality: 82 });
      st.file = `story/screenshots/${f}`;
    }
    stepsOut.push(st);
  }

  const rendered = await page.evaluate(() => Array.from(document.querySelectorAll('[data-m]'))
    .map(e => ({ id: e.dataset.m, unit: e.hasAttribute('data-u'), text: e.textContent })));
  const mismatches = rendered.filter(r => r.text !== expected(r.id, r.unit)).map(r => ({ ...r, expected: expected(r.id, r.unit) }));
  const jsNumbers = await page.evaluate(() => document.querySelectorAll('[data-mh]').length);
  const todos = await page.evaluate(() => Array.from(document.querySelectorAll('.todo')).map(t => (t.title || '').split(':')[0]).filter(Boolean));
  const bodyText = await page.evaluate(() => document.body.innerText);
  const forbidden = bodyText.match(/\b(uav|uavs|drone|drones)\b/gi) || [];
  await ctx.close();
  return { label, ready_ms: tReady, nav, steps: stepsOut, console_errors: errors, failed_requests: failed,
           external_requests: [...external], rendered_numbers: rendered.length, js_built_numbers: jsNumbers,
           metric_mismatches: mismatches, todo_ids: [...new Set(todos)], forbidden_words: forbidden };
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const report = {};
  report.main = await walk(browser, { label: 'online, 1920x1080', shots: true });
  if (!LIVE_ONLY) {
    report.offline = await walk(browser, { label: 'offline (non-localhost requests blocked)', offline: true,
      subset: ['hero', 'a2', 'a8', 'a10', 'w6', 'w7'], prefix: 'offline_' });
    report.reduced_motion = await walk(browser, { label: 'prefers-reduced-motion', reduced: true });
  }
  await browser.close();
  fs.writeFileSync(path.join(OUT, LIVE_ONLY ? 'report_live.json' : 'report.json'), JSON.stringify(report, null, 1));
  for (const r of Object.values(report)) {
    console.log(`\n== ${r.label}: ready ${r.ready_ms} ms (DCL ${r.nav.domContentLoaded} ms, load ${r.nav.load} ms), ${r.steps.length} steps`);
    console.log(`   console errors: ${r.console_errors.length}${r.console_errors.length ? '\n     ' + r.console_errors.slice(0, 8).join('\n     ') : ''}`);
    console.log(`   failed requests: ${r.failed_requests.length}${r.failed_requests.length ? '\n     ' + r.failed_requests.slice(0, 8).join('\n     ') : ''}`);
    console.log(`   external requests: ${r.external_requests.join(', ') || 'none'}`);
    console.log(`   numbers: ${r.rendered_numbers} [data-m] + ${r.js_built_numbers} JS-built; mismatches vs metrics.json: ${r.metric_mismatches.length}`);
    if (r.metric_mismatches.length) console.log('     ' + JSON.stringify(r.metric_mismatches.slice(0, 5)));
    console.log(`   TODO badges: ${r.todo_ids.join(', ') || 'none'}; out-of-scope words: ${r.forbidden_words.length}`);
  }
  const live = report.main.steps.find(s => s.id === 'live');
  if (live) console.log(`\nlive step: ${live.live}${live.live_info ? ' | ' + live.live_info : ''}`);
})().catch(e => { console.error(e); process.exit(1); });
