// Colours and zone helpers shared by the map and the DOM visuals (no MapLibre import here, so
// the cards and charts can render before the map chunk loads).
import { getMetric, hasMetric } from "@/lib/core";

export const C = {
  flood: "#3d93ea", slide: "#e07b30", savior: "#19b8a6", blind: "#d46ae8", danger: "#ff5468", amber: "#f2b544",
  ink: "#f1f2f4", ink3: "#6f7b91", bg: "#05070a",
};
export const TIER: Record<string, string> = { Critical: "#ff5468", High: "#f29a4a", Moderate: "#e9c46a", Low: "#8b97ab" };

/** Assam zone ids in severity order (rank 1 first), from the per-zone metrics. */
export function zoneIds(): number[] {
  const ids: number[] = [];
  for (let z = 0; z < 256; z++) if (hasMetric(`zone.${z}.rank`)) ids.push(z);
  return ids.sort((a, b) => Number(getMetric(`zone.${a}.rank`).value) - Number(getMetric(`zone.${b}.rank`).value));
}

/** The highest-ranked Critical zone that S.A.V.I.O.R routes: the routing beats' example. */
export function heroZone(): number {
  const z = zoneIds().find((id) => getMetric(`zone.${id}.tier`).value === "Critical" && getMetric(`zone.${id}.status`).value === "routed");
  if (z == null) throw new Error("no routed Critical zone in metrics.json");
  return z;
}

/** The zone S.A.V.I.O.R flags as cut off (no route under the block depth). */
export function cutZone(): number | null {
  return zoneIds().find((id) => getMetric(`zone.${id}.status`).value === "cut off") ?? null;
}
