"use client";
// Story shell: full-bleed map, glass cards in a left column (charts and map keys live inside the
// card), DOM visuals over the map, top bar with chapters, progress and sound, keyboard/clicker
// navigation and URL hashes. Scene changes are debounced (fast scrolling applies one scene).
import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronLeft, ChevronRight, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { BEATS, CHAPTERS, type Beat } from "@/story/beats";
import { Mark, Wordmark } from "@/components/ui";
import type { Transition } from "@/components/StoryMap";
import { animationsOff, asset, cn, story, useStory } from "@/lib/core";
import { sound } from "@/lib/sound";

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

/** Chapter changes get the longer motion grammar; Assam <-> Wayanad gets the full chapter flight. */
function transitionFor(prev: Beat | undefined, next: Beat): Transition {
  if (!prev || prev.id === next.id) return "none";
  const geo = (b: Beat) => (b.chapter === "routing" ? "assam" : b.chapter);
  const a = geo(prev), b = geo(next);
  if (a === b) return "none";
  if ((a === "assam" && b === "wayanad") || (a === "wayanad" && b === "assam")) return "chapter";
  return "short";
}

// images shown in DOM visuals: decoded during idle time so a swipe never pops in
const PREFETCH = [
  "data/assam/sar_pre.jpg", "data/assam/sar_post.jpg", "data/wayanad/landsat_pre.webp", "data/wayanad/landsat_post.webp",
  "data/assam/assam2024_panel_0.jpg", "data/assam/assam2024_panel_1.jpg", "data/assam/assam2024_panel_2.jpg", "data/assam/assam2024_panel_3.jpg",
  "data/unitbug/input_old.png", "data/unitbug/input_fixed.png", "data/unitbug/pred_old.png", "data/unitbug/pred_fixed.png", "data/unitbug/label.png",
];

export default function Story() {
  const [active, setActive] = useState(0);
  const [view, setView] = useState<{ i: number; transition: Transition }>({ i: 0, transition: "none" });
  const viewRef = useRef(0);
  const [counter, setCounter] = useState(false);
  const [padLeft, setPadLeft] = useState(600);
  const sections = useRef<(HTMLElement | null)[]>([]);
  const col = useRef<HTMLDivElement | null>(null);
  const activeRef = useRef(0);
  const lockUntil = useRef(0); // ignore the observer while a programmatic scroll settles
  const desktop = useDesktop();
  const beat = BEATS[active];
  const scene = BEATS[view.i].scene;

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

  // the map follows the active beat 120 ms later: fast scrolling applies one scene, not every one
  useEffect(() => {
    const apply = () => {
      const prev = viewRef.current;
      viewRef.current = active;
      setView({ i: active, transition: transitionFor(BEATS[prev], BEATS[active]) });
    };
    if (animationsOff()) {
      apply();
      return;
    }
    const t = window.setTimeout(apply, 120);
    return () => window.clearTimeout(t);
  }, [active]);

  const first = useRef(true);
  useEffect(() => {
    activeRef.current = active;
    story.set({ beat: active });
    const id = BEATS[active].id;
    if (window.location.hash.slice(1) !== id) history.replaceState(null, "", `${window.location.search}#${id}`);
    if (first.current) first.current = false;
    else sound.play("tick");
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

  // sound needs a user gesture; then M toggles it
  useEffect(() => {
    const unlock = () => sound.unlock();
    window.addEventListener("keydown", unlock);
    window.addEventListener("pointerdown", unlock);
    return () => {
      window.removeEventListener("keydown", unlock);
      window.removeEventListener("pointerdown", unlock);
    };
  }, []);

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
      else if (k === "m" || k === "M") sound.toggleMute();
      else if (k === "s" || k === "S") {
        // skip the optional beats that follow the current one
        let j = activeRef.current + 1;
        while (j < BEATS.length - 1 && BEATS[j].optional) j++;
        go(j);
      } else if (k === "f" || k === "F") {
        if (document.fullscreenElement) void document.exitFullscreen();
        else void document.documentElement.requestFullscreen?.();
      } else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go]);

  useEffect(() => {
    const idle = (window as unknown as { requestIdleCallback?: (f: () => void) => void }).requestIdleCallback ?? ((f: () => void) => window.setTimeout(f, 800));
    idle(() => {
      for (const p of PREFETCH) {
        const im = new Image();
        im.src = asset(p);
        void im.decode().catch(() => {});
      }
    });
  }, []);

  const chapterStart = (c: string) => BEATS.findIndex((b) => b.chapter === c && !b.interstitial);

  return (
    <div className="relative min-h-screen bg-bg text-ink">
      {/* map, full bleed (top half on small screens) */}
      <div className="fixed inset-x-0 top-0 z-0 h-[46svh] lg:h-screen" aria-label="Map">
        <StoryMap scene={scene} transition={view.transition} padLeft={desktop ? padLeft : 12} />
        <div className="pointer-events-none absolute inset-y-0 left-0 hidden w-[42vw] bg-gradient-to-r from-bg/70 to-transparent lg:block" />
        {/* the 3D valley sits in the page: a soft vignette around it */}
        <div
          className={cn("pointer-events-none absolute inset-0 transition-opacity duration-700", scene.terrain ? "opacity-100" : "opacity-0")}
          style={{ background: "radial-gradient(ellipse 70% 75% at 62% 55%, transparent 55%, rgb(6 8 12 / 0.75) 100%)" }}
        />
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

      {/* chapter title card (interstitial beats): fades in while the camera travels */}
      <AnimatePresence>
        {beat.interstitial && desktop && (
          <motion.div
            key={`title-${beat.id}`}
            className="pointer-events-none fixed inset-x-0 top-[30vh] z-20 flex justify-center px-6"
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: animationsOff() ? 0 : 0.8, delay: animationsOff() ? 0 : 0.5, ease: [0.16, 1, 0.3, 1] }}
            data-chapter-title
          >
            <div className="glass pointer-events-auto max-w-[880px] rounded-3xl px-10 py-8 text-center">{beat.title}</div>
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
            aria-label={b.interstitial ? "Chapter" : b.kicker || "S.A.V.I.O.R"}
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
  const zoneSel = useStory((st) => st.zone);
  const H = beat.id === "intro" ? "h1" : "h2";
  if (beat.interstitial) {
    // desktop: the chapter title is drawn full width over the map; phones keep it in the card
    return (
      <article className={cn("glass rounded-3xl p-6 text-center lg:invisible", !active && "opacity-30")} data-beat={beat.id} data-active={active || undefined}>
        {!desktop && beat.title}
      </article>
    );
  }
  const showPanel = beat.panel && (!beat.panelOnSelect || zoneSel != null);
  return (
    <motion.article
      initial={false}
      animate={{ opacity: active ? 1 : 0.32, y: active ? 0 : 12 }}
      transition={{ duration: animationsOff() ? 0 : 0.5, ease: [0.16, 1, 0.3, 1] }}
      className="glass max-h-[calc(52svh-24px)] space-y-4 overflow-y-auto overscroll-contain rounded-3xl p-6 lg:max-h-[calc(100svh-96px)] lg:p-7"
      data-beat={beat.id}
      data-active={active || undefined}
    >
      {beat.kicker && <p className="kicker">{beat.kicker}</p>}
      <H className={cn("font-semibold tracking-tight text-ink", beat.id === "intro" ? "" : "text-[25px] leading-tight")}>{beat.title}</H>
      {beat.body}
      {showPanel && <div className="rounded-2xl border border-white/[0.07] bg-black/20 px-3 pt-2.5 pb-2" data-panel>{beat.panel}</div>}
      {beat.legend && <div className="border-t border-white/[0.07] pt-3">{beat.legend}</div>}
      {!desktop && beat.overlay && active && <div>{beat.overlay}</div>}
      {!desktop && beat.visual && active && <div className="-mx-3 overflow-hidden [&>div]:h-auto">{beat.visual}</div>}
    </motion.article>
  );
}

function SoundToggle() {
  const muted = useSyncExternalStore(sound.subscribe, sound.muted, () => true);
  // server render: shown; client with ?mute=1: hidden (no hydration mismatch: same markup, then hidden)
  const available = useSyncExternalStore(sound.subscribe, sound.available, () => true);
  if (!available) return null;
  return (
    <button
      type="button"
      onClick={() => {
        sound.unlock();
        sound.toggleMute();
      }}
      className="rounded-full p-1.5 text-ink-3 hover:text-ink-2"
      aria-label={muted ? "Sound off (M to turn on)" : "Sound on (M to mute)"}
      aria-pressed={!muted}
      data-sound
    >
      {muted ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
    </button>
  );
}

function TopBar({ active, onChapter, onStep }: { active: number; onChapter: (c: string) => void; onStep: (d: number) => void }) {
  const ch = BEATS[active].chapter;
  const chLabel = CHAPTERS.find((c) => c.id === ch)?.label;
  return (
    <header className="fixed inset-x-0 top-0 z-30 h-14 border-b border-white/[0.06] bg-gradient-to-b from-bg/90 to-bg/60 backdrop-blur-md">
      <div className="flex h-full items-center gap-3 px-4 lg:px-8">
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
        <SoundToggle />
      </div>
      <div className="absolute inset-x-0 bottom-0 h-[2px] bg-white/[0.04]">
        <div className="h-full bg-savior transition-[width] duration-500" style={{ width: `${((active + 1) / BEATS.length) * 100}%` }} data-progress />
      </div>
    </header>
  );
}
