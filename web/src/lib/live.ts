// The live API (story/live_server.py -> Clustering app.py /api/flood) and the recorded replay use one
// typed path: parse the payload with zod, then map it to the layers and marks the recorded beats use.
import { z } from "zod";

const Feature = z.object({
  type: z.literal("Feature"),
  geometry: z.object({ type: z.string(), coordinates: z.any() }),
  properties: z.record(z.string(), z.any()).nullable(),
});
const FC = z.object({ type: z.literal("FeatureCollection"), features: z.array(Feature) });

export const LivePayload = z.object({
  city: z.object({
    key: z.string(),
    hazard: z.enum(["flood", "landslide"]),
    bbox: z.tuple([z.number(), z.number(), z.number(), z.number()]),
    safe_points: z.array(z.object({ lat: z.number(), lon: z.number(), name: z.string() })),
  }),
  zones: FC,
  routes: FC,
  landslides: FC,
  summary: z.array(z.object({ zone: z.number(), route: z.object({ reachable: z.boolean().nullable() }).partial().nullable().optional() }).passthrough()),
  stats: z.record(z.string(), z.any()),
});
export type LivePayload = z.infer<typeof LivePayload>;

export interface LiveScene {
  kind: "assam" | "wayanad";
  key: string;
  bbox: [number, number, number, number];
  zones: GeoJSON.FeatureCollection;
  /** S.A.V.I.O.R (hazard-aware) routes, kind = "savior" */
  routes: GeoJSON.FeatureCollection;
  /** the safe points the routes end at */
  safe: GeoJSON.FeatureCollection<GeoJSON.Point>;
  /** landslide polygons (strict + relaxed); null for floods */
  slides: GeoJSON.FeatureCollection | null;
  /** zones flagged cut off */
  cut: number[];
  /** what the map draws from the recorded scene data because the API does not return it */
  fromRecording: string[];
}

export const LIVE_SCENES: Record<string, LiveScene["kind"]> = { sar_assam_model: "assam", ls_wayanad_in_2024: "wayanad" };

/** Map an /api/flood payload to the story's layers. Throws (zod) if the payload is not the API's shape. */
export function liveToScene(raw: unknown): LiveScene {
  const p = LivePayload.parse(raw);
  const kind = LIVE_SCENES[p.city.key] ?? (p.city.hazard === "landslide" ? "wayanad" : "assam");
  const used = new Set(p.routes.features.map((f) => String(f.properties?.safe_name ?? "")));
  const safe: GeoJSON.FeatureCollection<GeoJSON.Point> = {
    type: "FeatureCollection",
    features: p.city.safe_points
      .filter((s) => used.has(s.name))
      .map((s) => ({
        type: "Feature",
        properties: { name: s.name, label: s.name.replace(/\s*\(.*\)$/, ""), used: true, role: "with_guard" },
        geometry: { type: "Point", coordinates: [s.lon, s.lat] },
      })),
  };
  return {
    kind,
    key: p.city.key,
    bbox: p.city.bbox,
    zones: p.zones as GeoJSON.FeatureCollection,
    routes: { type: "FeatureCollection", features: p.routes.features.map((f) => ({ ...f, properties: { ...f.properties, kind: "savior" } })) } as GeoJSON.FeatureCollection,
    safe,
    slides: kind === "wayanad" ? (p.landslides as GeoJSON.FeatureCollection) : null,
    cut: p.summary.filter((s) => s.route && s.route.reachable === false).map((s) => s.zone),
    // The API returns zones, routes, slides and the safe points it routed to. It does not return the
    // blocked road edges (only their count, stats.n_blocked_edges), the debris runout path, or the
    // refuge the runout guard rejected: for Wayanad the map draws those from the recorded scene
    // data (story/data/wayanad/blocked_roads, runout_cells, safe_points role=without_guard).
    fromRecording: kind === "wayanad" ? ["blocked road edges", "debris runout path", "safe point without the guard"] : [],
  };
}
