"use client";
// The intro in front of the story: loading (the logo motion graphic + the real loading bar) ->
// start (the start page) -> entering (the Enter transition into the map) -> app.
//
// The story mounts from the start underneath, hidden (opacity 0, pointer-events none, aria-hidden,
// inert, fixed to the viewport so the reveal's scale and blur act on one screen), so the map and
// its data load behind the loader. The loader leaves when the motion graphic has played (~3.9 s)
// AND the preload manifest is complete; after 20 s a quiet "Continue anyway" appears. Esc / skip
// finishes the animations at once (still waiting for the manifest). ?intro=0 or ?static goes
// straight to the story; a reload in the same tab (sessionStorage) shows the start page without
// the long loader animation.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type ReactNode, type RefObject } from "react";
import { story, useStory, type Gate } from "@/lib/core";
import { sound } from "@/lib/sound";
import { Timeline } from "./anim";
import LogoMotion, { emptyEls, playLogo, type LogoEls } from "./LogoMotion";
import StartPage from "./StartPage";
import TopoBackground from "./TopoBackground";
import { enter } from "./enterTransition";
import { runManifest } from "./preload";

const SEEN = "savior-intro";
const setGate = (gate: Gate) => story.set({ gate, gateAt: performance.now() });
const ss = {
  get: (k: string) => { try { return window.sessionStorage.getItem(k); } catch { return null; } },
  set: (k: string, v: string) => { try { window.sessionStorage.setItem(k, v); } catch { /* storage blocked: the full intro plays again */ } },
};

export default function IntroGate({ children }: { children: ReactNode }) {
  const gate = useStory((s) => s.gate);
  // the overlay stays up until the Enter transition has finished (its brackets fade over the story)
  const [entering, setEntering] = useState<"no" | "running" | "done">("no");
  const overlay = gate !== "app" || entering === "running";
  const [revealed, setRevealed] = useState(false);
  const [late, setLate] = useState(false);
  const els = useRef<LogoEls>(emptyEls());
  const canvas = useRef<HTMLCanvasElement | null>(null);
  const start = useRef<HTMLElement | null>(null);
  const btn = useRef<HTMLButtonElement | null>(null);
  const soundBtn = useRef<HTMLButtonElement | null>(null);
  const lens = useRef<HTMLDivElement | null>(null);
  const stage = useRef<HTMLDivElement | null>(null);
  const app = useRef<HTMLDivElement | null>(null);
  const prog = useRef<HTMLDivElement | null>(null);
  const bar = useRef<HTMLElement | null>(null);
  const ptask = useRef<HTMLSpanElement | null>(null);
  const ppct = useRef<HTMLSpanElement | null>(null);
  const skip = useRef<HTMLButtonElement | null>(null);
  const tl = useRef<Timeline | null>(null);
  const goOn = useRef<() => void>(() => {});
  const reduced = useRef(false);

  /** loader -> start page (the prototype's toStart) */
  const toStart = useCallback(async (t: Timeline) => {
    const rm = reduced.current;
    setGate("start");
    ss.set(SEEN, "seen");
    t.A(prog.current, [{ opacity: 1 }, { opacity: 0, transform: "translate(-50%,8px)" }], { duration: 350 });
    t.A(skip.current, [{ opacity: 0.8 }, { opacity: 0 }], { duration: 300 });
    t.A(canvas.current, [{ opacity: 0, transform: "scale(1.12)" }, { opacity: 1, transform: "scale(1)" }], { duration: rm ? 400 : 2200 });
    const up = Math.min(window.innerHeight * 0.27, window.innerHeight / 2 - 90);
    const to = `translate(-50%,calc(-50% - ${up}px)) scale(.6)`;
    t.A(els.current.wrap, [{ transform: rm ? to : "translate(-50%,-50%)" }, { transform: to }], { duration: rm ? 1 : 1300, easing: "cubic-bezier(.65,0,.15,1)" });
    [...(start.current?.querySelectorAll(".S") ?? [])].forEach((el, i) =>
      t.A(el, [{ opacity: 0, transform: "translateY(18px)", filter: "blur(6px)" }, { opacity: 1, transform: "none", filter: "blur(0)" }], { duration: rm ? 300 : 900, delay: rm ? 0 : 520 + i * 95 }));
    t.A(soundBtn.current, [{ opacity: 0 }, { opacity: 1 }], { duration: 600, delay: rm ? 0 : 1100 });
    await t.wait(rm ? 300 : 900);
    btn.current?.focus({ preventScroll: true });
  }, []);

  // decide before the first paint: skip the intro, or run it
  useLayoutEffect(() => {
    const q = new URLSearchParams(window.location.search);
    if (q.get("intro") === "0" || q.has("static")) {
      setGate("app"); // the store, not React state: the overlay follows the gate
      return;
    }
    reduced.current = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const t = (tl.current = new Timeline());
    if (ss.get(SEEN) === "seen") t.fast = true; // a reload during the review: no long loader animation
    const signal = { cancelled: false };
    let alive = true;
    (async () => {
      t.A(prog.current, [{ opacity: 0 }, { opacity: 1 }], { duration: reduced.current ? 400 : 600, delay: reduced.current ? 0 : 300 });
      if (!reduced.current) t.A(skip.current, [{ opacity: 0 }, { opacity: 0.8 }], { duration: 600, delay: 1200 });
      const loaded = runManifest((p) => {
        // DOM writes every frame, not React state
        if (bar.current) bar.current.style.transform = `scaleX(${p.pct / 100})`;
        if (ppct.current) ppct.current.textContent = `${Math.round(p.pct)}%`;
        if (ptask.current) ptask.current.textContent = p.label;
      }, signal);
      const lateTimer = window.setTimeout(() => alive && setLate(true), 20000);
      const anyway = new Promise<void>((r) => (goOn.current = r));
      await Promise.race([Promise.all([playLogo(t, els.current, { reduced: reduced.current, sfx: (cue) => sound.play(cue) }), loaded]), anyway]);
      window.clearTimeout(lateTimer);
      if (!alive) return;
      t.fast = false;
      await toStart(t);
    })();
    return () => {
      alive = false;
      signal.cancelled = true;
      t.stop();
    };
  }, [toStart]);

  const doEnter = useCallback(() => {
    if (story.get().gate !== "start") return;
    sound.unlock();
    setGate("entering");
    setEntering("running");
    const t = new Timeline();
    tl.current = t;
    void enter(t, {
      logo: els.current, start: start.current, soundBtn: soundBtn.current, canvas: canvas.current, lens: lens.current, stage: stage.current, app: app.current,
    }, {
      reduced: reduced.current,
      // the canvas blur was over the frame budget (Enter transition p95 151-266 ms with it, 51 ms
      // without, headed on the review laptop): dropped, the emblem keeps its blur
      canvasBlur: false,
      sfx: (cue) => (cue === "whoosh" ? sound.play("whoosh", { dur: 1.1 }) : sound.play(cue)),
      onReveal: () => {
        setRevealed(true);
        // the map's hero flight starts with the reveal (StoryMap listens; no MapLibre import here)
        window.dispatchEvent(new CustomEvent("savior:intro-flight"));
      },
      onRevealed: () => {
        setGate("app");
        app.current?.focus({ preventScroll: true });
        window.dispatchEvent(new CustomEvent("savior:entered"));
      },
    }).then(() => setEntering("done"));
  }, []);

  // the story is up: its wrapper drops the reveal's transform and filter (they would make the
  // fixed map and top bar move with the page)
  useLayoutEffect(() => {
    if (gate !== "app" || !app.current) return;
    app.current.getAnimations().forEach((a) => a.cancel());
  }, [gate]);

  // keys while the intro is up (the story ignores them until the gate opens)
  useEffect(() => {
    if (!overlay) return;
    const onKey = (e: KeyboardEvent) => {
      const g = story.get().gate;
      if (g === "app") return;
      if (e.key === "Escape" && g === "loading") tl.current?.finishAll();
      else if ((e.key === "Enter" || e.key === " ") && g === "start") {
        e.preventDefault();
        doEnter();
      } else if (e.key === "m" || e.key === "M") {
        sound.unlock();
        sound.toggleMute();
      } else if (e.key === "b" || e.key === "B") {
        sound.unlock();
        sound.toggleMusic();
      } else if (e.key === "f" || e.key === "F") {
        if (document.fullscreenElement) void document.exitFullscreen();
        else void document.documentElement.requestFullscreen?.().catch(() => {});
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [overlay, doEnter]);

  const hidden = gate !== "app";
  return (
    <>
      <div
        ref={app}
        className={hidden ? "intro-app-hidden" : undefined}
        aria-hidden={hidden || undefined}
        inert={gate === "loading" || gate === "start" ? true : undefined}
        tabIndex={-1}
        data-intro-app={gate}
      >
        {children}
      </div>
      {overlay && (
        <div className="intro" data-gate={gate} data-loader={gate === "loading" || gate === "start" || (gate === "entering" && !revealed) ? "" : undefined}
          style={gate === "entering" ? { pointerEvents: "none" } : undefined}>
          <TopoBackground on={gate !== "loading"} canvasRef={canvas} />
          <div className="intro-grain" aria-hidden />
          <div className="intro-vignette" aria-hidden />
          <div className="intro-stage" ref={stage}>
            <LogoMotion els={els} />
            <div className="intro-progress" ref={prog} aria-live="polite" data-intro-progress>
              <div className="intro-bar"><i ref={bar} /></div>
              <div className="intro-pmeta"><span ref={ptask}>Initialising</span><span ref={ppct}>0%</span></div>
              {late && gate === "loading" && (
                <button type="button" className="intro-anyway" onClick={() => goOn.current()} data-intro-anyway>Continue anyway</button>
              )}
            </div>
            <StartPage onEnter={doEnter} buttonRef={btn} rootRef={start} on={gate === "start"} />
          </div>
          {gate === "loading" && (
            <button type="button" ref={skip} className="intro-skip" onClick={() => tl.current?.finishAll()} data-intro-skip>Esc · skip</button>
          )}
          <SoundButton btnRef={soundBtn} />
          <div className="intro-lens" ref={lens} aria-hidden />
        </div>
      )}
    </>
  );
}

function SoundButton({ btnRef }: { btnRef: RefObject<HTMLButtonElement | null> }) {
  const muted = useSyncExternalStore(sound.subscribe, sound.muted, () => true);
  const available = useSyncExternalStore(sound.subscribe, sound.available, () => true);
  if (!available) return null;
  return (
    <button type="button" ref={btnRef} className="intro-sound" aria-label={muted ? "Sound off (M to turn on)" : "Sound on (M to mute)"} aria-pressed={!muted}
      onClick={() => { sound.unlock(); sound.toggleMute(); }}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
        <path d="M4 9v6h4l5 4V5L8 9H4z" />
        <path d="M16 9a4 4 0 0 1 0 6" style={{ opacity: muted ? 0 : 1 }} />
        <path d="M18.5 6.5a8 8 0 0 1 0 11" style={{ opacity: muted ? 0 : 1 }} />
      </svg>
      <span>{muted ? "Sound off" : "Sound on"}</span>
    </button>
  );
}
