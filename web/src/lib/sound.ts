// Procedural sound for the story: Web Audio oscillators, filtered noise and envelopes only (no
// audio files, so it works offline and needs no licences). One AudioContext, one master gain.
// UI cues (ticks, whooshes, count-ups, pops) duck under story cues; at most two cues sound at once.
//
// On by default; the browser only allows audio after a user gesture, so the context is created on
// the first key press or click (`unlock`). `M` toggles mute (stored in localStorage), `?mute=1`
// disables sound entirely (Playwright). With prefers-reduced-motion the whooshes are dropped.
// Every cue, trigger and gain is listed in web/SOUND.md.

export type Cue =
  | "tick" | "whoosh" | "swell" | "count" | "countEnd" | "radar" | "water"
  | "stop" | "chime" | "cutoff" | "rumble" | "move" | "pop"
  // the intro: a scan line, the reticle lock-on, the wordmark sheen, the story arriving
  | "scan" | "lock" | "shimmer" | "arrive";

/** Relative gain of each cue (the master is 0.25). Tuned for a projector room. */
export const CUE_GAIN: Record<Cue, number> = {
  tick: 0.32, whoosh: 0.5, swell: 0.5, count: 0.22, countEnd: 0.32, radar: 0.45, water: 0.95,
  stop: 0.6, chime: 0.5, cutoff: 0.5, rumble: 0.75, move: 0.45, pop: 0.3,
  scan: 0.4, lock: 0.3, shimmer: 0.3, arrive: 0.5,
};
const STORY_CUES = new Set<Cue>(["swell", "radar", "water", "stop", "chime", "cutoff", "rumble", "move"]);
const SHORT_CUES = new Set<Cue>(["tick", "count", "countEnd", "pop", "lock"]);
const MASTER = 0.25;
const MAX_CUE_S = 2.5;
const LS_KEY = "savior-muted";

type Out = { ctx: BaseAudioContext; dest: AudioNode };
interface Opts { dur?: number; gain?: number }

// ------------------------------------------------------------------ building blocks
const noiseCache = new WeakMap<BaseAudioContext, AudioBuffer>();
function noise(ctx: BaseAudioContext): AudioBuffer {
  let b = noiseCache.get(ctx);
  if (!b) {
    b = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
    const d = b.getChannelData(0);
    let seed = 12345;
    for (let i = 0; i < d.length; i++) {
      seed = (seed * 1103515245 + 12345) & 0x7fffffff; // deterministic noise: the WAV render is reproducible
      d[i] = (seed / 0x3fffffff - 1) * 0.9;
    }
    noiseCache.set(ctx, b);
  }
  return b;
}

function env(ctx: BaseAudioContext, t: number, peak: number, attack: number, hold: number, release: number): GainNode {
  const g = ctx.createGain();
  const p = Math.max(0.0002, peak);
  g.gain.setValueAtTime(0.0001, t);
  g.gain.exponentialRampToValueAtTime(p, t + attack);
  g.gain.setValueAtTime(p, t + attack + hold);
  g.gain.exponentialRampToValueAtTime(0.0001, t + attack + hold + release);
  return g;
}

function osc(o: Out, type: OscillatorType, f0: number, t: number, dur: number, peak: number, f1?: number, attack = 0.005) {
  const { ctx, dest } = o;
  const s = ctx.createOscillator();
  s.type = type;
  s.frequency.setValueAtTime(f0, t);
  if (f1) s.frequency.exponentialRampToValueAtTime(f1, t + dur);
  const g = env(ctx, t, peak, attack, 0, Math.max(0.01, dur - attack));
  s.connect(g).connect(dest);
  s.start(t);
  s.stop(t + dur + 0.05);
}

function noiseBurst(o: Out, t: number, dur: number, peak: number, filter: BiquadFilterType, f0: number, f1?: number, q = 1, attack = 0.002, hold = 0) {
  const { ctx, dest } = o;
  const src = ctx.createBufferSource();
  src.buffer = noise(ctx);
  src.loop = true;
  const bq = ctx.createBiquadFilter();
  bq.type = filter;
  bq.Q.value = q;
  bq.frequency.setValueAtTime(f0, t);
  if (f1) bq.frequency.exponentialRampToValueAtTime(f1, t + dur);
  const g = env(ctx, t, peak, attack, hold, Math.max(0.01, dur - attack - hold));
  src.connect(bq).connect(g).connect(dest);
  src.start(t, 0.37);
  src.stop(t + dur + 0.05);
}

// ------------------------------------------------------------------ the cues (each returns its length, s)
const BUILD: Record<Cue, (o: Out, t: number, g: number, x: Opts) => number> = {
  // 25 ms soft filtered click
  tick: (o, t, g) => (noiseBurst(o, t, 0.025, g, "bandpass", 3200, undefined, 1.4, 0.001), 0.03),
  // band-passed noise sweep, as long as the camera flight
  whoosh: (o, t, g, x) => {
    const d = Math.min(MAX_CUE_S, Math.max(0.5, x.dur ?? 1.6));
    const { ctx, dest } = o;
    const src = ctx.createBufferSource();
    src.buffer = noise(ctx);
    src.loop = true;
    const bq = ctx.createBiquadFilter();
    bq.type = "bandpass";
    bq.Q.value = 0.9;
    bq.frequency.setValueAtTime(320, t);
    bq.frequency.exponentialRampToValueAtTime(1900, t + d * 0.45);
    bq.frequency.exponentialRampToValueAtTime(520, t + d);
    const e = ctx.createGain();
    e.gain.setValueAtTime(0.0001, t);
    e.gain.exponentialRampToValueAtTime(Math.max(0.0002, g), t + d * 0.45);
    e.gain.exponentialRampToValueAtTime(0.0001, t + d);
    src.connect(bq).connect(e).connect(dest);
    src.start(t, 0.11);
    src.stop(t + d + 0.05);
    return d;
  },
  // slow rising filtered pad, 1.5 s
  swell: (o, t, g) => {
    const { ctx, dest } = o;
    const lp = ctx.createBiquadFilter();
    lp.type = "lowpass";
    lp.Q.value = 0.7;
    lp.frequency.setValueAtTime(260, t);
    lp.frequency.exponentialRampToValueAtTime(1600, t + 1.2);
    const e = ctx.createGain();
    e.gain.setValueAtTime(0.0001, t);
    e.gain.exponentialRampToValueAtTime(g * 0.4, t + 1.0); // three tones sum: keep the peak with the others
    e.gain.exponentialRampToValueAtTime(0.0001, t + 1.5);
    lp.connect(e).connect(dest);
    for (const [f, det] of [[220, -6], [329.6, 5], [440, 0]] as const) {
      const s = ctx.createOscillator();
      s.type = "triangle";
      s.frequency.value = f;
      s.detune.value = det;
      s.connect(lp);
      s.start(t);
      s.stop(t + 1.55);
    }
    return 1.5;
  },
  // soft ticks while a big number counts up; the last one is brighter
  count: (o, t, g) => (osc(o, "sine", 1500, t, 0.02, g), 0.025),
  countEnd: (o, t, g) => (osc(o, "sine", 2100, t, 0.07, g), osc(o, "sine", 3150, t, 0.06, g * 0.4), 0.08),
  // short sine chirp and a faint ping (radar / satellite swipes)
  radar: (o, t, g) => (osc(o, "sine", 620, t, 0.32, g, 1900, 0.01), osc(o, "sine", 2400, t + 0.42, 0.6, g * 0.35, undefined, 0.004), 1.05),
  // gentle low-passed noise swell (water layers appear)
  water: (o, t, g) => (noiseBurst(o, t, 1.2, g, "lowpass", 380, 720, 0.6, 0.45, 0.15), 1.2),
  // low two-tone falling blip (a hazard-blind vehicle stops)
  stop: (o, t, g) => (osc(o, "triangle", 520, t, 0.13, g), osc(o, "triangle", 370, t + 0.15, 0.22, g), 0.4),
  // two-note rising chime (a S.A.V.I.O.R vehicle reaches the safe point)
  chime: (o, t, g) => {
    for (const [f, dt] of [[784, 0], [1046.5, 0.14]] as const) {
      osc(o, "sine", f, t + dt, 0.7, g);
      osc(o, "sine", f * 2, t + dt, 0.35, g * 0.18);
    }
    return 0.9;
  },
  // soft double siren blip (cut-off zone)
  cutoff: (o, t, g) => (osc(o, "triangle", 760, t, 0.2, g, 540), osc(o, "triangle", 760, t + 0.3, 0.2, g, 540), 0.55),
  // low noise and a sub sine, fading over 1.5 s (debris runout)
  rumble: (o, t, g) => (noiseBurst(o, t, 1.5, g, "lowpass", 150, 90, 0.8, 0.12, 0.2), osc(o, "sine", 46, t, 1.5, g * 0.8, 38, 0.15), 1.5),
  // safe point moves: a small whoosh (dropped with reduced motion) and a chime
  move: (o, t, g, x) => {
    if (!x.dur) BUILD.whoosh(o, t, g * 0.7, { dur: 0.6 });
    BUILD.chime(o, t + 0.5, g, {});
    return 1.4;
  },
  // soft pop (each 28-event dot)
  pop: (o, t, g) => (osc(o, "sine", 900, t, 0.07, g, 320, 0.003), 0.08),
  // intro: band-passed noise rising 900 -> 3200 Hz as the scan line passes the emblem
  scan: (o, t, g) => (noiseBurst(o, t, 0.7, g, "bandpass", 900, 3200, 0.9, 0.3), 0.7),
  // intro: two short square blips, 880 then 1320 Hz (the reticle locks on)
  lock: (o, t, g) => (osc(o, "square", 880, t, 0.09, g), osc(o, "square", 1320, t + 0.11, 0.14, g * 0.85), 0.26),
  // intro: two high sines gliding up (the metal sheen on the wordmark)
  shimmer: (o, t, g) => (osc(o, "sine", 2600, t, 0.5, g, 3400), osc(o, "sine", 1950, t, 0.6, g * 0.8, 2600), 0.6),
  // intro: C5 then G5 (the story appears after the Enter transition)
  arrive: (o, t, g) => (osc(o, "sine", 523.25, t, 0.5, g), osc(o, "sine", 784, t + 0.09, 0.7, g * 0.85), 0.8),
};

// ------------------------------------------------------------------ the live engine
let ctx: AudioContext | null = null;
let master: GainNode | null = null;
let uiBus: GainNode | null = null;
let storyBus: GainNode | null = null;
let muted = false;
let disabled = false;
const active: { end: number; story: boolean }[] = [];
const listeners = new Set<() => void>();
let lastCount = 0;

if (typeof window !== "undefined") {
  disabled = new URLSearchParams(window.location.search).get("mute") === "1" || typeof window.AudioContext === "undefined";
  try {
    muted = window.localStorage.getItem(LS_KEY) === "1";
  } catch {
    muted = false;
  }
}

const reducedMotion = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export const sound = {
  /** sound is possible here (not ?mute=1, Web Audio present) */
  available: () => !disabled,
  muted: () => muted || disabled,
  subscribe(l: () => void) {
    listeners.add(l);
    return () => void listeners.delete(l);
  },
  /** create / resume the context on the first gesture */
  unlock() {
    if (disabled) return;
    if (!ctx) {
      ctx = new AudioContext();
      master = ctx.createGain();
      master.gain.value = muted ? 0 : MASTER;
      master.connect(ctx.destination);
      uiBus = ctx.createGain();
      storyBus = ctx.createGain();
      uiBus.connect(master);
      storyBus.connect(master);
    }
    if (ctx.state === "suspended") void ctx.resume();
  },
  toggleMute() {
    muted = !muted;
    try {
      window.localStorage.setItem(LS_KEY, muted ? "1" : "0");
    } catch {
      /* private mode: the toggle still works for this visit */
    }
    if (ctx && master) master.gain.setTargetAtTime(muted ? 0 : MASTER, ctx.currentTime, 0.05);
    listeners.forEach((l) => l());
  },
  play(cue: Cue, o: Opts = {}) {
    if (disabled || muted || !ctx || !uiBus || !storyBus || ctx.state !== "running") return;
    if (cue === "whoosh" && reducedMotion()) return;
    const now = ctx.currentTime;
    if (cue === "count") {
      if (now - lastCount < 1 / 12) return; // at most 12 ticks a second
      lastCount = now;
    }
    for (let i = active.length - 1; i >= 0; i--) if (active[i].end <= now) active.splice(i, 1);
    const story = STORY_CUES.has(cue);
    const short = SHORT_CUES.has(cue);
    if (active.length >= 2 && !short) {
      if (!story || active.every((a) => a.story)) return; // two cues already sounding
      active.splice(active.findIndex((a) => !a.story), 1);
    }
    const bus = story ? storyBus : uiBus;
    const x = reducedMotion() && cue === "move" ? { ...o, dur: 1 } : o;
    const len = BUILD[cue]({ ctx, dest: bus }, now + 0.005, CUE_GAIN[cue] * (o.gain ?? 1), x);
    if (!short) active.push({ end: now + len, story });
    if (story) {
      // duck UI sounds under story cues
      uiBus.gain.setTargetAtTime(0.35, now, 0.04);
      uiBus.gain.setTargetAtTime(1, now + len, 0.15);
    }
  },
};

// ------------------------------------------------------------------ offline audio check
const LENS: Record<Cue, number> = {
  tick: 0.03, whoosh: 1.6, swell: 1.5, count: 0.025, countEnd: 0.08, radar: 1.05, water: 1.2, stop: 0.4, chime: 0.9,
  cutoff: 0.55, rumble: 1.5, move: 1.4, pop: 0.08, scan: 0.7, lock: 0.26, shimmer: 0.6, arrive: 0.8,
};

/** Render every cue in sequence into a 16-bit mono WAV (base64), for review without the page. */
export async function renderCueSheet(): Promise<{ wav: string; cues: { cue: Cue; at: number; dur: number; gain: number }[] }> {
  const order: [Cue, Opts][] = [
    ["tick", {}], ["whoosh", { dur: 1.6 }], ["swell", {}], ["count", {}], ["count", {}], ["count", {}], ["count", {}],
    ["countEnd", {}], ["radar", {}], ["water", {}], ["stop", {}], ["chime", {}], ["cutoff", {}], ["rumble", {}],
    ["move", {}], ["pop", {}], ["pop", {}], ["pop", {}], ["scan", {}], ["lock", {}], ["shimmer", {}], ["arrive", {}],
  ];
  const gap = (c: Cue) => (c === "count" || c === "pop" ? 0.09 : 0.7);
  const total = order.reduce((a, [c]) => a + LENS[c] + gap(c), 0.3) + 0.6;
  const sr = 44100;
  const off = new OfflineAudioContext(1, Math.ceil(total * sr), sr);
  const m = off.createGain();
  m.gain.value = MASTER;
  m.connect(off.destination);
  let t = 0.3;
  const cues: { cue: Cue; at: number; dur: number; gain: number }[] = [];
  for (const [c, o] of order) {
    const d = BUILD[c]({ ctx: off, dest: m }, t, CUE_GAIN[c], o);
    cues.push({ cue: c, at: +t.toFixed(3), dur: +d.toFixed(3), gain: +(CUE_GAIN[c] * MASTER).toFixed(3) });
    t += d + gap(c);
  }
  const pcm = (await off.startRendering()).getChannelData(0);
  const bytes = new Uint8Array(44 + pcm.length * 2);
  const v = new DataView(bytes.buffer);
  const str = (at: number, s: string) => [...s].forEach((ch, i) => v.setUint8(at + i, ch.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + pcm.length * 2, true); str(8, "WAVE"); str(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true);
  v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, "data");
  v.setUint32(40, pcm.length * 2, true);
  for (let i = 0; i < pcm.length; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, pcm[i])) * 0x7fff, true);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return { wav: btoa(bin), cues };
}

if (typeof window !== "undefined") (window as unknown as { __saviorSound?: unknown }).__saviorSound = { sound, renderCueSheet };
