"use client";
// Story shell: full-bleed map, glass cards in a left column (charts and map keys live inside the
// card), DOM visuals over the map, top bar with chapters, progress and sound, keyboard/clicker
// navigation and URL hashes. Scene changes are debounced (fast scrolling applies one scene).
import dynamic from "next/dynamic";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronLeft, ChevronRight, Music, Volume2, VolumeX } from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { BEATS, CHAPTERS, type Beat } from "@/story/beats";
import { Mark, Wordmark } from "@/components/ui";
import type { Transition } from "@/components/StoryMap";
import { animationsOff, asset, cn, story, storyInputOpen, useStory } from "@/lib/core";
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

// images shown in DOM visuals and on the map: decoded during idle time so nothing pops in
const PREFETCH = [
  "data/assam/sar_pre.jpg", "data/assam/sar_post.jpg", "data/wayanad/landsat_pre.webp", "data/wayanad/landsat_post.webp",
  "data/assam/assam2024_panel_0.jpg", "data/assam/assam2024_panel_1.jpg", "data/assam/assam2024_panel_2.jpg", "data/assam/assam2024_panel_3.jpg",
  "data/unitbug/input_old.png", "data/unitbug/input_fixed.png", "data/unitbug/pred_old.png", "data/unitbug/pred_fixed.png", "data/unitbug/label.png",
  // map rasters (MapLibre fetches them again: this warms the HTTP cache before their beats)
  "data/assam/sar_2016.webp", "data/assam/depth.png", "data/assam/depth_display.webp",
  "data/wayanad/landsat_map.webp", "data/wayanad/ndvi_loss.png", "data/wayanad/runout.png",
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
  // wheel / touch: one beat per gesture (accumulate to 60 px), then ignore input for 700 ms
  const input = useRef({ acc: 0, last: 0, stepped: false, lock: 0, lastInput: "", touchY: null as number | null });
  const desktop = useDesktop();
  const beat = BEATS[active];
  const scene = BEATS[view.i].scene;
  const chapterTitle = useStory((st) => st.chapterTitle);
  // overlays (DOM visual, date ticker, chapter title) belong to the beat the map has taken: they
  // appear after the outgoing card has gone, never next to it
  const landed = view.i === active;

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
      { rootMargin: "-50% 0px -50% 0px", threshold: 0 }, // the section crossing the viewport centre line
    );
    sections.current.forEach((s) => s && io.observe(s));
    return () => io.disconnect();
  }, []);

  // the map follows the active beat 300 ms later: one scene per step, never one per scroll position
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
    // the map waits until the card's 420 ms scroll has mostly landed: the scroll keeps the main thread
    const t = window.setTimeout(apply, 300);
    return () => window.clearTimeout(t);
  }, [active]);

  const first = useRef(true);
  useEffect(() => {
    activeRef.current = active;
    story.set({ beat: active });
    const id = BEATS[active].id;
    // the first run leaves the URL alone: a deep link is read (and jumped to) by the effect below
    if (first.current) {
      first.current = false;
      return;
    }
    if (window.location.hash.slice(1) !== id) history.replaceState(null, "", `${window.location.search}#${id}`);
    sound.play("tick");
  }, [active]);

  // time-based scroll (420 ms, ease-out): it always lands on time, even while the map drops frames
  const scrollAnim = useRef(0);
  const go = useCallback((i: number, instant = false) => {
    const j = Math.max(0, Math.min(BEATS.length - 1, i));
    const fast = instant || animationsOff();
    lockUntil.current = performance.now() + (fast ? 150 : 600);
    input.current.lock = performance.now() + 700; // a key step also absorbs a following wheel burst
    setActive(j);
    const sec = sections.current[j];
    if (!sec) return;
    const r = sec.getBoundingClientRect();
    const target = Math.max(0, window.scrollY + r.top + r.height / 2 - window.innerHeight / 2);
    cancelAnimationFrame(scrollAnim.current);
    if (fast) {
      window.scrollTo(0, target);
      return;
    }
    const y0 = window.scrollY, t0 = performance.now(), ms = 420;
    const tick = (now: number) => {
      const f = Math.min(1, (now - t0) / ms);
      window.scrollTo(0, y0 + (target - y0) * (1 - Math.pow(1 - f, 3)));
      if (f < 1) scrollAnim.current = requestAnimationFrame(tick);
    };
    scrollAnim.current = requestAnimationFrame(tick);
  }, []);

  // deep link: #beat-id (also when the hash is edited during Q&A). Behind the intro the page
  // cannot scroll yet: the linked beat is remembered and scrolled to once the gate opens.
  const linked = useRef<number | null>(null);
  useEffect(() => {
    const jump = () => {
      const i = BEATS.findIndex((b) => b.id === decodeURIComponent(window.location.hash.slice(1)));
      if (i >= 0 && i !== activeRef.current) go(i, true);
      return i;
    };
    // on load the page is always still inside the intro's fixed wrapper (it cannot scroll yet)
    linked.current = jump();
    window.addEventListener("hashchange", jump);
    return () => window.removeEventListener("hashchange", jump);
  }, [go]);
  // a store subscription, not useStory: re-rendering the whole story for this cost 150 ms
  useEffect(() => story.subscribe(() => {
    if (story.get().gate !== "app" || linked.current == null) return;
    const i = linked.current;
    linked.current = null;
    if (i > 0) requestAnimationFrame(() => go(i, true)); // after the wrapper has left the intro's fixed layout
  }), [go]);

  // Scrolling: the page never scrolls natively between beats. A wheel or swipe gesture steps exactly
  // one beat; inner scrollers (a tall card, the zone table) keep the wheel while they can still
  // scroll in that direction. The only lock is time-based, so nothing can stay stuck.
  useEffect(() => {
    const canScroll = (t: EventTarget | null, dy: number) => {
      for (let el = t as HTMLElement | null; el && el !== document.body; el = el.parentElement) {
        const st = getComputedStyle(el);
        if (!/(auto|scroll)/.test(st.overflowY) || el.scrollHeight <= el.clientHeight + 1) continue;
        if (dy > 0 ? el.scrollTop + el.clientHeight < el.scrollHeight - 1 : el.scrollTop > 0) return true;
      }
      return false;
    };
    // `at` is the input's own timestamp (same clock as performance.now()): an event sent during the
    // lock but handled after it, because the page was busy, still belongs to the locked window
    const step = (dir: number, how: string, at = performance.now()) => {
      const s = input.current;
      s.lastInput = how;
      if (at < s.lock || s.stepped) return;
      s.stepped = true;
      s.acc = 0;
      go(activeRef.current + dir);
    };
    const onWheel = (e: WheelEvent) => {
      const s = input.current;
      const t = e.target as HTMLElement;
      // the intro is still up (or its Enter transition is running, at most 2 s)
      if (!storyInputOpen()) {
        e.preventDefault();
        return;
      }
      // live beat: Ctrl/Cmd + wheel zooms the map (MapLibre handles it); elsewhere it stays browser zoom
      if (e.ctrlKey || e.metaKey) return;
      if (t.closest("select")) return;
      const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaMode === 2 ? e.deltaY * window.innerHeight : e.deltaY;
      if (canScroll(t, dy)) return; // the card or table scrolls itself
      e.preventDefault();
      // gaps are measured on the events' own timestamps: wheel events queued behind a busy frame
      // still belong to the same gesture (trackpad momentum keeps the gaps short)
      if (e.timeStamp - s.last > 300) {
        s.acc = 0;
        // a gesture that starts while a step is still settling is absorbed whole
        s.stepped = e.timeStamp < s.lock;
      }
      s.last = e.timeStamp;
      s.acc += dy;
      s.lastInput = `wheel ${Math.round(dy)} (acc ${Math.round(s.acc)})`;
      if (Math.abs(s.acc) >= 60) step(Math.sign(s.acc), `wheel ${s.acc > 0 ? "down" : "up"}`, e.timeStamp);
    };
    const onTouchStart = (e: TouchEvent) => {
      input.current.touchY = e.touches[0]?.clientY ?? null;
      input.current.stepped = performance.now() < input.current.lock;
    };
    const onTouchMove = (e: TouchEvent) => {
      if (!storyInputOpen()) return;
      const y0 = input.current.touchY;
      const y = e.touches[0]?.clientY;
      if (y0 == null || y == null || (e.target as HTMLElement).closest("[data-map], select, input")) return;
      if (canScroll(e.target, y0 - y)) return;
      e.preventDefault();
      if (Math.abs(y0 - y) >= 60) step(Math.sign(y0 - y), "swipe");
    };
    window.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("touchstart", onTouchStart, { passive: true });
    window.addEventListener("touchmove", onTouchMove, { passive: false });
    return () => {
      window.removeEventListener("wheel", onWheel);
      window.removeEventListener("touchstart", onTouchStart);
      window.removeEventListener("touchmove", onTouchMove);
    };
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
      if (!storyInputOpen()) return; // the intro handles its own keys
      const t = e.target as HTMLElement;
      if (t.closest("input, select, textarea, [role=slider]") || e.metaKey || e.ctrlKey || e.altKey) return;
      const k = e.key;
      input.current.lastInput = `key ${k}`;
      if (k === "ArrowRight" || k === "PageDown" || k === "ArrowDown" || k === " ") go(activeRef.current + 1);
      else if (k === "ArrowLeft" || k === "PageUp" || k === "ArrowUp") go(activeRef.current - 1);
      else if (k === "Home") go(0);
      else if (k === "End") go(BEATS.length - 1);
      else if (k === "p" || k === "P") setCounter((c) => !c);
      else if (k === "m" || k === "M") sound.toggleMute();
      else if (k === "b" || k === "B") sound.toggleMusic();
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
          style={{ background: "radial-gradient(ellipse 70% 75% at 62% 55%, transparent 55%, rgb(5 7 10 / 0.75) 100%)" }}
        />
      </div>

      {/* DOM visuals over the map area */}
      <div className="pointer-events-none fixed top-14 right-0 bottom-0 z-10 hidden lg:block" style={{ left: padLeft }}>
        <AnimatePresence mode="wait">
          {beat.visual && desktop && landed && (
            <motion.div key={beat.id} className="h-full w-full" exit={{ opacity: 0 }} transition={{ duration: animationsOff() ? 0 : 0.25 }}>
              {beat.visual}
            </motion.div>
          )}
        </AnimatePresence>
        <AnimatePresence>
          {beat.overlay && landed && (
            <motion.div key={`ov-${beat.id}`} className="absolute inset-x-0 top-5 flex justify-center" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: animationsOff() ? 0 : 0.25 }}>
              {beat.overlay}
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {/* chapter title card (interstitial beats): fades in while the camera travels */}
      <AnimatePresence>
        {beat.interstitial && desktop && chapterTitle && landed && (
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

      <DebugOverlay active={active} view={view.i} lockUntil={lockUntil} input={input} />

      <TopBar active={active} onChapter={(c) => go(chapterStart(c))} onStep={(d) => go(activeRef.current + d)} />

      {counter && (
        <div className="glass tnum fixed top-[68px] right-5 z-40 rounded-full px-3 py-1 font-mono text-[12px] text-ink-2" data-counter>
          {active + 1} / {BEATS.length}
          {beat.optional && <span className="ml-2 text-amber">optional</span>}
          {BEATS[active + 1]?.optional && <span className="ml-2 text-ink-3">next optional · S skips</span>}
          <button type="button" className="ml-3 text-ink-3 underline decoration-dotted underline-offset-4 hover:text-ink" onClick={replayIntro} data-replay-intro>
            Replay intro
          </button>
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
      <article className={cn("glass rounded-3xl p-6 text-center lg:invisible", !active && "opacity-0")} data-beat={beat.id} data-active={active || undefined}>
        {!desktop && beat.title}
      </article>
    );
  }
  const showPanel = beat.panel && (!beat.panelOnSelect || zoneSel != null);
  return (
    <motion.article
      initial={false}
      // one card at a time: the outgoing card fades out in 150 ms, then the incoming one enters
      animate={{ opacity: active ? 1 : 0, y: active ? 0 : 12 }}
      transition={animationsOff() ? { duration: 0 } : active ? { duration: 0.35, delay: 0.15, ease: [0.16, 1, 0.3, 1] } : { duration: 0.15, ease: "easeIn" }}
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

/** The P overlay's "Replay intro": forget that this tab saw the loader and reload at the start. */
function replayIntro() {
  try {
    window.sessionStorage.removeItem("savior-intro");
  } catch {
    /* storage blocked: the full intro plays anyway */
  }
  const q = new URLSearchParams(window.location.search);
  q.delete("intro");
  // a full reload (not a client navigation): the intro runs from the very start
  window.history.replaceState(null, "", `${window.location.pathname}${q.toString() ? `?${q}` : ""}`);
  window.location.reload();
}

function MusicToggle() {
  const on = useSyncExternalStore(sound.subscribe, sound.musicOn, () => true);
  const available = useSyncExternalStore(sound.subscribe, sound.available, () => true);
  if (!available) return null;
  return (
    <button
      type="button"
      onClick={() => {
        sound.unlock();
        sound.toggleMusic();
      }}
      className={cn("rounded-full p-1.5 hover:text-ink-2", on ? "text-ink-3" : "text-ink-3/40")}
      aria-label={on ? "Music on (B to turn off)" : "Music off (B to turn on)"}
      aria-pressed={on}
      data-music
    >
      <Music className="size-4" />
    </button>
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
          <Mark size={34} className="sm:hidden" />
          <Wordmark size={34} className="hidden sm:inline-flex" />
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
              className={cn("rounded-full px-2.5 py-1 whitespace-nowrap transition-colors sm:px-3", ch === c.id ? "bg-white/10 text-ink shadow-[inset_0_-2px_0_var(--color-brand)]" : "text-ink-3 hover:text-ink-2")}
            >
              {c.label}
            </button>
          ))}
        </nav>
        <MusicToggle />
        <SoundToggle />
      </div>
      <div className="absolute inset-x-0 bottom-0 h-[2px] bg-white/[0.04]">
        <div className="h-full bg-brand transition-[width] duration-500" style={{ width: `${((active + 1) / BEATS.length) * 100}%` }} data-progress />
      </div>
    </header>
  );
}

/** ?debug=1: the active beat, the map's beat, locks and the last input, to diagnose "stuck" reports. */
function DebugOverlay({ active, view, lockUntil, input }: {
  active: number; view: number; lockUntil: React.RefObject<number>;
  input: React.RefObject<{ acc: number; stepped: boolean; lock: number; lastInput: string }>;
}) {
  const ref = useRef<HTMLPreElement>(null);
  const [on] = useState(() => typeof window !== "undefined" && new URLSearchParams(window.location.search).get("debug") === "1");
  useEffect(() => {
    if (!on) return;
    const id = window.setInterval(() => {
      const now = performance.now();
      const s = input.current;
      const settled = (window as unknown as { __saviorSettled?: boolean }).__saviorSettled;
      if (ref.current) {
        ref.current.textContent = [
          `beat     ${active} ${BEATS[active]?.id}`,
          `map      ${view} ${BEATS[view]?.id}${settled ? " (settled)" : " (moving)"}`,
          `observer ${Math.max(0, Math.round(lockUntil.current - now))} ms lock`,
          `input    ${Math.max(0, Math.round(s.lock - now))} ms lock${s.stepped ? ", gesture used" : ""}`,
          `last     ${s.lastInput || "-"}`,
          `scrollY  ${Math.round(window.scrollY)}`,
          `camera   ${document.documentElement.hasAttribute("data-moving") ? "moving" : "still"}`,
        ].join("\n");
      }
    }, 100);
    return () => window.clearInterval(id);
  }, [on, active, view, lockUntil, input]);
  if (!on) return null;
  return <pre ref={ref} className="fixed right-3 bottom-3 z-50 rounded-lg bg-black/80 px-3 py-2 font-mono text-[11px] leading-snug text-[#9ef0b0]" data-debug />;
}
