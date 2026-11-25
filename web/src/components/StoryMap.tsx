"use client";
// The full-bleed map behind the story. One MapLibre instance (via react-map-gl) driven by the
// active beat's Scene: camera, visible layer groups, terrain and animations. Everything it loads
// is local: PMTiles basemap extracts, vendored glyphs/sprites, and the story's own data files.
//
// Motion budget (measured with `node scripts/verify.mjs --perf`):
//  - nothing calls GeoJSON setData per frame: vehicles are HTML markers moved with setLngLat,
//    trails are revealed with feature-state, the runout plays as paint-only buckets, zone badges
//    are HTML markers dodged in screen space;
//  - one motion grammar: outgoing layers fade first, the camera flies (one easing curve), incoming
//    layers arrive in the last 40 % of the flight; under 3D terrain layer switches are stepped
//    (MapLibre's terrain texture cache does not follow paint transitions);
//  - terrain is enabled once per chapter (always via setTerrain, at its final exaggeration), never per beat.
import * as maplibregl from "maplibre-gl";
import type { ExpressionSpecification, FilterSpecification, GeoJSONSource, LayerSpecification, Map as MLMap, SourceSpecification } from "maplibre-gl";
import Map from "react-map-gl/maplibre";
import { Protocol } from "pmtiles";
import { layers as pmLayers, namedFlavor } from "@protomaps/basemaps";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import {
  absAsset, animationsOff, cn, cursor, getMetric, hasMetric, loadJSON, metricString, progress, story, useStory,
  type Bounds, type LonLat, type RouteRun, type Vehicles, type WhatIf,
} from "@/lib/core";
import { C, TIER, cutZone, heroZone } from "@/lib/zones";
import { EventDot, MapPill, SafePin, StopMark, ZoneBadge, puckElement } from "@/components/marks";
import { M, TipProvider } from "@/components/ui";
import { sound } from "@/lib/sound";
import type { LiveScene } from "@/lib/live";

if (typeof window !== "undefined" && !(window as unknown as { __pmtiles?: boolean }).__pmtiles) {
  maplibregl.setWorkerUrl(absAsset("vendor/maplibre-gl-worker.mjs"));
  maplibregl.addProtocol("pmtiles", new Protocol().tile);
  (window as unknown as { __pmtiles?: boolean }).__pmtiles = true;
}

// ------------------------------------------------------------------ scene model
export type Group =
  | "sites" | "arc" | "a-sar2016-all" | "a-chips" | "a-window" | "a-sar2016-win" | "a-depth" | "a-water" | "a-roads" | "a-roads-wet"
  | "a-zones" | "a-zone-num" | "a-safe" | "a-routes" | "a-routes-naive" | "a-whatif" | "a-cutoff" | "a-focus"
  | "w-landsat" | "w-hillshade" | "w-slides" | "w-slides-line" | "w-ndvi" | "w-ndvi-fp" | "w-runout" | "w-runout-cells" | "w-runout-nodes"
  | "w-blocked" | "w-roads" | "w-zones" | "w-zone-num" | "w-places" | "w-safe-old" | "w-safe-new" | "w-move" | "w-routes"
  | "ls28";

export type CameraKey =
  | "world" | "india" | "assam-region" | "assam-chips" | "assam-window" | "assam-zone" | "assam-cut" | "wayanad-3d"
  | "wayanad-valley" | "wayanad-top" | "wayanad-runout" | "wayanad-zone" | "ls28";

export type Anim = "hero" | "flood-naive" | "flood-both" | "way-both" | "runout" | "safe-move" | "replay";
/** how the story arrived at this beat: a chapter change gets the longer grammar */
export type Transition = "none" | "short" | "chapter";

export interface Scene {
  camera: CameraKey;
  layers: Group[];
  terrain?: boolean;
  anim?: Anim;
  /** route focus: a zone id, "table" (follow the table selection) or "all" */
  zone?: number | "table" | "all" | "hero";
  /** darken the map under a full DOM visual */
  dim?: boolean;
  /** a caption sits over the top of the map (date ticker etc.): keep content below it */
  overlay?: boolean;
  /** chapter title beat: the title card shows during the flight and gives way as the camera lands */
  title?: boolean;
}

// ------------------------------------------------------------------ colours
const tierExpr = ["match", ["get", "tier"], "Critical", TIER.Critical, "High", TIER.High, "Moderate", TIER.Moderate, TIER.Low];
/** the depth ramp of the flood layers (assam/depth_legend.json), used for water on roads too */
const depthExpr = ["interpolate", ["linear"], ["get", "depth_cm"], 10, "#1d4e89", 50, "#2a7fb8", 100, "#3fb1d6", 200, "#8fdcea", 300, "#e6fbff"];
const OCEAN = "#0a1826";
const EASE = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const FLIGHT_MS = { none: 1600, short: 2400, chapter: 3200 } as const;
const TERRAIN_EXAGGERATION = 1.5;

// ------------------------------------------------------------------ basemap style
const BANDS: [string, number, number][] = [
  // source, minzoom, maxzoom (exclusive) of the layers drawn from it
  ["world", 0, 4.5],
  ["india", 4.5, 8.5],
  ["assam", 8.5, 24],
  ["wayanad", 8.5, 24],
];

function baseStyle(): maplibregl.StyleSpecification {
  const flavor = {
    ...namedFlavor("dark"),
    background: "#06080c", earth: "#0c1016", water: OCEAN, park_a: "#0f1a16", park_b: "#0f1a16",
    wood_a: "#0e1814", wood_b: "#0e1814", scrub_a: "#10161a", scrub_b: "#10161a",
  };
  const sources: Record<string, SourceSpecification> = {};
  const layers: LayerSpecification[] = [];
  BANDS.forEach(([name, zmin, zmax], bi) => {
    sources[`pm-${name}`] = { type: "vector", url: `pmtiles://${absAsset(`basemap/tiles/${name}.pmtiles`)}` };
    for (const l of pmLayers(`pm-${name}`, flavor, { lang: "en" }) as LayerSpecification[]) {
      if (l.type === "background") {
        if (bi === 0) layers.push({ ...l, id: "bg" });
        continue;
      }
      if (["pois", "roads_shields", "roads_oneway", "address_label"].includes(l.id)) continue;
      const lz = (l as { minzoom?: number }).minzoom ?? 0;
      const hz = (l as { maxzoom?: number }).maxzoom ?? 24;
      const spec = { ...l, id: `${name}-${l.id}`, minzoom: Math.max(lz, zmin), maxzoom: Math.min(hz, zmax) } as LayerSpecification;
      if (spec.type === "symbol") spec.paint = { ...(spec.paint ?? {}), "text-opacity": 0.6 } as typeof spec.paint;
      if ((spec.minzoom ?? 0) < (spec.maxzoom ?? 24)) layers.push(spec);
    }
  });
  return { version: 8, glyphs: absAsset("basemap/fonts/{fontstack}/{range}.pbf"), sprite: absAsset("basemap/sprites/dark"), sources, layers };
}

// ------------------------------------------------------------------ overlay layers
interface Overlay {
  group: Group;
  layer: LayerSpecification;
  fade?: Record<string, number>; // paint values when shown; 0 when hidden
}
const FONT = ["Noto Sans Medium"];
const imgSrc = (url: string, b: Bounds): SourceSpecification => {
  const [[s, w], [n, e]] = b.bounds;
  return { type: "image", url: absAsset(url), coordinates: [[w, n], [e, n], [e, s], [w, s]] };
};
const raster = (id: string, group: Group, source: string, opacity: number, linear = false): Overlay => ({
  group,
  layer: {
    id, type: "raster", source,
    paint: { "raster-opacity": 0, "raster-opacity-transition": { duration: 600, delay: 0 }, "raster-fade-duration": 0, ...(linear ? { "raster-resampling": "linear" } : {}) },
  } as LayerSpecification,
  fade: { "raster-opacity": opacity },
});
function line(id: string, group: Group, source: string, paint: Record<string, unknown>, opacity = 1, filter?: unknown): Overlay {
  const layer = { id, type: "line", source, layout: { "line-cap": "round", "line-join": "round" }, paint: { ...paint, "line-opacity": 0, "line-opacity-transition": { duration: 500, delay: 0 } } } as Record<string, unknown>;
  if (filter) layer.filter = filter;
  return { group, layer: layer as unknown as LayerSpecification, fade: { "line-opacity": opacity } };
}
function fill(id: string, group: Group, source: string, paint: Record<string, unknown>, opacity: number, filter?: unknown): Overlay {
  const layer = { id, type: "fill", source, paint: { ...paint, "fill-opacity": 0, "fill-opacity-transition": { duration: 500, delay: 0 } } } as Record<string, unknown>;
  if (filter) layer.filter = filter;
  return { group, layer: layer as unknown as LayerSpecification, fade: { "fill-opacity": opacity } };
}
function circle(id: string, group: Group, source: string, paint: Record<string, unknown>, filter?: unknown, op = 1): Overlay {
  const layer = {
    id, type: "circle", source,
    paint: { ...paint, "circle-opacity": 0, "circle-stroke-opacity": 0, "circle-opacity-transition": { duration: 450, delay: 0 }, "circle-stroke-opacity-transition": { duration: 450, delay: 0 } },
  } as Record<string, unknown>;
  if (filter) layer.filter = filter;
  return { group, layer: layer as unknown as LayerSpecification, fade: { "circle-opacity": op, "circle-stroke-opacity": op } };
}
function symbol(id: string, group: Group, source: string, layout: Record<string, unknown>, paint: Record<string, unknown>, filter?: unknown): Overlay {
  const layer: Record<string, unknown> = { id, type: "symbol", source, layout: { visibility: "none", "text-font": FONT, ...layout }, paint };
  if (filter) layer.filter = filter;
  return { group, layer: layer as unknown as LayerSpecification };
}

/** S.A.V.I.O.R route: soft glow, dark casing, teal core; flowing dashes and chevrons once drawn. */
function routeStack(prefix: string, group: Group, source: string, filter: unknown, flow = true): Overlay[] {
  const out = [
    line(`${prefix}-glow`, group, source, { "line-color": C.savior, "line-width": 12, "line-blur": 6 }, 0.2, filter),
    line(`${prefix}-casing`, group, source, { "line-color": "#05070b", "line-width": 6 }, 0.95, filter),
    line(`${prefix}-core`, group, source, { "line-color": C.savior, "line-width": 3 }, 1, filter),
  ];
  if (flow) out.push(line(`${prefix}-flow`, group, source, { "line-color": "#b9f7ee", "line-width": 1.4, "line-dasharray": [0, 4, 3] }, 0.75, filter));
  out.push(symbol(`${prefix}-chev`, group, source,
    { "symbol-placement": "line", "symbol-spacing": 90, "text-field": "›", "text-size": 17, "text-rotation-alignment": "map", "text-keep-upright": false, "text-allow-overlap": true, "text-ignore-placement": true, "text-offset": [0, -0.08] },
    { "text-color": "#d9fbf6", "text-halo-color": "#05070b", "text-halo-width": 0.8 }, filter));
  return out;
}
/** hazard-blind route: violet dashes, a red glow where it enters danger */
function blindStack(prefix: string, group: Group, source: string, filter: unknown, dangerSrc?: string): Overlay[] {
  const out: Overlay[] = [];
  if (dangerSrc) out.push(line(`${prefix}-danger`, group, dangerSrc, { "line-color": C.danger, "line-width": 11, "line-blur": 5 }, 0.55, ["==", ["get", "kind"], "naive"]));
  out.push(line(`${prefix}`, group, source, { "line-color": C.blind, "line-width": 3.2, "line-dasharray": [1.6, 1.4] }, 0.95, filter));
  return out;
}

const FOCUS_DIM = 0.62;
/** transparent centre -> FOCUS_DIM at the edge; drawn once on a canvas */
function focusImage(): string {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const g = c.getContext("2d");
  if (!g) return "";
  const r = g.createRadialGradient(128, 128, 0, 128, 128, 128);
  r.addColorStop(0, "rgba(5,7,11,0)");
  r.addColorStop(0.42, "rgba(5,7,11,0)");
  r.addColorStop(1, `rgba(5,7,11,${FOCUS_DIM})`);
  g.fillStyle = `rgba(5,7,11,${FOCUS_DIM})`;
  g.fillRect(0, 0, 256, 256);
  g.clearRect(0, 0, 256, 256);
  g.fillStyle = r;
  g.fillRect(0, 0, 256, 256);
  // corners beyond the circle stay at the edge value
  const d = g.getImageData(0, 0, 256, 256);
  for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) if (Math.hypot(x - 127.5, y - 127.5) > 127) d.data[(y * 256 + x) * 4 + 3] = Math.round(FOCUS_DIM * 255);
  g.putImageData(d, 0, 0);
  return c.toDataURL("image/png");
}
const RUNOUT_BUCKETS = 10;

function assamOverlays(): Overlay[] {
  return [
    raster("a-sar2016-all", "a-sar2016-all", "a-sar2016-all", 0.75),
    raster("a-sar2016-win", "a-sar2016-win", "a-sar2016-win", 0.5),
    raster("a-depth", "a-depth", "a-depth", 0.92),
    raster("a-water", "a-water", "a-water", 0.9, true),
    fill("a-chips-fill", "a-chips", "a-chips", { "fill-color": C.flood }, 0.06),
    line("a-chips-line", "a-chips", "a-chips", { "line-color": "#8fc3f5", "line-width": 0.8 }, 0.55),
    line("a-window-line", "a-window", "a-window", { "line-color": C.ink, "line-width": 1.4, "line-dasharray": [2, 2] }, 0.8),
    // soft radial dim around the focused route: a gradient image over the route, a flat fill outside it
    raster("a-focus-img", "a-focus", "a-focus-img", 1, true),
    fill("a-focus-out", "a-focus", "a-focus", { "fill-color": "#05070b" }, FOCUS_DIM),
    // the router's view of the roads: brighter than the basemap, flooded edges on the depth ramp
    line("a-roads", "a-roads", "a-roads", { "line-color": "#a3afc2", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.5, 14, 1.7] }, 0.5),
    line("a-roads-wet", "a-roads-wet", "a-roads-wet", { "line-color": depthExpr, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1.2, 14, 3.4] }, 0.95, ["!", ["get", "closed"]]),
    line("a-roads-closed", "a-roads-wet", "a-roads-wet", { "line-color": C.danger, "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1.4, 14, 3.2], "line-dasharray": [1.2, 1.1] }, 1, ["get", "closed"]),
    symbol("a-roads-closed-x", "a-roads-wet", "a-roads-wet",
      { "symbol-placement": "line", "symbol-spacing": 34, "text-field": "×", "text-size": 13, "text-allow-overlap": true, "text-ignore-placement": true },
      { "text-color": "#ffd0d6", "text-halo-color": "#05070b", "text-halo-width": 1 }, ["get", "closed"]),
    fill("a-zones-fill", "a-zones", "a-zones", { "fill-color": tierExpr }, 0.2),
    line("a-zones-line", "a-zones", "a-zones", { "line-color": tierExpr, "line-width": 1.6 }, 0.95),
    ...blindStack("a-route-naive", "a-routes-naive", "a-routes", ["==", ["get", "kind"], "naive"], "a-danger"),
    ...routeStack("a-route", "a-routes", "a-routes", ["==", ["get", "kind"], "savior"]),
    line("a-whatif-danger", "a-whatif", "a-whatif-danger", { "line-color": C.danger, "line-width": 11, "line-blur": 5 }, 0.6),
    ...routeStack("a-whatif", "a-whatif", "a-whatif", null, false),
  ];
}

function wayanadOverlays(): Overlay[] {
  return [
    {
      group: "w-hillshade",
      layer: { id: "w-hillshade", type: "hillshade", source: "w-dem-hs", paint: { "hillshade-exaggeration": 0, "hillshade-shadow-color": "#000000", "hillshade-highlight-color": "#3a4556", "hillshade-accent-color": "#11161d" } },
      fade: { "hillshade-exaggeration": 0.55 },
    },
    raster("w-landsat", "w-landsat", "w-landsat", 0.85),
    raster("w-ndvi", "w-ndvi", "w-ndvi", 0.9),
    raster("w-runout", "w-runout", "w-runout", 0.85),
    line("w-roads", "w-roads", "w-roads", { "line-color": "#b4bfcf", "line-width": ["interpolate", ["linear"], ["zoom"], 12, 0.6, 15, 1.8] }, 0.6),
    fill("w-slides-relaxed", "w-slides", "w-slides", { "fill-color": C.slide }, 0.18, ["==", ["get", "variant"], "relaxed"]),
    line("w-slides-relaxed-line", "w-slides", "w-slides", { "line-color": C.slide, "line-width": 1.4, "line-dasharray": [2, 1.5] }, 0.9, ["==", ["get", "variant"], "relaxed"]),
    fill("w-slides-strict", "w-slides", "w-slides", { "fill-color": C.slide }, 0.65, ["==", ["get", "variant"], "strict"]),
    line("w-slides-strict-line", "w-slides", "w-slides", { "line-color": "#ffb37a", "line-width": 1.6 }, 1, ["==", ["get", "variant"], "strict"]),
    line("w-slides-outline-relaxed", "w-slides-line", "w-slides", { "line-color": "#ffd2ad", "line-width": 1.4, "line-dasharray": [2, 1.5] }, 0.95, ["==", ["get", "variant"], "relaxed"]),
    line("w-slides-outline-strict", "w-slides-line", "w-slides", { "line-color": "#ffd2ad", "line-width": 2 }, 1, ["==", ["get", "variant"], "strict"]),
    line("w-ndvi-fp", "w-ndvi-fp", "w-ndvi-fp", { "line-color": C.amber, "line-width": 1.6 }, 0.9),
    circle("w-ndvi-fp-ring", "w-ndvi-fp", "w-ndvi-fp-pts", { "circle-radius": 22, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": C.amber, "circle-stroke-width": 1.8 }),
    {
      group: "w-runout-nodes",
      layer: {
        id: "w-runout-nodes", type: "heatmap", source: "w-runout-nodes",
        paint: {
          "heatmap-radius": 14, "heatmap-intensity": 0.6, "heatmap-opacity": 0, "heatmap-opacity-transition": { duration: 600, delay: 0 },
          "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"], 0, "rgba(255,84,104,0)", 0.3, "rgba(255,84,104,0.22)", 1, "rgba(255,84,104,0.5)"],
        },
      },
      fade: { "heatmap-opacity": 0.85 },
    },
    // the runout path in buckets of descent steps: the animation only changes constant paint values
    ...Array.from({ length: RUNOUT_BUCKETS }, (_, k) =>
      circle(`w-runout-cells-${k}`, "w-runout-cells", "w-runout-cells",
        { "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 2.2, 15, 6], "circle-color": "#6ec8ff", "circle-blur": 0.4 },
        ["==", ["get", "bucket"], k], 0.9)),
    line("w-blocked", "w-blocked", "w-blocked", { "line-color": C.danger, "line-width": 3.4, "line-dasharray": [1.2, 1] }, 0.95),
    fill("w-zones-fill", "w-zones", "w-zones", { "fill-color": tierExpr }, 0.2),
    line("w-zones-line", "w-zones", "w-zones", { "line-color": tierExpr, "line-width": 1.4 }, 0.9),
    ...routeStack("w-route", "w-routes", "w-routes", ["==", ["get", "kind"], "savior"], false),
    line("w-move", "w-move", "w-move", { "line-color": "#5ee6d4", "line-width": 3.6 }, 1),
    symbol("w-places", "w-places", "w-places", { "text-field": ["get", "name"], "text-size": 11.5, "text-variable-anchor": ["top", "bottom", "right", "left"], "text-radial-offset": 1, "symbol-sort-key": ["get", "prio"] },
      { "text-color": "#b9c3d3", "text-halo-color": "#05070b", "text-halo-width": 1.4 }),
  ];
}

function globalOverlays(): Overlay[] {
  return [
    {
      group: "arc",
      layer: {
        id: "arc", type: "line", source: "arc", layout: { "line-cap": "round" },
        paint: { "line-width": 3, "line-opacity": 0, "line-opacity-transition": { duration: 400, delay: 0 }, "line-gradient": ["step", ["line-progress"], C.savior, 0.001, "rgba(0,0,0,0)"] },
      } as LayerSpecification,
      fade: { "line-opacity": 0.95 },
    },
  ];
}

// ------------------------------------------------------------------ HTML marks
interface Mark {
  id: string;
  groups: Group[];
  ll: LonLat;
  marker: maplibregl.Marker;
  el: HTMLDivElement;
  root?: Root;
  zone?: number;           // zone badges
  lead?: SVGLineElement;   // leader line back to the zone
  dot?: SVGCircleElement;
  safeName?: string;       // safe-point pins
  stagger?: number;        // 28-event dots: pop order
}

/** MapLibre fades markers its terrain-occlusion test thinks are hidden (0.2 by default); on these
 *  steep slopes the test misfires, so story marks stay solid and cameras keep them in view. */
const SOLID = { opacity: "1", opacityWhenCovered: "1" } as const;

/** Re-place every visible mark: a marker's screen position includes the terrain height under it,
 *  which changes when terrain turns on and once the elevation tiles arrive. */
function refreshMarks(ctx: Ctx) {
  for (const m of [...ctx.marks, ...ctx.liveMarks]) if (m.stagger == null && m.el.dataset.hidden === undefined) m.marker.setLngLat(m.ll);
  for (const t of ctx.temp) t.setLngLat(t.getLngLat());
  if (ctx.cursorMk) ctx.cursorMk.setLngLat(ctx.cursorMk.getLngLat());
  layoutZones(ctx);
}

function mountMark(map: MLMap, id: string, ll: LonLat, node: ReactNode, groups: Group[], o: { anchor?: maplibregl.PositionAnchor; z?: number; zone?: number } = {}): Mark {
  const el = document.createElement("div");
  el.className = "mk";
  el.dataset.hidden = "";
  el.dataset.mark = id;
  if (o.z) el.style.zIndex = String(o.z);
  const body = document.createElement("div");
  el.appendChild(body);
  const root = createRoot(body);
  root.render(<TipProvider>{node}</TipProvider>);
  const marker = new maplibregl.Marker({ element: el, anchor: o.anchor ?? "center", ...SOLID }).setLngLat(ll).addTo(map);
  return { id, groups, ll, marker, el, root, zone: o.zone };
}

function rerender(m: Mark, node: ReactNode) {
  m.root?.render(<TipProvider>{node}</TipProvider>);
}

function setMarkVisible(m: Mark, on: boolean) {
  if (on) delete m.el.dataset.hidden;
  else m.el.dataset.hidden = "";
}

// ------------------------------------------------------------------ vehicles
interface Run { key: string; run: RouteRun; color: string; dashed: boolean; zone?: string }
const empty: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

function posAt(run: RouteRun, t: number): LonLat {
  const { coords, t_s } = run;
  if (t <= 0) return coords[0];
  for (let i = 1; i < coords.length; i++) {
    if (t_s[i] < t) continue;
    const f = (t - t_s[i - 1]) / Math.max(1e-6, t_s[i] - t_s[i - 1]);
    const a = coords[i - 1], b = coords[i];
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  }
  return coords[coords.length - 1];
}

function bearingOf(a: LonLat, b: LonLat): number {
  const r = Math.PI / 180;
  const y = Math.sin((b[0] - a[0]) * r) * Math.cos(b[1] * r);
  const x = Math.cos(a[1] * r) * Math.sin(b[1] * r) - Math.sin(a[1] * r) * Math.cos(b[1] * r) * Math.cos((b[0] - a[0]) * r);
  return Math.atan2(y, x) / r;
}

// ------------------------------------------------------------------ the component
interface Ctx {
  map: MLMap;
  token: number;
  raf: number;
  timers: number[];
  wayanad: Promise<void> | null;
  bounds: Record<string, [number, number, number, number]>;
  vehicles: Vehicles | null;
  overlays: Overlay[];
  scene: Scene | null;
  shown: Set<Group>;
  marks: Mark[];
  temp: maplibregl.Marker[];          // per-animation marks (pucks, stop marks)
  cursorMk: maplibregl.Marker | null;
  zoneOnly: number | null;
  cutZones: number[] | null;          // what-if cut-off zones (null = published)
  routes: GeoJSON.FeatureCollection | null;
  original: Record<string, GeoJSON.FeatureCollection>; // recorded data, restored after a live run
  ls28Lons: number[];
  live: LiveScene | null;
  liveMarks: Mark[];
  flow: number;
  terrainOn: boolean;
  pad: Pad;
  whatif: number | null;
  moved: boolean; // the refuge arrow has reached the new safe point
  onReady?: () => void;
}
type Pad = { left: number; bottom: number };

let CTX: Ctx | null = null;

export default function StoryMap({ scene, transition, padLeft }: { scene: Scene; transition: Transition; padLeft: number }) {
  const ctxRef = useRef<Ctx | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [ready, setReady] = useState(false); // canvas hidden until the first scene is in place (no world flash)
  const [style] = useState(baseStyle);
  const pad = useRef<Pad>({ left: padLeft, bottom: 0 });
  useEffect(() => {
    pad.current = { left: padLeft, bottom: 0 };
    if (ctxRef.current) ctxRef.current.pad = pad.current;
  }, [padLeft]);

  const zoneSel = useStory((s) => s.zone);
  const block = useStory((s) => s.block);
  useEffect(() => {
    if (!loaded || !ctxRef.current) return;
    void applyScene(ctxRef.current, scene, pad.current, transition);
    // the transition belongs to this scene change only
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, scene]);
  useEffect(() => {
    const ctx = ctxRef.current;
    if (!loaded || !ctx || scene.zone !== "table") return;
    focusZone(ctx, zoneSel, pad.current);
  }, [loaded, zoneSel, scene.zone]);
  useEffect(() => {
    const ctx = ctxRef.current;
    if (!loaded || !ctx) return;
    void setWhatIf(ctx, block, scene.layers.includes("a-whatif"));
  }, [loaded, block, scene.layers]);

  return (
    <div className={cn("absolute inset-0 transition-[filter,opacity] duration-700", scene.dim && "brightness-[0.35] saturate-50", !ready && "opacity-0")} data-map>
      <Map
        mapLib={maplibregl}
        mapStyle={style}
        initialViewState={{ longitude: 80, latitude: 18, zoom: 1.6 }}
        attributionControl={{ compact: true, customAttribution: "© OpenStreetMap contributors · Protomaps" }}
        scrollZoom={false}
        dragRotate={false}
        touchZoomRotate={false}
        touchPitch={false}
        maxPitch={70}
        pixelRatio={typeof window === "undefined" ? 1 : Math.min(window.devicePixelRatio || 1, 1.5)}
        fadeDuration={0}
        style={{ position: "absolute", inset: 0 }}
        onLoad={async (e) => {
          const map = e.target as unknown as MLMap;
          ctxRef.current = await setup(map, pad.current);
          ctxRef.current.onReady = () => setReady(true);
          (window as unknown as { __savior?: unknown }).__savior = { map, ctx: ctxRef.current };
          setLoaded(true);
        }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ setup
async function setup(map: MLMap, pad: Pad): Promise<Ctx> {
  const [win, chips, depth, water, zones, vehicles, ls28, safe, routes, wet] = await Promise.all([
    loadJSON<Bounds>("data/assam/sar_2016_window.bounds.json"),
    loadJSON<Bounds>("data/assam/sar_2016.bounds.json"),
    loadJSON<Bounds>("data/assam/depth.bounds.json"),
    loadJSON<Bounds>("data/assam/depth_display.bounds.json"),
    loadJSON<GeoJSON.FeatureCollection>("data/assam/zones.geojson"),
    loadJSON<Vehicles>("data/vehicles.json"),
    loadJSON<{ scenes: { scene: string; name: string; lon: number; lat: number; blind: { cross: number; routes: number } }[] }>("data/landslide_28_scenes.json"),
    loadJSON<GeoJSON.FeatureCollection>("data/assam/safe_points.geojson"),
    loadJSON<GeoJSON.FeatureCollection>("data/assam/routes.geojson"),
    loadJSON<GeoJSON.FeatureCollection>("data/assam/roads_wet.geojson"),
  ]);
  const bb = (b: Bounds): [number, number, number, number] => [b.bounds[0][1], b.bounds[0][0], b.bounds[1][1], b.bounds[1][0]];
  const lons = ls28.scenes.map((r) => r.lon), lats = ls28.scenes.map((r) => r.lat);
  const ctx: Ctx = {
    map, token: 0, raf: 0, timers: [], wayanad: null, vehicles, overlays: [], scene: null, shown: new Set(), marks: [], temp: [],
    cursorMk: null, zoneOnly: null, cutZones: null, routes, original: { "a-zones": zones, "a-routes": routes }, ls28Lons: lons,
    live: null, liveMarks: [], flow: 0, terrainOn: false, pad, whatif: null, moved: false,
    bounds: {
      window: bb(win), chips: bb(chips),
      ls28: [Math.min(...lons) - 4, Math.min(...lats) - 4, Math.max(...lons) + 4, Math.max(...lats) + 4],
      india: [68.0, 7.0, 97.5, 35.5],
    },
  };
  const [w, s, e, n] = ctx.bounds.window;
  const add = (id: string, src: SourceSpecification) => {
    if (!map.getSource(id)) map.addSource(id, src);
  };
  add("a-sar2016-all", imgSrc("data/assam/sar_2016.webp", chips));
  add("a-sar2016-win", imgSrc("data/assam/sar_2016_window.webp", win));
  add("a-depth", imgSrc("data/assam/depth.png", depth));
  add("a-water", imgSrc("data/assam/depth_display.webp", water));
  add("a-chips", { type: "geojson", data: absAsset("data/assam/chips.geojson") });
  add("a-window", { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: [[w, s], [e, s], [e, n], [w, n], [w, s]] } } });
  add("a-roads", { type: "geojson", data: absAsset("data/assam/roads.geojson") });
  add("a-roads-wet", { type: "geojson", data: wet });
  add("a-zones", { type: "geojson", data: zones });
  add("a-routes", { type: "geojson", data: routes });
  add("a-danger", { type: "geojson", data: absAsset("data/assam/routes_danger.geojson") });
  add("a-whatif", { type: "geojson", data: empty });
  add("a-whatif-danger", { type: "geojson", data: empty });
  add("a-focus", { type: "geojson", data: empty });
  add("a-focus-img", { type: "image", url: focusImage(), coordinates: [[w, n], [e, n], [e, s], [w, s]] });
  add("veh-trail", { type: "geojson", data: empty });
  add("veh-ghost", { type: "geojson", data: empty });
  const A: LonLat = [(w + e) / 2, (s + n) / 2], W: LonLat = [76.1456, 11.4795];
  add("arc", { type: "geojson", lineMetrics: true, data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: greatCircle(A, W, 96) } } });
  ctx.overlays = [...assamOverlays(), ...globalOverlays()];
  for (const o of ctx.overlays) map.addLayer(o.layer);
  // vehicle trails: revealed segment by segment with feature-state (no setData per frame)
  const on = ["case", ["boolean", ["feature-state", "on"], false], 1, 0];
  const lay = { "line-cap": "round", "line-join": "round" } as const;
  map.addLayer({ id: "veh-ghost", type: "line", source: "veh-ghost", layout: lay, paint: { "line-color": ["get", "color"], "line-width": 3, "line-opacity": 0.4, "line-dasharray": [1.6, 1.4] } });
  map.addLayer({ id: "veh-trail-glow", type: "line", source: "veh-trail", filter: ["!", ["get", "dashed"]], layout: lay, paint: { "line-color": ["get", "color"], "line-width": 12, "line-blur": 6, "line-opacity": ["*", 0.2, on] as never } });
  map.addLayer({ id: "veh-trail-casing", type: "line", source: "veh-trail", filter: ["!", ["get", "dashed"]], layout: lay, paint: { "line-color": "#05070b", "line-width": 6, "line-opacity": on as never } });
  map.addLayer({ id: "veh-trail-core", type: "line", source: "veh-trail", filter: ["!", ["get", "dashed"]], layout: lay, paint: { "line-color": ["get", "color"], "line-width": 3.2, "line-opacity": on as never } });
  map.addLayer({ id: "veh-trail-dash", type: "line", source: "veh-trail", filter: ["get", "dashed"], layout: lay, paint: { "line-color": ["get", "color"], "line-width": 3.4, "line-dasharray": [1.6, 1.4], "line-opacity": on as never } });

  // HTML marks: zone badges, safe-point pins, sites, the 28 events
  for (const f of zones.features) {
    const z = Number(f.properties?.zone);
    ctx.marks.push(zoneMark(map, `zone-${z}`, z, [Number(f.properties?.centroid_lon), Number(f.properties?.centroid_lat)], ["a-zone-num"]));
  }
  for (const f of safe.features.filter((x) => x.properties?.used)) {
    const name = String(f.properties?.name ?? "");
    const m = mountMark(map, `safe-${name}`, (f.geometry as GeoJSON.Point).coordinates as LonLat,
      <SafePin label={name.replace(/\s*\(.*\)$/, "")} />, ["a-safe"], { anchor: "bottom", z: 4 });
    m.safeName = name;
    ctx.marks.push(m);
  }
  ctx.marks.push(mountMark(map, "site-assam", A, <SiteMark name="Assam" color={C.flood} />, ["sites"], { z: 3 }));
  ctx.marks.push(mountMark(map, "site-wayanad", W, <SiteMark name="Wayanad" color={C.slide} />, ["sites"], { z: 3 }));
  ls28.scenes.forEach((r, i) => {
    const blind = r.blind.cross > 0;
    const m = mountMark(map, `ls28-${r.scene}`, [r.lon, r.lat],
      <EventHover k={r.scene}><EventDot blind={blind} routes={r.blind.routes} label={blind ? r.name.replace(/\s*\(\d{4}\)$/, "") : undefined} /></EventHover>,
      ["ls28"], { z: blind ? 3 : 2 });
    m.stagger = i;
    ctx.marks.push(m);
  });

  CTX = ctx;
  map.on("move", () => layoutZones(ctx));
  map.on("movestart", () => document.documentElement.setAttribute("data-moving", ""));
  map.on("moveend", () => {
    window.setTimeout(() => {
      if (!map.isMoving()) document.documentElement.removeAttribute("data-moving");
    }, 120);
  });
  map.on("moveend", () => placePills());
  let demPending = false;
  map.on("sourcedata", (e) => {
    if (e.sourceId !== "w-dem" || !ctx.terrainOn || demPending) return;
    demPending = true;
    requestAnimationFrame(() => {
      demPending = false;
      refreshMarks(ctx);
    });
  });
  map.on("idle", () => ctx.terrainOn && refreshMarks(ctx));
  if (animationsOff()) document.documentElement.setAttribute("data-static", "");
  // chart hover -> a cursor dot on the route
  cursor.subscribe(() => moveCursor(ctx));
  // load chapter 2 (sources, terrain tiles, images) while the first beats play
  const idle = (window as unknown as { requestIdleCallback?: (f: () => void) => void }).requestIdleCallback ?? ((f: () => void) => window.setTimeout(f, 400));
  idle(() => {
    void ensureWayanad(ctx).then(() => {
      // compile the terrain shaders now, while a still beat is read, not during the chapter flight
      const warm = () => {
        if (ctx.terrainOn || ctx.scene?.terrain || map.isMoving()) return;
        map.setTerrain({ source: "w-dem", exaggeration: 0.01 });
        map.once("render", () => {
          if (!ctx.terrainOn) map.setTerrain(null);
        });
        map.triggerRepaint();
      };
      if (map.isMoving()) map.once("moveend", () => window.setTimeout(warm, 1500)); // not "idle": flowing dashes keep the map busy
      else warm();
    });
  });
  return ctx;
}

function SiteMark({ name, color }: { name: string; color: string }) {
  return (
    <span className="relative flex items-center" data-site={name}>
      <span className="size-3.5 rounded-full border-2 border-[#05070b]" style={{ background: color, boxShadow: `0 0 18px 6px ${color}66` }} />
      <MapPill className="absolute top-1/2 left-5 -translate-y-1/2 text-[14px]">{name}</MapPill>
    </span>
  );
}

function EventHover({ k, children }: { k: string; children: ReactNode }) {
  if (!hasMetric(`ls28.s.${k}.name`)) return <>{children}</>;
  return (
    <span className="group relative inline-flex cursor-help" data-ev={k}>
      {children}
      <span className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 -translate-x-1/2 opacity-0 transition-opacity group-hover:opacity-100">
        <span className="map-pill flex-col items-start gap-0.5 rounded-xl px-3 py-1.5 text-[12px]">
          <b>{metricString(`ls28.s.${k}.name`)}{hasMetric(`ls28.s.${k}.date`) ? ` · ${getMetric(`ls28.s.${k}.date`).display}` : ""}</b>
          <span>Debris-blind: <M id={`ls28.s.${k}.blind`} className="no-underline" /> routes through debris</span>
          <span>S.A.V.I.O.R: <M id={`ls28.s.${k}.aware`} className="no-underline" /></span>
        </span>
      </span>
    </span>
  );
}

function zoneMark(map: MLMap, id: string, z: number, ll: LonLat, groups: Group[]): Mark {
  const m = mountMark(map, id, ll, <ZoneBadge z={z} pulse={!animationsOff()} />, groups, { z: 5, zone: z });
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "zm-lead");
  svg.setAttribute("width", "1");
  svg.setAttribute("height", "1");
  svg.style.left = "50%";
  svg.style.top = "50%";
  const ln = document.createElementNS(ns, "line");
  ln.setAttribute("stroke", "#c9d2e0");
  ln.setAttribute("stroke-width", "1");
  ln.setAttribute("stroke-opacity", "0.7");
  const dot = document.createElementNS(ns, "circle");
  dot.setAttribute("r", "2.6");
  dot.setAttribute("stroke", "#05070b");
  const tierId = hasMetric(`zone.${z}.tier`) ? `zone.${z}.tier` : `wzone.${z}.tier`;
  dot.setAttribute("fill", TIER[String(hasMetric(tierId) ? getMetric(tierId).value : "Low")] ?? TIER.Low);
  svg.append(ln, dot);
  m.el.insertBefore(svg, m.el.firstChild);
  m.lead = ln;
  m.dot = dot;
  return m;
}

/** Zone badges never overlap: dodge them apart in screen space (>= 36 px) and draw a thin leader
 *  line back to each zone's true position when a badge had to move. DOM only. */
function layoutZones(ctx: Ctx) {
  const { map } = ctx;
  const vis = [...ctx.marks, ...ctx.liveMarks].filter((m) => m.zone != null && m.el.dataset.hidden === undefined);
  if (!vis.length) return;
  const pts = vis.map((m) => {
    const p = map.project(m.ll);
    return { x: p.x, y: p.y, ox: p.x, oy: p.y };
  });
  const D = 36;
  for (let it = 0; it < 80; it++) {
    let moved = false;
    for (let i = 0; i < pts.length; i++) {
      for (let j = i + 1; j < pts.length; j++) {
        const dx = pts[j].x - pts[i].x, dy = pts[j].y - pts[i].y, d = Math.hypot(dx, dy);
        if (d >= D) continue;
        const ux = d > 0.01 ? dx / d : 1, uy = d > 0.01 ? dy / d : 0, push = (D - d) / 2 + 0.05;
        pts[i].x -= ux * push; pts[i].y -= uy * push;
        pts[j].x += ux * push; pts[j].y += uy * push;
        moved = true;
      }
    }
    if (!moved) break;
  }
  vis.forEach((m, i) => {
    const dx = pts[i].x - pts[i].ox, dy = pts[i].y - pts[i].oy;
    m.marker.setOffset([dx, dy]);
    const far = Math.hypot(dx, dy) > 4;
    m.lead?.setAttribute("x2", far ? String(-dx) : "0");
    m.lead?.setAttribute("y2", far ? String(-dy) : "0");
    m.dot?.setAttribute("cx", String(-dx));
    m.dot?.setAttribute("cy", String(-dy));
    m.dot?.setAttribute("opacity", far ? "1" : "0");
  });
}

/** HTML markers sit on whichever world copy is nearest where they were drawn before; on the world
 *  map put every event on the copy nearest the camera centre (so none hides under the card). */
function pinToView(ctx: Ctx) {
  const c = ctx.map.getCenter().lng;
  for (const m of ctx.marks) {
    if (m.stagger == null) continue;
    let lon = m.ll[0];
    while (lon - c > 180) lon -= 360;
    while (lon - c < -180) lon += 360;
    const mk = m.marker as unknown as { _pos?: unknown; _flatPos?: unknown };
    mk._pos = undefined;
    mk._flatPos = undefined; // smartWrap keeps the copy nearest the previous position otherwise
    m.marker.setLngLat([lon, m.ll[1]]);
  }
  placePills();
}

/** Map pills (event labels, pin labels) that collide are nudged: try below, above, then further. */
function placePills() {
  const pills = [...document.querySelectorAll<HTMLElement>(".mk:not([data-hidden]) .ev-label")];
  const placed: DOMRect[] = [];
  for (const p of pills) {
    p.style.marginTop = "";
    const tries = [0, -46, 18, -64, 36];
    for (const dy of tries) {
      p.style.marginTop = `${dy}px`;
      const r = p.getBoundingClientRect();
      if (!placed.some((q) => r.left < q.right + 2 && r.right > q.left - 2 && r.top < q.bottom + 1 && r.bottom > q.top - 1)) break;
    }
    placed.push(p.getBoundingClientRect());
  }
}

function greatCircle(a: LonLat, b: LonLat, n: number): LonLat[] {
  const r = Math.PI / 180;
  const [l1, p1, l2, p2] = [a[0] * r, a[1] * r, b[0] * r, b[1] * r];
  const d = 2 * Math.asin(Math.sqrt(Math.sin((p2 - p1) / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin((l2 - l1) / 2) ** 2));
  const out: LonLat[] = [];
  for (let i = 0; i <= n; i++) {
    const f = i / n;
    const A = Math.sin((1 - f) * d) / Math.sin(d), B = Math.sin(f * d) / Math.sin(d);
    const x = A * Math.cos(p1) * Math.cos(l1) + B * Math.cos(p2) * Math.cos(l2);
    const y = A * Math.cos(p1) * Math.sin(l1) + B * Math.cos(p2) * Math.sin(l2);
    const z = A * Math.sin(p1) + B * Math.sin(p2);
    out.push([Math.atan2(y, x) / r, Math.atan2(z, Math.hypot(x, y)) / r]);
  }
  return out;
}

async function ensureWayanad(ctx: Ctx): Promise<void> {
  if (ctx.wayanad) return ctx.wayanad;
  ctx.wayanad = (async () => {
    const { map } = ctx;
    const [ls, ndvi, runout, terrainCfg, safe, places, fp, slides, wzones, cells, wroutes] = await Promise.all([
      loadJSON<Bounds>("data/wayanad/landsat_map.bounds.json"),
      loadJSON<Bounds>("data/wayanad/ndvi_loss.bounds.json"),
      loadJSON<Bounds>("data/wayanad/runout.bounds.json"),
      loadJSON<{ tiles: string; tileSize: number; minzoom: number; maxzoom: number; bounds: [number, number, number, number] }>("data/wayanad/terrain.json"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/safe_points.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/places.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/ndvi_false_pos.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/slides.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/zones.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/runout_cells.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/routes.geojson"),
    ]);
    ctx.original["w-slides"] = slides;
    ctx.original["w-zones"] = wzones;
    ctx.original["w-routes"] = wroutes;
    ctx.bounds.wayanad = [ls.bounds[0][1], ls.bounds[0][0], ls.bounds[1][1], ls.bounds[1][0]];
    // the valley: the scene shrunk to 60 %, centred on the mapped slides
    const sp = slides.features.flatMap((f) => (f.geometry.type === "Polygon" ? f.geometry.coordinates[0] : f.geometry.type === "MultiPolygon" ? f.geometry.coordinates.flatMap((pp) => pp[0]) : []));
    const [w0, s0, e0, n0] = ctx.bounds.wayanad;
    if (sp.length) {
      const cx = (Math.min(...sp.map((q) => q[0])) + Math.max(...sp.map((q) => q[0]))) / 2;
      const cy = (Math.min(...sp.map((q) => q[1])) + Math.max(...sp.map((q) => q[1]))) / 2;
      const hw = ((e0 - w0) / 2) * 0.6, hh = ((n0 - s0) / 2) * 0.6;
      ctx.bounds.valley = [cx - hw, cy - hh, cx + hw, cy + hh];
    } else ctx.bounds.valley = shrink(ctx.bounds.wayanad, 0.6);
    const dem = (): SourceSpecification => ({
      type: "raster-dem", tiles: [absAsset(terrainCfg.tiles)], tileSize: terrainCfg.tileSize, minzoom: terrainCfg.minzoom,
      maxzoom: terrainCfg.maxzoom, bounds: terrainCfg.bounds, encoding: "terrarium",
    });
    const add = (id: string, src: SourceSpecification) => {
      if (!map.getSource(id)) map.addSource(id, src);
    };
    add("w-dem", dem());
    add("w-dem-hs", dem());
    add("w-landsat", imgSrc("data/wayanad/landsat_map.webp", ls));
    add("w-ndvi", imgSrc("data/wayanad/ndvi_loss.png", ndvi));
    add("w-runout", imgSrc("data/wayanad/runout.png", runout));
    const maxStep = Math.max(1, ...cells.features.map((f) => Number(f.properties?.step ?? 0)));
    add("w-runout-cells", {
      type: "geojson",
      data: { ...cells, features: cells.features.map((f) => ({ ...f, properties: { ...f.properties, bucket: Math.min(RUNOUT_BUCKETS - 1, Math.floor((Number(f.properties?.step ?? 0) / maxStep) * RUNOUT_BUCKETS)) } })) },
    });
    add("w-slides", { type: "geojson", data: slides });
    add("w-zones", { type: "geojson", data: wzones });
    add("w-routes", { type: "geojson", data: wroutes });
    for (const [id, f] of Object.entries({ "w-roads": "roads", "w-blocked": "blocked_roads", "w-runout-nodes": "runout_nodes" })) add(id, { type: "geojson", data: absAsset(`data/wayanad/${f}.geojson`) });
    add("w-ndvi-fp", { type: "geojson", data: fp });
    add("w-ndvi-fp-pts", {
      type: "geojson",
      data: {
        type: "FeatureCollection",
        features: fp.features.filter((f) => f.properties?.highlight).map((f) => {
          const ring = (f.geometry as GeoJSON.Polygon).coordinates[0];
          const cx = ring.reduce((a, c) => a + c[0], 0) / ring.length;
          const cy = ring.reduce((a, c) => a + c[1], 0) / ring.length;
          return { type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [cx, cy] } };
        }),
      },
    });
    const keep = ["Punchiri Mattam", "Attamala", "Mundakkai", "Kalladi"];
    add("w-places", {
      type: "geojson",
      data: {
        ...places,
        features: places.features
          .filter((f) => keep.some((k) => String(f.properties?.name).startsWith(k)))
          .filter((f, i, arr) => arr.findIndex((g) => keep.find((k) => String(g.properties?.name).startsWith(k)) === keep.find((k) => String(f.properties?.name).startsWith(k))) === i)
          .map((f) => ({ ...f, properties: { name: String(f.properties?.name).replace(/ Colony$/, ""), prio: keep.findIndex((k) => String(f.properties?.name).startsWith(k)) + 1 } })),
      },
    });
    const old = safe.features.find((f) => f.properties?.role === "without_guard")?.geometry as GeoJSON.Point | undefined;
    const nw = safe.features.find((f) => f.properties?.role === "with_guard")?.geometry as GeoJSON.Point | undefined;
    add("w-move", { type: "geojson", lineMetrics: true, data: old && nw ? arrow(old.coordinates as LonLat, nw.coordinates as LonLat) : empty });
    const ov = wayanadOverlays();
    for (const o of ov) map.addLayer(o.layer, o.layer.type === "hillshade" || o.layer.type === "raster" ? "a-sar2016-all" : "veh-ghost");
    ctx.overlays.push(...ov);
    // marks: the two safe points (the refuge without the guard is on the valley floor, east of the new
    // one; its label starts on the side away from the routes, so it does not jump after landing)
    if (old) ctx.marks.push(mountMark(map, "w-safe-old", old.coordinates as LonLat, <SafePin old side="left" label={<>Without the guard: <M id="ls.safe_old" className="no-underline" /></>} />, ["w-safe-old"], { anchor: "bottom", z: 4 }));
    const wzEnd = ctx.vehicles?.wayanad[wayanadZone(ctx) ?? ""]?.savior?.coords.at(-1);
    if (nw) ctx.marks.push(mountMark(map, "w-safe-new", (wzEnd ?? nw.coordinates) as LonLat, <SafePin side="left" label={<>Safe point: <M id="ls.safe_new" className="no-underline" /></>} />, ["w-safe-new"], { anchor: "bottom", z: 4 }));
    // Wayanad zone badges sit at the start of each zone's route
    for (const f of wzones.features) {
      const z = Number(f.properties?.zone);
      const r = ctx.vehicles?.wayanad[String(z)]?.savior;
      const ll: LonLat = r ? r.coords[0] : [Number(f.properties?.centroid_lon), Number(f.properties?.centroid_lat)];
      ctx.marks.push(zoneMark(map, `wzone-${z}`, z, ll, ["w-zone-num"]));
    }
  })();
  return ctx.wayanad;
}

/** Curved arrow (arc + head) from a to b as one feature; the arc is revealed with line-gradient. */
function arrow(a: LonLat, b: LonLat): GeoJSON.Feature {
  const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const c: LonLat = [mx - dy * 0.6, my + dx * 0.6];
  const pts: LonLat[] = [];
  for (let i = 0; i <= 40; i++) {
    const t = i / 40;
    pts.push([(1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]]);
  }
  const h = pts[pts.length - 1], q = pts[pts.length - 3];
  const L = Math.hypot(dx, dy) * 0.22, ang = Math.atan2(h[1] - q[1], h[0] - q[0]);
  const head = [0.5, -0.5].map((sg) => [[h[0] - L * Math.cos(ang + sg), h[1] - L * Math.sin(ang + sg)], h] as LonLat[]);
  return { type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: [pts, ...head] } };
}

// ------------------------------------------------------------------ scene application
type Mode = "fade" | "instant" | "steps";

/** Show exactly `groups` (layers and HTML marks). `steps` fades by hand in a few paint steps: under
 *  3D terrain MapLibre's draped texture is refreshed on a paint change but not during a transition. */
function setGroups(ctx: Ctx, groups: Group[], mode: Mode) {
  const { map } = ctx;
  const want = new Set(groups);
  const set = map.setPaintProperty as (l: string, p: string, v: unknown) => void;
  const changed = ctx.overlays.filter((o) => map.getLayer(o.layer.id) && want.has(o.group) !== ctx.shown.has(o.group));
  const instant = mode !== "fade" || animationsOff();
  for (const o of changed) for (const prop of Object.keys(o.fade ?? {})) set.call(map, o.layer.id, `${prop}-transition`, { duration: instant ? 0 : 500, delay: 0 });
  const apply = (f: number) => {
    for (const o of changed) {
      const on = want.has(o.group);
      if (o.layer.type === "symbol") {
        if (f === 1 || on) map.setLayoutProperty(o.layer.id, "visibility", on ? "visible" : "none");
        continue;
      }
      // the runout beat reveals its cells bucket by bucket itself
      if (on && o.group === "w-runout-cells" && ctx.scene?.anim === "runout" && !animationsOff()) continue;
      for (const [prop, val] of Object.entries(o.fade ?? {})) set.call(map, o.layer.id, prop, on ? val * f : val * (1 - f));
    }
  };
  if (mode === "steps" && !animationsOff()) [0.34, 0.67, 1].forEach((f, i) => ctx.timers.push(window.setTimeout(() => apply(f), i * 110)));
  else apply(1);
  const newlyWater = changed.some((o) => (o.group === "a-water" || o.group === "a-depth") && want.has(o.group));
  ctx.shown = want;
  updateMarks(ctx);
  if (newlyWater && !animationsOff()) sound.play("water");
}

function updateMarks(ctx: Ctx) {
  const scene = ctx.scene;
  const sel = story.get().zone;
  const routeSafe = new Set<string>();
  if (scene?.zone === "table" && sel != null) {
    const r = ctx.routes?.features.find((f) => f.properties?.kind === "savior" && Number(f.properties?.zone) === sel);
    if (r) routeSafe.add(String(r.properties?.safe_name ?? ""));
  }
  const cutList = ctx.cutZones ?? (cutZone() != null ? [cutZone() as number] : []);
  for (const m of ctx.marks) {
    let on = !ctx.live && m.groups.some((g) => ctx.shown.has(g));
    if (on && m.zone != null && m.groups.includes("a-zone-num") && ctx.zoneOnly != null) on = m.zone === ctx.zoneOnly;
    // refuge: the new safe point appears when the arrow reaches it, not as the camera lands
    if (on && m.id === "w-safe-new" && scene?.anim === "safe-move" && !ctx.moved && !animationsOff()) on = false;
    if (on && m.safeName && scene?.zone === "table") on = sel == null ? false : routeSafe.has(m.safeName);
    if (on && m.safeName && ctx.zoneOnly != null) {
      const r = ctx.routes?.features.find((f) => f.properties?.kind === "savior" && Number(f.properties?.zone) === ctx.zoneOnly);
      on = !!r && String(r.properties?.safe_name) === m.safeName;
    }
    const was = m.el.dataset.hidden === undefined;
    setMarkVisible(m, on);
    if (on && !was && m.stagger != null && !animationsOff()) {
      m.el.style.transitionDelay = `${m.stagger * 45}ms`;
      const t = m.stagger * 45;
      ctx.timers.push(window.setTimeout(() => sound.play("pop", { gain: 0.8 }), t));
    } else if (m.stagger != null) m.el.style.transitionDelay = "";
    if (m.zone != null && m.groups.includes("a-zone-num")) {
      const cut = ctx.shown.has("a-cutoff") && cutList.includes(m.zone);
      const selected = scene?.zone === "table" && sel === m.zone;
      const key = `${cut}-${selected}`;
      if (m.el.dataset.state !== key) {
        m.el.dataset.state = key;
        rerender(m, <ZoneBadge z={m.zone} cut={cut} selected={selected} pulse={!animationsOff()} />);
      }
    }
  }
  layoutZones(ctx);
  window.setTimeout(() => placePills(), 520);
}

function zoneFilter(ctx: Ctx, zone: number | "all" | null) {
  const { map } = ctx;
  const zf = zone == null || zone === "all" ? null : ["==", ["get", "zone"], zone];
  const kind = (k: string) => (zf ? ["all", ["==", ["get", "kind"], k], zf] : ["==", ["get", "kind"], k]) as FilterSpecification;
  for (const id of ["a-route-naive", "a-route-naive-danger"]) if (map.getLayer(id)) map.setFilter(id, kind("naive"));
  for (const sfx of ["glow", "casing", "core", "flow", "chev"]) if (map.getLayer(`a-route-${sfx}`)) map.setFilter(`a-route-${sfx}`, kind("savior"));
}

function routeBounds(runs: (RouteRun | undefined)[]): [number, number, number, number] | null {
  const pts = runs.flatMap((r) => r?.coords ?? []);
  if (!pts.length) return null;
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

/** The Wayanad zone whose debris-blind route crosses debris. */
function wayanadZone(ctx: Ctx): string | null {
  const v = ctx.vehicles?.wayanad ?? {};
  return Object.keys(v).find((z) => v[z].naive?.stop) ?? Object.keys(v)[0] ?? null;
}

function padding(p: Pad, top = 0) {
  return { left: p.left + 24, right: 48, top: 76 + top, bottom: 40 };
}

/** Route-aligned bearing for the pitched zone views: the route runs across the screen. */
function alongBearing(r: RouteRun | undefined): number {
  if (!r || r.coords.length < 2) return 0;
  let b = bearingOf(r.coords[0], r.coords[r.coords.length - 1]) - 90;
  b = ((b + 540) % 360) - 180;
  if (Math.abs(b) > 90) b = ((b + 360) % 360) - 180;
  return Math.max(-60, Math.min(60, b));
}

function cameraFor(ctx: Ctx, scene: Scene): { bounds?: [number, number, number, number]; center?: LonLat; zoom?: number; pitch: number; bearing: number } {
  const B = ctx.bounds;
  switch (scene.camera) {
    case "world": return { center: [20, 18], zoom: 1.25, pitch: 0, bearing: 0 };
    case "ls28": return { bounds: B.ls28, pitch: 0, bearing: 0 };
    case "india": return { bounds: B.india, pitch: 0, bearing: 0 };
    case "assam-region": return { center: [92.75, 26.5], zoom: 7.6, pitch: 0, bearing: 0 };
    case "assam-chips": return { bounds: B.chips, pitch: 0, bearing: 0 };
    case "assam-window": return { bounds: B.window, pitch: 0, bearing: 0 };
    case "assam-zone": {
      const z = typeof scene.zone === "number" ? scene.zone : heroZone();
      const r = ctx.vehicles?.assam[String(z)];
      return { bounds: routeBounds([r?.naive, r?.savior]) ?? B.window, pitch: 35, bearing: alongBearing(r?.savior ?? r?.naive) };
    }
    case "assam-cut": {
      const z = cutZone();
      const r = z != null ? ctx.vehicles?.assam[String(z)] : undefined;
      return { bounds: routeBounds([r?.naive]) ?? B.window, pitch: 35, bearing: alongBearing(r?.naive) };
    }
    case "wayanad-3d": return { bounds: B.wayanad, pitch: 58, bearing: 200 };
    case "wayanad-valley": return { bounds: B.valley ?? B.wayanad, pitch: 55, bearing: 200 };
    case "wayanad-top": return { bounds: B.wayanad, pitch: 0, bearing: 0 };
    case "wayanad-runout": return { bounds: B.wayanad, pitch: 62, bearing: 190 };
    case "wayanad-zone": {
      const z = wayanadZone(ctx);
      const r = z ? ctx.vehicles?.wayanad[z] : undefined;
      // bearing 150: the scene's feathered west edge falls behind the card, not across the frame
      return { bounds: routeBounds([r?.naive, r?.savior]) ?? B.wayanad, pitch: 42, bearing: 150 };
    }
  }
}

function shrink(b: [number, number, number, number], k: number): [number, number, number, number] {
  const cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
  return [cx - ((b[2] - b[0]) / 2) * k, cy - ((b[3] - b[1]) / 2) * k, cx + ((b[2] - b[0]) / 2) * k, cy + ((b[3] - b[1]) / 2) * k];
}

/** The 28 events span most of the globe. Centre them on the side of the largest empty longitude gap
 *  and zoom so the world is at least as wide as the map area: no event appears twice. */
function ls28Camera(ctx: Ctx, pad: ReturnType<typeof padding>): { center: LonLat; zoom: number } {
  const lons = [...ctx.ls28Lons].sort((a, b) => a - b);
  let gap = 0, gi = 0;
  lons.forEach((l, i) => {
    const next = i + 1 < lons.length ? lons[i + 1] : lons[0] + 360;
    if (next - l > gap) { gap = next - l; gi = i; }
  });
  const start = (gi + 1 < lons.length ? lons[gi + 1] : lons[0]) - 9;
  const span = 360 - gap + 18;
  const [, s, , n] = ctx.bounds.ls28;
  const c = ctx.map.getContainer();
  const aw = c.clientWidth - pad.left - pad.right, ah = c.clientHeight - pad.top - pad.bottom;
  const my = (lat: number) => (180 - (180 / Math.PI) * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))) / 360;
  const zx = Math.log2((aw * 360) / span / 512), zy = Math.log2(ah / Math.abs(my(s) - my(n)) / 512);
  const lon = ((start + span / 2 + 540) % 360) - 180;
  return { center: [lon, (s + n) / 2], zoom: Math.min(zx, zy) };
}

interface Target { center: LonLat; zoom: number; pitch: number; bearing: number; padding?: ReturnType<typeof padding> }

function targetFor(ctx: Ctx, scene: Scene, p: Pad): Target {
  const { map } = ctx;
  const cam = cameraFor(ctx, scene);
  const pad = padding(p, (scene.overlay ? 90 : 0) + (scene.camera === "wayanad-zone" ? 40 : 0));
  if (scene.camera === "ls28") return { ...ls28Camera(ctx, pad), pitch: 0, bearing: 0, padding: pad };
  if (!cam.bounds) return { center: cam.center as LonLat, zoom: cam.zoom as number, pitch: cam.pitch, bearing: cam.bearing, padding: pad };
  // fitting under pitch leaves the far side empty; frame the terrain a little tighter
  const b = cam.pitch > 40 && !["wayanad-zone", "wayanad-valley"].includes(scene.camera) ? shrink(cam.bounds, 0.88) : cam.bounds;
  // the chips view stays below z8.5, where the India basemap band covers every chip
  const maxZoom = scene.camera === "assam-chips" ? 8.45 : scene.camera.startsWith("assam-") ? 13 : scene.camera === "wayanad-zone" ? 13.3 : 15;
  if (map.getPadding().left || map.getPadding().bottom || map.getPadding().top) map.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });
  const c = map.cameraForBounds([[b[0], b[1]], [b[2], b[3]]], { padding: pad, pitch: cam.pitch, bearing: cam.bearing, maxZoom });
  return { center: (c?.center as LonLat) ?? [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2], zoom: c?.zoom ?? map.getZoom(), pitch: cam.pitch, bearing: cam.bearing };
}

/** Fly to the target with the story's one easing curve; resolves on arrival. */
function fly(ctx: Ctx, t: Target, ms: number, curve = 1.42): Promise<void> {
  const { map } = ctx;
  if (!t.padding && (map.getPadding().left || map.getPadding().top)) map.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });
  const opts = { center: t.center, zoom: t.zoom, pitch: t.pitch, bearing: t.bearing, ...(t.padding ? { padding: t.padding } : {}) };
  const near = !t.padding && Math.abs(map.getZoom() - t.zoom) < 0.02 && map.project(t.center).dist(map.project(map.getCenter())) < 2 &&
    Math.abs(map.getPitch() - t.pitch) < 0.5 && Math.abs(map.getBearing() - t.bearing) < 0.5;
  if (animationsOff() || near || ms <= 0) {
    map.jumpTo(opts);
    return Promise.resolve();
  }
  sound.play("whoosh", { dur: ms / 1000, gain: Math.min(1, 0.45 + Math.abs(map.getZoom() - t.zoom) * 0.12) });
  return new Promise((res) => {
    map.once("moveend", () => res());
    map.flyTo({ ...opts, duration: ms, curve, easing: EASE, essential: true });
  });
}

/** Basemap labels are the main cost of a 3D frame (each is placed on the terrain every frame:
 *  p50 39 -> 24 ms with them off, measured uncapped): the 3D chapter uses its own place names. */
function basemapLabels(map: MLMap, on: boolean) {
  for (const l of map.getStyle().layers) {
    if (l.type === "symbol" && /^(world|india|assam|wayanad)-/.test(l.id)) map.setLayoutProperty(l.id, "visibility", on ? "visible" : "none");
  }
}

/** Terrain on (or off). Only at chapter boundaries.
 *  Always through setTerrain() at the final exaggeration: MapLibre's height sampler (TerrainCoverage,
 *  used by map.project() and every HTML marker) copies the exaggeration when setTerrain() builds it,
 *  while the GPU reads terrain.exaggeration each frame. Easing the exaggeration by writing that field
 *  drew the valley at 1.5x while markers were projected onto almost flat ground (80-127 px off).
 *  The "rising" feel comes from the camera tilt after the flat chapter flight instead. */
function terrain(ctx: Ctx, on: boolean): Promise<void> {
  const { map } = ctx;
  if (!on) {
    if (map.getTerrain()) map.setTerrain(null);
    if (ctx.terrainOn) basemapLabels(map, true); // the pixel ratio comes back once the camera has landed
    ctx.terrainOn = false;
    return Promise.resolve();
  }
  if (ctx.terrainOn) return Promise.resolve();
  ctx.terrainOn = true;
  basemapLabels(map, false);
  // the 3D valley renders at 1x: on a Retina projector laptop 1.5x is 2.25x the fill for 30 m imagery
  map.setPixelRatio(1);
  map.setTerrain({ source: "w-dem", exaggeration: TERRAIN_EXAGGERATION });
  refreshMarks(ctx);
  return Promise.resolve();
}

function stopAnims(ctx: Ctx) {
  cancelAnimationFrame(ctx.raf);
  ctx.raf = 0;
  ctx.timers.forEach((t) => clearTimeout(t));
  ctx.timers = [];
  ctx.temp.forEach((m) => m.remove());
  ctx.temp = [];
  ctx.flow++;
  const { map } = ctx;
  const trail = map.getSource("veh-trail") as GeoJSONSource | undefined;
  if ((trail as unknown as { _data?: { features?: unknown[] } })?._data?.features?.length !== 0) trail?.setData(empty);
  (map.getSource("veh-ghost") as GeoJSONSource | undefined)?.setData(empty);
  progress.set({ v: {} });
}

const wait = (ctx: Ctx, ms: number) => new Promise<void>((r) => ctx.timers.push(window.setTimeout(r, ms)));

async function applyScene(ctx: Ctx, scene: Scene, p: Pad, transition: Transition) {
  const token = ++ctx.token;
  const { map } = ctx;
  const prev = ctx.scene;
  ctx.scene = scene;
  ctx.moved = false;
  stopAnims(ctx);
  clearLive(ctx);
  (window as unknown as { __saviorSettled?: boolean }).__saviorSettled = false;
  const off = animationsOff();
  const needsW = scene.layers.some((g) => g.startsWith("w-")) || scene.terrain || scene.camera.startsWith("wayanad");
  if (needsW) await ensureWayanad(ctx);
  if (token !== ctx.token) return;

  const focus = scene.zone === "table" ? story.get().zone ?? "all" : typeof scene.zone === "number" ? scene.zone : scene.zone === "hero" ? heroZone() : "all";
  zoneFilter(ctx, focus);
  ctx.zoneOnly = scene.camera === "assam-zone" ? heroZone() : scene.camera === "assam-cut" ? cutZone() : null;
  if (scene.layers.includes("a-focus")) {
    const r = ctx.zoneOnly != null ? ctx.vehicles?.assam[String(ctx.zoneOnly)] : undefined;
    setFocusMask(ctx, routeBounds(scene.camera === "assam-cut" ? [r?.naive] : [r?.naive, r?.savior]));
  }
  // the Wayanad route that is not being discussed is dimmed
  if (map.getLayer("w-route-core")) {
    const wz = Number(wayanadZone(ctx));
    const isWz = ["==", ["get", "zone"], wz] as unknown as ExpressionSpecification;
    map.setPaintProperty("w-route-core", "line-color", ["case", isWz, C.savior, "rgba(25,184,166,0.35)"]);
    map.setPaintProperty("w-route-casing", "line-color", ["case", isWz, "#05070b", "rgba(5,7,11,0.35)"]);
    map.setPaintProperty("w-route-glow", "line-color", ["case", isWz, C.savior, "rgba(0,0,0,0)"]);
    if (!ctx.live) map.setFilter("w-route-chev", ["all", ["==", ["get", "kind"], "savior"], isWz] as FilterSpecification);
    else map.setFilter("w-route-chev", ["==", ["get", "kind"], "savior"]);
  }
  map.setPaintProperty("bg", "background-color", scene.camera === "ls28" ? OCEAN : "#06080c");

  const target = targetFor(ctx, scene, p);
  const first = !prev; // first scene after load: jump there (no flight from the world view)
  const moving = !off && !first && prev.camera !== scene.camera;
  if (scene.title) story.set({ chapterTitle: true });
  const ms = FLIGHT_MS[transition];
  const wantTerrain = Boolean(scene.terrain);
  const keep = scene.layers.filter((g) => ctx.shown.has(g));
  const mode = (): Mode => (off ? "instant" : ctx.terrainOn ? "steps" : "fade");

  // 1. outgoing layers fade first (a chapter change waits for them)
  if (moving) {
    setGroups(ctx, keep, mode());
    if (transition !== "none") {
      sound.play("swell");
      await wait(ctx, 400);
      if (token !== ctx.token) return;
    }
  }
  if (!wantTerrain && ctx.terrainOn) await terrain(ctx, false);

  // 2. the camera moves; incoming layers arrive in the last 40 % of the flight
  if (transition === "chapter" && moving && wantTerrain && !ctx.terrainOn) {
    // fly flat, draw the arc between the two sites on the way, then tilt into the valley
    const flat: Target = { ...target, pitch: 0, bearing: 0, zoom: target.zoom - 0.4 };
    if (scene.layers.includes("arc")) {
      setGroups(ctx, [...keep, "arc"], "fade");
      void tween(ctx, token, ms * 0.85, (f) => map.setPaintProperty("arc", "line-gradient", ["step", ["line-progress"], C.savior, Math.max(0.001, EASE(f)), "rgba(0,0,0,0)"]));
    }
    await fly(ctx, flat, ms, 1.6);
    if (token !== ctx.token) return;
    // landed: the title card and the arc give way before the camera tilts into the valley
    story.set({ chapterTitle: false });
    map.setPaintProperty("arc", "line-opacity-transition", { duration: 600, delay: 0 });
    setGroups(ctx, scene.layers.filter((g) => g !== "arc"), "fade");
    await wait(ctx, 600);
    if (token !== ctx.token) return;
    await Promise.all([terrain(ctx, true), fly(ctx, target, 1200)]);
  } else {
    if (moving) ctx.timers.push(window.setTimeout(() => token === ctx.token && setGroups(ctx, scene.layers, mode()), ms * 0.6));
    else setGroups(ctx, scene.layers, mode());
    if (wantTerrain && !ctx.terrainOn && !moving) await terrain(ctx, true);
    await fly(ctx, target, first ? 0 : ms, transition === "none" ? 1.42 : 1.6);
    if (token !== ctx.token) return;
    if (scene.title && moving) story.set({ chapterTitle: false }); // landed: the title gives way
    if (wantTerrain && !ctx.terrainOn) await terrain(ctx, true);
    setGroups(ctx, scene.layers, mode());
  }
  if (token !== ctx.token) return;
  // back on flat maps, restore the full pixel ratio at rest (a canvas resize mid-flight would stall it)
  const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
  if (!ctx.terrainOn && map.getPixelRatio() !== dpr) map.setPixelRatio(dpr);
  if (scene.camera === "ls28") pinToView(ctx);
  refreshMarks(ctx);
  sidePills(ctx);
  if (scene.camera === "assam-cut" && !off) sound.play("cutoff");
  // first load: show the map once its tiles are in (not after the beat's animation)
  if (first) {
    await tilesLoaded(map, 2000);
    ctx.onReady?.();
  }
  if (token !== ctx.token) return;
  await runAnim(ctx, scene, token);
  if (token === ctx.token) settleThen(ctx, token, () => startFlow(ctx));
}

/** Resolve when the map's visible tiles are loaded, or after maxMs. */
function tilesLoaded(map: MLMap, maxMs: number): Promise<void> {
  return new Promise((res) => {
    const t0 = performance.now();
    const check = () => (map.areTilesLoaded() || performance.now() - t0 > maxMs ? res() : window.setTimeout(check, 80));
    check();
  });
}

/** Mark the scene settled at the next idle (2.5 s fallback), then start the endless decorations
 *  (flowing dashes). Started before, they repaint every 90 ms and the map would never go idle. */
function settleThen(ctx: Ctx, token: number, after: () => void) {
  let done = false;
  const finish = () => {
    if (done || token !== ctx.token) return;
    done = true;
    (window as unknown as { __saviorSettled?: boolean }).__saviorSettled = true;
    ctx.onReady?.();
    after();
  };
  ctx.map.once("idle", finish);
  ctx.timers.push(window.setTimeout(finish, 2500));
  ctx.map.triggerRepaint();
}

/** Pin labels go on the side away from the routes next to them (they must not cover a route). */
function sidePills(ctx: Ctx) {
  const { map } = ctx;
  const runs = Object.values(ctx.vehicles?.assam ?? {}).concat(Object.values(ctx.vehicles?.wayanad ?? {}))
    .flatMap((r) => [r.savior, r.naive]).filter((r): r is RouteRun => !!r);
  const c = map.getContainer();
  const pts = runs.flatMap((r) => r.coords).map((ll) => map.project(ll)).filter((q) => q.x > -50 && q.y > -50 && q.x < c.clientWidth + 50 && q.y < c.clientHeight + 50);
  for (const m of [...ctx.marks, ...ctx.liveMarks]) {
    const pin = m.el.querySelector(".pin");
    if (!pin || m.el.dataset.hidden !== undefined) continue;
    const p = map.project(m.ll);
    const y = p.y - 15; // the label sits beside the pin's body, above the anchor
    let L = 0, R = 0;
    for (const q of pts) {
      if (Math.abs(q.y - y) > 16) continue;
      const dx = q.x - p.x;
      if (dx > 8 && dx < 240) R++;
      else if (dx < -8 && dx > -240) L++;
    }
    if (L !== R) pin.classList.toggle("pin-left", R > L);
  }
}

/** Slow flow of dashes along the S.A.V.I.O.R routes once drawn (flat maps only; stepped dasharray). */
function startFlow(ctx: Ctx) {
  const { map } = ctx;
  if (animationsOff() || ctx.terrainOn || !ctx.shown.has("a-routes") || !map.getLayer("a-route-flow")) return;
  const id = ++ctx.flow;
  const seq = [[0, 4, 3], [0.5, 4, 2.5], [1, 4, 2], [1.5, 4, 1.5], [2, 4, 1], [2.5, 4, 0.5], [3, 4, 0], [0, 0.5, 3, 3.5], [0, 1, 3, 3], [0, 1.5, 3, 2.5], [0, 2, 3, 2], [0, 2.5, 3, 1.5], [0, 3, 3, 1], [0, 3.5, 3, 0.5]];
  let i = 0;
  const step = () => {
    if (id !== ctx.flow) return;
    map.setPaintProperty("a-route-flow", "line-dasharray", seq[i++ % seq.length]);
    ctx.timers.push(window.setTimeout(step, 90));
  };
  step();
}

function setFocusMask(ctx: Ctx, b: [number, number, number, number] | null) {
  const src = ctx.map.getSource("a-focus") as GeoJSONSource | undefined;
  const img = ctx.map.getSource("a-focus-img") as maplibregl.ImageSource | undefined;
  if (!src || !b) return;
  const [w, s, e, n] = shrink(b, 2.8);
  img?.setCoordinates([[w, n], [e, n], [e, s], [w, s]]);
  const world: LonLat[] = [[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]];
  src.setData({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [world, [[w, s], [w, n], [e, n], [e, s], [w, s]]] } });
}

function focusZone(ctx: Ctx, zone: number | null, p: Pad) {
  zoneFilter(ctx, zone ?? "all");
  updateMarks(ctx);
  const r = zone == null ? undefined : ctx.vehicles?.assam[String(zone)];
  const b = zone == null ? ctx.bounds.window : routeBounds([r?.naive, r?.savior]);
  if (!b) return;
  const c = ctx.map.cameraForBounds([[b[0], b[1]], [b[2], b[3]]], { padding: padding(p), maxZoom: 13 });
  if (c?.center && c.zoom != null) void fly(ctx, { center: c.center as LonLat, zoom: c.zoom, pitch: 0, bearing: 0 }, 1200);
}

async function setWhatIf(ctx: Ctx, block: number, active: boolean) {
  const w = await loadJSON<WhatIf>("data/assam/whatif.json");
  const run = w.runs[String(block)];
  if (!run) return;
  if (ctx.whatif !== block) {
    // same block depth = same data: never re-upload it on a scene change
    ctx.whatif = block;
    (ctx.map.getSource("a-whatif") as GeoJSONSource | undefined)?.setData(run.routes);
    (ctx.map.getSource("a-whatif-danger") as GeoJSONSource | undefined)?.setData(run.danger);
  }
  const next = active ? run.cut_zones : null;
  if (JSON.stringify(next) === JSON.stringify(ctx.cutZones)) return;
  ctx.cutZones = active ? run.cut_zones : null;
  updateMarks(ctx);
}

function moveCursor(ctx: Ctx) {
  const { key, d } = cursor.get();
  const run = key ? runByKey(ctx, key) : null;
  if (!run || !ctx.vehicles) {
    ctx.cursorMk?.remove();
    ctx.cursorMk = null;
    return;
  }
  const ll = posAt(run, d / (ctx.vehicles.speed_kmh / 3.6));
  if (!ctx.cursorMk) {
    const el = document.createElement("div");
    el.className = "size-3.5 rounded-full border-2 border-white bg-[#05070b] shadow-[0_0_10px_rgba(255,255,255,0.6)]";
    el.dataset.cursor = "";
    ctx.cursorMk = new maplibregl.Marker({ element: el, ...SOLID }).setLngLat(ll).addTo(ctx.map);
  } else ctx.cursorMk.setLngLat(ll);
}

function runByKey(ctx: Ctx, key: string): RouteRun | null {
  const m = /^(assam|wayanad)-(\d+)-(naive|savior)$/.exec(key);
  if (!m || !ctx.vehicles) return null;
  return ctx.vehicles[m[1] as "assam" | "wayanad"][m[2]]?.[m[3] as "naive" | "savior"] ?? null;
}

// ------------------------------------------------------------------ live run
/** Draw a live (or recorded) /api/flood result with the same layers and marks as the recorded beats. */
export async function showLive(live: LiveScene) {
  const ctx = CTX;
  if (!ctx) return;
  const { map } = ctx;
  const token = ++ctx.token;
  stopAnims(ctx);
  (window as unknown as { __saviorSettled?: boolean }).__saviorSettled = false;
  const switching = !!ctx.live && ctx.live.kind !== live.kind;
  if (live.kind === "wayanad") await ensureWayanad(ctx);
  if (token !== ctx.token) return;
  clearLive(ctx, false);
  ctx.live = live;
  const groups: Group[] = live.kind === "wayanad"
    ? ["w-hillshade", "w-landsat", "w-slides", "w-roads", "w-blocked", "w-runout-cells", "w-zones", "w-routes"]
    : ["a-water", "a-roads", "a-zones", "a-routes"];
  // fade the current layers out, then fly (the chapter grammar when switching scenes)
  setGroups(ctx, [], animationsOff() ? "instant" : ctx.terrainOn ? "steps" : "fade");
  if (switching && !animationsOff()) {
    sound.play("swell");
    await wait(ctx, 400);
    if (token !== ctx.token) return;
  }
  const src = (id: string) => map.getSource(id) as GeoJSONSource | undefined;
  if (live.kind === "wayanad") {
    src("w-slides")?.setData(live.slides ?? empty);
    src("w-zones")?.setData(live.zones);
    src("w-routes")?.setData(live.routes);
    for (let k = 0; k < RUNOUT_BUCKETS; k++) if (map.getLayer(`w-runout-cells-${k}`)) map.setPaintProperty(`w-runout-cells-${k}`, "circle-opacity", 0);
  } else {
    src("a-zones")?.setData(live.zones);
    src("a-routes")?.setData(live.routes);
    zoneFilter(ctx, "all");
  }
  if (live.kind === "assam" && ctx.terrainOn) await terrain(ctx, false);
  const scene: Scene = live.kind === "wayanad" ? { camera: "wayanad-zone", layers: groups, terrain: true } : { camera: "assam-window", layers: groups };
  const t = targetFor(ctx, scene, ctx.pad);
  await fly(ctx, t, switching ? FLIGHT_MS.chapter : FLIGHT_MS.none, switching ? 1.6 : 1.42);
  if (token !== ctx.token) return;
  if (live.kind === "wayanad") await terrain(ctx, true);
  if (token !== ctx.token) return;
  // everything arrives together: layers and marks in one step
  for (const f of live.zones.features) {
    const z = Number(f.properties?.zone);
    if (!hasMetric(`zone.${z}.rank`) && !hasMetric(`wzone.${z}.rank`)) continue;
    const r = live.routes.features.find((x) => Number(x.properties?.zone) === z);
    const ll: LonLat = live.kind === "wayanad" && r ? ((r.geometry as GeoJSON.LineString).coordinates[0] as LonLat) : [Number(f.properties?.centroid_lon), Number(f.properties?.centroid_lat)];
    const m = zoneMark(map, `live-zone-${z}`, z, ll, []);
    if (live.cut.includes(z)) rerender(m, <ZoneBadge z={z} cut pulse={!animationsOff()} />);
    ctx.liveMarks.push(m);
  }
  for (const f of live.safe.features) {
    const name = String(f.properties?.label ?? "");
    ctx.liveMarks.push(mountMark(map, `live-safe-${name}`, (f.geometry as GeoJSON.Point).coordinates as LonLat,
      <SafePin side={live.kind === "wayanad" ? "left" : "right"} label={name} />, [], { anchor: "bottom", z: 4 }));
  }
  ctx.scene = scene;
  // the live beat may be explored: Ctrl/Cmd + wheel zooms (MapLibre shows the hint on a plain wheel)
  map.scrollZoom.enable();
  map.cooperativeGestures.enable();
  setGroups(ctx, groups, ctx.terrainOn ? "steps" : animationsOff() ? "instant" : "fade");
  if (live.kind === "wayanad") for (let k = 0; k < RUNOUT_BUCKETS; k++) map.setPaintProperty(`w-runout-cells-${k}`, "circle-opacity", 0.9);
  // the refuge the runout guard rejected comes from the recorded data (the API does not return it)
  for (const m of ctx.marks) if (m.id === "w-safe-old") setMarkVisible(m, live.kind === "wayanad");
  ctx.liveMarks.forEach((m) => setMarkVisible(m, true));
  layoutZones(ctx);
  refreshMarks(ctx);
  sidePills(ctx);
  settleThen(ctx, token, () => startFlow(ctx));
}

function clearLive(ctx: Ctx, restore = true) {
  ctx.liveMarks.forEach((m) => {
    m.marker.remove();
    const r = m.root;
    queueMicrotask(() => r?.unmount());
  });
  ctx.liveMarks = [];
  for (const m of ctx.marks) if (m.id === "w-safe-old" && ctx.live) setMarkVisible(m, false);
  if (!ctx.live || !restore) return;
  ctx.live = null;
  ctx.map.cooperativeGestures.disable();
  ctx.map.scrollZoom.disable();
  for (const [id, data] of Object.entries(ctx.original)) (ctx.map.getSource(id) as GeoJSONSource | undefined)?.setData(data);
}

// ------------------------------------------------------------------ animations
function tween(ctx: Ctx, token: number, ms: number, fn: (f: number) => void): Promise<void> {
  if (animationsOff()) {
    fn(1);
    return Promise.resolve();
  }
  return new Promise((res) => {
    const t0 = performance.now();
    const step = (now: number) => {
      if (token !== ctx.token) return res();
      const f = Math.min(1, (now - t0) / ms);
      fn(f);
      if (f < 1) requestAnimationFrame(step);
      else res();
    };
    requestAnimationFrame(step);
  });
}

/** Vehicles: pucks are HTML markers; trails are pre-split into segments revealed with feature-state. */
function drive(ctx: Ctx, runs: Run[], token: number, ms = 6500, fixed: Run[] = []): Promise<void> {
  const { map } = ctx;
  const all = [...fixed, ...runs];
  const endOf = (r: Run) => (r.run.stop ? r.run.stop.t_s : r.run.t_s[r.run.t_s.length - 1]);
  const tEnd = Math.max(1, ...runs.map(endOf));
  const speed = (ctx.vehicles?.speed_kmh ?? 30) / 3.6;
  const feats: GeoJSON.Feature[] = [];
  all.forEach((r, slot) => {
    for (let i = 1; i < r.run.coords.length; i++) {
      feats.push({ type: "Feature", id: slot * 10000 + i, properties: { color: r.color, dashed: r.dashed }, geometry: { type: "LineString", coordinates: [r.run.coords[i - 1], r.run.coords[i]] } });
    }
  });
  (map.getSource("veh-trail") as GeoJSONSource).setData({ type: "FeatureCollection", features: feats });
  (map.getSource("veh-ghost") as GeoJSONSource).setData({
    type: "FeatureCollection",
    features: all.filter((r) => r.dashed).map((r) => ({ type: "Feature", properties: { color: r.color }, geometry: { type: "LineString", coordinates: r.run.coords } })),
  });
  const pucks = all.map((r) => {
    const m = new maplibregl.Marker({ element: puckElement(r.color, r.dashed), ...SOLID }).setLngLat(r.run.coords[0]).addTo(map);
    ctx.temp.push(m);
    return m;
  });
  for (const r of all) if (r.run.stop && r.run.stop.d_m < 30) addStop(ctx, r, true); // starts on the hazard
  const reached = all.map(() => 0);
  const done = all.map((_, i) => i < fixed.length);
  let frame = 0;
  const draw = (t: number, final = false) => {
    const v: Record<string, number> = {};
    frame++;
    const throttle = ctx.terrainOn && !final && frame % 3 !== 0; // draped trails: fewer texture refreshes
    all.forEach((r, i) => {
      const tt = i < fixed.length ? endOf(r) : Math.min(t, endOf(r));
      pucks[i].setLngLat(posAt(r.run, tt));
      v[r.key] = tt * speed;
      if (!throttle) {
        let k = reached[i];
        while (k + 1 < r.run.coords.length && r.run.t_s[k + 1] <= tt + 1e-6) {
          k++;
          map.setFeatureState({ source: "veh-trail", id: i * 10000 + k }, { on: true });
        }
        reached[i] = k;
      }
      if (!done[i] && tt >= endOf(r) - 1e-6) {
        done[i] = true;
        if (r.run.stop && r.run.stop.d_m >= 30) addStop(ctx, r, false);
        else if (!r.run.stop && !animationsOff()) sound.play("chime");
      }
    });
    progress.set({ v });
  };
  if (animationsOff()) {
    draw(tEnd, true);
    return Promise.resolve();
  }
  return new Promise((res) => {
    const t0 = performance.now();
    const step = (now: number) => {
      if (token !== ctx.token) return res();
      const f = Math.min(1, (now - t0) / ms);
      if (f < 1) {
        draw((f < 0.5 ? 2 * f * f : 1 - Math.pow(-2 * f + 2, 2) / 2) * tEnd);
        ctx.raf = requestAnimationFrame(step);
      } else {
        draw(tEnd, true);
        res();
      }
    };
    ctx.raf = requestAnimationFrame(step);
  });
}

function addStop(ctx: Ctx, r: Run, atStart: boolean) {
  const stop = r.run.stop;
  if (!stop) return;
  const z = r.zone;
  const label = atStart
    ? <>starts on debris</>
    : z && hasMetric(`zone.${z}.sp_stop_cm`) ? <><M id={`zone.${z}.sp_stop_cm`} className="no-underline" /> · stopped</> : <>stopped</>;
  const el = document.createElement("div");
  el.className = "mk";
  el.dataset.stop = "";
  const root = createRoot(el);
  root.render(<TipProvider><StopMark label={label} /></TipProvider>);
  const m = new maplibregl.Marker({ element: el, offset: atStart ? [0, -22] : [0, 0], ...SOLID }).setLngLat(atStart ? r.run.coords[0] : stop.lonlat).addTo(ctx.map);
  const remove = m.remove.bind(m);
  m.remove = () => {
    queueMicrotask(() => root.unmount());
    return remove();
  };
  ctx.temp.push(m);
  if (!animationsOff()) sound.play("stop");
}

async function runAnim(ctx: Ctx, scene: Scene, token: number) {
  const V = ctx.vehicles;
  if (!V) return;
  const { map } = ctx;
  const off = animationsOff();
  switch (scene.anim) {
    case "flood-naive": {
      const z = String(heroZone());
      const r = V.assam[z]?.naive;
      if (r) await drive(ctx, [{ key: `assam-${z}-naive`, run: r, color: C.blind, dashed: true, zone: z }], token, 5200);
      break;
    }
    case "flood-both": {
      const z = String(heroZone());
      const n = V.assam[z]?.naive, s = V.assam[z]?.savior;
      if (n && s) await drive(ctx, [{ key: `assam-${z}-savior`, run: s, color: C.savior, dashed: false, zone: z }], token, 7000, [{ key: `assam-${z}-naive`, run: n, color: C.blind, dashed: true, zone: z }]);
      if (token === ctx.token) {
        // the drawn route takes the full styling: glow, flowing dashes, chevrons
        zoneFilter(ctx, Number(z));
        setGroups(ctx, [...ctx.shown, "a-routes"], off ? "instant" : "fade");
      }
      break;
    }
    case "way-both": {
      const z = wayanadZone(ctx);
      const n = z ? V.wayanad[z]?.naive : undefined, s = z ? V.wayanad[z]?.savior : undefined;
      if (n && s) await drive(ctx, [
        { key: `wayanad-${z}-naive`, run: n, color: C.blind, dashed: true, zone: z ?? undefined },
        { key: `wayanad-${z}-savior`, run: s, color: C.savior, dashed: false, zone: z ?? undefined },
      ], token, 6500);
      break;
    }
    case "replay": {
      const runs: Run[] = Object.entries(V.assam).flatMap(([z, r]) => (r.savior ? [{ key: `replay-${z}`, run: r.savior, color: C.savior, dashed: false }] : []));
      await drive(ctx, runs, token, 6000);
      break;
    }
    case "runout": {
      if (!off) sound.play("rumble");
      for (let k = 0; k < RUNOUT_BUCKETS; k++) map.setPaintProperty(`w-runout-cells-${k}`, "circle-opacity", off ? 0.9 : 0);
      if (!off) {
        for (let k = 0; k < RUNOUT_BUCKETS; k++) {
          await wait(ctx, 340);
          if (token !== ctx.token) return;
          map.setPaintProperty(`w-runout-cells-${k}`, "circle-opacity", 0.9);
        }
      }
      break;
    }
    case "safe-move": {
      const newMk = ctx.marks.find((m) => m.id === "w-safe-new");
      if (!off) {
        if (newMk) setMarkVisible(newMk, false);
        sound.play("move");
      }
      let n = 0;
      await tween(ctx, token, 1600, (f) => {
        // a few gradient steps: each one refreshes the draped terrain texture
        if (f === 1 || n++ % 4 === 0) map.setPaintProperty("w-move", "line-gradient", ["step", ["line-progress"], "#5ee6d4", Math.max(0.001, f), "rgba(0,0,0,0)"]);
      });
      if (token !== ctx.token) return;
      ctx.moved = true;
      if (newMk) {
        setMarkVisible(newMk, true);
        refreshMarks(ctx);
      }
      break;
    }
    default:
      break;
  }
}
