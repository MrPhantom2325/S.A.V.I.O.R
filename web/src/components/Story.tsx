"use client";
// Story shell: full-bleed map, glass cards in a left column, DOM visuals and chart panels over
// the map, top bar with chapters and progress, keyboard/clicker navigation and URL hashes.
import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "framer-motion";
import { useCallback, useEffect, useRef, useState } from "react";
import { BEATS, CHAPTERS, type Beat } from "@/story/beats";
import { Wordmark } from "@/components/ui";
import { Panel } from "@/components/visuals";
import { animationsOff, cn, story } from "@/lib/core";

const StoryMap = dynamic(() => import("@/components/StoryMap"), { ssr: false, loading: () => null });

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
  const beat = BEATS[active];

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
        <StoryMap scene={beat.scene} padLeft={desktop ? padLeft : 12} padBottom={desktop ? 300 : 0} />
        <div className="pointer-events-none absolute inset-y-0 left-0 hidden w-[42vw] bg-gradient-to-r from-bg/70 to-transparent lg:block" />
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
        {beat.panel && desktop && (
          <motion.div
            key={`panel-${beat.id}`}
            initial={{ opacity: 0, y: 16 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 10 }}
            transition={{ duration: animationsOff() ? 0 : 0.4 }}
            className="fixed right-6 bottom-6 z-20"
            style={{ width: `min(680px, calc(100vw - ${padLeft}px - 72px))` }}
            data-panel
          >
            <Panel>{beat.panel}</Panel>
          </motion.div>
        )}
      </AnimatePresence>

      <TopBar active={active} onChapter={(c) => go(chapterStart(c))} />

      {counter && (
        <div className="glass tnum fixed top-[68px] right-5 z-40 rounded-full px-3 py-1 font-mono text-[12px] text-ink-2" data-counter>
          {active + 1} / {BEATS.length}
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
            className="flex min-h-[100svh] items-end px-3 pt-[48svh] pb-6 lg:items-center lg:px-8 lg:py-20"
          >
            <div
              ref={i === 0 ? col : undefined}
              className={cn("pointer-events-auto w-full lg:w-[35vw] lg:max-w-[540px] lg:min-w-[400px]", b.wide && "lg:max-w-[600px]")}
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
      className="glass space-y-4 rounded-3xl p-6 lg:p-7"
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

function TopBar({ active, onChapter }: { active: number; onChapter: (c: string) => void }) {
  const ch = BEATS[active].chapter;
  return (
    <header className="fixed inset-x-0 top-0 z-30 h-14 border-b border-white/[0.06] bg-gradient-to-b from-bg/90 to-bg/60 backdrop-blur-md">
      <div className="flex h-full items-center gap-4 px-4 lg:px-8">
        <button type="button" onClick={() => onChapter("intro")} className="shrink-0" aria-label="Back to the start">
          <Wordmark size={26} />
        </button>
        <nav className="ml-auto flex items-center gap-0.5 overflow-x-auto text-[12.5px] sm:gap-1" aria-label="Chapters">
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
