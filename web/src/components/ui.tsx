"use client";
// Shared UI: sourced numbers (<M>, <Stat>), tooltip, slider, labels and the wordmark.
import * as TooltipP from "@radix-ui/react-tooltip";
import * as SliderP from "@radix-ui/react-slider";
import { animate, useInView } from "framer-motion";
import { Info } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { animationsOff, cn, getMetric, unitSuffix, useStory, type Metric } from "@/lib/core";
import { sound } from "@/lib/sound";

// ------------------------------------------------------------------ tooltip
export function TipProvider({ children }: { children: ReactNode }) {
  return (
    <TooltipP.Provider delayDuration={120} skipDelayDuration={60}>
      {children}
    </TooltipP.Provider>
  );
}

export function Tip({ content, children, side = "top" }: { content: ReactNode; children: ReactNode; side?: "top" | "bottom" | "left" | "right" }) {
  return (
    <TooltipP.Root>
      <TooltipP.Trigger asChild>{children}</TooltipP.Trigger>
      <TooltipP.Portal>
        <TooltipP.Content
          side={side}
          sideOffset={6}
          collisionPadding={12}
          className="z-[100] max-w-[340px] rounded-lg border border-white/10 bg-[#0d121b]/95 px-3 py-2.5 text-[12px] leading-snug text-ink-2 shadow-2xl backdrop-blur"
        >
          {content}
          <TooltipP.Arrow className="fill-[#0d121b]" />
        </TooltipP.Content>
      </TooltipP.Portal>
    </TooltipP.Root>
  );
}

function hostOf(url: string) {
  try {
    return new URL(url).host.replace(/^www\./, "");
  } catch {
    return url;
  }
}

export function SourceCard({ m }: { m: Metric }) {
  const s = m.source;
  return (
    <div className="space-y-1.5">
      <div className="font-medium text-ink">{m.label}</div>
      <div className="flex flex-wrap items-center gap-1.5">
        <span
          className={cn(
            "rounded px-1.5 py-px text-[10px] font-semibold tracking-wide",
            m.status === "REPRODUCED" ? "bg-savior/15 text-savior" : "bg-white/10 text-ink-2",
          )}
        >
          {m.status}
        </span>
        {m.exploratory && <span className="rounded bg-amber/15 px-1.5 py-px text-[10px] font-semibold text-amber">EXPLORATORY</span>}
      </div>
      {m.note && <p className="text-ink-3">{m.note}</p>}
      {(s.path || s.url || s.command) && (
        <div className="flex items-start gap-1.5 border-t border-white/10 pt-1.5 font-mono text-[10.5px] text-ink-3">
          <Info className="mt-px size-3 shrink-0" aria-label="source" />
          <span className="break-all">
            {s.path ? `${s.path}${s.line ? `:${s.line}` : ""}` : s.url ? hostOf(s.url) : s.command}
            {s.path && s.url ? ` · ${hostOf(s.url)}` : ""}
          </span>
        </div>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ numbers
/** An inline number from metrics.json; hover shows label, status and source. */
export function M({ id, unit = true, className }: { id: string; unit?: boolean; className?: string }) {
  const m = getMetric(id);
  return (
    <Tip content={<SourceCard m={m} />}>
      <span tabIndex={0} className={cn("metric", className)} data-m={id} data-u={unit ? 1 : 0}>
        {m.display}
        {unit ? unitSuffix(m.unit) : ""}
      </span>
    </Tip>
  );
}

const NUM = /^([+−-]?)(\d[\d,]*(?:\.\d+)?)$/;

/** A big number that counts up once when it first comes into view (static when motion is off).
 *  The count writes the text node directly (no React state per frame) and ticks softly. */
/** metrics that have counted up already this session */
const COUNTED = new Set<string>();

export function Stat({ id, unit = true, className }: { id: string; unit?: boolean; className?: string }) {
  const m = getMetric(id);
  const ref = useRef<HTMLSpanElement>(null);
  const num = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true, amount: 0.6 });
  const beat = useStory((st) => st.beat);

  useEffect(() => {
    const match = NUM.exec(m.display);
    if (!inView || COUNTED.has(id) || !match || animationsOff()) return;
    // in a card: only once that card is the active beat (not while it scrolls past)
    const host = ref.current?.closest("[data-beat]");
    if (host && !host.hasAttribute("data-active")) return;
    COUNTED.add(id); // once per session: a revisit shows the final value at once
    const [, sign, digits] = match;
    const decimals = digits.includes(".") ? digits.split(".")[1].length : 0;
    const grouped = digits.includes(",");
    const target = Number(digits.replace(/,/g, ""));
    const fmt = (v: number) =>
      sign + v.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals, useGrouping: grouped });
    const el = num.current;
    let last = "";
    const ctl = animate(0, target, {
      duration: 0.9,
      ease: [0.33, 1, 0.68, 1], // ease-out cubic: no long crawl near the final value
      onUpdate: (v) => {
        const t = fmt(v);
        if (el && t !== last) {
          el.textContent = t;
          last = t;
          sound.play("count");
        }
      },
      onComplete: () => {
        if (el) el.textContent = m.display;
        sound.play("countEnd");
      },
    });
    return () => {
      ctl.stop();
      if (el) el.textContent = m.display;
    };
  }, [inView, beat, id, m.display]);

  const u = unit ? unitSuffix(m.unit) : "";
  return (
    <Tip content={<SourceCard m={m} />}>
      <span ref={ref} tabIndex={0} className={cn("metric tnum whitespace-nowrap", className)} data-m={id} data-u={unit ? 1 : 0} data-final={m.display}>
        <span ref={num}>{m.display}</span>
        {u ? <span className="text-[0.62em] font-medium">{u}</span> : ""}
      </span>
    </Tip>
  );
}

// ------------------------------------------------------------------ labels
export function Exploratory({ className, children }: { className?: string; children?: ReactNode }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border border-amber/40 bg-amber/10 px-2.5 py-0.5 text-[11px] font-medium text-amber",
        className,
      )}
      data-exploratory
    >
      <span className="size-1.5 rounded-full bg-amber" aria-hidden />
      {children ?? "Exploratory, not in the papers"}
    </span>
  );
}

export function Caveat({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <p className={cn("border-l-2 border-amber/60 pl-3 text-[13.5px] leading-relaxed text-ink-2", className)}>{children}</p>
  );
}

export function Swatch({ color, dashed, label }: { color: string; dashed?: boolean; label: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 text-[12.5px] text-ink-2">
      <svg width="22" height="8" aria-hidden>
        <line x1="1" y1="4" x2="21" y2="4" stroke={color} strokeWidth="3" strokeLinecap="round" strokeDasharray={dashed ? "4 4" : undefined} />
      </svg>
      {label}
    </span>
  );
}

// ------------------------------------------------------------------ slider (shadcn-style)
export function Slider({ className, ...props }: SliderP.SliderProps) {
  return (
    <SliderP.Root className={cn("relative flex w-full touch-pan-y select-none items-center", className)} {...props}>
      <SliderP.Track className="relative h-1.5 w-full grow overflow-hidden rounded-full bg-white/10">
        <SliderP.Range className="absolute h-full bg-savior/70" />
      </SliderP.Track>
      <SliderP.Thumb
        aria-label="Block depth"
        className="block size-5 rounded-full border-2 border-savior bg-bg shadow focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-savior/30"
      />
    </SliderP.Root>
  );
}

// ------------------------------------------------------------------ wordmark
/** S.A.V.I.O.R wordmark: a route (teal) threading between water (blue) and a slope (orange). */
export function Mark({ size = 32, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" className={className} aria-hidden>
      <defs>
        <linearGradient id="wm-g" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#19b8a6" />
          <stop offset="1" stopColor="#5ee6d4" />
        </linearGradient>
      </defs>
      <rect x="1" y="1" width="46" height="46" rx="12" fill="#0d131c" stroke="rgba(255,255,255,0.12)" />
      <path d="M8 34c4-3 8-3 12 0s8 3 12 0" fill="none" stroke="#3d93ea" strokeWidth="3" strokeLinecap="round" />
      <path d="M24 30 32 13l8 17" fill="none" stroke="#e07b30" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
      <path d="M9 22c6 0 7-9 14-9s6 18 15 17" fill="none" stroke="url(#wm-g)" strokeWidth="3.4" strokeLinecap="round" />
      <circle cx="38.5" cy="30" r="3.4" fill="#19b8a6" stroke="#0d131c" strokeWidth="1.5" />
    </svg>
  );
}

export function Wordmark({ size = 30, className, large = false }: { size?: number; className?: string; large?: boolean }) {
  const letters = ["S", "A", "V", "I", "O", "R"];
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)} aria-label="S.A.V.I.O.R">
      <Mark size={size} />
      <span
        aria-hidden
        className={cn("font-semibold tracking-[0.08em] text-ink", large ? "text-5xl md:text-6xl" : "text-[17px]")}
      >
        {letters.map((l, i) => (
          <span key={l}>
            {l}
            {i < letters.length - 1 && <span className="text-savior">.</span>}
          </span>
        ))}
      </span>
    </span>
  );
}
