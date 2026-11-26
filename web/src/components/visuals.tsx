"use client";
// DOM visuals that sit over (or under) the map: pipeline, swipes, figure stepper, unit-bug grid,
// date ticker, profile charts, zone list/table, what-if control, live demo and closing panels.
// Every number rendered here comes from metrics.json (via <M>, <Stat> or getMetric).
import { AxisBottom, AxisLeft } from "@visx/axis";
import { scaleLinear } from "@visx/scale";
import { LinePath } from "@visx/shape";
import { animate, AnimatePresence, motion, useInView } from "framer-motion";
import { ChevronLeft, ChevronRight, Info, Layers, MapPin, Mountain, Radio, Route, Satellite, Waves } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import {
  animationsOff, asset, cn, cursor, getMetric, metricNumber, metricText, progress, story, useJSON, useStory,
  type DebrisProfiles, type DepthProfiles,
} from "@/lib/core";
import { C, heroZone, zoneIds } from "@/lib/zones";
import { Exploratory, M, Slider, SourceCard, Stat, Swatch, Tip } from "@/components/ui";
import { ZoneBadge } from "@/components/marks";
import { sound } from "@/lib/sound";

// ------------------------------------------------------------------ helpers
function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(560);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(260, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

/** Below 1500 px wide the chart panel is compact. */
export function useCompact() {
  const [c, setC] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(max-width: 1499px)");
    const on = () => setC(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return c;
}

/** A full visual over the map area (right of the cards on desktop). */
export function Stage({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: animationsOff() ? 0 : 0.45, ease: [0.16, 1, 0.3, 1] }}
      className={cn("pointer-events-auto flex h-full w-full items-center justify-center", className)}
    >
      {children}
    </motion.div>
  );
}

/** Chart panel at the bottom of the map area. */
export function Panel({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("glass pointer-events-auto rounded-2xl px-4 pt-3 pb-3", className)}>{children}</div>;
}

// ------------------------------------------------------------------ 2. pipeline
const PIPE = {
  nodes: [
    { id: "s1", x: 20, y: 30, w: 175, title: "Sentinel-1 radar", sub: "sees through cloud", color: C.flood, icon: Satellite },
    { id: "fm", x: 235, y: 30, w: 175, title: "Flood model", sub: "U-Net water mask", color: C.flood, icon: Waves },
    { id: "dp", x: 450, y: 30, w: 175, title: "Depth from terrain", sub: "DEM, per flooded cell", color: C.flood, icon: Layers },
    { id: "ls", x: 20, y: 190, w: 175, title: "Landsat 8/9", sub: "before and after", color: C.slide, icon: Satellite },
    { id: "lm", x: 235, y: 190, w: 175, title: "Landslide model", sub: "Siamese U-Net", color: C.slide, icon: Mountain },
    { id: "sl", x: 450, y: 190, w: 175, title: "Slides", sub: "strict and relaxed", color: C.slide, icon: Layers },
    { id: "zn", x: 670, y: 110, w: 175, title: "Priority zones", sub: "DBSCAN, severity tiers", color: "#c9d2e0", icon: MapPin },
    { id: "rt", x: 885, y: 110, w: 195, title: "Shared routing layer", sub: "one multi-source Dijkstra", color: C.savior, icon: Route },
  ],
  edges: [["s1", "fm"], ["fm", "dp"], ["ls", "lm"], ["lm", "sl"], ["dp", "zn"], ["sl", "zn"], ["zn", "rt"]],
};
const ORDER = ["s1", "ls", "fm", "lm", "dp", "sl", "zn", "rt"];

export function Pipeline() {
  const off = animationsOff();
  const node = (id: string) => PIPE.nodes.find((n) => n.id === id)!;
  return (
    <Stage>
      <div className="glass w-[min(92%,1120px)] rounded-3xl p-6">
        <svg viewBox="0 0 1100 285" className="w-full" role="img" aria-label="S.A.V.I.O.R pipeline: two hazard models feed one zoning and routing layer">
          {PIPE.edges.map(([a, b], i) => {
            const A = node(a), B = node(b);
            const x1 = A.x + A.w, y1 = A.y + 32, x2 = B.x, y2 = B.y + 32;
            const mx = (x1 + x2) / 2;
            return (
              <motion.path
                key={i}
                d={`M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`}
                fill="none"
                stroke={B.id === "rt" ? C.savior : "#5b6577"}
                strokeWidth={B.id === "rt" ? 2.6 : 1.6}
                initial={{ pathLength: off ? 1 : 0, opacity: off ? 1 : 0 }}
                animate={{ pathLength: 1, opacity: 1 }}
                transition={{ delay: off ? 0 : 0.25 + ORDER.indexOf(b) * 0.32, duration: off ? 0 : 0.5 }}
              />
            );
          })}
          {PIPE.nodes.map((n) => {
            const Icon = n.icon;
            return (
              <motion.g key={n.id} initial={{ opacity: off ? 1 : 0.12 }} animate={{ opacity: 1 }} transition={{ delay: off ? 0 : 0.2 + ORDER.indexOf(n.id) * 0.32, duration: 0.4 }}>
                <rect x={n.x} y={n.y} width={n.w} height={64} rx={14} fill="#0f151f" stroke={n.color} strokeOpacity={n.id === "rt" ? 1 : 0.55} strokeWidth={n.id === "rt" ? 2.2 : 1.2} />
                <foreignObject x={n.x + 12} y={n.y + 10} width={n.w - 20} height={48}>
                  <div className="flex items-start gap-2 text-left">
                    <Icon className="mt-0.5 size-4 shrink-0" style={{ color: n.color }} aria-hidden />
                    <div className="leading-tight">
                      <div className="text-[13.5px] font-semibold text-ink">{n.title}</div>
                      <div className="text-[11.5px] text-ink-3">{n.sub}</div>
                    </div>
                  </div>
                </foreignObject>
              </motion.g>
            );
          })}
        </svg>
        <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 px-1">
          <Swatch color={C.flood} label="flood" />
          <Swatch color={C.slide} label="landslide" />
          <Swatch color={C.savior} label="one routing layer, shared by both hazards" />
        </div>
      </div>
    </Stage>
  );
}

// ------------------------------------------------------------------ swipe
export function ImageCompare({ before, after, beforeId, afterId, note }: { before: string; after: string; beforeId: string; afterId: string; note: ReactNode }) {
  const [pos, setPos] = useState(50);
  const box = useRef<HTMLDivElement>(null);
  const dragging = useRef(false);
  useEffect(() => {
    if (animationsOff()) return;
    const t = window.setTimeout(() => sound.play("radar"), 450);
    const a = animate(92, 50, { duration: 1.8, ease: [0.65, 0, 0.35, 1], delay: 0.5, onUpdate: setPos });
    return () => {
      window.clearTimeout(t);
      a.stop();
    };
  }, []);
  useEffect(() => {
    if (animationsOff()) return;
  }, []);
  const move = (clientX: number) => {
    const r = box.current?.getBoundingClientRect();
    if (r) setPos(Math.max(0, Math.min(100, ((clientX - r.left) / r.width) * 100)));
  };
  return (
    <Stage className="p-6">
      <div className="flex max-h-full w-full max-w-[1100px] flex-col items-center gap-3">
        <div
          ref={box}
          className="relative cursor-ew-resize touch-pan-y overflow-hidden rounded-2xl border border-white/10 shadow-2xl select-none"
          onPointerDown={(e) => {
            dragging.current = true;
            e.currentTarget.setPointerCapture?.(e.pointerId);
            move(e.clientX);
          }}
          onPointerMove={(e) => {
            if (dragging.current) move(e.clientX);
          }}
          onPointerUp={() => {
            dragging.current = false;
          }}
          // touch-pan-y: a vertical swipe over the images still scrolls the card or steps the story
          // (touch-none blocked it, and a phone could not get past this beat); a sideways drag compares
          onPointerCancel={() => {
            dragging.current = false;
          }}
          role="slider"
          aria-label="Drag to compare before and after"
          aria-valuenow={Math.round(pos)}
          aria-valuemin={0}
          aria-valuemax={100}
          tabIndex={0}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={asset(after)} alt="after" className="block h-[min(68vh,760px)] w-auto max-w-full object-contain" draggable={false} />
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={asset(before)} alt="before" className="absolute inset-0 h-full w-full" style={{ clipPath: `inset(0 ${100 - pos}% 0 0)` }} draggable={false} />
          <div className="absolute inset-y-0 w-0.5 bg-white/90 shadow-[0_0_12px_rgba(0,0,0,0.8)]" style={{ left: `${pos}%` }}>
            <div className="absolute top-1/2 left-1/2 flex size-9 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-white/70 bg-bg/80 text-ink">
              <ChevronLeft className="size-3.5" />
              <ChevronRight className="size-3.5" />
            </div>
          </div>
          <span className="glass absolute top-3 left-3 rounded-full px-3 py-1 text-[12.5px]">before · <M id={beforeId} /></span>
          <span className="glass absolute top-3 right-3 rounded-full px-3 py-1 text-[12.5px]">after · <M id={afterId} /></span>
        </div>
        <p className="text-center text-[12px] text-ink-3">{note}</p>
      </div>
    </Stage>
  );
}

// ------------------------------------------------------------------ 5. figure stepper
const PANELS: { title: string; caption: string }[] = [
  { title: "VV radar", caption: "Sentinel-1 VV backscatter: open water is dark" },
  { title: "VH radar", caption: "Sentinel-1 VH backscatter, the second polarisation" },
  { title: "Water probability", caption: "Model output per pixel, before the threshold" },
  { title: "Response map", caption: "Red = active flood, blue = permanent water from the May baseline" },
];
export function PanelStepper() {
  const [step, setStep] = useState(4); // 1..4 = one panel (default: response map); 0 = all four
  const img = (i: number, cls: string) => (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={asset(`data/assam/assam2024_panel_${i}.jpg`)} alt={`${PANELS[i].title}: ${PANELS[i].caption}`} className={cls} draggable={false} />
  );
  const btn = (on: boolean) => cn("rounded-full border px-3.5 py-1 text-[13.5px]", on ? "border-flood/60 bg-flood/15 text-ink" : "border-white/10 text-ink-2 hover:bg-white/5");
  return (
    <Stage className="p-6">
      <div className="flex w-full max-w-[1150px] flex-col items-center gap-3">
        <div className="glass rounded-2xl p-3">
          {step === 0 ? (
            <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
              {PANELS.map((pnl, i) => (
                <button key={pnl.title} type="button" onClick={() => setStep(i + 1)} className="group flex flex-col gap-1.5 text-left">
                  {img(i, "h-[min(30vh,260px)] w-auto rounded-lg border border-white/10 group-hover:border-flood/60")}
                  <span className="text-[13.5px] font-medium text-ink">{pnl.title}</span>
                </button>
              ))}
            </div>
          ) : (
            <figure className="flex flex-col gap-2">
              {img(step - 1, "h-[min(60vh,600px)] w-auto rounded-lg border border-white/10")}
              <figcaption className="text-[14px] text-ink-2"><b className="font-semibold text-ink">{PANELS[step - 1].title}.</b> {PANELS[step - 1].caption}</figcaption>
            </figure>
          )}
        </div>
        <div className="flex flex-wrap items-center justify-center gap-2">
          {PANELS.map((pnl, i) => (
            <button key={pnl.title} type="button" onClick={() => setStep(i + 1)} aria-pressed={step === i + 1} className={btn(step === i + 1)}>{pnl.title}</button>
          ))}
          <button type="button" onClick={() => setStep(0)} aria-pressed={step === 0} className={btn(step === 0)}>All four</button>
        </div>
        <p className="text-center text-[13px] text-ink-3">Full Sentinel-1 scene of <M id="a24.post_date" />, cropped from the flood paper&rsquo;s figure.</p>
      </div>
    </Stage>
  );
}

// ------------------------------------------------------------------ 6. unit-bug grid
export function UnitBugGrid() {
  const cell = (src: string, alt: string) => (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={asset(src)} alt={alt} className="aspect-square w-full rounded-lg border border-white/10 object-cover" />
  );
  return (
    <Stage className="p-6">
      <div className="glass grid w-[min(92%,860px)] grid-cols-[auto_1fr_1fr_1fr] items-center gap-x-4 gap-y-3 rounded-3xl p-6">
        <div />
        <div className="text-center text-[12.5px] text-ink-3">VV band, as the model sees it</div>
        <div className="text-center text-[12.5px] text-ink-3">Prediction (blue = water)</div>
        <div className="text-center text-[12.5px] text-ink-3">Hand label (reference)</div>
        <div className="text-[13px] font-semibold text-danger">With the bug</div>
        {cell("data/unitbug/input_old.png", "VV band after the double log transform")}
        <div className="relative">
          {cell("data/unitbug/pred_old.png", "Prediction with the bug")}
          <span className="glass absolute bottom-2 left-2 rounded-full px-2.5 py-0.5 text-[12px]">IoU <M id="unitbug.chip_iou_old" /></span>
        </div>
        <div className="row-span-2 flex items-center self-stretch">{cell("data/unitbug/label.png", "Hand label")}</div>
        <div className="text-[13px] font-semibold text-savior">Fixed</div>
        {cell("data/unitbug/input_fixed.png", "VV band with the fixed normalisation")}
        <div className="relative">
          {cell("data/unitbug/pred_fixed.png", "Prediction with the fix")}
          <span className="glass absolute bottom-2 left-2 rounded-full px-2.5 py-0.5 text-[12px]">IoU <M id="unitbug.chip_iou_fixed" /></span>
        </div>
        <p className="col-span-4 text-center text-[12px] text-ink-3">
          Sen1Floods11 chip <M id="unitbug.chip" className="no-underline" />, same weights, same threshold.
        </p>
      </div>
    </Stage>
  );
}

// ------------------------------------------------------------------ 7. date ticker
export function DateTicker() {
  const [flip, setFlip] = useState(() => animationsOff());
  useEffect(() => {
    if (animationsOff()) return;
    const t = setTimeout(() => setFlip(true), 900);
    return () => clearTimeout(t);
  }, []);
  return (
    <div className="glass pointer-events-auto inline-flex items-center gap-3 rounded-full px-5 py-2.5 text-[15px]">
      <span className={cn("tnum transition-colors duration-500", flip ? "text-ink-3 line-through decoration-white/30" : "text-ink")}>
        <M id="a24.post_date" />
      </span>
      <span className="text-ink-3">→</span>
      <span className="relative inline-block min-w-[9.5em]">
        <AnimatePresence>
          {flip && (
            <motion.span initial={{ y: animationsOff() ? 0 : 14, opacity: animationsOff() ? 1 : 0 }} animate={{ y: 0, opacity: 1 }} transition={{ duration: 0.5 }} className="font-semibold text-ink">
              <M id="mos.event_date" />
            </motion.span>
          )}
        </AnimatePresence>
      </span>
    </div>
  );
}

// ------------------------------------------------------------------ profile charts
interface Series { key: string; d: number[]; y: number[]; color: string; dashed: boolean; label: string; progressKey: string; stopAt?: number | null }

function ProfileChart({ series, yMax, yLabel, xLabel, refs, height: h0 = 170, animated, header, yCap }: {
  series: Series[]; yMax: number; yLabel: string; xLabel: string; height?: number; animated: boolean;
  refs: { y: number; label: string; color: string }[]; header?: ReactNode; yCap?: boolean;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const compact = useCompact();
  const height = compact ? 132 : h0;
  const m = { l: 46, r: 14, t: 16, b: 36 };
  const xMax = Math.max(...series.map((s) => s.d[s.d.length - 1] ?? 0), 1) / 1000;
  const x = scaleLinear({ domain: [0, xMax], range: [m.l, width - m.r] });
  const y = scaleLinear({ domain: [0, yMax], range: [height - m.b, m.t] });
  const uid = `pc${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const svg = useRef<SVGSVGElement | null>(null);
  const cur = useRef<SVGLineElement | null>(null);
  const hover = useRef<SVGLineElement | null>(null);
  const lead = series.find((s) => s.key === "savior") ?? series[0];
  // vehicle progress -> clip widths, stop dots and the chart cursor, written straight to the SVG
  useEffect(() => {
    const paint = () => {
      const v = progress.get().v;
      for (const s of series) {
        const p = v[s.progressKey];
        const reach = !animated ? Infinity : p == null ? 0 : p + 0.5;
        const c = svg.current?.querySelector<SVGRectElement>(`[data-clip="${s.key}"]`);
        if (c) c.setAttribute("width", String(Math.max(0, (reach === Infinity ? width : x(Math.min(reach, xMax * 1000) / 1000)) - m.l + 3)));
        const st = svg.current?.querySelector<SVGGElement>(`[data-stop-dot="${s.key}"]`);
        const stopD = s.stopAt != null ? s.d[s.d.findIndex((d) => d >= (s.stopAt as number))] : null;
        if (st) st.style.opacity = stopD != null && reach >= stopD ? "1" : "0";
      }
      const pl = lead ? v[lead.progressKey] : undefined;
      if (cur.current) {
        const on = animated && pl != null && pl > 0 && !animationsOff();
        cur.current.style.opacity = on ? "0.55" : "0";
        if (on) cur.current.setAttribute("transform", `translate(${x(Math.min(pl, xMax * 1000) / 1000)},0)`);
      }
    };
    paint();
    return progress.subscribe(paint);
  }, [series, animated, width, x, xMax, lead, m.l]);
  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const km = Math.max(0, Math.min(xMax, x.invert(e.clientX - r.left)));
    hover.current?.setAttribute("transform", `translate(${x(km)},0)`);
    if (hover.current) hover.current.style.opacity = "0.8";
    if (lead) cursor.set({ key: lead.progressKey, d: km * 1000 });
  };
  const onLeave = () => {
    if (hover.current) hover.current.style.opacity = "0";
    cursor.set({ key: null, d: 0 });
  };
  return (
    <div ref={ref} className="w-full" data-chart>
      {header}
      <svg ref={svg} width={width} height={height} role="img" aria-label={`${yLabel} against ${xLabel}`} onPointerMove={onMove} onPointerLeave={onLeave} className="touch-pan-y">
        <defs>
          {series.map((s) => (
            <clipPath key={s.key} id={`${uid}-${s.key}`}>
              <rect data-clip={s.key} x={m.l - 3} y={0} width={animated ? 0 : width} height={height} />
            </clipPath>
          ))}
        </defs>
        {refs.map((r) => {
          // two reference lines close together: the lower one's label goes under its line
          const below = refs.some((o) => o.y > r.y && Math.abs(y(o.y) - y(r.y)) < 18);
          return (
            <g key={r.label}>
              <line x1={m.l} x2={width - m.r} y1={y(r.y)} y2={y(r.y)} stroke={r.color} strokeDasharray="5 4" strokeWidth={1.3} opacity={0.85} />
              <text x={width - m.r - 4} y={below ? y(r.y) + 14 : y(r.y) - 5} textAnchor="end" fontSize={12.5} fill={r.color}>{r.label}</text>
            </g>
          );
        })}
        {series.map((s) => {
          const pts = s.d.map((d, i) => ({ d, v: Math.min(s.y[i], yMax) }));
          const stopIdx = s.stopAt != null ? s.d.findIndex((d) => d >= (s.stopAt as number)) : -1;
          const rest = stopIdx >= 0 ? pts.filter((q) => q.d >= s.d[stopIdx]) : [];
          return (
            <g key={s.key}>
              {/* past the stop point the rest of the hazard-blind profile is faint, so its peak stays visible */}
              {rest.length > 1 && <LinePath data={rest} x={(q) => x(q.d / 1000)} y={(q) => y(q.v)} stroke={s.color} strokeOpacity={0.4} strokeWidth={2} strokeDasharray="3 4" />}
              <g clipPath={`url(#${uid}-${s.key})`}>
                <LinePath data={stopIdx >= 0 ? pts.filter((q) => q.d <= s.d[stopIdx]) : pts} x={(q) => x(q.d / 1000)} y={(q) => y(q.v)} stroke={s.color} strokeWidth={2.4} strokeDasharray={s.dashed ? "6 4" : undefined} />
              </g>
              {stopIdx >= 0 && (
                <g data-stop-dot={s.key} style={{ opacity: animated ? 0 : 1 }}>
                  <circle cx={x(s.d[stopIdx] / 1000)} cy={y(Math.min(s.y[stopIdx], yMax))} r={5.5} fill={C.danger} stroke="#05070b" strokeWidth={1.5} />
                </g>
              )}
            </g>
          );
        })}
        <line ref={cur} x1={0} x2={0} y1={m.t} y2={height - m.b} stroke="#e9eef6" strokeWidth={1} strokeDasharray="2 3" style={{ opacity: 0 }} />
        <line ref={hover} x1={0} x2={0} y1={m.t} y2={height - m.b} stroke="#ffffff" strokeWidth={1.2} style={{ opacity: 0 }} />
        <AxisLeft scale={y} left={m.l} numTicks={4} stroke="#2a3242" tickStroke="#2a3242"
          tickFormat={(v) => (yCap && Number(v) >= yMax ? `≥${String(v)}` : String(v))}
          tickLabelProps={{ fill: "#9aa6ba", fontSize: 12, textAnchor: "end", dx: -4, dy: 3 }} />
        <AxisBottom scale={x} top={height - m.b} numTicks={5} stroke="#2a3242" tickStroke="#2a3242"
          tickLabelProps={{ fill: "#9aa6ba", fontSize: 12, textAnchor: "middle" }} />
        <text x={width - m.r} y={height - 3} fontSize={12.5} fill="#9aa6ba" textAnchor="end">{xLabel}</text>
        <text x={m.l + 6} y={m.t + 2} fontSize={12.5} fill="#9aa6ba">{yLabel}</text>
      </svg>
      <div className="mt-0.5 flex flex-wrap items-center gap-x-5 gap-y-1 pl-1">
        {series.map((s) => <Swatch key={s.key} color={s.color} dashed={s.dashed} label={s.label} />)}
        <span className="ml-auto text-[11.5px] text-ink-3">hover to find it on the map</span>
      </div>
    </div>
  );
}

/** Depth along the shortest path and the S.A.V.I.O.R route of one Assam zone. */
export function DepthChart({ zone, kinds, animated = true, header = false }: { zone?: number; kinds: ("naive" | "savior")[]; animated?: boolean; header?: boolean }) {
  const prof = useJSON<DepthProfiles>("data/assam/profiles.json");
  const tableZone = useStory((s) => s.zone);
  const z = zone ?? tableZone ?? heroZone();
  if (!prof) return <div className="h-[200px]" />;
  const zp = prof.zones[String(z)] ?? {};
  const series: Series[] = [];
  if (kinds.includes("naive") && zp.naive) {
    const stop = zp.naive.depth_cm.findIndex((v) => v > prof.danger_cm);
    series.push({ key: "naive", d: zp.naive.d_m, y: zp.naive.depth_cm.map((v) => v / 100), color: C.blind, dashed: true, label: "Shortest path", progressKey: `assam-${z}-naive`, stopAt: stop >= 0 ? zp.naive.d_m[stop] : null });
  }
  if (kinds.includes("savior") && zp.savior) {
    series.push({ key: "savior", d: zp.savior.d_m, y: zp.savior.depth_cm.map((v) => v / 100), color: C.savior, dashed: false, label: "S.A.V.I.O.R", progressKey: `assam-${z}-savior` });
  }
  return (
    <ProfileChart
      key={z}
      series={series}
      yMax={3.5}
      yLabel="water depth (m)"
      xLabel="distance from the zone (km)"
      animated={animated}
      header={header ? (
        <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13.5px]">
          <ZoneBadge z={z} size={22} expand={false} pulse={false} />
          <span className="font-medium whitespace-nowrap text-ink"><M id={`zone.${z}.name`} className="no-underline" /></span>
          <span className="text-ink-3">· <M id={`zone.${z}.tier`} className="no-underline" /> · water depth along the routes</span>
        </div>
      ) : undefined}
      refs={[
        { y: metricNumber("route.danger_m"), label: `${metricText("route.danger_m")}: danger`, color: C.danger },
        { y: metricNumber("route.block_cm") / 100, label: `${metricText("route.block_cm")}: road closed`, color: C.amber },
      ]}
    />
  );
}

/** Distance to the nearest relaxed debris along both Wayanad routes (capped at 400 m). */
export function DebrisChart() {
  const prof = useJSON<DebrisProfiles>("data/wayanad/profiles.json");
  if (!prof) return <div className="h-[200px]" />;
  const z = Object.keys(prof.zones).find((k) => (prof.zones[k].naive?.debris_m ?? []).some((v) => v < prof.buffer_m)) ?? Object.keys(prof.zones)[0];
  const zp = prof.zones[z];
  const series: Series[] = [];
  if (zp.naive) {
    const stop = zp.naive.debris_m.findIndex((v) => v < prof.buffer_m);
    series.push({ key: "naive", d: zp.naive.d_m, y: zp.naive.debris_m, color: C.blind, dashed: true, label: "Debris-blind route", progressKey: `wayanad-${z}-naive`, stopAt: stop >= 0 ? zp.naive.d_m[stop] : null });
  }
  if (zp.savior) series.push({ key: "savior", d: zp.savior.d_m, y: zp.savior.debris_m, color: C.savior, dashed: false, label: "S.A.V.I.O.R", progressKey: `wayanad-${z}-savior` });
  return (
    <ProfileChart
      series={series}
      yMax={400}
      yCap
      yLabel="distance to mapped debris (m)"
      xLabel="distance along the route (km)"
      animated
      header={(
        <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13.5px]">
          <ZoneBadge z={Number(z)} size={22} expand={false} pulse={false} />
          <span className="font-medium whitespace-nowrap text-ink"><M id={`wzone.${z}.name`} className="no-underline" /></span>
          <span className="text-ink-3">· distance to debris along the routes</span>
        </div>
      )}
      refs={[{ y: metricNumber("ls.block_buffer_m"), label: `${metricText("ls.block_buffer_m")}: road blocked`, color: C.danger }]}
    />
  );
}

// ------------------------------------------------------------------ 9. ranked zones / 12. table
export function ZoneList() {
  return (
    <ol className="mt-3 space-y-0.5">
      {zoneIds().map((z) => (
        <li key={z}>
          <button type="button" onClick={() => story.set({ zone: z })} className="flex w-full items-center gap-3 rounded-lg px-2 py-1 text-left text-[13.5px] hover:bg-white/[0.05]">
            <ZoneBadge z={z} size={26} expand={false} pulse={false} />
            <span className="flex-1 text-ink"><M id={`zone.${z}.name`} className="no-underline" /></span>
            <span className="w-20 text-ink-2"><M id={`zone.${z}.tier`} className="no-underline" /></span>
            <span className="w-12 text-right text-ink-2"><M id={`zone.${z}.score`} /></span>
          </button>
        </li>
      ))}
    </ol>
  );
}

export function ZoneTable() {
  const sel = useStory((s) => s.zone);
  return (
    <div className="mt-3 overflow-hidden rounded-xl border border-white/10">
      <table className="w-full text-[12.5px]">
        <thead className="bg-white/[0.04] text-left text-ink-3">
          <tr>
            <th className="py-1.5 pl-2 font-medium">#</th>
            <th className="font-medium">zone</th>
            <th className="font-medium">deepest water<br />shortest / ours</th>
            <th className="font-medium">km<br />shortest / ours</th>
            <th className="pr-2 font-medium">status</th>
          </tr>
        </thead>
        <tbody>
          {zoneIds().map((z) => {
            const cut = getMetric(`zone.${z}.status`).value === "cut off";
            return (
              <tr key={z} onClick={() => story.set({ zone: sel === z ? null : z })}
                className={cn("cursor-pointer border-t border-white/5 hover:bg-white/[0.04]", sel === z && "bg-savior/10")}>
                <td className="py-1.5 pl-2"><ZoneBadge z={z} size={22} expand={false} pulse={false} /></td>
                <td><M id={`zone.${z}.name`} className="no-underline" /></td>
                <td className="tnum"><M id={`zone.${z}.sp_max_cm`} /> / {cut ? "–" : <M id={`zone.${z}.da_max_cm`} />}</td>
                <td className="tnum"><M id={`zone.${z}.sp_km`} unit={false} /> / {cut ? "–" : <M id={`zone.${z}.da_km`} unit={false} />}</td>
                <td className={cn("pr-2", cut ? "text-danger" : "text-savior")}><M id={`zone.${z}.status`} className="no-underline" /></td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

// ------------------------------------------------------------------ 15. what-if
const BLOCKS = [150, 200, 250, 300];
export function WhatIfControl() {
  const block = useStory((s) => s.block);
  const i = Math.max(0, BLOCKS.indexOf(block));
  const b = BLOCKS[i];
  return (
    <div className="mt-4 space-y-4">
      <div>
        <div className="mb-2 grid grid-cols-4 text-center text-[12px] text-ink-3">
          {BLOCKS.map((o) => (
            <button key={o} type="button" onClick={() => story.set({ block: o })} className={cn("tnum rounded px-1", o === b && "font-semibold text-ink")}>
              <M id={`whatif.b${o}.block_m`} />
              {o === 250 && <span className="block text-[10px] font-normal text-savior">published setting</span>}
            </button>
          ))}
        </div>
        <div className="px-[12.5%]">
          <Slider value={[i]} min={0} max={3} step={1} onValueChange={([v]) => story.set({ block: BLOCKS[v] })} />
        </div>
      </div>
      <div className="grid grid-cols-3 gap-2 text-center">
        {[
          ["n_gt2", `routes into > ${metricText("route.danger_m")} water`],
          ["n_cut", "zones cut off"],
          ["total_km", "total route length"],
        ].map(([k, l]) => (
          <div key={k} className="rounded-xl border border-white/10 bg-white/[0.03] px-2 py-2.5">
            <div className="text-[22px] font-semibold text-ink"><M id={`whatif.b${b}.${k}`} /></div>
            <div className="text-[11.5px] leading-tight text-ink-3">{l}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ 25. side by side
export function SideBySide() {
  const groups = [
    { name: "Flood · Assam", blind: { pct: "chart.flood_naive_pct", n: ["route.sp_zones_gt2m", "route.n_zones_compared"] }, savior: { pct: "chart.flood_savior_pct", n: ["route.da_zones_gt2m", "mos.n_zones"] }, extra: true, measure: <>routes entering water deeper than <M id="route.danger_m" /></> },
    { name: "Landslide · 28 events", blind: { pct: "chart.ls_naive_pct", n: ["ls28.blind_cross", "ls28.blind_routes"] }, savior: { pct: "chart.ls_savior_pct", n: ["ls28.aware_cross", "ls28.aware_routes"] }, extra: false, measure: <>routes within <M id="ls.block_buffer_m" /> of mapped debris</> },
  ];
  const rows: [string, ReactNode][] = [
    ["Sen1Floods11 test IoU, unit bug fixed", <><M id="model.test_iou_old" /> → <M id="model.test_iou_fixed" /></>],
    ["Assam IoU, all / unseen chips", <><M id="mos.iou_all68" /> / <M id="mos.iou_test14" /></>],
    ["Full radar scene, one GPU", <M key="i" id="a24.inference_s" />],
    ["Zoning + routing, Assam (CPU)", <M key="z" id="speed.zoning_routing_s" />],
    ["Landslide4Sense F1, clean split (ensemble)", <><M id="ls.l4s_f1" /> (<M id="ls.l4s_f1_ensemble" />)</>],
    ["Event model F1, train / held-out (vs pseudo-labels)", <><M id="ls.event_train_f1" /> / <M id="ls.event_val_f1" /></>],
    ["Events with mapped slides", <M key="e" id="ls.n_events_mapped" />],
  ];
  return (
    <Stage className="p-6">
      <div className="grid w-[min(94%,1100px)] grid-cols-1 gap-5 xl:grid-cols-[1.15fr_1fr]">
        <div className="glass rounded-3xl p-6">
          <div className="mb-4 flex flex-wrap gap-5">
            <Swatch color={C.blind} dashed label="Hazard-blind routing" />
            <Swatch color={C.savior} label="S.A.V.I.O.R" />
          </div>
          <div className="space-y-6">
            {groups.map((g) => (
              <div key={g.name}>
                <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="text-[14px] font-semibold text-ink">{g.name}</span>
                  <span className="text-[11.5px] text-ink-3">{g.measure}</span>
                </div>
                {(["blind", "savior"] as const).map((k) => {
                  const spec = g[k];
                  const pct = metricNumber(spec.pct);
                  return (
                    <div key={k} className="mb-2 flex items-center gap-3">
                      <div className="relative h-7 flex-1 overflow-hidden rounded-md bg-white/[0.04]">
                        <motion.div
                          className="absolute inset-y-0 left-0 rounded-r-[4px]"
                          style={{ background: k === "blind" ? `repeating-linear-gradient(135deg, ${C.blind} 0 6px, ${C.blind}bb 6px 9px)` : C.savior }}
                          initial={{ width: animationsOff() ? `${pct}%` : 0 }}
                          animate={{ width: `${pct}%` }}
                          transition={{ duration: animationsOff() ? 0 : 1, delay: 0.2 }}
                        />
                        {pct === 0 && <span className="absolute inset-y-0 left-0 w-[3px] rounded bg-savior" />}
                      </div>
                      <div className="w-[190px] text-[13px] text-ink-2">
                        <span className="font-semibold text-ink"><M id={spec.n[0]} /> of <M id={spec.n[1]} /></span> (<M id={spec.pct} />)
                        {k === "savior" && g.extra && <span className="block text-[11px] text-ink-3"><M id="mos.n_routed" /> routed, <M id="mos.n_cutoff" /> cut off</span>}
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </div>
        <div className="glass rounded-3xl p-6">
          <div className="kicker mb-3">Key numbers</div>
          <table className="w-full text-[13px]">
            <tbody>
              {rows.map(([l, v]) => (
                <tr key={l} className="border-t border-white/5 first:border-0">
                  <td className="py-2 pr-3 text-ink-2">{l}</td>
                  <td className="py-2 text-right font-medium whitespace-nowrap text-ink">{v}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-3 flex items-center gap-1.5 text-[11.5px] text-ink-3"><Info className="size-3.5" /> Hover any number for its source and status.</p>
        </div>
      </div>
    </Stage>
  );
}

// ------------------------------------------------------------------ 26. live
type LiveState = "checking" | "live" | "replay";
const API = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:5001").replace(/\/$/, "");
const LIVE_OPTIONS = [
  { key: "sar_assam_model", label: "Assam: Silghat-Kaliabor (flood)", rec: "assam" },
  { key: "ls_wayanad_in_2024", label: "Wayanad (landslide)", rec: "wayanad" },
] as const;

/** Live: call the running API; replay: the recorded responses of the same API (data/live/*.json).
 *  Both go through liveToScene() and draw with the recorded beats' layers and marks. */
export function LiveDemo() {
  const [state, setState] = useState<LiveState>("checking");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [missing, setMissing] = useState<string[]>([]);
  const scene = useStory((s) => s.liveScene);
  const root = useRef<HTMLDivElement>(null);
  const seen = useInView(root, { once: true, amount: 0.5 });
  const run = async (key = scene, mode: LiveState = state) => {
    setBusy(true);
    story.set({ liveScene: key });
    try {
      const opt = LIVE_OPTIONS.find((o) => o.key === key) ?? LIVE_OPTIONS[0];
      const url = mode === "live" ? `${API}/api/flood?city=${encodeURIComponent(key)}` : asset(`data/live/live_${opt.rec}.json`);
      const [res, mod, live] = await Promise.all([fetch(url), import("@/components/StoryMap"), import("@/lib/live")]);
      const sc = live.liveToScene(await res.json());
      setMissing(sc.fromRecording);
      await mod.showLive(sc);
      setDone(key);
    } catch {
      if (mode === "live") setState("replay");
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    if (!seen) return;
    const local = ["localhost", "127.0.0.1"].includes(window.location.hostname);
    const ctl = new AbortController();
    const replay = () => {
      setState("replay");
      void run("sar_assam_model", "replay"); // the replay draws the recorded Assam run straight away
    };
    if (!local || new URLSearchParams(window.location.search).has("replay")) {
      queueMicrotask(replay);
      return () => ctl.abort();
    }
    const t = setTimeout(() => ctl.abort(), 2500);
    fetch(`${API}/`, { signal: ctl.signal, mode: "cors" })
      .then((r) => (r.ok ? setState("live") : replay()))
      .catch(() => replay())
      .finally(() => clearTimeout(t));
    return () => ctl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seen]);
  if (state === "checking") {
    return (
      <div ref={root} className="mt-3 space-y-2" data-live="checking">
        <p className="text-[13.5px] text-ink-3">Looking for the S.A.V.I.O.R server on this laptop…</p>
        <div className="shimmer h-9 w-full" />
      </div>
    );
  }
  return (
    <div className="mt-3 space-y-3 text-[13.5px]" data-live={state}>
      {state === "live" ? (
        <p className="flex items-center gap-2 text-savior"><Radio className="size-4" /> Connected to the local S.A.V.I.O.R API.</p>
      ) : (
        <p className="flex items-start gap-2 text-ink-2"><Radio className="mt-0.5 size-4 shrink-0 text-amber" /> Server not reachable, so this replays the API&rsquo;s recorded responses, drawn exactly as a live run would be.</p>
      )}
      <div className="flex items-center gap-2">
        <select value={scene} onChange={(e) => void run(e.target.value)} disabled={busy} className="flex-1 rounded-lg border border-white/10 bg-black/40 px-2 py-1.5 text-ink" data-live-scene>
          {LIVE_OPTIONS.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
        </select>
        <button type="button" onClick={() => void run()} disabled={busy} className="rounded-lg bg-savior px-3 py-1.5 font-semibold text-[#05070b] disabled:opacity-50" data-live-run>
          {busy ? "Running…" : "Run"}
        </button>
      </div>
      {busy && (
        <div className="space-y-1.5" aria-hidden>
          <div className="shimmer h-3 w-4/5" />
          <div className="shimmer h-3 w-3/5" />
        </div>
      )}
      {done && !busy && (
        <p className="text-ink-2" data-live-done={done}>
          Zones, routes and safe points drawn from the {state === "live" ? "API response" : "recorded response"}.
          {missing.length > 0 && <span className="block text-[12.5px] text-ink-3">Not in the API response, drawn from the recorded scene: {missing.join(", ")}.</span>}
        </p>
      )}
      {state === "replay" && (
        <>
          <p className="text-[12.5px] text-ink-3">To run it live on this laptop, start the API from the repo root and come back to this step:</p>
          <pre className="overflow-x-auto rounded-lg border border-white/10 bg-black/40 px-3 py-2 font-mono text-[11.5px] text-ink">Clustering/.venv/bin/python story/live_server.py</pre>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ 27. limits
export function Limits() {
  const lim: ReactNode[] = [
    <>Assam flood IoU is moderate: <M id="mos.iou_all68" /> (<M id="mos.iou_test14" /> on unseen chips). The weights predate the unit fix.</>,
    <>Depth is estimated from a <M id="ls.dem_res_m" /> DEM, not measured.</>,
    <>Tiers are relative within a scene, so every scene has a Critical zone.</>,
    <>The landslide model learns from pseudo-labels and overfits: F1 <M id="ls.event_train_f1" /> in training, <M id="ls.event_val_f1" /> on held-out events.</>,
    <>Safe points are geometric (high or stable road junctions), not relief camps.</>,
    <>Assam routes use the <M id="mos.event_date" /> mosaic, not the July 2024 scene.</>,
  ];
  const next: ReactNode[] = [
    <>Retrain the flood model on correctly scaled inputs.</>,
    <>Route the July 2024 scene end to end.</>,
    <>Check safe points against official relief camps.</>,
    <>A region-held-out landslide benchmark.</>,
    <>Shorter post-event windows, and radar, for landslides.</>,
  ];
  const cols: [string, ReactNode[], string][] = [["What we can't claim yet", lim, C.amber], ["What's next", next, C.savior]];
  return (
    <Stage className="justify-start p-6 pl-2">
      <div className="grid w-[min(96%,1000px)] grid-cols-1 gap-5 md:grid-cols-2">
        {cols.map(([t, items, color]) => (
          <div key={t} className="glass rounded-3xl p-6">
            <div className="mb-3 text-[15px] font-semibold" style={{ color }}>{t}</div>
            <ul className="space-y-2.5 text-[14.5px] leading-relaxed text-ink-2">
              {items.map((it, i) => (
                <li key={i} className="flex gap-2.5"><span className="mt-2 size-1.5 shrink-0 rounded-full" style={{ background: color }} /><span>{it}</span></li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Stage>
  );
}

// ------------------------------------------------------------------ 28. India experiments
export function IndiaCards() {
  const cards: { title: string; body: ReactNode; stat: ReactNode }[] = [
    {
      title: "Sentinel-2 on a real Kodagu inventory",
      stat: <><Stat id="ind.s2_siamese_f1" className="text-savior" /> <span className="text-[14px] font-normal text-ink-3">F1 vs NDVI</span> <M id="ind.s2_ndvi_f1" className="text-[22px] text-ink-2" /></>,
      body: <>Siamese CNN (mean over seeds, ± <M id="ind.s2_siamese_std" />) against an NDVI-difference baseline, on a held-out block of the real Kodagu landslide inventory; trained on Kodagu and Wayanad.</>,
    },
    {
      title: "Uttarakhand (Rudraprayag) susceptibility",
      stat: <><Stat id="ind.utk_auc" className="text-savior" /> <span className="text-[14px] font-normal text-ink-3">AUC vs</span> <M id="ind.utk_coords_auc" className="text-[22px] text-ink-2" /></>,
      body: <>Terrain features beat a coordinates-only model in <M id="ind.utk_wins" /> of <M id="ind.utk_draws" /> random draws. Terrain AUC ranges from <M id="ind.utk_auc_min" /> to <M id="ind.utk_auc_max" /> across draws (a range, not a confidence interval).</>,
    },
    {
      title: "Sentinel-1, Western Ghats",
      stat: <span className="text-[17px] font-medium text-ink-2">in progress</span>,
      body: <>All-weather (radar) landslide detection. No numbers yet: the current runs choose their best epoch on the test events, so their scores would be optimistic.</>,
    },
  ];
  return (
    <Stage className="p-6">
      <div className="w-[min(94%,1100px)] space-y-4">
        <Exploratory>Exploratory · branch landslide-management · not in the papers</Exploratory>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {cards.map((c) => (
            <div key={c.title} className="glass flex flex-col rounded-3xl p-5">
              <div className="mb-2 text-[14.5px] font-semibold text-ink">{c.title}</div>
              <div className="mb-3 text-[30px] leading-none font-semibold">{c.stat}</div>
              <p className="text-[13px] leading-relaxed text-ink-2">{c.body}</p>
            </div>
          ))}
        </div>
      </div>
    </Stage>
  );
}

// ------------------------------------------------------------------ 29. credits
function Cred({ id }: { id: string }) {
  const m = getMetric(id);
  return (
    <Tip content={<SourceCard m={m} />}>
      <li tabIndex={0} className="flex cursor-help gap-2 text-[12.5px] leading-snug">
        <Info className="mt-0.5 size-3.5 shrink-0 text-ink-3" aria-hidden />
        <span><span className="text-ink">{m.label}</span> <span className="text-ink-3">· {String(m.value)}</span></span>
      </li>
    </Tip>
  );
}

export function Credits() {
  const authors = getMetric("team.authors").value as string[];
  const guide = String(getMetric("team.guide").value);
  return (
    <Stage className="p-6">
      <div className="grid w-[min(94%,1060px)] grid-cols-1 gap-5 md:grid-cols-[0.85fr_1.15fr]">
        <div className="glass rounded-3xl p-6">
          <div className="kicker mb-3">Team</div>
          <ul className="space-y-1 text-[16px] text-ink">{authors.filter((a) => a !== guide).map((a) => <li key={a}>{a}</li>)}</ul>
          <div className="kicker mt-5 mb-1">Guide</div>
          <div className="text-[16px] text-ink">{guide}</div>
          <p className="mt-4 text-[12.5px] text-ink-3">{String(getMetric("team.dept").value)}</p>
        </div>
        <div className="glass rounded-3xl p-6">
          <div className="kicker mb-3">Data and software</div>
          <ul className="space-y-2">
            {["credit.sentinel1", "credit.s1rtc", "credit.landsat", "credit.sen1floods11", "credit.l4s", "credit.osm", "credit.protomaps", "credit.terrain", "credit.srtm_gee", "credit.kerala", "credit.maplibre"].map((id) => <Cred key={id} id={id} />)}
          </ul>
          <p className="mt-4 text-[11.5px] text-ink-3">Every number on these pages is read from metrics.json; hover one for its source.</p>
        </div>
      </div>
    </Stage>
  );
}
