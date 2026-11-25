"use client";
// The full-bleed map behind the story. One MapLibre instance (via react-map-gl) driven by the
// active beat's Scene: camera, visible layer groups, terrain and animations. Everything it loads
// is local: PMTiles basemap extracts, vendored glyphs/sprites, and the story's own data files.
import * as maplibregl from "maplibre-gl";
import type { FilterSpecification, GeoJSONSource, LayerSpecification, Map as MLMap, SourceSpecification } from "maplibre-gl";
import Map from "react-map-gl/maplibre";
import { Protocol } from "pmtiles";
import { layers as pmLayers, namedFlavor } from "@protomaps/basemaps";
import { useEffect, useRef, useState } from "react";
import {
  absAsset, animationsOff, cn, getMetric, hasMetric, loadJSON, metricString, progress, story, useStory,
  type Bounds, type LonLat, type RouteRun, type Vehicles, type WhatIf,
} from "@/lib/core";
import { C, TIER, cutZone, heroZone } from "@/lib/zones";

if (typeof window !== "undefined" && !(window as unknown as { __pmtiles?: boolean }).__pmtiles) {
  maplibregl.setWorkerUrl(absAsset("vendor/maplibre-gl-worker.mjs"));
  maplibregl.addProtocol("pmtiles", new Protocol().tile);
  (window as unknown as { __pmtiles?: boolean }).__pmtiles = true;
}

// ------------------------------------------------------------------ scene model
export type Group =
  | "sites" | "a-sar2016-all" | "a-chips" | "a-window" | "a-sar2016-win" | "a-flood" | "a-depth" | "a-roads"
  | "a-zones" | "a-zone-num" | "a-safe" | "a-routes" | "a-routes-naive" | "a-danger" | "a-whatif" | "a-cutoff" | "a-focus"
  | "w-landsat" | "w-hillshade" | "w-slides" | "w-slides-line" | "w-ndvi" | "w-ndvi-fp" | "w-runout" | "w-runout-cells" | "w-runout-nodes"
  | "w-blocked" | "w-roads" | "w-zones" | "w-places" | "w-safe-old" | "w-safe-new" | "w-routes"
  | "ls28";

export type CameraKey =
  | "world" | "india" | "assam-region" | "assam-chips" | "assam-window" | "assam-zone" | "assam-cut" | "wayanad-3d"
  | "wayanad-valley" | "wayanad-top" | "wayanad-runout" | "wayanad-zone" | "ls28";

export type Anim = "hero" | "flood-naive" | "flood-both" | "way-both" | "runout" | "safe-move" | "replay";

export interface Scene {
  camera: CameraKey;
  layers: Group[];
  terrain?: boolean;
  anim?: Anim;
  /** route focus: a zone id, "table" (follow the table selection) or "all" */
  zone?: number | "table" | "all" | "hero";
  /** darken the map under a full DOM visual */
  dim?: boolean;
  /** reserve the bottom of the map for a chart panel */
  panel?: boolean;
  /** a caption sits over the top of the map (date ticker etc.): keep content below it */
  overlay?: boolean;
}

// ------------------------------------------------------------------ colours
const tierExpr = ["match", ["get", "tier"], "Critical", TIER.Critical, "High", TIER.High, "Moderate", TIER.Moderate, TIER.Low];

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
    background: "#06080c", earth: "#0c1016", water: "#0a1826", park_a: "#0f1a16", park_b: "#0f1a16",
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
const raster = (id: string, group: Group, source: string, opacity: number): Overlay => ({
  group,
  layer: { id, type: "raster", source, paint: { "raster-opacity": 0, "raster-opacity-transition": { duration: 700, delay: 0 }, "raster-fade-duration": 0 } },
  fade: { "raster-opacity": opacity },
});
function line(id: string, group: Group, source: string, paint: Record<string, unknown>, opacity = 1, filter?: unknown): Overlay {
  const layer = { id, type: "line", source, layout: { "line-cap": "round", "line-join": "round" }, paint: { ...paint, "line-opacity": 0, "line-opacity-transition": { duration: 600, delay: 0 } } } as Record<string, unknown>;
  if (filter) layer.filter = filter;
  return { group, layer: layer as unknown as LayerSpecification, fade: { "line-opacity": opacity } };
}
function fill(id: string, group: Group, source: string, paint: Record<string, unknown>, opacity: number, filter?: unknown): Overlay {
  const layer = { id, type: "fill", source, paint: { ...paint, "fill-opacity": 0, "fill-opacity-transition": { duration: 600, delay: 0 } } } as Record<string, unknown>;
  if (filter) layer.filter = filter;
  return { group, layer: layer as unknown as LayerSpecification, fade: { "fill-opacity": opacity } };
}
function circle(id: string, group: Group, source: string, paint: Record<string, unknown>, filter?: unknown, op = 1): Overlay {
  const layer = {
    id, type: "circle", source,
    paint: { ...paint, "circle-opacity": 0, "circle-stroke-opacity": 0, "circle-opacity-transition": { duration: 500, delay: 0 }, "circle-stroke-opacity-transition": { duration: 500, delay: 0 } },
  } as Record<string, unknown>;
  if (filter) layer.filter = filter;
  return { group, layer: layer as unknown as LayerSpecification, fade: { "circle-opacity": op, "circle-stroke-opacity": op } };
}
function label(id: string, group: Group, source: string, text: unknown, o: { size?: number; color?: string; center?: boolean; sort?: unknown; filter?: unknown; halo?: number; anchors?: string[] } = {}): Overlay {
  const layout: Record<string, unknown> = {
    visibility: "none", "text-field": text, "text-font": FONT, "text-size": o.size ?? 12.5, "text-max-width": 12, "text-padding": 3,
  };
  if (o.center) Object.assign(layout, { "text-anchor": "center", "text-allow-overlap": true });
  else Object.assign(layout, { "text-variable-anchor": o.anchors ?? ["top", "bottom", "right", "left"], "text-radial-offset": 1.15, "text-justify": "auto" });
  if (o.sort !== undefined) layout["symbol-sort-key"] = o.sort;
  const layer: Record<string, unknown> = {
    id, type: "symbol", source, layout,
    paint: { "text-color": o.color ?? C.ink, "text-halo-color": "#05070b", "text-halo-width": o.halo ?? 1.6 },
  };
  if (o.filter) layer.filter = o.filter;
  return { group, layer: layer as unknown as LayerSpecification };
}

/** soft dim outside the focused route: nested masks, each a little darker further out */
const FOCUS_STEPS = [1.2, 1.38, 1.56, 1.74, 1.92, 2.1, 2.3];

function assamOverlays(): Overlay[] {
  return [
    raster("a-sar2016-all", "a-sar2016-all", "a-sar2016-all", 0.75),
    raster("a-sar2016-win", "a-sar2016-win", "a-sar2016-win", 0.55),
    raster("a-flood", "a-flood", "a-flood", 0.8),
    raster("a-depth", "a-depth", "a-depth", 0.92),
    fill("a-chips-fill", "a-chips", "a-chips", { "fill-color": C.flood }, 0.06),
    line("a-chips-line", "a-chips", "a-chips", { "line-color": "#8fc3f5", "line-width": 0.8 }, 0.55),
    line("a-window-line", "a-window", "a-window", { "line-color": C.ink, "line-width": 1.4, "line-dasharray": [2, 2] }, 0.8),
    ...FOCUS_STEPS.map((_, k) => fill(`a-focus-${k}`, "a-focus", "a-focus", { "fill-color": "#05070b" }, 0.13, ["==", ["get", "k"], k])),
    line("a-roads", "a-roads", "a-roads", { "line-color": "#8792a6", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.4, 14, 1.4] }, 0.5),
    fill("a-zones-fill", "a-zones", "a-zones", { "fill-color": tierExpr }, 0.22),
    line("a-zones-line", "a-zones", "a-zones", { "line-color": tierExpr, "line-width": 1.6 }, 0.95),
    line("a-route-naive", "a-routes-naive", "a-routes", { "line-color": C.blind, "line-width": 3.2, "line-dasharray": [1.6, 1.4] }, 0.95, ["==", ["get", "kind"], "naive"]),
    line("a-route-savior", "a-routes", "a-routes", { "line-color": C.savior, "line-width": 4 }, 1, ["==", ["get", "kind"], "savior"]),
    line("a-danger", "a-danger", "a-danger", { "line-color": C.danger, "line-width": 6 }, 0.9, ["==", ["get", "kind"], "naive"]),
    line("a-whatif-route", "a-whatif", "a-whatif", { "line-color": C.savior, "line-width": 4 }, 1),
    line("a-whatif-danger", "a-whatif", "a-whatif-danger", { "line-color": C.danger, "line-width": 6.5 }, 0.95),
    circle("a-safe", "a-safe", "a-safe", { "circle-radius": 6, "circle-color": C.savior, "circle-stroke-color": C.ink, "circle-stroke-width": 1.6 }, ["==", ["get", "used"], true]),
    line("a-zone-lead", "a-zone-num", "a-zone-lead", { "line-color": "#c9d2e0", "line-width": 1 }, 0.7),
    circle("a-zone-anchor", "a-zone-num", "a-zone-pts", { "circle-radius": 2.4, "circle-color": tierExpr, "circle-stroke-color": "#05070b", "circle-stroke-width": 1 }),
    circle("a-cutoff-ring", "a-cutoff", "a-zone-disp", { "circle-radius": 19.5, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": C.danger, "circle-stroke-width": 2.4 }, ["==", ["get", "cut"], true]),
    circle("a-zone-num-bg", "a-zone-num", "a-zone-disp", { "circle-radius": 14, "circle-color": tierExpr, "circle-stroke-color": "#05070b", "circle-stroke-width": 2 }),
    label("a-zone-num", "a-zone-num", "a-zone-disp", ["to-string", ["get", "rank"]], { size: 14, color: "#05070b", center: true, halo: 0 }),
    label("a-safe-label", "a-safe", "a-safe", ["get", "label"], { size: 12, color: "#cfe9e5", filter: ["==", ["get", "used"], true] }),
  ];
}

function wayanadOverlays(): Overlay[] {
  return [
    {
      group: "w-hillshade",
      layer: { id: "w-hillshade", type: "hillshade", source: "w-dem-hs", paint: { "hillshade-exaggeration": 0, "hillshade-shadow-color": "#000000", "hillshade-highlight-color": "#3a4556", "hillshade-accent-color": "#11161d" } },
      fade: { "hillshade-exaggeration": 0.55 },
    },
    raster("w-landsat", "w-landsat", "w-landsat", 0.6),
    raster("w-ndvi", "w-ndvi", "w-ndvi", 0.9),
    raster("w-runout", "w-runout", "w-runout", 0.85),
    line("w-roads", "w-roads", "w-roads", { "line-color": "#9aa5b8", "line-width": ["interpolate", ["linear"], ["zoom"], 12, 0.6, 15, 1.8] }, 0.55),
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
    circle("w-runout-cells", "w-runout-cells", "w-runout-cells", { "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 2.2, 15, 6], "circle-color": "#6ec8ff", "circle-blur": 0.4 }, ["<=", ["get", "step"], 9999], 0.9),
    line("w-blocked", "w-blocked", "w-blocked", { "line-color": C.danger, "line-width": 4 }, 0.95),
    fill("w-zones-fill", "w-zones", "w-zones", { "fill-color": tierExpr }, 0.2),
    line("w-zones-line", "w-zones", "w-zones", { "line-color": tierExpr, "line-width": 1.4 }, 0.9),
    line("w-route-naive", "w-routes", "w-routes", { "line-color": C.blind, "line-width": 3.2, "line-dasharray": [1.6, 1.4] }, 0.95, ["==", ["get", "kind"], "naive"]),
    line("w-route-savior", "w-routes", "w-routes", { "line-color": C.savior, "line-width": 4 }, 1, ["==", ["get", "kind"], "savior"]),
    line("w-move", "w-safe-new", "w-move", { "line-color": "#5ee6d4", "line-width": 3.6 }, 1),
    circle("w-safe-old", "w-safe-old", "w-safe", { "circle-radius": 7, "circle-color": "#3a2230", "circle-stroke-color": C.danger, "circle-stroke-width": 2 }, ["==", ["get", "role"], "without_guard"]),
    circle("w-safe-new", "w-safe-new", "w-safe", { "circle-radius": 8, "circle-color": C.savior, "circle-stroke-color": C.ink, "circle-stroke-width": 2 }, ["==", ["get", "role"], "with_guard"]),
    label("w-places", "w-places", "w-places", ["get", "name"], { size: 11.5, color: "#b9c3d3", sort: ["get", "prio"] }),
    label("w-safe-old-label", "w-safe-old", "w-safe", ["get", "label"], { size: 12.5, color: "#ffc2ca", filter: ["==", ["get", "role"], "without_guard"], sort: 0, anchors: ["right", "top-right", "bottom-right"] }),
    label("w-safe-new-label", "w-safe-new", "w-safe", ["get", "label"], { size: 12.5, color: "#bff3ec", filter: ["==", ["get", "role"], "with_guard"], sort: 0, anchors: ["left", "bottom-left", "top-left"] }),
  ];
}

function globalOverlays(): Overlay[] {
  return [
    circle("ls28-dots", "ls28", "ls28", {
      "circle-radius": ["interpolate", ["linear"], ["get", "routes"], 0, 5.9, 8, 12.4],
      "circle-color": ["case", [">", ["get", "blind"], 0], C.blind, "#5b6577"],
      "circle-stroke-color": "#05070b", "circle-stroke-width": 1.4,
    }),
    label("ls28-label", "ls28", "ls28", ["get", "short"], { size: 11, color: "#c3cad6", filter: [">", ["get", "blind"], 0] }),
    circle("sites-glow", "sites", "sites", { "circle-radius": 24, "circle-color": ["get", "color"], "circle-blur": 1 }, undefined, 0.6),
    circle("sites-dot", "sites", "sites", { "circle-radius": 5.5, "circle-color": ["get", "color"], "circle-stroke-color": "#05070b", "circle-stroke-width": 1.5 }),
    label("sites-label", "sites", "sites", ["get", "name"], { size: 14, sort: 0 }),
  ];
}

// ------------------------------------------------------------------ vehicles
const SLOTS = 8;
const empty: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
interface Run { key: string; run: RouteRun; color: string; dashed: boolean }

function vehicleLayers(): LayerSpecification[] {
  const out: LayerSpecification[] = [
    // the whole hazard-blind route, faint, so the comparison stays visible past the stop point
    { id: "veh-ghost", type: "line", source: "veh-ghost", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": 3, "line-opacity": 0.42, "line-dasharray": [1.6, 1.4] } },
  ];
  for (let i = 0; i < SLOTS; i++) {
    out.push({ id: `veh-trail-${i}`, type: "line", source: `veh-trail-${i}`, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": 4.4, "line-opacity": 0.96 }, filter: ["!", ["get", "dashed"]] });
    out.push({ id: `veh-trail-d-${i}`, type: "line", source: `veh-trail-${i}`, layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": ["get", "color"], "line-width": 3.4, "line-dasharray": [1.6, 1.4] }, filter: ["get", "dashed"] });
    out.push({ id: `veh-glow-${i}`, type: "circle", source: `veh-head-${i}`, paint: { "circle-radius": 13, "circle-color": ["get", "color"], "circle-blur": 1, "circle-opacity": 0.6 } });
    out.push({ id: `veh-head-${i}`, type: "circle", source: `veh-head-${i}`, paint: { "circle-radius": 5.5, "circle-color": "#ffffff", "circle-stroke-color": ["get", "color"], "circle-stroke-width": 2.5 } });
  }
  out.push({
    id: "veh-note", type: "symbol", source: "veh-note",
    layout: { "text-field": ["get", "text"], "text-font": FONT, "text-size": 13, "text-anchor": "top", "text-offset": [0, 1.3], "text-allow-overlap": true },
    paint: { "text-color": "#f3c9fb", "text-halo-color": "#05070b", "text-halo-width": 1.6 },
  });
  return out;
}

function posAt(run: RouteRun, t: number): { coords: LonLat[]; head: LonLat } {
  const { coords, t_s } = run;
  if (t <= 0) return { coords: [coords[0]], head: coords[0] };
  const out: LonLat[] = [coords[0]];
  for (let i = 1; i < coords.length; i++) {
    if (t_s[i] <= t) {
      out.push(coords[i]);
      continue;
    }
    const f = (t - t_s[i - 1]) / Math.max(1e-6, t_s[i] - t_s[i - 1]);
    const a = coords[i - 1], b = coords[i];
    const h: LonLat = [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    out.push(h);
    return { coords: out, head: h };
  }
  return { coords: out, head: coords[coords.length - 1] };
}

// ------------------------------------------------------------------ the component
interface Ctx {
  map: MLMap;
  token: number;
  raf: number;
  markers: maplibregl.Marker[];
  wayanad: Promise<void> | null;
  bounds: Record<string, [number, number, number, number]>;
  vehicles: Vehicles | null;
  overlays: Overlay[];
  scene: Scene | null;
  zonePts: GeoJSON.FeatureCollection<GeoJSON.Point> | null;
  lastZone: number | null;
  zoneOnly: number | null; // zone-focused beats draw only that zone's marker
  ls28Lons: number[];
  routes: GeoJSON.FeatureCollection | null;
}
type Pad = { left: number; bottom: number };

export default function StoryMap({ scene, padLeft, padBottom }: { scene: Scene; padLeft: number; padBottom: number }) {
  const ctxRef = useRef<Ctx | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [style] = useState(baseStyle);
  const pad = useRef<Pad>({ left: padLeft, bottom: padBottom });
  useEffect(() => {
    const prev = pad.current.bottom;
    pad.current = { left: padLeft, bottom: padBottom };
    // the chart panel was measured after the camera moved: re-frame above its real height
    const ctx = ctxRef.current;
    if (ctx?.scene?.panel && Math.abs(prev - padBottom) > 16) void moveCamera(ctx, ctx.scene, pad.current);
  }, [padLeft, padBottom]);

  const zoneSel = useStory((s) => s.zone);
  const block = useStory((s) => s.block);
  useEffect(() => {
    if (!loaded || !ctxRef.current) return;
    void applyScene(ctxRef.current, scene, pad.current);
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
    <div className={cn("absolute inset-0 transition-[filter] duration-700", scene.dim && "brightness-[0.35] saturate-50")} data-map>
      <Map
        mapLib={maplibregl}
        mapStyle={style}
        initialViewState={{ longitude: 80, latitude: 18, zoom: 1.6 }}
        attributionControl={{ compact: true, customAttribution: "© OpenStreetMap contributors · Protomaps" }}
        scrollZoom={false}
        touchPitch={false}
        maxPitch={70}
        style={{ position: "absolute", inset: 0 }}
        onLoad={async (e) => {
          const map = e.target as unknown as MLMap;
          ctxRef.current = await setup(map);
          (window as unknown as { __savior?: unknown }).__savior = { map, ctx: ctxRef.current };
          setLoaded(true);
        }}
      />
    </div>
  );
}

// ------------------------------------------------------------------ setup
async function setup(map: MLMap): Promise<Ctx> {
  const [win, chips, flood, depth, zones, vehicles, ls28, safe, routes] = await Promise.all([
    loadJSON<Bounds>("data/assam/sar_2016_window.bounds.json"),
    loadJSON<Bounds>("data/assam/sar_2016.bounds.json"),
    loadJSON<Bounds>("data/assam/flood_extent.bounds.json"),
    loadJSON<Bounds>("data/assam/depth.bounds.json"),
    loadJSON<GeoJSON.FeatureCollection>("data/assam/zones.geojson"),
    loadJSON<Vehicles>("data/vehicles.json"),
    loadJSON<{ scenes: { scene: string; name: string; lon: number; lat: number; blind: { cross: number; routes: number } }[] }>("data/landslide_28_scenes.json"),
    loadJSON<GeoJSON.FeatureCollection>("data/assam/safe_points.geojson"),
    loadJSON<GeoJSON.FeatureCollection>("data/assam/routes.geojson"),
  ]);
  const bb = (b: Bounds): [number, number, number, number] => [b.bounds[0][1], b.bounds[0][0], b.bounds[1][1], b.bounds[1][0]];
  const lons = ls28.scenes.map((r) => r.lon), lats = ls28.scenes.map((r) => r.lat);
  const ctx: Ctx = {
    map, token: 0, raf: 0, markers: [], wayanad: null, vehicles, overlays: [], scene: null, zonePts: null, lastZone: null, zoneOnly: null,
    ls28Lons: lons, routes,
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
  add("a-sar2016-all", imgSrc("data/assam/sar_2016.png", chips));
  add("a-sar2016-win", imgSrc("data/assam/sar_2016_window.png", win));
  add("a-flood", imgSrc("data/assam/flood_extent.png", flood));
  add("a-depth", imgSrc("data/assam/depth.png", depth));
  add("a-chips", { type: "geojson", data: absAsset("data/assam/chips.geojson") });
  add("a-window", { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: [[w, s], [e, s], [e, n], [w, n], [w, s]] } } });
  add("a-roads", { type: "geojson", data: absAsset("data/assam/roads.geojson") });
  add("a-zones", { type: "geojson", data: zones });
  add("a-routes", { type: "geojson", data: routes });
  add("a-danger", { type: "geojson", data: absAsset("data/assam/routes_danger.geojson") });
  add("a-whatif", { type: "geojson", data: empty });
  add("a-whatif-danger", { type: "geojson", data: empty });
  add("a-safe", {
    type: "geojson",
    data: { ...safe, features: safe.features.map((f) => ({ ...f, properties: { ...f.properties, label: String(f.properties?.name ?? "").replace(/\s*\(.*\)$/, "") } })) },
  });
  ctx.zonePts = zonePoints(zones, null);
  add("a-zone-pts", { type: "geojson", data: ctx.zonePts });
  add("a-zone-disp", { type: "geojson", data: ctx.zonePts });
  add("a-zone-lead", { type: "geojson", data: empty });
  add("ls28", {
    type: "geojson",
    data: {
      type: "FeatureCollection",
      features: ls28.scenes.map((r) => ({
        type: "Feature", geometry: { type: "Point", coordinates: [r.lon, r.lat] },
        properties: { scene: r.scene, blind: r.blind.cross, routes: r.blind.routes, short: r.name.replace(/\s*\(\d{4}\)$/, "") },
      })),
    },
  });
  add("sites", {
    type: "geojson",
    data: {
      type: "FeatureCollection",
      features: [
        { type: "Feature", properties: { name: "Assam", color: C.flood }, geometry: { type: "Point", coordinates: [(w + e) / 2, (s + n) / 2] } },
        { type: "Feature", properties: { name: "Wayanad", color: C.slide }, geometry: { type: "Point", coordinates: [76.1456, 11.4795] } },
      ],
    },
  });
  add("veh-ghost", { type: "geojson", data: empty });
  add("veh-note", { type: "geojson", data: empty });
  add("a-focus", { type: "geojson", data: empty });
  for (let i = 0; i < SLOTS; i++) {
    add(`veh-trail-${i}`, { type: "geojson", data: empty });
    add(`veh-head-${i}`, { type: "geojson", data: empty });
  }
  ctx.overlays = [...assamOverlays(), ...globalOverlays()];
  for (const o of ctx.overlays) map.addLayer(o.layer);
  for (const l of vehicleLayers()) map.addLayer(l);
  CTX = ctx;
  map.on("move", () => layoutZones(ctx));

  map.on("click", "a-zone-num-bg", (ev) => {
    if (ctx.scene?.zone !== "table") return;
    const z = ev.features?.[0]?.properties?.zone;
    if (z != null) story.set({ zone: Number(z) });
  });
  const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "savior-popup" });
  map.on("mousemove", "ls28-dots", (ev) => {
    const k = ev.features?.[0]?.properties?.scene as string | undefined;
    if (!k || !hasMetric(`ls28.s.${k}.name`)) return;
    const date = hasMetric(`ls28.s.${k}.date`) ? ` · ${getMetric(`ls28.s.${k}.date`).display}` : "";
    const el = document.createElement("div");
    el.style.cssText = "font:12px/1.45 var(--font-geist-sans),sans-serif;color:#0b0f16";
    const b = document.createElement("b");
    b.textContent = metricString(`ls28.s.${k}.name`) + date;
    el.append(b, document.createElement("br"), `Debris-blind: ${getMetric(`ls28.s.${k}.blind`).display} routes through debris`,
      document.createElement("br"), `S.A.V.I.O.R: ${getMetric(`ls28.s.${k}.aware`).display}`);
    popup.setLngLat(ev.lngLat).setDOMContent(el).addTo(map);
  });
  map.on("mouseleave", "ls28-dots", () => popup.remove());
  map.on("mousemove", "a-zone-num-bg", (ev) => {
    const z = ev.features?.[0]?.properties?.zone;
    if (z == null || !hasMetric(`zone.${z}.name`)) return;
    const el = document.createElement("div");
    el.style.cssText = "font:12px/1.45 var(--font-geist-sans),sans-serif;color:#0b0f16";
    el.textContent = `${getMetric(`zone.${z}.rank`).display} · ${metricString(`zone.${z}.name`)} · ${metricString(`zone.${z}.tier`)}`;
    popup.setLngLat(ev.lngLat).setDOMContent(el).addTo(map);
  });
  map.on("mouseleave", "a-zone-num-bg", () => popup.remove());
  for (const id of ["a-zone-num-bg", "ls28-dots"]) {
    map.on("mouseenter", id, () => (map.getCanvas().style.cursor = "pointer"));
    map.on("mouseleave", id, () => (map.getCanvas().style.cursor = ""));
  }
  return ctx;
}

/** Numbered zone markers must never overlap: dodge them apart in screen space (>= 30 px) and draw a
 *  thin leader line back to each zone's true centroid when a marker had to move. */
function layoutZones(ctx: Ctx) {
  const { map } = ctx;
  if (!ctx.zonePts || !map.getLayer("a-zone-num-bg")) return;
  if (!(Number(map.getPaintProperty("a-zone-num-bg", "circle-opacity")) > 0)) return;
  const feats = ctx.zonePts.features.filter((f) => ctx.zoneOnly == null || Number(f.properties?.zone) === ctx.zoneOnly);
  const pts = feats.map((f) => {
    const p = map.project(f.geometry.coordinates as [number, number]);
    return { x: p.x, y: p.y, ox: p.x, oy: p.y };
  });
  const D = 34;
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
  const disp: GeoJSON.Feature[] = [], lead: GeoJSON.Feature[] = [];
  feats.forEach((f, i) => {
    const ll = map.unproject([pts[i].x, pts[i].y]);
    disp.push({ ...f, geometry: { type: "Point", coordinates: [ll.lng, ll.lat] } });
    if (Math.hypot(pts[i].x - pts[i].ox, pts[i].y - pts[i].oy) > 4) {
      lead.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: [f.geometry.coordinates, [ll.lng, ll.lat]] } });
    }
  });
  (map.getSource("a-zone-disp") as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: disp });
  (map.getSource("a-zone-lead") as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: lead });
}

function zonePoints(zones: GeoJSON.FeatureCollection, cut: number[] | null): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: "FeatureCollection",
    features: zones.features.map((f) => {
      const p = f.properties as Record<string, number | string | boolean>;
      const z = Number(p.zone);
      return {
        type: "Feature" as const,
        geometry: { type: "Point" as const, coordinates: [Number(p.centroid_lon), Number(p.centroid_lat)] },
        properties: { zone: z, tier: p.tier, rank: Number(getMetric(`zone.${z}.rank`).value), cut: cut ? cut.includes(z) : Boolean(p.cut_off) },
      };
    }),
  };
}

async function ensureWayanad(ctx: Ctx): Promise<void> {
  if (ctx.wayanad) return ctx.wayanad;
  ctx.wayanad = (async () => {
    const { map } = ctx;
    const [ls, ndvi, runout, terrain, safe, places, fp, slides] = await Promise.all([
      loadJSON<Bounds>("data/wayanad/landsat_post.bounds.json"),
      loadJSON<Bounds>("data/wayanad/ndvi_loss.bounds.json"),
      loadJSON<Bounds>("data/wayanad/runout.bounds.json"),
      loadJSON<{ tiles: string; tileSize: number; minzoom: number; maxzoom: number; bounds: [number, number, number, number] }>("data/wayanad/terrain.json"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/safe_points.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/places.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/ndvi_false_pos.geojson"),
      loadJSON<GeoJSON.FeatureCollection>("data/wayanad/slides.geojson"),
    ]);
    ctx.bounds.wayanad = [ls.bounds[0][1], ls.bounds[0][0], ls.bounds[1][1], ls.bounds[1][0]];
    // the valley: the scene shrunk to 60 %, centred on the mapped slides
    const sp = slides.features.flatMap((f) => (f.geometry.type === "Polygon" ? f.geometry.coordinates[0] : f.geometry.type === "MultiPolygon" ? f.geometry.coordinates.flatMap((pp) => pp[0]) : []));
    if (sp.length) {
      const cx = (Math.min(...sp.map((q) => q[0])) + Math.max(...sp.map((q) => q[0]))) / 2;
      const cy = (Math.min(...sp.map((q) => q[1])) + Math.max(...sp.map((q) => q[1]))) / 2;
      const [w0, s0, e0, n0] = ctx.bounds.wayanad;
      const hw = ((e0 - w0) / 2) * 0.6, hh = ((n0 - s0) / 2) * 0.6;
      ctx.bounds.valley = [cx - hw, cy - hh, cx + hw, cy + hh];
    } else ctx.bounds.valley = shrink(ctx.bounds.wayanad, 0.6);
    const dem = (): SourceSpecification => ({
      type: "raster-dem", tiles: [absAsset(terrain.tiles)], tileSize: terrain.tileSize, minzoom: terrain.minzoom,
      maxzoom: terrain.maxzoom, bounds: terrain.bounds, encoding: "terrarium",
    });
    const add = (id: string, src: SourceSpecification) => {
      if (!map.getSource(id)) map.addSource(id, src);
    };
    add("w-dem", dem());
    add("w-dem-hs", dem());
    add("w-landsat", imgSrc("data/wayanad/landsat_post.png", ls));
    add("w-ndvi", imgSrc("data/wayanad/ndvi_loss.png", ndvi));
    add("w-runout", imgSrc("data/wayanad/runout.png", runout));
    const files: Record<string, string> = {
      "w-roads": "roads", "w-slides": "slides", "w-blocked": "blocked_roads", "w-zones": "zones", "w-routes": "routes",
      "w-runout-nodes": "runout_nodes", "w-runout-cells": "runout_cells",
    };
    for (const [id, f] of Object.entries(files)) add(id, { type: "geojson", data: absAsset(`data/wayanad/${f}.geojson`) });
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
    const safeOld = getMetric("ls.safe_old").display, safeNew = getMetric("ls.safe_new").display;
    add("w-safe", {
      type: "geojson",
      data: {
        ...safe,
        features: safe.features.map((f) => ({
          ...f, properties: { ...f.properties, label: f.properties?.role === "with_guard" ? `Safe point: ${safeNew}` : `Without the guard: ${safeOld}` },
        })),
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
    add("w-move", { type: "geojson", data: old && nw ? arrow(old.coordinates as LonLat, nw.coordinates as LonLat, 1) : empty });
    const ov = wayanadOverlays();
    for (const o of ov) map.addLayer(o.layer, o.layer.type === "hillshade" || o.layer.type === "raster" ? "a-sar2016-all" : "a-zone-num-bg");
    ctx.overlays.push(...ov);
  })();
  return ctx.wayanad;
}

// ------------------------------------------------------------------ scene application
/** Show/hide layer groups. With 3D terrain, MapLibre draws raster/line/fill layers into a cached
 *  texture that is refreshed on a paint change but not on every frame of a paint transition, so a
 *  fade would freeze at its first frame. Under terrain the switch is therefore instant. */
function setGroupVisibility(ctx: Ctx, groups: Group[], instant = false) {
  const { map } = ctx;
  const set = map.setPaintProperty as (l: string, p: string, v: unknown) => void;
  for (const o of ctx.overlays) {
    if (!map.getLayer(o.layer.id)) continue;
    const on = groups.includes(o.group);
    if (o.layer.type === "symbol") map.setLayoutProperty(o.layer.id, "visibility", on ? "visible" : "none");
    else if (o.fade) {
      for (const [prop, val] of Object.entries(o.fade)) {
        set.call(map, o.layer.id, `${prop}-transition`, { duration: instant ? 0 : prop.startsWith("raster") ? 700 : 600, delay: 0 });
        set.call(map, o.layer.id, prop, on ? val : 0);
      }
    }
  }
}

/** Arc from a to b with an arrowhead, drawn up to fraction f. */
function arrow(a: LonLat, b: LonLat, f: number): GeoJSON.Feature {
  const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const c: LonLat = [mx - dy * 0.6, my + dx * 0.6]; // bulge to the left of a->b
  const n = Math.max(2, Math.round(32 * f));
  const pts: LonLat[] = [];
  for (let i = 0; i <= n; i++) {
    const t = (i / n) * f;
    pts.push([(1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]]);
  }
  const lines: LonLat[][] = [pts];
  const h = pts[pts.length - 1], q = pts[pts.length - 2];
  const L = Math.hypot(dx, dy) * 0.22, ang = Math.atan2(h[1] - q[1], h[0] - q[0]);
  if (f > 0.15) for (const s of [0.5, -0.5]) lines.push([[h[0] - L * Math.cos(ang + s), h[1] - L * Math.sin(ang + s)], h]);
  return { type: "Feature", properties: {}, geometry: { type: "MultiLineString", coordinates: lines } };
}

/** Darken everything outside the focused route: nested masks give a soft edge. */
function setFocus(ctx: Ctx, b: [number, number, number, number] | null) {
  const src = ctx.map.getSource("a-focus") as GeoJSONSource | undefined;
  if (!src) return;
  if (!b) return src.setData(empty);
  const world: LonLat[] = [[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]];
  src.setData({
    type: "FeatureCollection",
    features: FOCUS_STEPS.map((k, i) => {
      const [w, s, e, n] = shrink(b, k);
      return { type: "Feature", properties: { k: i }, geometry: { type: "Polygon", coordinates: [world, [[w, s], [w, n], [e, n], [e, s], [w, s]]] } };
    }),
  });
}

function zoneFilter(ctx: Ctx, zone: number | "all" | null) {
  const { map } = ctx;
  const zf = zone == null || zone === "all" ? null : ["==", ["get", "zone"], zone];
  const kind = (k: string) => (zf ? ["all", ["==", ["get", "kind"], k], zf] : ["==", ["get", "kind"], k]) as FilterSpecification;
  if (map.getLayer("a-route-naive")) map.setFilter("a-route-naive", kind("naive"));
  if (map.getLayer("a-route-savior")) map.setFilter("a-route-savior", kind("savior"));
  if (map.getLayer("a-danger")) map.setFilter("a-danger", kind("naive"));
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

/** Route overview scenes carry a key at the bottom-left of the map (Story.tsx RouteLegend). */
export function hasLegend(scene: Scene): boolean {
  return scene.layers.includes("a-routes") || scene.layers.includes("a-whatif") || scene.anim === "replay";
}

function padding(p: Pad, panel?: boolean, top = 0) {
  return { left: p.left + 24, right: 48, top: 76 + top, bottom: (panel ? p.bottom : 0) + 40 };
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
      return { bounds: routeBounds([r?.naive, r?.savior]) ?? B.window, pitch: 0, bearing: 0 };
    }
    case "assam-cut": {
      const z = cutZone();
      const r = z != null ? ctx.vehicles?.assam[String(z)] : undefined;
      return { bounds: routeBounds([r?.naive]) ?? B.window, pitch: 0, bearing: 0 };
    }
    case "wayanad-3d": return { bounds: B.wayanad, pitch: 58, bearing: 200 };
    case "wayanad-valley": return { bounds: B.valley ?? B.wayanad, pitch: 55, bearing: 200 };
    case "wayanad-top": return { bounds: B.wayanad, pitch: 0, bearing: 0 };
    case "wayanad-runout": return { bounds: B.wayanad, pitch: 62, bearing: 190 };
    case "wayanad-zone": {
      const z = wayanadZone(ctx);
      const r = z ? ctx.vehicles?.wayanad[z] : undefined;
      return { bounds: routeBounds([r?.naive, r?.savior]) ?? B.wayanad, pitch: 42, bearing: 200 };
    }
  }
}

function shrink(b: [number, number, number, number], k: number): [number, number, number, number] {
  const cx = (b[0] + b[2]) / 2, cy = (b[1] + b[3]) / 2;
  return [cx - ((b[2] - b[0]) / 2) * k, cy - ((b[3] - b[1]) / 2) * k, cx + ((b[2] - b[0]) / 2) * k, cy + ((b[3] - b[1]) / 2) * k];
}

/** Fit bounds inside the padded area (card column on the left, chart panel below). The camera is
 *  computed once with cameraForBounds and then jumped/flown to without persistent map padding. */
function fit(map: MLMap, b: [number, number, number, number], o: { padding: ReturnType<typeof padding>; pitch?: number; bearing?: number; maxZoom?: number; duration?: number }): Promise<void> {
  const pitch = o.pitch ?? 0, bearing = o.bearing ?? 0;
  if (map.getPadding().left || map.getPadding().bottom) map.setPadding({ top: 0, bottom: 0, left: 0, right: 0 });
  const cam = map.cameraForBounds([[b[0], b[1]], [b[2], b[3]]], { padding: o.padding, pitch, bearing, maxZoom: o.maxZoom ?? 15 });
  const target = { center: cam?.center ?? [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] as LonLat, zoom: cam?.zoom ?? map.getZoom(), pitch, bearing };
  return new Promise((res) => {
    map.once("moveend", () => res());
    if (animationsOff()) map.jumpTo(target);
    else map.flyTo({ ...target, duration: o.duration ?? 1900, curve: 1.3, essential: true });
  });
}

/** The 28 events span most of the globe. Centre them on the side of the largest empty longitude gap
 *  and zoom so the world is at least as wide as the map area: no wrapped copy can appear there. */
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

function moveCamera(ctx: Ctx, scene: Scene, p: Pad, slow = false): Promise<void> {
  const { map } = ctx;
  const cam = cameraFor(ctx, scene);
  const pad = padding(p, scene.panel, (scene.overlay ? 90 : 0) + (scene.camera === "wayanad-zone" ? 40 : 0));
  if (!scene.panel && hasLegend(scene)) pad.bottom += 56; // the route legend sits at the bottom of the map
  if (scene.camera === "ls28") {
    const t = ls28Camera(ctx, pad);
    cam.bounds = undefined;
    cam.center = t.center;
    cam.zoom = t.zoom;
  }
  if (cam.bounds) {
    // fitting under pitch leaves the far side empty; frame the terrain a little tighter
    const b = cam.pitch > 30 && !["wayanad-zone", "wayanad-valley"].includes(scene.camera) ? shrink(cam.bounds, 0.88) : cam.bounds;
    // the chips view stays below z8.5, where the India basemap band covers every chip
    const maxZoom = scene.camera === "assam-chips" ? 8.45 : scene.camera.startsWith("assam-") ? 13 : scene.camera === "wayanad-zone" ? 13.6 : 15;
    return fit(map, b, { padding: pad, pitch: cam.pitch, bearing: cam.bearing, maxZoom, duration: slow ? 4200 : 1900 });
  }
  return new Promise((res) => {
    map.once("moveend", () => res());
    const o = { center: cam.center as LonLat, zoom: cam.zoom as number, pitch: cam.pitch, bearing: cam.bearing, padding: pad };
    if (animationsOff()) map.jumpTo(o);
    else map.flyTo({ ...o, duration: slow ? 4200 : 1900, curve: 1.3, essential: true });
  });
}

function stopAnims(ctx: Ctx) {
  cancelAnimationFrame(ctx.raf);
  ctx.raf = 0;
  ctx.markers.forEach((m) => m.remove());
  ctx.markers = [];
  for (let i = 0; i < SLOTS; i++) {
    (ctx.map.getSource(`veh-trail-${i}`) as GeoJSONSource | undefined)?.setData(empty);
    (ctx.map.getSource(`veh-head-${i}`) as GeoJSONSource | undefined)?.setData(empty);
  }
  (ctx.map.getSource("veh-ghost") as GeoJSONSource | undefined)?.setData(empty);
  (ctx.map.getSource("veh-note") as GeoJSONSource | undefined)?.setData(empty);
  progress.set({ v: {} });
}

async function applyScene(ctx: Ctx, scene: Scene, p: Pad) {
  const token = ++ctx.token;
  const { map } = ctx;
  ctx.scene = scene;
  stopAnims(ctx);
  clearLive(ctx);
  (window as unknown as { __saviorSettled?: boolean }).__saviorSettled = false;
  const needsW = scene.layers.some((g) => g.startsWith("w-")) || scene.terrain || scene.camera.startsWith("wayanad");
  if (needsW) await ensureWayanad(ctx);
  if (token !== ctx.token) return;
  if (!needsW && story.get().beat >= 12) void ensureWayanad(ctx); // warm chapter 2 while the routing beats play

  if (scene.terrain) map.setTerrain({ source: "w-dem", exaggeration: 1.5 });
  else if (map.getTerrain()) map.setTerrain(null);

  const focus =
    scene.zone === "table" ? story.get().zone ?? "all"
      : typeof scene.zone === "number" ? scene.zone
        : scene.zone === "hero" ? heroZone()
          : "all";
  zoneFilter(ctx, focus);
  ctx.zoneOnly = scene.camera === "assam-zone" ? heroZone() : scene.camera === "assam-cut" ? cutZone() : null;
  if (scene.layers.includes("a-focus")) {
    const r = ctx.zoneOnly != null ? ctx.vehicles?.assam[String(ctx.zoneOnly)] : undefined;
    setFocus(ctx, routeBounds(scene.camera === "assam-cut" ? [r?.naive] : [r?.naive, r?.savior]));
  }
  safeLabelFilter(ctx, scene.zone === "table" ? story.get().zone : undefined);
  if (map.getLayer("a-zone-anchor")) map.setFilter("a-zone-anchor", ctx.zoneOnly == null ? null : ["==", ["get", "zone"], ctx.zoneOnly]);
  setGroupVisibility(ctx, scene.layers, Boolean(scene.terrain) || Boolean(map.getTerrain()) || animationsOff());
  layoutZones(ctx);
  if (map.getLayer("w-runout-cells")) map.setFilter("w-runout-cells", ["<=", ["get", "step"], scene.anim === "runout" && !animationsOff() ? -1 : 9999]);

  await moveCamera(ctx, scene, p, scene.anim === "hero");
  if (token !== ctx.token) return;
  await runAnim(ctx, scene, token);
  if (token === ctx.token) {
    map.once("idle", () => {
      if (token === ctx.token) (window as unknown as { __saviorSettled?: boolean }).__saviorSettled = true;
    });
    map.triggerRepaint();
  }
}

/** Safe-point labels: in the all-zones table only the selected zone's safe point is named. */
function safeLabelFilter(ctx: Ctx, zone: number | null | undefined) {
  const { map } = ctx;
  if (!map.getLayer("a-safe-label")) return;
  if (zone === undefined) return map.setFilter("a-safe-label", ["==", ["get", "used"], true]);
  const route = ctx.routes?.features.find((f) => f.properties?.kind === "savior" && Number(f.properties?.zone) === zone);
  const name = route ? String(route.properties?.safe_name ?? "") : "";
  map.setFilter("a-safe-label", ["==", ["get", "name"], name || "(none)"]);
}

function focusZone(ctx: Ctx, zone: number | null, p: Pad) {
  zoneFilter(ctx, zone ?? "all");
  safeLabelFilter(ctx, zone);
  const prev = ctx.lastZone;
  ctx.lastZone = zone;
  if (zone == null && prev == null) return;
  const r = zone == null ? undefined : ctx.vehicles?.assam[String(zone)];
  const b = zone == null ? ctx.bounds.window : routeBounds([r?.naive, r?.savior]);
  if (b) void fit(ctx.map, b, { padding: padding(p, true), maxZoom: 13, duration: 1200 });
}

async function setWhatIf(ctx: Ctx, block: number, active: boolean) {
  const w = await loadJSON<WhatIf>("data/assam/whatif.json");
  const run = w.runs[String(block)];
  if (!run) return;
  (ctx.map.getSource("a-whatif") as GeoJSONSource | undefined)?.setData(run.routes);
  (ctx.map.getSource("a-whatif-danger") as GeoJSONSource | undefined)?.setData(run.danger);
  const zones = await loadJSON<GeoJSON.FeatureCollection>("data/assam/zones.geojson");
  ctx.zonePts = zonePoints(zones, active ? run.cut_zones : null);
  (ctx.map.getSource("a-zone-pts") as GeoJSONSource | undefined)?.setData(ctx.zonePts);
  layoutZones(ctx);
}

// ------------------------------------------------------------------ live demo
let CTX: Ctx | null = null;

/** Draw a live /api/flood response (zones + routes) over the map; clicking a zone isolates its route. */
export function showLiveResult(res: { zones?: GeoJSON.FeatureCollection; routes?: GeoJSON.FeatureCollection; meta?: { bbox?: number[] } }) {
  const ctx = CTX;
  if (!ctx) return;
  const { map } = ctx;
  ctx.token++;
  stopAnims(ctx);
  const zones = res.zones ?? empty, routes = res.routes ?? empty;
  if (!map.getSource("live-zones")) {
    map.addSource("live-zones", { type: "geojson", data: zones });
    map.addSource("live-routes", { type: "geojson", data: routes });
    map.addLayer({ id: "live-zones", type: "fill", source: "live-zones", paint: { "fill-color": tierExpr as never, "fill-opacity": 0.35 } }, "veh-trail-0");
    map.addLayer({ id: "live-zones-line", type: "line", source: "live-zones", paint: { "line-color": tierExpr as never, "line-width": 1.6 } }, "veh-trail-0");
    map.addLayer({ id: "live-routes", type: "line", source: "live-routes", layout: { "line-cap": "round" }, paint: { "line-color": C.savior, "line-width": 4 } }, "veh-trail-0");
    map.on("click", "live-zones", (ev) => {
      const z = ev.features?.[0]?.properties?.zone;
      map.setFilter("live-routes", z == null ? null : ["==", ["get", "zone"], Number(z)]);
    });
  } else {
    (map.getSource("live-zones") as GeoJSONSource).setData(zones);
    (map.getSource("live-routes") as GeoJSONSource).setData(routes);
    map.setFilter("live-routes", null);
  }
  setGroupVisibility(ctx, []);
  const pts = zones.features.flatMap((f) => (f.geometry.type === "Polygon" ? f.geometry.coordinates[0] : []));
  if (pts.length) {
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: padding({ left: 420, bottom: 0 }), duration: animationsOff() ? 0 : 1200, pitch: 0, bearing: 0 });
  }
}

function clearLive(ctx: Ctx) {
  for (const id of ["live-zones", "live-zones-line", "live-routes"]) if (ctx.map.getLayer(id)) ctx.map.removeLayer(id);
  for (const id of ["live-zones", "live-routes"]) if (ctx.map.getSource(id)) ctx.map.removeSource(id);
}

// ------------------------------------------------------------------ animations
function pulseMarker(ctx: Ctx, at: LonLat, color: string) {
  const el = document.createElement("div");
  el.style.cssText = "position:relative;width:18px;height:18px;pointer-events:none";
  el.innerHTML = `<span class="pulse-ring" style="position:absolute;inset:0;border-radius:9999px;border:2px solid ${color}"></span><span style="position:absolute;inset:5px;border-radius:9999px;background:${color}"></span>`;
  el.setAttribute("data-stop", "");
  ctx.markers.push(new maplibregl.Marker({ element: el }).setLngLat(at).addTo(ctx.map));
}

function drive(ctx: Ctx, runs: Run[], token: number, ms = 6500, fixed: Run[] = []): Promise<void> {
  const { map } = ctx;
  const all = [...fixed, ...runs].slice(0, SLOTS);
  const endOf = (r: Run) => (r.run.stop ? r.run.stop.t_s : r.run.t_s[r.run.t_s.length - 1]);
  const tEnd = Math.max(1, ...runs.map(endOf));
  const speed = (ctx.vehicles?.speed_kmh ?? 30) / 3.6;
  const blind = all.filter((r) => r.dashed);
  (map.getSource("veh-ghost") as GeoJSONSource | undefined)?.setData({
    type: "FeatureCollection",
    features: blind.map((r) => ({ type: "Feature", properties: { color: r.color }, geometry: { type: "LineString", coordinates: r.run.coords } })),
  });
  (map.getSource("veh-note") as GeoJSONSource | undefined)?.setData({
    type: "FeatureCollection",
    features: blind.filter((r) => r.run.stop && r.run.stop.d_m < 30).map((r) => ({ type: "Feature", properties: { text: "starts on debris" }, geometry: { type: "Point", coordinates: r.run.coords[0] } })),
  });
  const draw = (t: number) => {
    const v: Record<string, number> = {};
    all.forEach((r, i) => {
      const tt = i < fixed.length ? endOf(r) : Math.min(t, endOf(r));
      const { coords, head } = posAt(r.run, tt);
      const props = { color: r.color, dashed: r.dashed };
      (map.getSource(`veh-trail-${i}`) as GeoJSONSource).setData({ type: "Feature", properties: props, geometry: { type: "LineString", coordinates: coords.length > 1 ? coords : [coords[0], coords[0]] } });
      (map.getSource(`veh-head-${i}`) as GeoJSONSource).setData({ type: "Feature", properties: props, geometry: { type: "Point", coordinates: head } });
      v[r.key] = tt * speed;
    });
    progress.set({ v });
  };
  const finish = () => {
    draw(tEnd);
    for (const r of all) if (r.run.stop) pulseMarker(ctx, r.run.stop.lonlat, C.danger);
  };
  if (animationsOff()) {
    finish();
    return Promise.resolve();
  }
  return new Promise((res) => {
    const t0 = performance.now();
    const step = (now: number) => {
      if (token !== ctx.token) return res();
      const f = Math.min(1, (now - t0) / ms);
      draw((f < 0.5 ? 2 * f * f : 1 - Math.pow(-2 * f + 2, 2) / 2) * tEnd);
      if (f < 1) ctx.raf = requestAnimationFrame(step);
      else {
        finish();
        res();
      }
    };
    ctx.raf = requestAnimationFrame(step);
  });
}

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
      if (f < 1) ctx.raf = requestAnimationFrame(step);
      else res();
    };
    ctx.raf = requestAnimationFrame(step);
  });
}

async function runAnim(ctx: Ctx, scene: Scene, token: number) {
  const V = ctx.vehicles;
  if (!V) return;
  switch (scene.anim) {
    case "flood-naive": {
      const z = String(heroZone());
      const r = V.assam[z]?.naive;
      if (r) await drive(ctx, [{ key: `assam-${z}-naive`, run: r, color: C.blind, dashed: true }], token, 5200);
      break;
    }
    case "flood-both": {
      const z = String(heroZone());
      const n = V.assam[z]?.naive, s = V.assam[z]?.savior;
      if (n && s) await drive(ctx, [{ key: `assam-${z}-savior`, run: s, color: C.savior, dashed: false }], token, 7000, [{ key: `assam-${z}-naive`, run: n, color: C.blind, dashed: true }]);
      break;
    }
    case "way-both": {
      const z = wayanadZone(ctx);
      const n = z ? V.wayanad[z]?.naive : undefined, s = z ? V.wayanad[z]?.savior : undefined;
      if (n && s) await drive(ctx, [
        { key: `wayanad-${z}-naive`, run: n, color: C.blind, dashed: true },
        { key: `wayanad-${z}-savior`, run: s, color: C.savior, dashed: false },
      ], token, 6500);
      break;
    }
    case "replay": {
      const runs: Run[] = Object.entries(V.assam).flatMap(([z, r]) => (r.savior ? [{ key: `replay-${z}`, run: r.savior, color: C.savior, dashed: false }] : []));
      await drive(ctx, runs, token, 6000);
      const cz = cutZone();
      if (cz != null && token === ctx.token) {
        const zones = await loadJSON<GeoJSON.FeatureCollection>("data/assam/zones.geojson");
        const f = zones.features.find((x) => Number(x.properties?.zone) === cz);
        if (f) pulseMarker(ctx, [Number(f.properties?.centroid_lon), Number(f.properties?.centroid_lat)], C.danger);
      }
      break;
    }
    case "runout": {
      const cells = await loadJSON<GeoJSON.FeatureCollection>("data/wayanad/runout_cells.geojson");
      const maxStep = Math.max(...cells.features.map((f) => Number(f.properties?.step ?? 0)));
      await tween(ctx, token, 3800, (f) => ctx.map.setFilter("w-runout-cells", ["<=", ["get", "step"], Math.round(f * maxStep)]));
      break;
    }
    case "safe-move": {
      const src = ctx.map.getSource("w-move") as GeoJSONSource | undefined;
      const safe = await loadJSON<GeoJSON.FeatureCollection>("data/wayanad/safe_points.geojson");
      const a = (safe.features.find((f) => f.properties?.role === "without_guard")?.geometry as GeoJSON.Point).coordinates;
      const b = (safe.features.find((f) => f.properties?.role === "with_guard")?.geometry as GeoJSON.Point).coordinates;
      if (!animationsOff()) {
        ctx.map.setPaintProperty("w-safe-new", "circle-opacity", 0);
        ctx.map.setPaintProperty("w-safe-new", "circle-stroke-opacity", 0);
        ctx.map.setLayoutProperty("w-safe-new-label", "visibility", "none");
      }
      await tween(ctx, token, 1800, (f) => src?.setData(arrow(a as LonLat, b as LonLat, Math.max(0.02, f))));
      if (token !== ctx.token) return;
      ctx.map.setPaintProperty("w-safe-new", "circle-opacity", 1);
      ctx.map.setPaintProperty("w-safe-new", "circle-stroke-opacity", 1);
      ctx.map.setLayoutProperty("w-safe-new-label", "visibility", "visible");
      break;
    }
    default:
      break;
  }
}
