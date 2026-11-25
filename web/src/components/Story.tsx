"use client";
// Story shell: full-bleed map, glass cards in a left column, DOM visuals and chart panels over
// the map, top bar with chapters and progress, keyboard/clicker navigation and URL hashes.
import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { BEATS, CHAPTERS, type Beat } from "@/story/beats";
import { Mark, Swatch, Wordmark } from "@/components/ui";
import { Panel, useCompact } from "@/components/visuals";
import { animationsOff, cn, story, useStory } from "@/lib/core";
import { C, TIER } from "@/lib/zones";

const StoryMap = dynamic(() => import("@/components/StoryMap"), { ssr: false, loading: () => null });
/** keep in sync with StoryMap.hasLegend (StoryMap itself loads client-side only) */
const hasLegend = (sc: Beat["scene"]) => sc.layers.includes("a-routes") || sc.layers.includes("a-whatif") || sc.anim === "replay";

function useDesktop() {
  const [desk, setDesk] = useState(true);
  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1024px)");
    const on = () => setDesk(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return desk;
}

export default function Story() {
  const [active, setActive] = useState(0);
  const [counter, setCounter] = useState(false);
  const [padLeft, setPadLeft] = useState(600);
  const sections = useRef<(HTMLElement | null)[]>([]);
  const col = useRef<HTMLDivElement | null>(null);
  const activeRef = useRef(0);
  const lockUntil = useRef(0); // ignore the observer while a programmatic scroll settles
  const desktop = useDesktop();
  const compact = useCompact();
  const beat = BEATS[active];
  const zoneSel = useStory((st) => st.zone);
  const showPanel = Boolean(beat.panel) && desktop && (!beat.panelOnSelect || zoneSel != null);
  // the chart panel's measured height reserves the bottom of the map (estimate until first measured)
  const [panelH, setPanelH] = useState(0);
  const panelRO = useRef<ResizeObserver | null>(null);
  const panelRef = useCallback((el: HTMLDivElement | null) => {
    panelRO.current?.disconnect();
    if (!el) return;
    panelRO.current = new ResizeObserver(() => setPanelH(Math.round(el.getBoundingClientRect().height)));
    panelRO.current.observe(el);
  }, []);
  const padBottom = panelH > 0 ? panelH + 32 : compact ? 230 : 300;

  // width of the card column -> map padding and visual area
  useEffect(() => {
    const el = col.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setPadLeft(Math.round(el.getBoundingClientRect().right)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // the beat whose card crosses the middle of the viewport is active
  useEffect(() => {
    const io = new IntersectionObserver(
      (entries) => {
        if (performance.now() < lockUntil.current) return;
        for (const e of entries) if (e.isIntersecting) setActive(Number((e.target as HTMLElement).dataset.index));
      },
      { rootMargin: "-48% 0px -48% 0px" },
    );
    sections.current.forEach((s) => s && io.observe(s));
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    activeRef.current = active;
    story.set({ beat: active });
    const id = BEATS[active].id;
    if (window.location.hash.slice(1) !== id) history.replaceState(null, "", `${window.location.search}#${id}`);
  }, [active]);

  const go = useCallback((i: number, instant = false) => {
    const j = Math.max(0, Math.min(BEATS.length - 1, i));
    lockUntil.current = performance.now() + (instant || animationsOff() ? 150 : 1100);
    setActive(j);
    sections.current[j]?.scrollIntoView({ behavior: instant || animationsOff() ? "auto" : "smooth", block: "center" });
  }, []);

  // deep link: #beat-id (also when the hash is edited during Q&A)
  useEffect(() => {
    const jump = () => {
      const i = BEATS.findIndex((b) => b.id === decodeURIComponent(window.location.hash.slice(1)));
      if (i >= 0 && i !== activeRef.current) go(i, true);
    };
    jump();
    window.addEventListener("hashchange", jump);
    return () => window.removeEventListener("hashchange", jump);
  }, [go]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, select, textarea, [role=slider]") || e.metaKey || e.ctrlKey || e.altKey) return;
      const k = e.key;
      if (k === "ArrowRight" || k === "PageDown") go(activeRef.current + 1);
      else if (k === "ArrowLeft" || k === "PageUp") go(activeRef.current - 1);
      else if (k === "Home") go(0);
      else if (k === "End") go(BEATS.length - 1);
      else if (k === "p" || k === "P") setCounter((c) => !c);
      else if (k === "s" || k === "S") {
        // skip the optional beats that follow the current one
        let j = activeRef.current + 1;
        while (j < BEATS.length - 1 && BEATS[j].optional) j++;
        go(j);
      }
      else if (k === "f" || k === "F") {
        if (document.fullscreenElement) void document.exitFullscreen();
        else void document.documentElement.requestFullscreen?.();
      } else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  const chapterStart = (c: string) => BEATS.findIndex((b) => b.chapter === c);

  return (
    <div className="relative min-h-screen bg-bg text-ink">
      {/* map, full bleed (top half on small screens) */}
      <div className="fixed inset-x-0 top-0 z-0 h-[46svh] lg:h-screen" aria-label="Map">
        <StoryMap scene={beat.scene} padLeft={desktop ? padLeft : 12} padBottom={desktop ? padBottom : 0} />
        <div className="pointer-events-none absolute inset-y-0 left-0 hidden w-[42vw] bg-gradient-to-r from-bg/70 to-transparent lg:block" />
        {/* world map: hide the card column, where the wrapped copy of the world would show */}
        <div
          className={cn("pointer-events-none absolute inset-y-0 left-0 hidden transition-opacity duration-500 lg:block", beat.scene.camera === "ls28" ? "opacity-100" : "opacity-0")}
          style={{ width: padLeft + 24, background: "linear-gradient(90deg, var(--color-bg) 0%, var(--color-bg) 88%, transparent 100%)" }}
          data-mask
        />
        {desktop && <RouteLegend beat={beat} left={padLeft + 20} />}
      </div>

      {/* DOM visuals over the map area */}
      <div className="pointer-events-none fixed top-14 right-0 bottom-0 z-10 hidden lg:block" style={{ left: padLeft }}>
        <AnimatePresence mode="wait">
          {beat.visual && desktop && (
            <motion.div key={beat.id} className="h-full w-full" exit={{ opacity: 0 }} transition={{ duration: animationsOff() ? 0 : 0.25 }}>
              {beat.visual}
            </motion.div>
          )}
        </AnimatePresence>
        {beat.overlay && <div className="absolute inset-x-0 top-5 flex justify-center">{beat.overlay}</div>}
      </div>

      {/* chart panel under the map (desktop) */}
      <AnimatePresence>
        {showPanel && (
          <motion.div
            ref={panelRef}
            key={`panel-${beat.id}`}
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
            transition={{ duration: animationsOff() ? 0 : 0.4 }}
            className="fixed right-6 bottom-6 z-20"
            style={{ width: `min(${compact ? 400 : 680}px, calc(100vw - ${padLeft}px - 72px))` }}
            data-panel
          >
            <Panel>{beat.panel}</Panel>
          </motion.div>
        )}
      </AnimatePresence>

      <TopBar active={active} onChapter={(c) => go(chapterStart(c))} onStep={(d) => go(activeRef.current + d)} />

      {counter && (
        <div className="glass tnum fixed top-[68px] right-5 z-40 rounded-full px-3 py-1 font-mono text-[12px] text-ink-2" data-counter>
          {active + 1} / {BEATS.length}
          {beat.optional && <span className="ml-2 text-amber">optional</span>}
          {BEATS[active + 1]?.optional && <span className="ml-2 text-ink-3">next optional · S skips</span>}
        </div>
      )}

      <main className="pointer-events-none relative z-20">
        {BEATS.map((b, i) => (
          <section
            key={b.id}
            id={b.id}
            data-index={i}
            ref={(el) => {
              sections.current[i] = el;
            }}
            aria-label={b.kicker || "S.A.V.I.O.R"}
            className="flex min-h-[100svh] items-start px-3 pt-[48svh] pb-6 lg:items-center lg:px-8 lg:py-20"
          >
            <div
              ref={i === 0 ? col : undefined}
              className={cn(
                "pointer-events-auto w-full lg:w-[32vw] lg:max-w-[540px] lg:min-w-[360px] min-[1500px]:w-[35vw] min-[1500px]:min-w-[400px]",
                b.wide && "lg:max-w-[600px]",
              )}
            >
              <Card beat={b} active={i === active} desktop={desktop} />
            </div>
          </section>
        ))}
        <div className="h-[35vh]" />
      </main>
    </div>
  );
}

function Card({ beat, active, desktop }: { beat: Beat; active: boolean; desktop: boolean }) {
  const H = beat.id === "intro" ? "h1" : "h2";
  return (
    <motion.article
      initial={false}
      animate={{ opacity: active ? 1 : 0.32, y: active ? 0 : 14, scale: active ? 1 : 0.985 }}
      transition={{ duration: animationsOff() ? 0 : 0.5, ease: [0.16, 1, 0.3, 1] }}
      className="glass max-h-[calc(52svh-24px)] space-y-4 overflow-y-auto overscroll-contain rounded-3xl p-6 lg:max-h-none lg:overflow-visible lg:p-7"
      data-beat={beat.id}
      data-active={active || undefined}
    >
      {beat.kicker && <p className="kicker">{beat.kicker}</p>}
      <H className={cn("font-semibold tracking-tight text-ink", beat.id === "intro" ? "" : "text-[25px] leading-tight")}>{beat.title}</H>
      {beat.body}
      {!desktop && beat.overlay && active && <div>{beat.overlay}</div>}
      {!desktop && beat.panel && <div className="pt-1">{beat.panel}</div>}
      {!desktop && beat.visual && active && <div className="-mx-3 overflow-hidden [&>div]:h-auto">{beat.visual}</div>}
    </motion.article>
  );
}

function TopBar({ active, onChapter, onStep }: { active: number; onChapter: (c: string) => void; onStep: (d: number) => void }) {
  const ch = BEATS[active].chapter;
  const chLabel = CHAPTERS.find((c) => c.id === ch)?.label;
  return (
    <header className="fixed inset-x-0 top-0 z-30 h-14 border-b border-white/[0.06] bg-gradient-to-b from-bg/90 to-bg/60 backdrop-blur-md">
      <div className="flex h-full items-center gap-4 px-4 lg:px-8">
        <button type="button" onClick={() => onChapter("intro")} className="shrink-0" aria-label="Back to the start">
          <Mark size={26} className="sm:hidden" />
          <Wordmark size={26} className="hidden sm:inline-flex" />
        </button>
        {/* phones: current chapter with previous/next */}
        <div className="ml-auto flex items-center gap-1 sm:hidden">
          <button type="button" onClick={() => onStep(-1)} className="rounded-full p-1.5 text-ink-2" aria-label="Previous step"><ChevronLeft className="size-4" /></button>
          <span className="rounded-full bg-white/10 px-3 py-1 text-[12.5px] text-ink">{chLabel} · {active + 1}/{BEATS.length}</span>
          <button type="button" onClick={() => onStep(1)} className="rounded-full p-1.5 text-ink-2" aria-label="Next step"><ChevronRight className="size-4" /></button>
        </div>
        <nav className="ml-auto hidden items-center gap-1 text-[12.5px] sm:flex" aria-label="Chapters">
          {CHAPTERS.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => onChapter(c.id)}
              aria-current={ch === c.id ? "step" : undefined}
              className={cn("rounded-full px-2.5 py-1 whitespace-nowrap transition-colors sm:px-3", ch === c.id ? "bg-white/10 text-ink" : "text-ink-3 hover:text-ink-2")}
            >
              {c.label}
            </button>
          ))}
        </nav>
      </div>
      <div className="absolute inset-x-0 bottom-0 h-[2px] bg-white/[0.04]">
        <div className="h-full bg-savior transition-[width] duration-500" style={{ width: `${((active + 1) / BEATS.length) * 100}%` }} data-progress />
      </div>
    </header>
  );
}

/** Compact key for the routing overview beats (bottom-left of the map area). */
function RouteLegend({ beat, left }: { beat: Beat; left: number }) {
  const L = beat.scene.layers;
  if (!hasLegend(beat.scene)) return null;
  const dot = (color: string, label: string, ring = false) => (
    <span key={label} className="inline-flex items-center gap-1.5">
      <span className={cn("size-3 rounded-full", ring ? "border-2" : "border border-black/60")} style={ring ? { borderColor: color } : { background: color }} aria-hidden />
      {label}
    </span>
  );
  return (
    <div className="glass pointer-events-none absolute bottom-5 z-[6] flex max-w-[calc(100vw-var(--l)-24px)] flex-wrap items-center gap-x-3.5 gap-y-1 rounded-xl px-3 py-1.5 text-[12.5px] text-ink-2"
      style={{ left, ["--l" as string]: `${left}px` }} data-legend>
      <span className="inline-flex items-center gap-1.5">
        {(["Critical", "High", "Moderate", "Low"] as const).map((t) => <span key={t} className="size-3 rounded-full border border-black/60" style={{ background: TIER[t] }} title={t} />)}
        zone tier
      </span>
      {L.includes("a-routes-naive") && <Swatch color={C.blind} dashed label="shortest path" />}
      <Swatch color={C.savior} label="S.A.V.I.O.R route" />
      {dot(C.savior, "safe point")}
      {(L.includes("a-cutoff") || beat.scene.anim === "replay") && dot(C.danger, "cut off", true)}
    </div>
  );
}
