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

// ------------------------------------------------------------------ background music
// A slow ambient loop: four chords in A minor (Am - F - C - G), 8 s each (a 32 s cycle). Each chord
// is a soft pad (detuned triangles through a low-pass) over a sine bass; a sparse bell note from the
// A minor pentatonic sounds on some 2 s steps, from a fixed pattern so every cycle is the same.
// It plays on its own bus, well under the cues, and ducks further while a story cue sounds.
const CHORD_S = 8;
const CHORDS: { bass: number; pad: number[] }[] = [
  { bass: 110, pad: [220, 261.63, 329.63, 493.88] },       // Am(add9): A2 | A3 C4 E4 B4
  { bass: 87.31, pad: [174.61, 220, 261.63, 329.63] },     // Fmaj7: F2 | F3 A3 C4 E4
  { bass: 65.41, pad: [196, 261.63, 329.63, 293.66] },     // C(add9): C2 | G3 C4 E4 D4
  { bass: 98, pad: [196, 246.94, 293.66, 440] },           // G(add9): G2 | G3 B3 D4 A4
];
const BELLS = [440, 523.25, 587.33, 659.25, 783.99, 880];  // A minor pentatonic, A4-A5
// one cycle of bell steps (4 per chord, 2 s apart): -1 is a rest
const BELL_STEPS = [-1, 3, -1, -1, 2, -1, 4, -1, -1, 1, -1, 3, 0, -1, -1, 2];
/** the music bus level, relative to the master (0.25) */
export const MUSIC_GAIN = 0.4;
const MUSIC_LS_KEY = "savior-music";

function musicChord(o: Out, t: number, i: number) {
  const { ctx, dest } = o;
  const c = CHORDS[i % CHORDS.length];
  const len = CHORD_S + 2.5; // overlaps the next chord while that one fades in
  const lp = ctx.createBiquadFilter();
  lp.type = "lowpass";
  lp.Q.value = 0.5;
  lp.frequency.setValueAtTime(700, t);
  lp.frequency.linearRampToValueAtTime(1100, t + CHORD_S * 0.5);
  lp.frequency.linearRampToValueAtTime(650, t + len);
  const e = ctx.createGain();
  e.gain.setValueAtTime(0.0001, t);
  e.gain.linearRampToValueAtTime(0.11, t + 2.5);
  e.gain.setValueAtTime(0.11, t + CHORD_S - 0.5);
  e.gain.linearRampToValueAtTime(0.0001, t + len);
  lp.connect(e).connect(dest);
  for (const f of c.pad) {
    for (const det of [-7, 6]) {
      const s = ctx.createOscillator();
      s.type = "triangle";
      s.frequency.value = f;
      s.detune.value = det;
      s.connect(lp);
      s.start(t);
      s.stop(t + len + 0.05);
    }
  }
  // the bass: a plain sine under the pad
  const b = ctx.createOscillator();
  b.type = "sine";
  b.frequency.value = c.bass;
  const be = ctx.createGain();
  be.gain.setValueAtTime(0.0001, t);
  be.gain.linearRampToValueAtTime(0.16, t + 1.5);
  be.gain.setValueAtTime(0.16, t + CHORD_S - 0.5);
  be.gain.linearRampToValueAtTime(0.0001, t + len);
  b.connect(be).connect(dest);
  b.start(t);
  b.stop(t + len + 0.05);
  // the bells on this chord's four steps
  for (let k = 0; k < 4; k++) {
    const n = BELL_STEPS[(i % CHORDS.length) * 4 + k];
    if (n < 0) continue;
    const bt = t + k * 2 + 0.4;
    osc(o, "sine", BELLS[n], bt, 2.2, 0.05, undefined, 0.01);
    osc(o, "sine", BELLS[n] * 2, bt, 0.9, 0.012, undefined, 0.01);
  }
}

/** Keep the music scheduled about one chord ahead on a running context. */
function startMusicLoop(c: AudioContext, dest: AudioNode) {
  let i = 0;
  let next = c.currentTime + 0.1;
  const tick = () => {
    // timers are throttled in a hidden tab: skip the chords that were missed, never bunch them up
    if (next < c.currentTime) next = c.currentTime + 0.1;
    while (next < c.currentTime + CHORD_S + 1) {
      musicChord({ ctx: c, dest }, next, i++);
      next += CHORD_S;
    }
  };
  tick();
  window.setInterval(tick, 2000);
}

// ------------------------------------------------------------------ the live engine
let ctx: AudioContext | null = null;
let master: GainNode | null = null;
let uiBus: GainNode | null = null;
let storyBus: GainNode | null = null;
let musicBus: GainNode | null = null;
let musicStarted = false;
let muted = false;
let musicOn = true;
let disabled = false;
const active: { end: number; story: boolean }[] = [];
const listeners = new Set<() => void>();
let lastCount = 0;

if (typeof window !== "undefined") {
  const q = new URLSearchParams(window.location.search);
  disabled = q.get("mute") === "1" || typeof window.AudioContext === "undefined";
  try {
    muted = window.localStorage.getItem(LS_KEY) === "1";
    musicOn = window.localStorage.getItem(MUSIC_LS_KEY) !== "0";
  } catch {
    muted = false;
  }
  if (q.get("music") === "0") musicOn = false;
}

/** The music bus follows the music toggle and the tab's visibility (it fades, it never cuts). */
function syncMusic(fade = 1.5) {
  if (!ctx || !musicBus) return;
  const want = musicOn && !document.hidden ? MUSIC_GAIN : 0;
  if (want > 0 && !musicStarted) {
    musicStarted = true;
    startMusicLoop(ctx, musicBus);
  }
  musicBus.gain.cancelScheduledValues(ctx.currentTime);
  musicBus.gain.setTargetAtTime(want, ctx.currentTime, fade / 3);
}

const reducedMotion = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export const sound = {
  /** sound is possible here (not ?mute=1, Web Audio present) */
  available: () => !disabled,
  muted: () => muted || disabled,
  /** the background music is on (it is still silent while everything is muted) */
  musicOn: () => musicOn && !disabled,
  subscribe(l: () => void) {
    listeners.add(l);
    return () => void listeners.delete(l);
  },
  /** create / resume the context on the first gesture; the music fades in from here */
  unlock() {
    if (disabled) return;
    if (!ctx) {
      ctx = new AudioContext();
      master = ctx.createGain();
      master.gain.value = muted ? 0 : MASTER;
      master.connect(ctx.destination);
      uiBus = ctx.createGain();
      storyBus = ctx.createGain();
      musicBus = ctx.createGain();
      musicBus.gain.value = 0;
      uiBus.connect(master);
      storyBus.connect(master);
      musicBus.connect(master);
      syncMusic(4);
      document.addEventListener("visibilitychange", () => syncMusic(document.hidden ? 0.6 : 2));
    }
    if (ctx.state === "suspended") void ctx.resume();
  },
  /** B: background music on or off (stored in localStorage; M still mutes everything) */
  toggleMusic() {
    musicOn = !musicOn;
    try {
      window.localStorage.setItem(MUSIC_LS_KEY, musicOn ? "1" : "0");
    } catch {
      /* private mode: the toggle still works for this visit */
    }
    syncMusic(musicOn ? 2 : 0.8);
    listeners.forEach((l) => l());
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
      // duck UI sounds and the music under story cues
      uiBus.gain.setTargetAtTime(0.35, now, 0.04);
      uiBus.gain.setTargetAtTime(1, now + len, 0.15);
      if (musicBus && musicOn && !document.hidden) {
        musicBus.gain.cancelScheduledValues(now);
        musicBus.gain.setTargetAtTime(MUSIC_GAIN * 0.45, now, 0.08);
        musicBus.gain.setTargetAtTime(MUSIC_GAIN, now + len, 0.5);
      }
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
  return { wav: toWav((await off.startRendering()).getChannelData(0), sr), cues };
}

/** Render one full cycle of the background music (32 s, plus the last chord's tail) at its playing
 *  level into a WAV, with its peak and RMS, for review and for balancing against the cues. */
export async function renderMusic(): Promise<{ wav: string; seconds: number; peak: number; rms: number }> {
  const sr = 44100;
  const seconds = CHORDS.length * CHORD_S + 3;
  const off = new OfflineAudioContext(1, Math.ceil(seconds * sr), sr);
  const m = off.createGain();
  m.gain.value = MASTER * MUSIC_GAIN;
  m.connect(off.destination);
  for (let i = 0; i < CHORDS.length; i++) musicChord({ ctx: off, dest: m }, 0.1 + i * CHORD_S, i);
  const pcm = (await off.startRendering()).getChannelData(0);
  let peak = 0, sq = 0;
  for (const x of pcm) {
    peak = Math.max(peak, Math.abs(x));
    sq += x * x;
  }
  return { wav: toWav(pcm, sr), seconds, peak: +peak.toFixed(4), rms: +Math.sqrt(sq / pcm.length).toFixed(4) };
}

function toWav(pcm: Float32Array, sr: number): string {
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
  return btoa(bin);
}

if (typeof window !== "undefined") {
  (window as unknown as { __saviorSound?: unknown }).__saviorSound = {
    sound, renderCueSheet, renderMusic,
    /** read-only levels for the checks: context state and the master and music bus gains */
    levels: () => ({ ctx: ctx?.state ?? null, master: master?.gain.value ?? null, music: musicBus?.gain.value ?? null, musicStarted }),
  };
}
