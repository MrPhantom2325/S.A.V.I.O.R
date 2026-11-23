/* S.A.V.I.O.R story page.
 * Every number shown comes from data/metrics.json (window.STORY_METRICS); a missing or
 * unverified value renders as an amber TODO badge. Map layers come from data/ (built by
 * story/build_story_data.py). No network access is needed except the optional basemap
 * tiles and the optional live API on localhost. */
(() => {
  'use strict';
  const REDUCED = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const M = (window.STORY_METRICS || {}).metrics || {};
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const C = {
    flood: '#5aaeff', slide: '#d08a4b', savior: '#22a08b', naive: '#9a62cf', danger: '#ff4b4b',
    road: '#6f8296', tier: { Critical: '#e31a1c', High: '#fd8d3c', Moderate: '#fecc5c', Low: '#ffffb2' },
  };

  /* ------------------------------------------------------------------ metrics */
  function srcText(m) {
    const s = m.source || {};
    const parts = [];
    if (s.path) parts.push(s.path + (s.line ? ':' + s.line : ''));
    if (s.command) parts.push(s.command);
    if (s.url) parts.push(s.url);
    return parts.join(' · ') || 'metrics.json';
  }
  function srcShort(m) {
    const s = m.source || {};
    if (s.path) return s.path + (s.line ? ':' + s.line : '');
    return s.command ? 'computed by story/build_story_data.py' : (s.url || 'metrics.json');
  }
  const ok = id => !!(M[id] && M[id].status !== 'TODO' && M[id].value !== null);
  function fmt(m, unit) {
    let s = m.display != null ? m.display : String(m.value);
    if (unit && m.unit) s += (m.unit === '%' ? '' : ' ') + m.unit;
    return s;
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
  function badge(id) {
    const b = document.createElement('span');
    b.className = 'todo';
    b.textContent = 'TODO';
    b.title = `${id}: ${(M[id] && M[id].note) || 'value not available - see metrics.json'}`;
    return b;
  }
  /** HTML for a metric (or a TODO badge), for strings built in JS. */
  function mh(id, unit) {
    if (!ok(id)) return badge(id).outerHTML;
    const m = M[id];
    return `<span data-mh title="${esc(`${m.label} — ${srcText(m)}`)}">${esc(fmt(m, unit))}</span>`;
  }
  const mt = (id, unit) => (ok(id) ? fmt(M[id], unit) : 'TODO');
  function fillMetrics(root = document) {
    for (const el of $$('[data-m]', root)) {
      const id = el.dataset.m;
      if (!ok(id)) { el.replaceWith(badge(id)); continue; }
      const m = M[id];
      el.textContent = fmt(m, el.hasAttribute('data-u'));
      el.title = `${m.label} — ${srcText(m)}${m.note ? '\n' + m.note : ''}`;
    }
  }

  /* ------------------------------------------------------------------ map */
  const map = L.map('map', { zoomSnap: 0.25, scrollWheelZoom: false, zoomControl: true, attributionControl: true });
  map.attributionControl.setPrefix(false);
  map.zoomControl.setPosition('topright');
  [['basemap', 150], ['imgPre', 210], ['imgPost', 220], ['overlay', 300], ['roads', 350], ['zones', 420],
   ['routes', 460], ['danger', 470], ['points', 620]].forEach(([n, z]) => { map.createPane(n).style.zIndex = z; });
  map.getPane('roads').style.pointerEvents = 'none';
  map.getPane('danger').style.pointerEvents = 'none';
  map.setView([20, 85], 5);

  // python -m http.server only queues 5 pending connections, so a burst of parallel fetches
  // can be reset: keep at most 4 in flight and retry a failed fetch twice.
  let inflight = 0;
  const waiting = [];
  function limited(fn) {
    return new Promise((resolve, reject) => {
      const run = () => {
        inflight++;
        fn().then(resolve, reject).finally(() => { inflight--; if (waiting.length) waiting.shift()(); });
      };
      if (inflight < 4) run(); else waiting.push(run);
    });
  }
  const fetchJSON = url => fetch(url).then(r => { if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`); return r.json(); });
  const getJSON = (url, tries = 3) => limited(() => fetchJSON(url)).catch(e =>
    (tries > 1 && !/HTTP 404/.test(e.message)) ? new Promise(r => setTimeout(r, 250)).then(() => getJSON(url, tries - 1)) : Promise.reject(e));
  const LY = {};          // name -> {layer, opacity, draw}
  const B = {};           // named view bounds
  const D = {};           // misc loaded data

  const img = (url, bounds, pane, opacity = 1, cls = '') =>
    L.imageOverlay(url, bounds, { pane, opacity, className: cls, interactive: false, alt: '' });
  function reg(name, layer, opts = {}) { LY[name] = Object.assign({ layer, opacity: 1 }, opts); }
  const lineStyle = (color, weight, extra = {}) => Object.assign({ color, weight, opacity: 0.95, lineCap: 'round', lineJoin: 'round' }, extra);
  const triIcon = used => L.divIcon({ className: 'sp-icon' + (used ? '' : ' unused'), html: '<span></span>', iconSize: [18, 16], iconAnchor: [9, 12] });
  const cm2m = v => (v == null ? '–' : `${(v / 100).toFixed(1)} m`);
  const boundsOf = j => L.latLngBounds(j.bounds);

  function zonePopup(p) {
    const rows = [['Tier', p.tier], ['Severity score', p.severity_score]];
    if (p.hazard === 'flood') rows.push(['Mean depth', cm2m(p.mean_depth)], ['Max depth', cm2m(p.max_depth)], ['Flood marks', p.n_marks]);
    else rows.push(['Impact (mean)', p.mean_impact], ['Slides', p.n_slides], ['Roads cut', p.roads_cut]);
    if (p.cut_off) rows.push(['Route', '<b style="color:#ff8b8b">cut off — boat / air rescue</b>']);
    else if (p.route_km != null) rows.push(['Route', `${p.route_km} km → ${esc(p.safe_name || 'safe ground')}`]);
    if (p.naive_max_cm != null) rows.push(['Shortest path, deepest water', cm2m(p.naive_max_cm)]);
    if (p.savior_max_cm != null) rows.push(['S.A.V.I.O.R route, deepest water', cm2m(p.savior_max_cm)]);
    return `<h4>${esc(p.name || 'Zone')} <span style="color:${C.tier[p.tier]}">●</span></h4><table>` +
      rows.map(([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join('') + '</table>' +
      '<div style="margin-top:6px;font-size:12px;color:#8593a3">Exported zone attributes (zones.geojson)</div>';
  }
  const zonesLayer = fc => L.geoJSON(fc, {
    pane: 'zones',
    style: f => ({ color: C.tier[f.properties.tier], weight: 2.5, fillColor: C.tier[f.properties.tier], fillOpacity: 0.42, opacity: 1 }),
    onEachFeature: (f, l) => {
      l.bindPopup(zonePopup(f.properties));
      l.bindTooltip(`${esc(f.properties.name)} · ${f.properties.tier}`, { permanent: true, direction: 'top', className: 'zone-label zlab', offset: [0, -6] });
    },
  });
  function routeLayer(fc, kind) {
    const st = kind === 'naive' ? lineStyle(C.naive, 4, { dashArray: '9 8' }) : lineStyle(C.savior, 5.5);
    return L.geoJSON({ type: 'FeatureCollection', features: fc.features.filter(f => f.properties.kind === kind) },
      { pane: 'routes', style: () => st, interactive: false });
  }
  const dangerLayer = fc => {
    const fcN = { type: 'FeatureCollection', features: fc.features.filter(f => f.properties.kind === 'naive') };
    return L.featureGroup([
      L.geoJSON(fcN, { pane: 'danger', style: () => lineStyle('#ffffff', 15, { opacity: 0.9 }), interactive: false }),
      L.geoJSON(fcN, { pane: 'danger', style: () => lineStyle(C.danger, 9, { opacity: 1 }), interactive: false }),
    ]);
  };
  const roadsLayer = fc => L.geoJSON(fc, { pane: 'roads', style: () => ({ color: C.road, weight: 1, opacity: 0.6 }), interactive: false });
  const safeLayer = fc => L.geoJSON(fc, {
    pane: 'points',
    pointToLayer: (f, ll) => L.marker(ll, { icon: triIcon(f.properties.used !== false), pane: 'points', keyboard: false })
      .bindTooltip(esc(f.properties.name), { direction: 'right', className: 'zone-label', offset: [8, 0] }),
  });

  /* ---------- scene loaders (chapter 2 is lazy) ---------- */
  let boundsP = null, assamP = null, wayP = null;
  function loadBounds() {
    if (!boundsP) getJSON('data/context/coast.geojson').then(fc => {    // offline backdrop, always on
      L.geoJSON(fc, { pane: 'basemap', interactive: false, style: () => ({ color: '#4d6580', weight: 1.4, opacity: 0.9 }) }).addTo(map);
    }).catch(() => {});
    return boundsP || (boundsP = Promise.all([getJSON('data/assam/flood_extent.bounds.json'), getJSON('data/wayanad/runout.bounds.json')])
      .then(([a, w]) => {
        B.assam = boundsOf(a);
        B.wayanad = boundsOf(w);
        B.overview = boundsOf(a).extend(boundsOf(w)).pad(0.25);
        const ov = L.layerGroup();
        [[B.assam.getCenter(), 'Assam · Silghat–Kaliabor', C.flood], [B.wayanad.getCenter(), 'Wayanad, Kerala', C.slide]].forEach(([c, t, col]) => {
          L.circleMarker(c, { radius: 9, color: '#fff', weight: 2, fillColor: col, fillOpacity: 1, pane: 'points' })
            .bindTooltip(t, { permanent: true, direction: 'right', className: 'zone-label big-label ov-label', offset: [10, 0] }).addTo(ov);
        });
        reg('overview', ov);
      }).catch(e => { boundsP = null; throw e; }));
  }
  function loadAssam() {
    return assamP || (assamP = (async () => {
      await loadBounds();
      const opt = u => getJSON(u).catch(() => null);
      const [sp, so, fe, de, dl, roads, zones, routes, danger, safe] = await Promise.all([
        opt('data/assam/sar_pre.bounds.json'), opt('data/assam/sar_post.bounds.json'),
        getJSON('data/assam/flood_extent.bounds.json'), getJSON('data/assam/depth.bounds.json'), getJSON('data/assam/depth_legend.json'),
        getJSON('data/assam/roads.geojson'), getJSON('data/assam/zones.geojson'), getJSON('data/assam/routes.geojson'),
        getJSON('data/assam/routes_danger.geojson'), getJSON('data/assam/safe_points.geojson')]);
      D.depthLegend = dl;
      if (sp) reg('sarPre', img('data/assam/sar_pre.jpg', boundsOf(sp), 'imgPre'));
      if (so) reg('sarPost', img('data/assam/sar_post.jpg', boundsOf(so), 'imgPost'));
      reg('flood', img('data/assam/flood_extent.png', boundsOf(fe), 'overlay', 1));
      reg('depth', img('data/assam/depth.png', boundsOf(de), 'overlay', 0.95, 'pixelated'));
      reg('aRoads', roadsLayer(roads));
      const zl = zonesLayer(zones);
      reg('aZones', zl);
      reg('aRoutesSavior', routeLayer(routes, 'savior'), { draw: true });
      reg('aRoutesNaive', routeLayer(routes, 'naive'));
      reg('aDanger', dangerLayer(danger));
      reg('aSafe', safeLayer(safe));
      B.assamRoutes = L.geoJSON(routes).getBounds().extend(zl.getBounds()).pad(0.12);
      const cut = zones.features.find(f => f.properties.cut_off);
      if (cut) {
        const c = L.latLng(cut.properties.centroid_lat, cut.properties.centroid_lon);
        reg('aCut', L.layerGroup([
          L.circleMarker(c, { radius: 30, color: '#ff8b8b', weight: 3, fill: false, pane: 'points', className: REDUCED ? '' : 'pulse', interactive: false }),
          L.circleMarker(c, { radius: 4, color: '#fff', weight: 0, fillColor: '#fff', fillOpacity: 1, pane: 'points' })
            .bindTooltip(`${esc(cut.properties.name)}: cut off — flagged for boat / air rescue`,
              { permanent: true, direction: 'bottom', className: 'zone-label big-label', offset: [0, 30] }),
        ]));
        B.silghat = L.geoJSON(cut).getBounds().pad(5);
      }
    })().catch(e => { assamP = null; throw e; }));
  }
  function loadWayanad() {
    return wayP || (wayP = (async () => {
      await loadBounds();
      const opt = u => getJSON(u).catch(() => null);
      const [lp, lq, nd, ro, roads, blocked, slides, zones, routes, danger, rnodes, safe, places] = await Promise.all([
        opt('data/wayanad/landsat_pre.bounds.json'), opt('data/wayanad/landsat_post.bounds.json'), opt('data/wayanad/ndvi_loss.bounds.json'),
        getJSON('data/wayanad/runout.bounds.json'), getJSON('data/wayanad/roads.geojson'), getJSON('data/wayanad/blocked_roads.geojson'),
        getJSON('data/wayanad/slides.geojson'), getJSON('data/wayanad/zones.geojson'), getJSON('data/wayanad/routes.geojson'),
        getJSON('data/wayanad/routes_danger.geojson'), getJSON('data/wayanad/runout_nodes.geojson'), opt('data/wayanad/safe_points.geojson'),
        getJSON('data/wayanad/places.geojson')]);
      if (lp) reg('lsPre', img('data/wayanad/landsat_pre.png', boundsOf(lp), 'imgPre'));
      if (lq) reg('lsPost', img('data/wayanad/landsat_post.png', boundsOf(lq), 'imgPost'));
      if (nd) reg('ndvi', img('data/wayanad/ndvi_loss.png', boundsOf(nd), 'overlay', 1));
      reg('runout', img('data/wayanad/runout.png', boundsOf(ro), 'overlay', 1, 'pixelated'));
      reg('wRoads', roadsLayer(roads));
      reg('wBlocked', L.geoJSON(blocked, { pane: 'danger', style: () => lineStyle(C.danger, 6), interactive: false }));
      const byV = v => ({ type: 'FeatureCollection', features: slides.features.filter(f => f.properties.variant === v) });
      reg('slidesStrict', L.geoJSON(byV('strict'), { pane: 'zones', interactive: false,
        style: () => ({ color: '#ffd2a6', weight: 2, fillColor: C.slide, fillOpacity: 0.75 }) }));
      reg('slidesRelaxed', L.geoJSON(byV('relaxed'), { pane: 'zones', interactive: false,
        style: () => ({ color: '#ffd2a6', weight: 2.5, dashArray: '6 6', fill: false }) }));
      const wz = zonesLayer(zones);
      reg('wZones', wz);
      reg('wRoutesSavior', routeLayer(routes, 'savior'), { draw: true });
      reg('wRoutesNaive', routeLayer(routes, 'naive'));
      reg('wDanger', dangerLayer(danger));
      const crossing = danger.features.filter(f => f.properties.kind === 'naive');
      if (crossing.length) B.wayanadCross = L.geoJSON({ type: 'FeatureCollection', features: crossing }).getBounds().pad(5);
      reg('wRunoutNodes', L.geoJSON(rnodes, { pane: 'routes', interactive: false,
        pointToLayer: (f, ll) => L.circleMarker(ll, { radius: 3, weight: 0, fillColor: '#ff9b9b', fillOpacity: 0.85 }) }));
      const KEEP = /Chooralmala|Mundakkai|Puthumala|Punchiri|Attamala|Meppadi/i;
      const pl = L.layerGroup();
      places.features.filter(f => KEEP.test(f.properties.name)).forEach(f => {
        const [lo, la] = f.geometry.coordinates;
        L.circleMarker([la, lo], { radius: 3, color: '#fff', weight: 1, fillColor: '#fff', fillOpacity: 1, pane: 'points' })
          .bindTooltip(esc(f.properties.name), { permanent: true, direction: 'right', className: 'place-label', offset: [6, 0] }).addTo(pl);
      });
      reg('wPlaces', pl);
      B.wayanadRoutes = L.geoJSON(routes).getBounds().extend(wz.getBounds()).pad(0.1);
      const old = safe && safe.features.find(f => f.properties.role === 'without_guard');
      const neu = safe && safe.features.find(f => f.properties.role === 'with_guard');
      if (old && neu) {
        D.safeOld = L.latLng(old.geometry.coordinates[1], old.geometry.coordinates[0]);
        D.safeNew = L.latLng(neu.geometry.coordinates[1], neu.geometry.coordinates[0]);
        D.safeOldName = old.properties.name;
        D.safeNewName = neu.properties.name;
        reg('safeNew', L.marker(D.safeNew, { icon: triIcon(true), pane: 'points' })
          .bindTooltip(`Safe point · ${esc(neu.properties.name)}`, { permanent: true, direction: 'right', className: 'zone-label', offset: [10, 0] }));
        D.mover = L.marker(D.safeOld, { icon: triIcon(true), pane: 'points' });
        D.ghost = L.marker(D.safeOld, { icon: L.divIcon({ className: 'x-icon', html: '✕', iconSize: [24, 24], iconAnchor: [12, 13] }), pane: 'points' });
        D.moveLine = L.polyline([D.safeOld, D.safeNew], lineStyle('#ffffff', 2, { dashArray: '4 7', opacity: 0.8, pane: 'routes' }));
        reg('safeMove', L.layerGroup([D.moveLine, D.ghost, D.mover]));
        B.wayanadSafe = L.latLngBounds([D.safeOld, D.safeNew]).extend(L.geoJSON(byV('strict')).getBounds()).pad(0.35);
      }
    })().catch(e => { wayP = null; throw e; }));
  }

  /* ---------- basemap: optional, never breaks offline ---------- */
  let base = null, baseOn = false;
  const BLANK = 'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==';
  function probeBasemap() {
    const t = new Image();
    const timer = setTimeout(() => { t.onload = t.onerror = null; }, 3500);
    t.onload = () => {
      clearTimeout(timer);
      base = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        pane: 'basemap', className: 'basemap-tiles', maxZoom: 18, errorTileUrl: BLANK,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' });
      setBase(true);
    };
    t.onerror = () => clearTimeout(timer);
    t.src = 'https://tile.openstreetmap.org/4/11/6.png';
  }
  function setBase(on) {
    if (!base) return;
    baseOn = on;
    if (on) base.addTo(map); else map.removeLayer(base);
  }

  /* ------------------------------------------------------------------ steps */
  const tierLegend = () => [{ h: 'Zone tier' }, ...['Critical', 'High', 'Moderate', 'Low'].map(t => ({ sw: C.tier[t], label: t }))];
  const depthLegend = () => {
    const st = (D.depthLegend && D.depthLegend.stops_cm) || [];
    return st.length ? [{ h: 'Estimated water depth' }, { ramp: st.map(s => s[1]), lo: `${st[0][0]} cm`, hi: `${st[st.length - 1][0]}+ cm` }] : [];
  };
  const roadL = { ln: C.road, w: 2, label: 'Road (OpenStreetMap)' };
  const naiveL = { ln: C.naive, dash: true, label: 'Shortest path (ignores the flood)' };
  const saviorL = { ln: C.savior, label: 'S.A.V.I.O.R route' };
  const dangerL = () => ({ ln: C.danger, w: 8, label: `Stretch in water > ${mt('route.danger_m', true)}` });
  const safeL = { tri: true, label: 'Safe point (auto-selected)' };
  const wNaiveL = { ln: C.naive, dash: true, label: 'Debris-blind route' };
  const wDangerL = () => ({ ln: C.danger, w: 8, label: `Within ${mt('ls.block_buffer_m', true)} of debris` });
  const strictL = { sw: C.slide, label: 'Slide (strict)' };
  const relaxedL = { ln: '#ffd2a6', dash: true, label: 'Slide (relaxed)' };
  const runoutL = { sw: '#6ec8ff', label: 'Runout path' };
  const sarNote = () => `Display imagery · Sentinel-1 RTC VV, ${mh('a24.post_date')} · Microsoft Planetary Computer · water is dark`;
  const mosaicNote = () => `<b>Sen1Floods11 India event</b>, Sentinel-1 ${mh('mos.event_date')} · model output, not the ${mh('a24.month')} scene`;

  const STEPS = {
    hero: { view: 'overview', layers: ['overview'] },
    problem: { view: 'assam', layers: ['sarPost', 'aRoads'], op: { sarPost: 0.5 }, note: sarNote, legend: () => [roadL] },
    pipeline: { panel: 'pipeline' },
    a1: { view: 'assam', layers: ['sarPost'], note: sarNote },
    a2: { view: 'assam', layers: ['sarPre', 'sarPost'], swipe: ['a24.pre_date', 'a24.post_date'],
      note: () => 'Display imagery · Sentinel-1 RTC VV · Microsoft Planetary Computer · water is dark' },
    a3: { panel: 'a24' },
    a4: { view: 'assam', layers: ['sarPost', 'flood'], op: { sarPost: 0.4 }, note: mosaicNote,
      legend: () => [{ sw: '#40aaff', label: 'Water mapped by the model' }] },
    a5: { panel: 'unitbug' },
    a6: { view: 'assam', layers: ['sarPost', 'depth', 'aRoads'], op: { sarPost: 0.3 }, note: mosaicNote, legend: () => [...depthLegend(), roadL] },
    a7: { view: 'assamRoutes', layers: ['sarPost', 'depth', 'aRoads', 'aZones'], op: { sarPost: 0.3, depth: 0.35 }, labels: true,
      note: mosaicNote, legend: () => [...tierLegend(), { p: 'Click a zone for details' }] },
    a8: { view: 'assamRoutes', layers: ['sarPost', 'aRoads', 'aZones', 'aRoutesNaive', 'aDanger', 'aSafe'], op: { sarPost: 0.3 },
      note: mosaicNote, legend: () => [naiveL, dangerL(), safeL, ...tierLegend()] },
    a9: { view: 'assamRoutes', layers: ['sarPost', 'aRoads', 'aZones', 'aRoutesSavior', 'aSafe'], op: { sarPost: 0.3 },
      note: mosaicNote, legend: () => [saviorL, safeL, ...tierLegend()] },
    a10: { view: 'silghat', layers: ['sarPost', 'flood', 'aRoads', 'aZones', 'aRoutesNaive', 'aDanger', 'aCut', 'aSafe'], op: { sarPost: 0.4, flood: 0.5 },
      note: mosaicNote, legend: () => [naiveL, dangerL(), { pt: '#ff8b8b', label: 'Cut off: boat / air rescue' }] },
    a11: { view: 'assamRoutes', layers: ['sarPost', 'aRoads', 'aZones', 'aRoutesNaive', 'aDanger', 'aRoutesSavior', 'aSafe'], op: { sarPost: 0.3 },
      note: mosaicNote, legend: () => [naiveL, dangerL(), saviorL, safeL] },
    w1: { view: 'wayanad', layers: ['lsPre', 'wRoads', 'wPlaces'], note: () => `Display imagery · Landsat, ${mh('ls.landsat_pre')} (before)`, legend: () => [roadL] },
    w2: { view: 'wayanad', layers: ['lsPre', 'lsPost'], swipe: ['ls.landsat_pre', 'ls.landsat_post'],
      note: () => 'Display imagery · Landsat 8/9 C2 L2 true colour · Microsoft Planetary Computer' },
    w3: { view: 'wayanad', layers: ['lsPost', 'ndvi'], op: { lsPost: 0.75 },
      note: () => `Display layer · NDVI drop > ${mh('ls.ndvi_threshold')} between the two Landsat dates`,
      legend: () => [{ h: 'NDVI loss' }, { ramp: ['#f2b27a', '#e07b39', '#b5521b'], lo: 'less', hi: 'more' }] },
    w4: { view: 'wayanad', layers: ['lsPost', 'wRoads', 'slidesRelaxed', 'slidesStrict'], op: { lsPost: 0.6 },
      note: () => 'Landslide model output (Landsat before / after)', legend: () => [strictL, relaxedL, roadL] },
    w5: { view: 'wayanad', layers: ['lsPost', 'wRoads', 'runout', 'wRunoutNodes', 'slidesStrict', 'wBlocked'], op: { lsPost: 0.45 },
      note: () => `Runout trace: steepest descent, ${mh('ls.runout_km', true)} from each slide`,
      legend: () => [strictL, { ln: C.danger, w: 6, label: 'Blocked road' }, runoutL, { pt: '#ff9b9b', label: 'Junction ruled out as safe point' }] },
    w6: { view: 'wayanadSafe', layers: ['lsPost', 'wRoads', 'runout', 'wRunoutNodes', 'slidesStrict', 'safeMove'], op: { lsPost: 0.45 },
      onEnter: animateSafe, note: () => `Safe point: ${mh('ls.safe_old')} → ${mh('ls.safe_new')}`,
      legend: () => [{ xx: true, label: 'Without the runout guard' }, { tri: true, label: 'With the runout guard' }, runoutL, strictL] },
    w7: { view: 'wayanadCross', layers: ['lsPost', 'wRoads', 'slidesRelaxed', 'slidesStrict', 'wZones', 'wRoutesNaive', 'wDanger', 'wRoutesSavior', 'safeNew'],
      op: { lsPost: 0.45 }, labels: true, legend: () => [wNaiveL, wDangerL(), saviorL, safeL, strictL] },
    w8: { view: 'wayanad', layers: ['lsPost', 'slidesStrict', 'runout'], op: { lsPost: 0.8 },
      note: () => `Mapped slides: ${mh('ls.n_strict')} · ${mh('ls.slide_km2', true)}`, legend: () => [strictL, runoutL] },
    compare: { panel: 'compare' },
    limits: { panel: 'limits' },
    live: { view: 'assamRoutes', layers: ['aRoads', 'live'], onEnter: startLive, legend: () => [...tierLegend(), saviorL],
      note: () => 'Live: zones and routes computed by app.py on this laptop' },
    credits: { panel: 'credits' },
  };
  const WAYANAD = new Set(['w1', 'w2', 'w3', 'w4', 'w5', 'w6', 'w7', 'w8']);

  /* ---------- legend / note ---------- */
  function setLegend(items) {
    const box = $('#legend');
    if (!items || !items.length) { box.hidden = true; return; }
    box.innerHTML = items.map(it => {
      if (it.h) return `<h4>${it.h}</h4>`;
      if (it.p) return `<div class="row" style="color:#8593a3;font-size:13px">${it.p}</div>`;
      if (it.ramp) return `<div class="row" style="display:block"><div class="ramp" style="background:linear-gradient(90deg,${it.ramp.join(',')})"></div>` +
        `<div class="rampl"><span>${it.lo}</span><span>${it.hi}</span></div></div>`;
      let sym = '';
      if (it.sw) sym = `<span class="sw" style="background:${it.sw}"></span>`;
      else if (it.ln) sym = `<span class="ln${it.dash ? ' dash' : ''}" style="border-top-color:${it.ln};border-top-width:${Math.max(2, Math.min(it.w || 4, 8))}px"></span>`;
      else if (it.tri) sym = '<span class="tri"></span>';
      else if (it.pt) sym = `<span class="pt" style="background:${it.pt}"></span>`;
      else if (it.xx) sym = '<span class="xx">✕</span>';
      return `<div class="row">${sym}<span>${it.label}</span></div>`;
    }).join('');
    box.hidden = false;
  }
  function setNote(html) { const n = $('#mapnote'); n.hidden = !html; if (html) n.innerHTML = html; }

  /* ---------- swipe (before / after) ---------- */
  let swipeOn = false, swipeX = 0.5, swipeAnim = 0;
  function clip() {
    const pane = map.getPane('imgPost');
    if (!swipeOn) { pane.style.clip = ''; return; }
    const size = map.getSize();
    const nw = map.containerPointToLayerPoint([0, 0]);
    const se = map.containerPointToLayerPoint(size);
    const cx = map.containerPointToLayerPoint([size.x * swipeX, 0]).x;
    pane.style.clip = `rect(${nw.y}px, ${se.x}px, ${se.y}px, ${cx}px)`;
    $('#swipe').style.setProperty('--x', `${swipeX * 100}%`);
  }
  function setSwipe(ids) {
    cancelAnimationFrame(swipeAnim);
    swipeOn = !!ids;
    $('#swipe').hidden = !ids;
    if (ids) {
      $('#swipe-left').innerHTML = `◀ ${mh(ids[0])}`;
      $('#swipe-right').innerHTML = `${mh(ids[1])} ▶`;
      if (REDUCED) swipeX = 0.5;
      else {
        const t0 = performance.now();
        const tick = t => {
          const k = Math.min(1, (t - t0) / 1400);
          swipeX = 0.88 - 0.38 * (1 - Math.pow(1 - k, 3));
          clip();
          if (k < 1) swipeAnim = requestAnimationFrame(tick);
        };
        swipeAnim = requestAnimationFrame(tick);
      }
    }
    clip();
  }
  map.on('move zoom zoomend moveend resize viewreset', clip);
  (() => {
    const h = $('.swipe-handle');
    const move = e => {
      const r = $('#visual').getBoundingClientRect();
      swipeX = Math.min(0.98, Math.max(0.02, (e.clientX - r.left) / r.width));
      clip();
    };
    h.addEventListener('pointerdown', e => {
      cancelAnimationFrame(swipeAnim);
      h.setPointerCapture(e.pointerId);
      h.addEventListener('pointermove', move);
      const up = () => { h.removeEventListener('pointermove', move); h.removeEventListener('pointerup', up); };
      h.addEventListener('pointerup', up);
    });
  })();

  /* ---------- layers / view ---------- */
  function drawOn(layer) {
    if (REDUCED) return;
    layer.eachLayer(l => {
      const p = l._path;
      if (!p || !p.getTotalLength) return;
      const len = p.getTotalLength();
      p.classList.remove('route-draw');
      p.style.strokeDasharray = `${len}`;
      p.style.strokeDashoffset = `${len}`;
      p.getBoundingClientRect();
      p.classList.add('route-draw');
      p.style.strokeDashoffset = '0';
      setTimeout(() => { p.style.strokeDasharray = ''; p.style.strokeDashoffset = ''; p.classList.remove('route-draw'); }, 1800);
    });
  }
  function showLayers(cfg) {
    const want = new Set(cfg.layers || []);
    for (const [name, rec] of Object.entries(LY)) {
      const on = map.hasLayer(rec.layer);
      if (want.has(name)) {
        const target = (cfg.op && cfg.op[name] != null) ? cfg.op[name] : rec.opacity;
        if (!on) {
          if (rec.layer.setOpacity && !REDUCED) rec.layer.setOpacity(0);
          rec.layer.addTo(map);
          if (rec.layer.setOpacity) requestAnimationFrame(() => requestAnimationFrame(() => rec.layer.setOpacity(target)));
          if (rec.draw) drawOn(rec.layer);
        } else if (rec.layer.setOpacity) rec.layer.setOpacity(target);
      } else if (on) map.removeLayer(rec.layer);
    }
    map.getContainer().classList.toggle('labels-on', !!cfg.labels);
  }
  let lastView = null;
  function setView(name) {
    const b = B[name];
    if (!b || name === lastView) return;
    lastView = name;
    if (REDUCED) map.fitBounds(b, { padding: [40, 40], animate: false });
    else map.flyToBounds(b, { padding: [40, 40], duration: 1.5 });
  }

  /* ---------- panels ---------- */
  function showPanel(id) {
    for (const p of $$('.panel')) {
      if (id && p.id === `panel-${id}`) {
        p.hidden = false;
        for (const im of $$('img[data-src]', p)) { im.src = im.dataset.src; im.removeAttribute('data-src'); }
        requestAnimationFrame(() => requestAnimationFrame(() => { if (!p.hidden) p.classList.add('show'); }));
      } else if (!p.hidden) {
        p.classList.remove('show');
        p.hidden = true;
      }
    }
    if (id) ['#legend', '#mapnote', '#swipe'].forEach(s => { $(s).hidden = true; });
  }

  /* ---------- Wayanad safe-point animation ---------- */
  let safeTimer = 0, safeRaf = 0;
  function animateSafe() {
    if (!D.mover) return;
    clearTimeout(safeTimer);
    cancelAnimationFrame(safeRaf);
    const tipOpts = (dir, big) => ({ permanent: true, direction: dir, className: 'zone-label' + (big ? ' big-label ok-label' : ''), offset: [dir === 'left' ? -10 : 10, 0] });
    D.mover.setLatLng(D.safeOld);
    D.ghost.setOpacity(0).unbindTooltip();
    D.moveLine.setStyle({ opacity: 0 });
    D.mover.unbindTooltip().bindTooltip(`Without the guard · ${esc(D.safeOldName)}`, tipOpts('right'));
    const finish = () => {
      D.mover.setLatLng(D.safeNew);
      D.ghost.setOpacity(1).bindTooltip(`Without the guard · ${esc(D.safeOldName)}`, tipOpts('left'));
      D.mover.unbindTooltip().bindTooltip(`With the guard · ${esc(D.safeNewName)}`, tipOpts('right', true));
      D.moveLine.setStyle({ opacity: 0.8 });
    };
    if (REDUCED) { finish(); return; }
    safeTimer = setTimeout(() => {
      D.mover.unbindTooltip();
      const t0 = performance.now(), a = D.safeOld, b = D.safeNew;
      const tick = t => {
        const k = Math.min(1, (t - t0) / 1800), e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
        D.mover.setLatLng([a.lat + (b.lat - a.lat) * e, a.lng + (b.lng - a.lng) * e]);
        if (k < 1) safeRaf = requestAnimationFrame(tick); else finish();
      };
      safeRaf = requestAnimationFrame(tick);
    }, 1600);
  }

  /* ---------- chart + tables ---------- */
  let tip = null;
  function showTip(e, html) {
    if (!tip) { tip = document.createElement('div'); tip.className = 'tip'; document.body.appendChild(tip); }
    tip.innerHTML = html;
    tip.style.display = 'block';
    tip.style.left = `${e.clientX + 14}px`;
    tip.style.top = `${e.clientY + 14}px`;
  }
  const hideTip = () => { if (tip) tip.style.display = 'none'; };
  function buildChart() {
    const rows = [
      { cat: 'Flood · Assam', sub: `entering water > ${mt('route.danger_m', true)}`,
        bars: [['naive', 'chart.flood_naive_pct', 'route.sp_zones_gt2m', 'route.n_zones_compared', 'Shortest path'],
               ['savior', 'chart.flood_savior_pct', 'route.da_zones_gt2m', 'mos.n_routed', 'S.A.V.I.O.R']] },
      { cat: `Landslide · ${mt('ls28.n_scenes')} scenes`, sub: `within ${mt('ls.block_buffer_m', true)} of debris`,
        bars: [['naive', 'chart.ls_naive_pct', 'ls28.blind_cross', 'ls28.blind_routes', 'Debris-blind'],
               ['savior', 'chart.ls_savior_pct', 'ls28.aware_cross', 'ls28.aware_routes', 'S.A.V.I.O.R']] },
    ];
    const W = 900, L0 = 230, R0 = 190, rowH = 120, barH = 28, gap = 4, top = 10;
    const H = top + rows.length * rowH + 34, max = 50;
    const x = v => L0 + (W - L0 - R0) * Math.min(v, max) / max;
    let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Share of routes entering the hazard: ignoring the hazard versus S.A.V.I.O.R">`;
    for (let t = 0; t <= max; t += 10) {
      s += `<line class="grid" x1="${x(t)}" x2="${x(t)}" y1="${top}" y2="${top + rows.length * rowH}"/>` +
        `<text x="${x(t)}" y="${top + rows.length * rowH + 22}" text-anchor="middle">${t}%</text>`;
    }
    const tips = [];
    rows.forEach((r, i) => {
      const y0 = top + i * rowH + 22;
      s += `<text class="cat" x="0" y="${y0 + 18}">${esc(r.cat)}</text><text x="0" y="${y0 + 42}">${esc(r.sub)}</text>`;
      r.bars.forEach(([kind, pid, nid, did, name], j) => {
        const y = y0 + j * (barH + gap);
        if (!ok(pid)) { s += `<text x="${L0 + 6}" y="${y + 19}" fill="#f5a524">TODO</text>`; return; }
        const v = M[pid].value, w = Math.max(3, x(v) - L0);
        const col = kind === 'naive' ? C.naive : C.savior;
        const count = ok(nid) && ok(did) ? `${M[nid].display} of ${M[did].display}` : 'TODO';
        const r4 = Math.min(4, w / 2);
        s += `<path d="M${L0},${y} h${w - r4} a${r4},${r4} 0 0 1 ${r4},${r4} v${barH - 2 * r4} a${r4},${r4} 0 0 1 -${r4},${r4} h-${w - r4} z" fill="${col}"/>` +
          `<text class="val" x="${L0 + w + 8}" y="${y + 19}">${esc(fmt(M[pid], true))}</text>` +
          `<text x="${L0 + w + 64}" y="${y + 19}">${esc(name)} · ${esc(count)}</text>` +
          `<rect class="hit" data-i="${tips.length}" x="${L0}" y="${y - 2}" width="${W - L0}" height="${barH + 4}"/>`;
        tips.push(`<b>${esc(name)}</b> · ${esc(r.cat)}<br>${esc(count)} routes ${esc(r.sub)} (${esc(fmt(M[pid], true))})`);
      });
    });
    s += `<line class="axis" x1="${L0}" x2="${L0}" y1="${top}" y2="${top + rows.length * rowH}"/></svg>`;
    const box = $('#chart');
    box.innerHTML = s;
    for (const h of $$('.hit', box)) {
      h.addEventListener('mousemove', e => showTip(e, tips[+h.dataset.i]));
      h.addEventListener('mouseleave', hideTip);
    }
    $('#chart-legend').innerHTML = `<span><i style="background:${C.naive}"></i>Ignores the hazard</span><span><i style="background:${C.savior}"></i>S.A.V.I.O.R</span>`;

    const T = [
      ['Sen1Floods11 test IoU, bug → fixed (same weights)', `${mh('model.test_iou_old', true)} → ${mh('model.test_iou_fixed', true)}`, 'model.test_iou_fixed'],
      ['Assam IoU, all chips / unseen chips', `${mh('mos.iou_all68')} / ${mh('mos.iou_test14')}`, 'mos.iou_all68'],
      ['Landslide4Sense F1 (human labels)', mh('ls.l4s_f1'), 'ls.l4s_f1'],
      ['Event landslide model F1, train / held-out (pseudo-labels)', `${mh('ls.event_train_f1')} / ${mh('ls.event_val_f1')}`, 'ls.event_val_f1'],
      ['Zoning + routing, Assam scene (CPU)', mh('speed.zoning_routing_s', true), 'speed.zoning_routing_s'],
      ['Full-scene flood inference (one GPU)', mh('a24.inference_s', true), 'a24.inference_s'],
      ['Training pool (permanent-water chips)', `${mh('model.pool')} (${mh('model.perm_train')} of ${mh('model.perm_total')})`, 'model.pool'],
      ['Optimiser, learning rate *', `${mh('model.optimiser')}, ${mh('model.lr')}`, 'model.optimiser'],
    ];
    $('#mtable').innerHTML = '<tr><th>Measure</th><th>Value</th><th>Source</th></tr>' +
      T.map(([l, v, id]) => `<tr><td>${l}</td><td class="v">${v}</td><td class="s" title="${ok(id) ? esc(srcText(M[id])) : ''}">${ok(id) ? esc(srcShort(M[id])) : ''}</td></tr>`).join('') +
      `<tr><td colspan="3" class="s">* ${esc((M['model.optimiser'] || {}).note || '')}</td></tr>`;

    const credits = Object.keys(M).filter(k => k.startsWith('credit.'));
    $('#credits-table').innerHTML = '<tr><th>Data / software</th><th>Licence / terms</th></tr>' + credits.map(k => {
      const m = M[k], url = m.source && m.source.url;
      const lic = ok(k) ? esc(m.display) : `${badge(k).outerHTML} <span class="s">${esc(m.note || '')}</span>`;
      return `<tr><td>${esc(m.label)}${url ? `<br><span class="s">${esc(url)}</span>` : ''}</td><td>${lic}</td></tr>`;
    }).join('');
  }

  /* ---------- live demo (optional; app.py via story/live_server.py) ---------- */
  const liveGroup = L.featureGroup();
  reg('live', liveGroup);
  let liveBase = null, liveData = null, liveBusy = false, liveRouteLayer = null;
  async function apiGet(baseUrl, scene, ms = 8000) {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), ms);
    try {
      const r = await fetch(`${baseUrl}/api/flood?city=${encodeURIComponent(scene)}`, { signal: ctl.signal });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      return await r.json();
    } finally { clearTimeout(t); }
  }
  async function startLive() {
    const st = $('#live-status');
    st.className = 'live-status';
    st.textContent = 'Checking for the S.A.V.I.O.R server on this laptop…';
    const bases = location.port === '5001' ? ['', 'http://127.0.0.1:5001'] : ['http://127.0.0.1:5001'];
    liveBase = null;
    for (const b of bases) {
      try { await apiGet(b, 'sar_assam_model', 4000); liveBase = b; break; } catch (e) { /* next */ }
    }
    if (liveBase === null) {
      st.className = 'live-status off';
      st.textContent = 'Server not running — showing a recorded run instead.';
      $('#live-controls').hidden = true;
      $('#live-offline').hidden = false;
      liveGroup.clearLayers();
      setNote('Live server not running · the recorded run is shown on the left');
      setLegend(null);
      return;
    }
    st.className = 'live-status ok';
    st.textContent = `Connected to ${liveBase || location.origin}: results are computed live by app.py.`;
    $('#live-controls').hidden = false;
    $('#live-offline').hidden = true;
    runLive();
  }
  async function runLive() {
    if (liveBusy || liveBase === null) return;
    liveBusy = true;
    const scene = $('#live-scene').value;
    const info = $('#live-info');
    info.textContent = 'Running the pipeline…';
    try {
      liveData = await apiGet(liveBase, scene);
      liveGroup.clearLayers();
      liveRouteLayer = null;
      if (liveData.landslides && liveData.landslides.features.length) {
        L.geoJSON(liveData.landslides, { pane: 'zones', interactive: false,
          style: f => ({ color: '#ffd2a6', weight: 2, fillColor: C.slide, fillOpacity: f.properties.variant === 'strict' ? 0.7 : 0,
            dashArray: f.properties.variant === 'strict' ? null : '6 6' }) }).addTo(liveGroup);
      }
      const zl = L.geoJSON(liveData.zones, {
        pane: 'zones',
        style: f => ({ color: C.tier[f.properties.tier], weight: 2.5, fillColor: C.tier[f.properties.tier], fillOpacity: 0.45 }),
        onEachFeature: (f, l) => l.on('click', () => liveRoute(f.properties)),
      }).addTo(liveGroup);
      const n = liveData.zones.features.length;
      info.innerHTML = `${esc((liveData.city && liveData.city.name) || scene)}: ${n} zone(s). Click one.`;
      if (n) {
        lastView = null;
        if (REDUCED) map.fitBounds(zl.getBounds().pad(0.4), { animate: false });
        else map.flyToBounds(zl.getBounds().pad(0.4), { duration: 1.2 });
      }
    } catch (e) {
      info.textContent = `Request failed: ${e.message}`;
    } finally { liveBusy = false; }
  }
  function liveRoute(p) {
    if (liveRouteLayer) liveGroup.removeLayer(liveRouteLayer);
    liveRouteLayer = null;
    const r = (liveData.routes.features || []).find(f => f.properties.zone === p.zone);
    const info = $('#live-info');
    if (!r) {
      info.innerHTML = `<b>${esc(p.name)}</b> (${esc(p.tier)}): <b style="color:#ff8b8b">cut off</b>, no road out. Flag for boat / air rescue.`;
      return;
    }
    liveRouteLayer = L.geoJSON(r, { pane: 'routes', style: () => lineStyle(C.savior, 6), interactive: false }).addTo(liveGroup);
    drawOn(liveRouteLayer);
    const rp = r.properties;
    info.innerHTML = `<b>${esc(p.name)}</b> (${esc(p.tier)}) → ${esc(rp.safe_name)}: ${esc(rp.distance_km)} km, heading ${esc(rp.bearing)}.`;
  }
  $('#live-run').addEventListener('click', runLive);
  $('#live-scene').addEventListener('change', runLive);

  /* ------------------------------------------------------------------ navigation */
  const steps = $$('.step');
  const index = Object.fromEntries(steps.map((s, i) => [s.dataset.step, i]));
  let cur = -1, token = 0;
  function chrome(i) {
    $('#progress-fill').style.width = `${(i / (steps.length - 1)) * 100}%`;
    const links = $$('#chapters a');
    let on = null;
    for (const a of links) if (index[a.dataset.jump] <= i) on = a;
    links.forEach(a => a.classList.toggle('on', a === on));
    $('#counter').textContent = `${i + 1} / ${steps.length} · ${steps[i].dataset.chapter || ''}`;
  }
  async function activate(i) {
    if (i === cur || i < 0 || i >= steps.length) return;
    cur = i;
    const my = ++token;
    const el = steps[i], id = el.dataset.step, cfg = STEPS[id] || {};
    steps.forEach(s => s.classList.toggle('active', s === el));
    chrome(i);
    if (i >= index.a9) loadWayanad().catch(() => {});            // prefetch chapter 2 just before it starts
    if (cfg.panel) { setSwipe(null); showPanel(cfg.panel); return; }
    showPanel(null);
    try {
      if (WAYANAD.has(id)) await loadWayanad();
      else if (id === 'hero') await loadBounds();
      else await loadAssam();
    } catch (e) {
      console.error(e);
      setNote(`Data failed to load (${esc(e.message)}). Serve this folder with <code>python -m http.server</code>.`);
      return;
    }
    if (my !== token) return;
    setView(cfg.view);
    showLayers(cfg);
    setSwipe(cfg.swipe || null);
    setLegend(cfg.legend ? cfg.legend() : null);
    setNote(cfg.note ? cfg.note() : null);
    if (cfg.onEnter) cfg.onEnter();
  }
  // While go() scrolls to a step, ignore the steps the page scrolls past on the way.
  let jumpUntil = 0;
  window.addEventListener('scrollend', () => { jumpUntil = 0; });
  function go(i) {
    i = Math.max(0, Math.min(steps.length - 1, i));
    jumpUntil = performance.now() + 1500;
    steps[i].scrollIntoView({ block: 'center', behavior: REDUCED ? 'auto' : 'smooth' });
    activate(i);
  }
  const io = new IntersectionObserver(entries => {
    if (performance.now() < jumpUntil) return;
    for (const e of entries) if (e.isIntersecting) activate(steps.indexOf(e.target));
  }, { rootMargin: '-45% 0px -45% 0px', threshold: 0 });
  steps.forEach(s => io.observe(s));

  document.addEventListener('keydown', e => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
    const k = e.key;
    if (k === 'ArrowRight' || k === 'PageDown') { e.preventDefault(); go(cur + 1); }
    else if (k === 'ArrowLeft' || k === 'PageUp') { e.preventDefault(); go(cur - 1); }
    else if (k === 'Home') { e.preventDefault(); go(0); }
    else if (k === 'End') { e.preventDefault(); go(steps.length - 1); }
    else if (k === 'p' || k === 'P') { const c = $('#counter'); c.hidden = !c.hidden; }
    else if (k === 'f' || k === 'F') {
      if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen().catch(() => {});
    } else if (k === 'b' || k === 'B') setBase(!baseOn);
  });
  $$('#chapters a').forEach(a => a.addEventListener('click', e => { e.preventDefault(); go(index[a.dataset.jump]); }));
  window.addEventListener('resize', () => { map.invalidateSize(); clip(); });

  /* ------------------------------------------------------------------ boot */
  fillMetrics();
  buildChart();
  probeBasemap();
  loadBounds().then(() => {
    map.fitBounds(B.overview, { animate: false });
    if (cur < 0) activate(0);
  }).catch(e => setNote(`Data failed to load (${esc(e.message)}). Serve this folder with <code>python -m http.server</code>.`));
  loadAssam().catch(() => {});
  window.STORY = { go, activate, steps, index, M, map, LY, get current() { return cur; }, get live() { return liveData; } };
})();
