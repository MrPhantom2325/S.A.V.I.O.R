/* Flood - affected zones & severity, multi-city (Leaflet) */
(() => {
  "use strict";
  const $ = (x) => document.getElementById(x);

  // ---- map ----------------------------------------------------------- //
  const map = L.map("map", { zoomControl: true, preferCanvas: true })
    .setView([40.700, -73.930], 11);

  // Keyless OpenStreetMap tiles; a CSS filter (style.css) darkens them so the
  // basemap recedes behind the flood overlay. Overlay panes are not filtered.
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);

  const svgRenderer = L.svg({ padding: 0.5 }); // zones/routes as SVG so CSS animation works
  const extentLayer = L.layerGroup().addTo(map); // model scenes: the detected flood raster
  const landslideLayer = L.layerGroup().addTo(map); // landslide model polygons
  const zonesLayer = L.layerGroup().addTo(map);
  const assetsLayer = L.layerGroup().addTo(map);    // UAV-triaged buildings / vehicles
  const RANK_COLOUR = { 1: "#ff3b3b", 2: "#ffb020", 3: "#f5e663", 4: "#5fbf7f", 5: "#5fbf7f" };
  const routesLayer = L.layerGroup().addTo(map);
  const marksLayer = L.layerGroup().addTo(map);
  const noiseLayer = L.layerGroup().addTo(map);

  // ---- colour helper ------------------------------------------------ //
  function depthColour(d) {
    const t = Math.max(0, Math.min(1, d / 300)); // 0..3 m
    const stops = [
      [140, 200, 235], [90, 155, 210], [70, 110, 180],
      [235, 150, 85], [205, 65, 40], [110, 8, 8],
    ];
    const seg = t * (stops.length - 1);
    const i = Math.min(stops.length - 2, Math.floor(seg));
    const f = seg - i;
    const c = (a, b) => Math.round(a + (b - a) * f);
    const [r, g, b] = [0, 1, 2].map((j) => c(stops[i][j], stops[i + 1][j]));
    return `rgb(${r},${g},${b})`;
  }

  // landslide impact 0..100: pale sand -> dark umber
  function impactColour(v) {
    const t = Math.max(0, Math.min(1, v / 100));
    const a = [236, 214, 170], b = [122, 61, 12];
    const [r, g, bl] = [0, 1, 2].map((j) => Math.round(a[j] + (b[j] - a[j]) * t));
    return `rgb(${r},${g},${bl})`;
  }

  // ---- controls --------------------------------------------------- //
  const ctl = {
    city: $("city"), stage_m: $("stage_m"), eps_m: $("eps_m"),
    min_samples: $("min_samples"), depth_weight: $("depth_weight"), seed: $("seed"),
  };

  let cityMeta = null;       // description of the current city
  let cityChanged = true;    // recenter the map on the next draw

  function syncLabels() {
    $("stage-v").textContent = (+ctl.stage_m.value).toFixed(1) + " m";
    $("eps_m-v").textContent = ctl.eps_m.value + " m";
    $("min_samples-v").textContent = ctl.min_samples.value;
    $("depth_weight-v").textContent = (+ctl.depth_weight.value).toFixed(2);
    $("seed-v").textContent = ctl.seed.value;
    if (cityMeta && cityMeta.references) {
      const s = +ctl.stage_m.value;
      let best = cityMeta.references[0];
      for (const r of cityMeta.references)
        if (Math.abs(r.stage_m - s) < Math.abs(best.stage_m - s)) best = r;
      $("surge-note").textContent = `≈ ${best.label}`;
    }
  }

  function applyCityMeta(m, hazards, stats) {
    cityMeta = m;
    const slide = m.hazard === "landslide";
    const hasSlides = hazards.includes("landslide");
    const hasFlood = hazards.includes("flood");
    $("title").textContent = slide ? `${m.name} — affected zones`
      : `${m.name} flood${hasSlides ? " + landslides" : ""} — affected zones`;
    $("subtitle").textContent = m.subtitle;
    // A model scene is a measured disaster: no stage to dial, no scenario to reseed.
    const model = m.source === "model";
    $("stage-card").hidden = model;
    $("seed-control").hidden = model;
    $("model-card").hidden = !model && !hasSlides;
    $("t-extent-label").hidden = !(model && !slide);
    $("t-landslides-label").hidden = !hasSlides;
    $("legend-flood").hidden = !hasFlood;
    $("legend-landslide").hidden = !hasSlides;
    $("safe-legend").textContent = slide ? "safe stable ground" : "safe high ground";
    $("no-zones").innerHTML = model || hasSlides
      ? "No zone meets the clustering threshold &mdash; widen the DBSCAN radius or lower min marks."
      : "No zone meets the clustering threshold yet &mdash; raise the stage.";
    const slideInfo = !hasSlides ? "" :
      `<span><b>${stats.n_slides}</b> landslides mapped &middot; <b>${stats.slide_km2}</b> km&sup2;</span>` +
      `<span><b>${stats.n_roads_cut}</b> cut a road &middot; <b>${stats.n_blocked_edges}</b> road segments blocked</span>`;
    if (slide) {
      const i = m.model;
      $("model-info").innerHTML = slideInfo +
        `<p class="note">Landsat 8/9 pre/post change detection (L4S F1 0.75), event ` +
        `${i.event_id}, ${i.event_date}. Zones use slides within ${i.exposure_m} m of a road; ` +
        `roads through any slide (relaxed set) are blocked. Safe points: ${i.safe_source}.</p>`;
    } else if (model) {
      const i = m.model;
      $("model-info").innerHTML =
        `<span><b>${i.flood_km2}</b> km&sup2; flooded</span>` +
        (i.perm_water_km2 ? `<span><b>${i.perm_water_km2}</b> km&sup2; permanent water</span>` : "") +
        slideInfo +
        `<p class="note">Marks every ${i.stride_m} m; zones use marks within ` +
        `${i.exposure_m} m of a road. Depth: ${i.depth_source}. Safe points: ${i.safe_source}.</p>`;
    } else if (hasSlides) {
      $("model-info").innerHTML = slideInfo +
        `<p class="note">Landslides mapped by the Landsat model inside this city's road network.</p>`;
    }
    if (!model) {
      $("stage-head").textContent = m.driver[0].toUpperCase() + m.driver.slice(1);
      $("stage-label").textContent = m.stage_label;
      const sl = ctl.stage_m;
      sl.min = m.stage_min;
      sl.max = m.stage_max;
      if (+sl.value < m.stage_min || +sl.value > m.stage_max) sl.value = m.stage_default;
    }
    if (cityChanged) {
      extentLayer.clearLayers();
      if (m.overlay) L.imageOverlay(m.overlay.url, m.overlay.bounds).addTo(extentLayer);
      map.setView(m.center, m.zoom);
      cityChanged = false;
    }
  }

  const layerByKey = { zones: zonesLayer, routes: routesLayer,
                       marks: marksLayer, noise: noiseLayer, extent: extentLayer,
                       landslides: landslideLayer, assets: assetsLayer };
  for (const key of Object.keys(layerByKey)) {
    $("t-" + key).addEventListener("change", (e) => {
      if (e.target.checked) layerByKey[key].addTo(map);
      else layerByKey[key].remove();
    });
  }

  // ---- render --------------------------------------------------- //
  const zoneRefs = new Map();
  const routeRefs = new Map();

  function draw(data) {
    const hazards = data.hazards || ["flood"];
    applyCityMeta(data.city, hazards, data.stats);
    zonesLayer.clearLayers();
    routesLayer.clearLayers();
    marksLayer.clearLayers();
    noiseLayer.clearLayers();
    landslideLayer.clearLayers();
    assetsLayer.clearLayers();
    zoneRefs.clear();
    routeRefs.clear();

    const assets = data.assets ? data.assets.features : [];
    $("t-assets-label").hidden = !assets.length;
    $("legend-uav").hidden = !assets.length;
    for (const f of assets) {
      const p = f.properties;
      L.polygon(f.geometry.coordinates[0].map((c) => [c[1], c[0]]), {
        color: RANK_COLOUR[p.rank] || "#5fbf7f", weight: p.rank <= 2 ? 2 : 1,
        fillColor: RANK_COLOUR[p.rank] || "#5fbf7f", fillOpacity: p.rank <= 2 ? 0.6 : 0.25,
      }).bindPopup(
        `<b>${p.class_name}</b> (UAV)<br>${p.status}<br>` +
        `triage rank ${p.rank}` + (p.submergence != null
          ? ` &middot; ${Math.round(p.submergence * 100)}% under water` : "")
      ).addTo(assetsLayer);
    }

    // landslide polygons from the model: relaxed (possible) as outlines, strict filled
    for (const f of (data.landslides ? data.landslides.features : [])) {
      const p = f.properties;
      const strict = p.variant === "strict";
      const rings = f.geometry.coordinates.map((r) => r.map((c) => [c[1], c[0]]));
      L.polygon(rings, strict
        ? { color: p.road_cut ? "#ff4d4d" : "#8c5a1e", weight: p.road_cut ? 2 : 1,
            fillColor: "#c08a3e", fillOpacity: 0.55 }
        : { color: "#d9b38c", weight: 1.2, dashArray: "4 3", fill: false, interactive: false }
      ).bindPopup(
        `<b>${strict ? "Landslide" : "Possible landslide (relaxed)"}</b><br>` +
        `${p.event_id} &middot; ${p.event_date}<br>` +
        `${(p.area_km2 * 100).toFixed(2)} ha` +
        (p.road_cut ? `<br><span class="warn">cuts a road &mdash; blocked for routing</span>` : "")
      ).addTo(landslideLayer);
    }

    for (const f of data.marks.features) {
      const [lon, lat] = f.geometry.coordinates;
      const p = f.properties;
      const target = p.noise ? noiseLayer : marksLayer;
      const slide = p.hazard === "landslide";
      L.circleMarker([lat, lon], {
        radius: p.noise ? 2.5 : slide ? 2.5 + p.impact * 0.03 : 3 + Math.sqrt(p.depth_cm) * 0.22,
        color: p.noise ? "#8b95a1" : "#00000055",
        weight: p.noise ? 0 : 0.5,
        fillColor: p.noise ? "#8b95a1" : slide ? impactColour(p.impact) : depthColour(p.depth_cm),
        fillOpacity: p.noise ? 0.5 : 0.9,
      }).bindPopup(
        (slide
          ? `<b>Landslide mark</b><br>impact <b>${p.impact}</b> / 100<br>` +
            `slide ${p.slide_ha} ha${p.road_cut ? " &middot; <span class=\"warn\">cuts a road</span>" : ""}`
          : `<b>Flood mark</b><br>depth <b>${p.depth_cm} cm</b>`) +
        (p.ground_elev_m != null ? `<br>ground elev ${p.ground_elev_m} m` : "") +
        `<br>${p.noise ? "unclustered (noise)" : p.area + " &middot; zone " + p.zone}`
      ).addTo(target);
    }

    const feats = [...data.zones.features].sort(
      (a, b) => (b.properties.area_km2 || 0) - (a.properties.area_km2 || 0)
    );
    for (const f of feats) {
      const p = f.properties;
      const latlngs = f.geometry.coordinates[0].map((c) => [c[1], c[0]]);
      const poly = L.polygon(latlngs, {
        renderer: svgRenderer,
        color: p.fill, weight: 2.5, opacity: 0.95, dashArray: "6 4",
        fillColor: p.fill,
        fillOpacity: p.tier === "Critical" ? 0.42 : 0.28,
        className: "zone-" + p.tier,
      }).bindPopup(
        `<b>${p.name}</b><br>` +
        `<span style="color:${p.fill};font-weight:700">${p.tier}</span> ` +
        `&middot; score ${(p.severity_score ?? 0).toFixed(3)}<br>` +
        `${p.n_marks} marks &middot; ${(p.area_km2 ?? 0).toFixed(3)} km&sup2;<br>` +
        (p.hazard === "landslide"
          ? `<b>Landslide</b>: ${p.n_slides} slide${p.n_slides === 1 ? "" : "s"}, ${p.slide_ha} ha` +
            (p.roads_cut ? ` &middot; <span class="warn">${p.roads_cut} cut a road</span>` : "") +
            `<br>impact mean ${p.mean_impact} &middot; max ${p.max_impact}<br>`
          : p.mean_depth != null
            ? `depth mean ${p.mean_depth} cm &middot; max ${p.max_depth} cm<br>` : "") +
        (p.rescue && (p.rescue.rank1 + p.rescue.rank2 + p.rescue.rank3)
          ? `<span class="warn">UAV: ${p.rescue.rank1} submerged, ${p.rescue.rank2} isolated/trapped, ` +
            `${p.rescue.rank3} threatened</span><br>` : "") +
        `${(p.localities || []).join(", ")}`
      );
      poly.addTo(zonesLayer);
      zoneRefs.set(p.zone, poly);
    }

    // evacuation routes: zone -> nearest safe high ground
    for (const f of (data.routes ? data.routes.features : [])) {
      const p = f.properties;
      const latlngs = f.geometry.coordinates.map((c) => [c[1], c[0]]);
      const line = L.polyline(latlngs, {
        renderer: svgRenderer,
        color: p.color, weight: 3.5, opacity: 0.95,
        dashArray: "2 9", lineCap: "round",
        className: "evac-route",
      }).bindPopup(
        `<b>Evacuation route — ${p.hazard === "landslide" ? "landslide" : "flood"} zone ${p.zone}</b><br>` +
        `<span style="color:${p.color};font-weight:700">${p.tier}</span> zone ` +
        `&rarr; <b>${p.safe_name}</b> (${p.bearing})<br>` +
        `${p.distance_km} km by road` +
        (p.max_depth_cm > 0 ? ` &middot; deepest water on route ${p.max_depth_cm} cm` : "") +
        (p.hazard === "landslide"
          ? `<br>starts at the nearest open road, ${p.access_m} m from the slide; avoids blocked roads`
          : "")
      );
      line.addTo(routesLayer);
      routeRefs.set(p.zone, line);
    }

    // safe points (static per city)
    for (const sp of (data.city.safe_points || [])) {
      L.marker([sp.lat, sp.lon], {
        icon: L.divIcon({ className: "safe-pin", iconSize: [18, 18],
                          iconAnchor: [9, 9], html: "<span></span>" }),
      }).bindTooltip(`Safe: ${sp.name}`, { direction: "top", offset: [0, -6] })
        .addTo(routesLayer);
    }

    renderPanel(data);
  }

  function renderPanel(data) {
    const s = data.stats;
    const hazards = data.hazards || ["flood"];
    const flood = hazards.includes("flood");
    const slides = hazards.includes("landslide");
    $("stats").innerHTML =
      (flood ? `<span><b>${s.n_wet}</b> ${data.city.source === "model"
        ? "flooded cells near roads" : "marks under water"}</span>` : "") +
      (slides ? `<span><b>${s.n_slides}</b> landslides</span>` +
        `<span class="${s.n_roads_cut ? "warn" : ""}"><b>${s.n_roads_cut}</b> roads cut</span>` : "") +
      `<span><b>${s.n_zones}</b> affected zones</span>` +
      (s.n_rescue != null ? `<span class="${s.n_rescue ? "warn" : ""}"><b>${s.n_rescue}</b> need rescue (UAV)</span>` : "") +
      (flood ? `<span><b>${Math.round(s.max_depth_cm)}</b> cm deepest</span>` : "") +
      (s.n_cutoff
        ? `<span class="warn"><b>${s.n_cutoff}</b> cut off</span>`
        : flood ? `<span><b>${s.n_noise}</b> isolated</span>` : "");
    $("zone-count").textContent = data.summary.length ? `(${data.summary.length})` : "";

    const tbody = $("zone-rows");
    tbody.innerHTML = "";
    $("no-zones").hidden = data.summary.length > 0;
    for (const z of data.summary) {
      const tr = document.createElement("tr");
      const nm = z.name.length > 16 ? z.name.slice(0, 15) + "…" : z.name;
      const rt = z.route;
      const evac = !rt ? "-"
        : !rt.reachable ? `<span class="warn">cut off</span>`
        : `<span title="to ${rt.safe_name}">${rt.bearing} ${rt.distance_km}&nbsp;km</span>`;
      const slide = z.hazard === "landslide";
      const peak = slide ? `<span title="impact 0-100">${z.max_impact ?? "-"}</span>`
                         : `${z.max_depth ?? "-"}`;
      tr.innerHTML =
        `<td><span class="chip" style="background:${data.tier_colour[z.tier]}">${z.tier}</span></td>` +
        `<td title="${slide ? "landslide" : "flood"}: ${z.name}">` +
        `<span class="hz ${slide ? "landslide" : "flood"}"></span>` +
        (z.rescue && z.rescue.rank1 + z.rescue.rank2
          ? `<span class="rescue" title="UAV: buildings/vehicles needing rescue">` +
            `${z.rescue.rank1 + z.rescue.rank2}</span> ` : "") + `${nm}</td>` +
        `<td>${(z.severity_score ?? 0).toFixed(3)}</td>` +
        `<td>${z.n_marks}</td>` +
        `<td>${peak}</td>` +
        `<td class="evac">${evac}</td>`;
      const hi = (on) => {
        const poly = zoneRefs.get(z.zone);
        if (poly) poly.setStyle(on
          ? { weight: 3, opacity: 1, fillOpacity: 0.6 }
          : { weight: 2.5, opacity: 0.95,
              fillOpacity: z.tier === "Critical" ? 0.42 : 0.28 });
        const line = routeRefs.get(z.zone);
        if (line) line.setStyle({ weight: on ? 6 : 3.5, opacity: on ? 1 : 0.95 });
      };
      tr.addEventListener("mouseenter", () => hi(true));
      tr.addEventListener("mouseleave", () => hi(false));
      tr.addEventListener("click", () => {
        const line = routeRefs.get(z.zone);
        const poly = zoneRefs.get(z.zone);
        if (line) { map.fitBounds(line.getBounds().pad(0.15)); line.openPopup(); }
        else if (poly) { map.fitBounds(poly.getBounds().pad(0.4)); poly.openPopup(); }
      });
      tbody.appendChild(tr);
    }
  }

  // ---- fetch loop -------------------------------------------- //
  let timer = null;
  let inflight = null;
  async function refresh() {
    syncLabels();
    const q = new URLSearchParams({
      city: ctl.city.value, stage_m: ctl.stage_m.value, eps_m: ctl.eps_m.value,
      min_samples: ctl.min_samples.value, depth_weight: ctl.depth_weight.value,
      seed: ctl.seed.value,
    });
    if (inflight) inflight.abort();
    inflight = new AbortController();
    $("map").classList.add("loading");
    try {
      const data = await (await fetch("/api/flood?" + q, { signal: inflight.signal })).json();
      draw(data);
      syncLabels();
    } catch (e) {
      if (e.name !== "AbortError") throw e;
      return;
    } finally {
      if (!inflight.signal.aborted) $("map").classList.remove("loading");
    }
  }
  const debounced = () => { clearTimeout(timer); timer = setTimeout(refresh, 200); };

  ctl.city.addEventListener("change", () => { cityChanged = true; refresh(); });
  for (const k of ["stage_m", "eps_m", "min_samples", "depth_weight", "seed"]) {
    ctl[k].addEventListener("input", () => { syncLabels(); debounced(); });
  }

  refresh();
})();
