// The intro's animation toolkit (ported from the prototype): Web Animations through refs, and rAF
// tweens that set CSS variables. `fast` finishes everything at once (Esc / skip, or a reload that
// already saw the loader), so every promise below still resolves in order.

export type Ease = (t: number) => number;
export const E: Record<"out" | "io" | "in", Ease> = {
  out: (t) => 1 - Math.pow(1 - t, 3),
  io: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
  in: (t) => t * t * t,
};
export const EASE_OUT = "cubic-bezier(.16,1,.3,1)";

export class Timeline {
  fast = false;
  private live = new Set<Animation>();
  private timers = new Set<number>();
  private stopped = false;

  /** Element.animate with fill both; finished at once in fast mode. */
  A(el: Element | null | undefined, kf: Keyframe[], o: KeyframeAnimationOptions = {}): Animation | null {
    if (!el || this.stopped) return null;
    const a = el.animate(kf, { fill: "both", easing: EASE_OUT, ...o });
    this.live.add(a);
    a.finished.then(() => this.live.delete(a), () => this.live.delete(a));
    if (this.fast) a.finish();
    return a;
  }

  /** rAF tween of fn(ease(t)) over dur ms after delay ms. */
  tween(dur: number, delay: number, ease: Ease, fn: (v: number) => void): Promise<void> {
    return new Promise((res) => {
      const t0 = performance.now() + delay;
      const f = (now: number) => {
        if (this.stopped) return res();
        const t = this.fast ? 1 : Math.min(1, Math.max(0, (now - t0) / dur));
        fn(ease(t));
        if (t < 1) requestAnimationFrame(f);
        else res();
      };
      f(performance.now());
    });
  }

  wait(ms: number): Promise<void> {
    return new Promise((res) => {
      const t0 = performance.now();
      const f = (n: number) => (this.fast || this.stopped || n - t0 >= ms ? res() : requestAnimationFrame(f));
      f(t0);
    });
  }

  /** setTimeout for sound cues: dropped in fast mode (a skipped timeline must not fire every
   *  pending cue at once) and never after stop(). */
  after(ms: number, fn: () => void) {
    if (this.fast) return;
    const id = window.setTimeout(() => {
      this.timers.delete(id);
      if (!this.stopped) fn();
    }, ms);
    this.timers.add(id);
  }

  /** Finish every running animation now (the timeline keeps its order). */
  finishAll() {
    this.fast = true;
    this.live.forEach((a) => a.finish());
    this.timers.forEach((id) => window.clearTimeout(id));
    this.timers.clear();
  }

  stop() {
    this.stopped = true;
    this.timers.forEach((id) => window.clearTimeout(id));
    this.timers.clear();
  }
}

export const done = (as: (Animation | null)[]) => Promise.all(as.map((a) => a?.finished.catch(() => {}))).then(() => {});
