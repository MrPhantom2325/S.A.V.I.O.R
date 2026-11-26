// The Enter transition (the prototype's enter()), handing off into the real map: the start page
// drops away, the four logo brackets fly to the corners of the map frame (below the 56 px top bar),
// the emblem dives into the reticle while the contour background rushes past, a soft lens bloom;
// at 1.05 s the story resolves out of the blur and the map starts its hero flight at the same
// moment, so the dive continues into the map's own movement. The brackets hold 0.6 s, then fade.
import { done, type Timeline } from "./anim";
import type { LayerId, LogoEls } from "./LogoMotion";

export interface EnterEls {
  logo: LogoEls;
  start: HTMLElement | null;
  soundBtn: HTMLElement | null;
  canvas: HTMLCanvasElement | null;
  lens: HTMLDivElement | null;
  stage: HTMLElement | null;
  app: HTMLElement | null;
}

export interface EnterHooks {
  reduced: boolean;
  /** blur the contour canvas as it rushes past (the first thing to drop if over the frame budget) */
  canvasBlur: boolean;
  sfx: (cue: "whoosh" | "tick" | "arrive") => void;
  /** the story starts to appear: start the map's hero flight */
  onReveal: () => void;
  /** the story has fully appeared (input opens); the brackets may still be fading */
  onRevealed: () => void;
}

const TOP_BAR = 56;

export async function enter(tl: Timeline, el: EnterEls, h: EnterHooks): Promise<void> {
  h.sfx("whoosh");
  const start = el.start;
  start?.classList.remove("on");
  if (h.reduced) {
    // reduced motion: a 400 ms cross-fade, no dive and no bracket flight
    h.onReveal();
    await done([
      tl.A(el.stage, [{ opacity: 1 }, { opacity: 0 }], { duration: 400 }),
      tl.A(el.canvas, [{ opacity: 1 }, { opacity: 0 }], { duration: 400 }),
      tl.A(el.app, [{ opacity: 0 }, { opacity: 1 }], { duration: 400 }),
    ]);
    h.onRevealed();
    return;
  }

  // content drops away
  [...(start?.querySelectorAll(".S") ?? [])].reverse().forEach((s, i) =>
    tl.A(s, [{ opacity: 1, transform: "none", filter: "blur(0)" }, { opacity: 0, transform: "translateY(14px)", filter: "blur(4px)" }],
      { duration: 380, delay: i * 35, easing: "cubic-bezier(.4,0,1,1)" }));
  tl.A(el.soundBtn, [{ opacity: 1 }, { opacity: 0 }], { duration: 300 });
  const L = el.logo.layer;
  for (const k of ["word", "peak", "sub1", "sub2", "lineL", "lineR"] as LayerId[]) {
    tl.A(L[k], [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-18%)" }], { duration: 420, delay: 80, easing: "cubic-bezier(.4,0,1,1)" });
  }
  tl.A(el.logo.sheen, [{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(-18%)" }], { duration: 420, delay: 80, easing: "cubic-bezier(.4,0,1,1)" });

  // the four brackets detach and travel to the corners of the map frame
  const W = window.innerWidth, H = window.innerHeight;
  const pad = Math.max(18, W * 0.018), tgt = Math.max(44, W * 0.034);
  const corners: Record<string, [number, number]> = {
    tl: [pad, pad + TOP_BAR], tr: [W - pad - tgt, pad + TOP_BAR], bl: [pad, H - pad - tgt], br: [W - pad - tgt, H - pad - tgt],
  };
  const clones = Object.keys(corners).map((k) => {
    const o = L[`br_${k}` as LayerId];
    if (!o) return null;
    const r = o.getBoundingClientRect();
    const c = o.cloneNode() as HTMLImageElement;
    c.className = "intro-fb";
    c.removeAttribute("id");
    c.dataset.bracket = k;
    Object.assign(c.style, { left: "0", top: "0", width: `${r.width}px`, height: `${r.height}px`, opacity: "1" });
    document.body.appendChild(c);
    o.style.visibility = "hidden";
    const s = tgt / r.width, [x, y] = corners[k];
    const cx = r.left + r.width * (k[1] === "l" ? 0.12 : -0.12), cy = r.top + r.height * (k[0] === "t" ? 0.12 : -0.12);
    tl.A(c, [{ transform: `translate(${r.left}px,${r.top}px) scale(1)` }, { transform: `translate(${cx}px,${cy}px) scale(.92)`, offset: 0.2 },
      { transform: `translate(${x}px,${y}px) scale(${s})` }], { duration: 1150, delay: 100, easing: "cubic-bezier(.7,0,.2,1)" });
    return c;
  }).filter((c): c is HTMLImageElement => !!c);
  clones.forEach((_, i) => tl.after(1250 + i * 40, () => h.sfx("tick")));

  // dive: zoom into the target reticle while the terrain rushes past
  const ret = L.reticle?.getBoundingClientRect();
  if (ret && el.logo.emblem && el.logo.wrap && el.logo.logo) {
    const lx = ret.left + ret.width / 2, ly = ret.top + ret.height / 2;
    el.lens?.style.setProperty("--lx", "50%");
    el.lens?.style.setProperty("--ly", "50%");
    const er = el.logo.emblem.getBoundingClientRect();
    el.logo.emblem.style.transformOrigin = `${((lx - er.left) / er.width) * 100}% ${((ly - er.top) / er.height) * 100}%`;
    const dx = W / 2 - lx, dy = H / 2 - ly, ls = el.logo.wrap.getBoundingClientRect().width / el.logo.logo.offsetWidth;
    tl.A(el.logo.wrap, [{ transform: "translate(0px,0px)" }, { transform: `translate(${dx / ls}px,${dy / ls}px)` }],
      { duration: 950, delay: 100, easing: "cubic-bezier(.45,0,.2,1)", composite: "add" });
    tl.A(el.logo.emblem, [{ transform: "scale(1)", filter: "blur(0) brightness(1)", opacity: 1 }, { transform: "scale(1.12)", filter: "blur(0) brightness(1.1)", opacity: 1, offset: 0.22 },
      { transform: "scale(9)", filter: "blur(5px) brightness(1.3)", opacity: 1, offset: 0.78 }, { transform: "scale(22)", filter: "blur(14px) brightness(1.6)", opacity: 0 }],
      { duration: 1350, delay: 100, easing: "cubic-bezier(.55,0,.8,.3)" });
  }
  if (el.canvas) {
    el.canvas.style.transformOrigin = "50% 50%";
    tl.A(el.canvas, h.canvasBlur
      ? [{ transform: "scale(1)", filter: "blur(0)", opacity: 1 }, { transform: "scale(3.4)", filter: "blur(16px)", opacity: 0 }]
      : [{ transform: "scale(1)", opacity: 1 }, { transform: "scale(3.4)", opacity: 0 }],
    { duration: 1350, delay: 100, easing: "cubic-bezier(.55,0,.8,.3)" });
  }
  tl.A(el.lens, [{ opacity: 0 }, { opacity: 0.85, offset: 0.5 }, { opacity: 0 }], { duration: 1000, delay: 760, easing: "ease-in-out" });

  // the story resolves out of the blur while the map starts its own flight
  await tl.wait(1050);
  h.onReveal();
  const reveal = tl.A(el.app, [{ opacity: 0, transform: "scale(1.07)", filter: "blur(16px) brightness(1.4)" }, { opacity: 1, transform: "none", filter: "blur(0) brightness(1)" }],
    { duration: 1100, easing: "cubic-bezier(.16,1,.3,1)" });
  tl.after(300, () => h.sfx("arrive"));
  // brackets landed at 1.25 s: hold 0.6 s, then fade (they are fixed overlays: no layout shift)
  const fade = tl.wait(1850 - 1050).then(() => done(clones.map((c, i) => tl.A(c, [{ opacity: 1 }, { opacity: 0 }], { duration: 500, delay: i * 40 }))));
  await done([reveal]);
  h.onRevealed();
  await fade;
  clones.forEach((c) => c.remove());
}
