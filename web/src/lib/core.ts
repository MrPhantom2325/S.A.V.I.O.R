// Core helpers: metrics (validated at build/prerender), asset paths, cached JSON loading, and a
// tiny global store for the active beat, selections and animation progress.
import { useEffect, useState, useSyncExternalStore } from "react";
import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import rawMetrics from "../../public/data/metrics.json";
import { MetricsFileSchema } from "../../scripts/metrics-schema.mjs";

export const cn = (...a: ClassValue[]) => twMerge(clsx(a));

// ------------------------------------------------------------------ metrics
/** Parsed once; a schema violation throws while the page is prerendered, so `next build` fails. */
export const METRICS_FILE = MetricsFileSchema.parse(rawMetrics);
export type Metric = (typeof METRICS_FILE)["metrics"][string];

export function getMetric(id: string): Metric {
  const m = METRICS_FILE.metrics[id];
  if (!m) throw new Error(`metric "${id}" is not in public/data/metrics.json`);
  return m;
}

export function hasMetric(id: string): boolean {
  return id in METRICS_FILE.metrics;
}

/** Unit suffix as it is printed after a number. */
export function unitSuffix(unit: string | null): string {
  if (!unit || unit === "people") return "";
  if (unit === "%") return "%";
  return ` ${unit}`;
}

/** The number as shown on the page: metrics.json `display` (+ unit). */
export function metricText(id: string, withUnit = true): string {
  const m = getMetric(id);
  return m.display + (withUnit ? unitSuffix(m.unit) : "");
}

export function metricNumber(id: string): number {
  const v = getMetric(id).value;
  if (typeof v !== "number") throw new Error(`metric "${id}" is not numeric`);
  return v;
}

export function metricString(id: string): string {
  const v = getMetric(id).value;
  return Array.isArray(v) ? v.join(", ") : String(v);
}

// ------------------------------------------------------------------ assets
export const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
export const asset = (p: string) => `${BASE_PATH}/${p.replace(/^\/+/, "")}`;
/** Absolute URL, built by concatenation so {z}/{x}/{y}, {fontstack} and {range} templates survive. */
export const absAsset = (p: string) => (typeof window === "undefined" ? asset(p) : `${window.location.origin}${asset(p)}`);

const jsonCache = new Map<string, Promise<unknown>>();
export function loadJSON<T>(p: string): Promise<T> {
  let hit = jsonCache.get(p);
  if (!hit) {
    hit = fetch(asset(p)).then((r) => {
      if (!r.ok) throw new Error(`${p}: HTTP ${r.status}`);
      return r.json();
    });
    jsonCache.set(p, hit);
  }
  return hit as Promise<T>;
}

export function useJSON<T>(p: string | null): T | null {
  const [data, setData] = useState<T | null>(null);
  useEffect(() => {
    if (!p) return;
    let live = true;
    loadJSON<T>(p).then((d) => live && setData(d));
    return () => {
      live = false;
    };
  }, [p]);
  return data;
}

// ------------------------------------------------------------------ data types
export type LonLat = [number, number];
export interface Bounds {
  bounds: [[number, number], [number, number]]; // [[S, W], [N, E]]
  size_px: [number, number];                    // image width, height
}
export interface RouteRun {
  coords: LonLat[];
  t_s: number[];
  stop: null | { d_m: number; t_s: number; lonlat: LonLat; depth_cm?: number; debris_m?: number };
}
export interface Vehicles {
  speed_kmh: number;
  assam: Record<string, Partial<Record<"savior" | "naive", RouteRun>>>;
  wayanad: Record<string, Partial<Record<"savior" | "naive", RouteRun>>>;
}
export interface DepthProfiles {
  danger_cm: number;
  block_cm: number;
  zones: Record<string, Partial<Record<"savior" | "naive", { d_m: number[]; depth_cm: number[] }>>>;
}
export interface DebrisProfiles {
  buffer_m: number;
  zones: Record<string, Partial<Record<"savior" | "naive", { d_m: number[]; debris_m: number[] }>>>;
}
export interface WhatIf {
  published_cm: number;
  runs: Record<string, { block_cm: number; published: boolean; routes: GeoJSON.FeatureCollection;
    danger: GeoJSON.FeatureCollection; cut_zones: number[] }>;
}

// ------------------------------------------------------------------ store
export interface StoryState {
  beat: number;
  zone: number | null;        // zone picked in the all-zones table
  block: number;              // what-if block depth (cm)
  liveScene: string;
  /** chapter title card: shown until the chapter flight lands */
  chapterTitle: boolean;
  /** the intro (src/intro): loader -> start page -> Enter transition -> the story */
  gate: Gate;
  /** performance.now() when the gate last changed (the Enter transition has a 2 s input guard) */
  gateAt: number;
}
export type Gate = "loading" | "start" | "entering" | "app";
type Listener = () => void;

function createStore<S extends object>(init: S) {
  let state = init;
  const ls = new Set<Listener>();
  return {
    get: () => state,
    set: (patch: Partial<S>) => {
      state = { ...state, ...patch };
      ls.forEach((l) => l());
    },
    subscribe: (l: Listener) => {
      ls.add(l);
      return () => {
        ls.delete(l);
      };
    },
  };
}

export const story = createStore<StoryState>({ beat: 0, zone: null, block: 250, liveScene: "sar_assam_model", chapterTitle: true, gate: "loading", gateAt: 0 });

/** Wheel and keys reach the story: the intro is over, or the Enter transition has run for 2 s. */
export function storyInputOpen(): boolean {
  const { gate, gateAt } = story.get();
  return gate === "app" || (gate === "entering" && performance.now() - gateAt > 2000);
}
export function useStory<T>(sel: (s: StoryState) => T): T {
  return useSyncExternalStore(story.subscribe, () => sel(story.get()), () => sel(story.get()));
}

/** Vehicle progress (metres along the route), written every animation frame. Read it with a
 *  subscription that touches the DOM directly, never through React state. */
export const progress = createStore<{ v: Record<string, number> }>({ v: {} });

/** Chart hover: the route (progress key) and distance (m) to mark on the map; null = none. */
export const cursor = createStore<{ key: string | null; d: number }>({ key: null, d: 0 });

// ------------------------------------------------------------------ motion
/** ?static freezes every animation at its end state (screenshots); reduced motion does the same. */
export function animationsOff(): boolean {
  if (typeof window === "undefined") return true;
  return (
    new URLSearchParams(window.location.search).has("static") ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}
