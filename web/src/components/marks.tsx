"use client";
// Map marks shared by the map (as HTML markers) and the cards: one visual family with the cards'
// glass. ZoneBadge is the same component in the zone table and on the map.
import { Anchor, Ship, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { M } from "@/components/ui";
import { cn, getMetric, hasMetric } from "@/lib/core";
import { TIER } from "@/lib/zones";

/** Metric id prefix of a zone: Assam zones are `zone.<id>`, Wayanad zones `wzone.<id>`. */
export const zonePrefix = (z: number) => (hasMetric(`zone.${z}.rank`) ? `zone.${z}` : `wzone.${z}`);

export function ZoneBadge({ z, size = 30, selected, cut, pulse = true, expand = true, className }: {
  z: number; size?: number; selected?: boolean; cut?: boolean; pulse?: boolean; expand?: boolean; className?: string;
}) {
  const pre = zonePrefix(z);
  const tier = String(getMetric(`${pre}.tier`).value);
  return (
    <span
      className={cn("zb", selected && "zb-selected", cut && "zb-cut", pulse && tier === "Critical" && "zb-pulse", className)}
      style={{ ["--tier" as string]: TIER[tier] ?? TIER.Low, ["--zb" as string]: `${size}px` }}
      data-zone-badge={z}
    >
      {cut && <span className="zb-cut-ring" aria-hidden />}
      <span className="zb-dot">{getMetric(`${pre}.rank`).display}</span>
      {expand && (
        <span className="zb-pill">
          <b>{getMetric(`${pre}.rank`).display}</b> · {String(getMetric(`${pre}.name`).value)} · {tier} · <M id={`${pre}.score`} className="no-underline" />
        </span>
      )}
      {cut && (
        <span className="map-pill map-pill-danger zb-cut-pill" data-pill>
          <Ship className="size-3.5" aria-hidden /> boat / air rescue
        </span>
      )}
    </span>
  );
}

/** A label on the map: glass, 12.5 px, like the card chips. */
export function MapPill({ children, tone = "ink", className }: { children: ReactNode; tone?: "ink" | "savior" | "danger" | "blind" | "muted"; className?: string }) {
  return <span className={cn("map-pill", `map-pill-${tone}`, className)} data-pill>{children}</span>;
}

/** Safe point: a teal shield pin; `old` = the crossed-out grey pin (the refuge without the guard). */
export function SafePin({ old, label, side = "right" }: { old?: boolean; label?: ReactNode; side?: "left" | "right" }) {
  return (
    <span className={cn("pin", old && "pin-old", side === "left" && "pin-left")}>
      <svg width="24" height="30" viewBox="0 0 26 32" aria-hidden className="pin-svg">
        <path d="M13 1.5 23.5 5.2v8.6c0 7.6-5 12.9-10.5 16.7C7.5 26.7 2.5 21.4 2.5 13.8V5.2Z" className="pin-shape" />
        {old ? <path d="M8.5 9.5 17.5 18.5M17.5 9.5 8.5 18.5" className="pin-x" /> : <path d="m8.6 13.6 3.1 3.1 5.8-6.2" className="pin-check" />}
      </svg>
      {label && <MapPill tone={old ? "muted" : "savior"} className="pin-label">{label}</MapPill>}
    </span>
  );
}

/** Where a hazard-blind vehicle stops (red warning glyph + pill). */
export function StopMark({ label }: { label: ReactNode }) {
  return (
    <span className="stop-mark">
      <span className="stop-glyph"><TriangleAlert className="size-[15px]" aria-hidden /></span>
      <MapPill tone="danger" className="stop-label">{label}</MapPill>
    </span>
  );
}

/** One of the 28 landslide events: glass ring + fill; violet when a debris-blind route crossed debris. */
export function EventDot({ blind, routes, label }: { blind: boolean; routes: number; label?: ReactNode }) {
  const d = 13 + Math.min(8, routes) * 1.5;
  return (
    <span className={cn("ev", blind && "ev-blind")} style={{ ["--d" as string]: `${d}px` }}>
      <span className="ev-dot" />
      {label && <MapPill tone="blind" className="ev-label">{label}</MapPill>}
    </span>
  );
}

/** Small glass vehicle puck (DOM only; moved with Marker.setLngLat every frame). */
export function puckElement(color: string, dashed: boolean): HTMLDivElement {
  const el = document.createElement("div");
  el.className = dashed ? "puck puck-blind" : "puck";
  el.style.setProperty("--c", color);
  el.innerHTML = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18H9"/><path d="M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.624l-3.48-4.35A1 1 0 0 0 17.52 8H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/></svg>`;
  return el;
}

/** Map key inside the card for the routing beats. */
export function RouteKey({ naive = true, cut = false, blindLabel = "shortest path", water = true, closed = true }: {
  naive?: boolean; cut?: boolean; blindLabel?: string; water?: boolean; closed?: boolean;
}) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[12.5px] text-ink-2" data-legend>
      <span className="inline-flex items-center gap-1.5">
        {(["Critical", "High", "Moderate", "Low"] as const).map((t) => <span key={t} className="size-3 rounded-full border-2 bg-[#0d1219]" style={{ borderColor: TIER[t] }} title={t} />)}
        zone tier
      </span>
      {naive && <KeyLine dashed color="var(--color-blind)" label={blindLabel} />}
      <KeyLine color="var(--color-savior)" label="S.A.V.I.O.R route" casing />
      <span className="inline-flex items-center gap-1.5"><Anchor className="size-3.5 text-savior" aria-hidden />safe point</span>
      {water && (
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-7 rounded-full" style={{ background: "linear-gradient(90deg,#1d4e89,#2a7fb8,#3fb1d6,#8fdcea)" }} aria-hidden />
          water on the road
        </span>
      )}
      {closed && <KeyLine dashed color="var(--color-danger)" label="road closed" />}
      {cut && <span className="inline-flex items-center gap-1.5"><Ship className="size-3.5 text-danger" aria-hidden />cut off</span>}
    </div>
  );
}

function KeyLine({ color, dashed, label, casing }: { color: string; dashed?: boolean; label: string; casing?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <svg width="24" height="8" aria-hidden>
        {casing && <line x1="2" y1="4" x2="22" y2="4" stroke="#05070b" strokeWidth="6" strokeLinecap="round" />}
        <line x1="2" y1="4" x2="22" y2="4" stroke={color} strokeWidth="3" strokeLinecap="round" strokeDasharray={dashed ? "4 4" : undefined} />
      </svg>
      {label}
    </span>
  );
}
