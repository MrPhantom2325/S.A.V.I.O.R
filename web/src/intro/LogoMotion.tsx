"use client";
// The team's logo, built from 13 transparent layers cut out of the artwork (public/intro/*.webp,
// placement in layers.json: x/y/w/h in the 2172x724 original). Each layer sits at its exact spot
// as a percentage of the frame x 240-1945, y 200-530. playLogo() is the prototype's intro()
// timeline, unchanged: Web Animations through refs, the orbit sweep (--a, conic mask) and the
// wordmark wipe (--w, linear mask) as rAF tweens on a CSS variable.
/* eslint-disable @next/next/no-img-element -- static export: layers are plain files */
import type { RefObject } from "react";
import META from "./layers.json";
import { E, type Timeline } from "./anim";
import { asset } from "@/lib/core";

export const FRAME = { x: 240, y: 200, w: 1705, h: 330 };
export type LayerId = "br_tl" | "br_tr" | "br_bl" | "br_br" | "globe" | "orbit" | "reticle" | "word" | "peak" | "sub1" | "sub2" | "lineL" | "lineR";
export const LAYERS: LayerId[] = ["br_tl", "br_tr", "br_bl", "br_br", "globe", "orbit", "reticle", "word", "peak", "sub1", "sub2", "lineL", "lineR"];
const ALT: Partial<Record<LayerId, string>> = { word: "S.A.V.I.O.R", sub1: "Strategic AI for vision-based", sub2: "observation and rescue" };

export const layerUrl = (k: LayerId) => asset(`intro/${k}.webp`);

const place = (k: string) => {
  const v = (META as unknown as Record<string, { x: number; y: number; w: number; h: number }>)[k];
  return { left: `${((v.x - FRAME.x) / FRAME.w) * 100}%`, top: `${((v.y - FRAME.y) / FRAME.h) * 100}%`, width: `${(v.w / FRAME.w) * 100}%`, height: `${(v.h / FRAME.h) * 100}%` };
};

export interface LogoEls {
  wrap: HTMLDivElement | null;
  logo: HTMLDivElement | null;
  emblem: HTMLDivElement | null;
  scan: HTMLDivElement | null;
  sheen: HTMLDivElement | null;
  layer: Partial<Record<LayerId, HTMLImageElement | null>>;
}
export const emptyEls = (): LogoEls => ({ wrap: null, logo: null, emblem: null, scan: null, sheen: null, layer: {} });

export default function LogoMotion({ els }: { els: RefObject<LogoEls> }) {
  const img = (k: LayerId, extra = "") => (
    <img
      key={k}
      ref={(el) => {
        els.current.layer[k] = el;
      }}
      className={`L ${extra}`}
      data-layer={k}
      id={`intro-${k}`}
      alt={ALT[k] ?? ""}
      aria-hidden={ALT[k] ? undefined : true}
      src={layerUrl(k)}
      style={place(k)}
      draggable={false}
    />
  );
  return (
    <div className="intro-logo-wrap" ref={(el) => { els.current.wrap = el; }}>
      <div className="intro-logo" ref={(el) => { els.current.logo = el; }} data-logo-frame>
        <div className="intro-emblem" ref={(el) => { els.current.emblem = el; }}>
          {img("globe")}
          {img("orbit")}
          {img("reticle")}
          <div className="intro-scan" ref={(el) => { els.current.scan = el; }} />
        </div>
        {img("br_tl", "br")}
        {img("br_tr", "br")}
        {img("br_bl", "br")}
        {img("br_br", "br")}
        {img("word")}
        <div
          className="intro-sheen"
          ref={(el) => { els.current.sheen = el; }}
          style={{ ...place("word"), WebkitMaskImage: `url("${layerUrl("word")}")`, maskImage: `url("${layerUrl("word")}")` }}
        />
        {img("peak")}
        {img("sub1")}
        {img("lineL")}
        {img("sub2")}
        {img("lineR")}
      </div>
    </div>
  );
}

/** The loader's motion graphic (the prototype's intro(), ~3.9 s). Resolves when it has played. */
export async function playLogo(tl: Timeline, els: LogoEls, o: { reduced: boolean; sfx: (cue: "tick" | "scan" | "lock" | "shimmer") => void }) {
  const L = (k: LayerId) => els.layer[k] ?? null;
  if (o.reduced) {
    for (const k of LAYERS) tl.A(L(k), [{ opacity: 0 }, { opacity: 1 }], { duration: 500 });
    L("orbit")?.style.setProperty("--a", "360deg");
    L("word")?.style.setProperty("--w", "120%");
    await tl.wait(500);
    return;
  }
  // brackets snap in from outside, with overshoot
  const off: Record<string, [number, number]> = { tl: [-1, -1], tr: [1, -1], bl: [-1, 1], br: [1, 1] };
  Object.entries(off).forEach(([k, [dx, dy]], i) => {
    tl.A(L(`br_${k}` as LayerId), [{ opacity: 0, transform: `translate(${dx * 90}%,${dy * 90}%) scale(1.7)` }, { opacity: 1, transform: "none" }],
      { duration: 650, delay: 150 + i * 70, easing: "cubic-bezier(.2,1.5,.35,1)" });
    tl.after(520 + i * 70, () => o.sfx("tick"));
  });

  // scan line passes over the emblem, globe resolves behind it
  tl.A(els.scan, [{ opacity: 0, top: "2%" }, { opacity: 0.9, offset: 0.15 }, { opacity: 0.9, offset: 0.85 }, { opacity: 0, top: "96%" }],
    { duration: 950, delay: 520, easing: "cubic-bezier(.45,0,.25,1)" });
  tl.after(520, () => o.sfx("scan"));
  tl.A(L("globe"), [{ opacity: 1, clipPath: "circle(0% at 45.6% 51%)", filter: "brightness(2.2) blur(6px)" },
    { opacity: 1, clipPath: "circle(75% at 45.6% 51%)", filter: "brightness(1) blur(0)" }], { duration: 1100, delay: 560, easing: "cubic-bezier(.6,0,.2,1)" });

  // red orbit sweeps around the globe
  const orbit = L("orbit");
  if (orbit) {
    orbit.style.opacity = "1";
    orbit.style.setProperty("--a", "0deg");
  }
  void tl.tween(760, 1080, E.io, (t) => orbit?.style.setProperty("--a", `${t * 190}deg`));

  // target reticle locks onto the person
  tl.A(L("reticle"), [{ opacity: 0, transform: "scale(2.3)", filter: "drop-shadow(0 0 0 rgba(224,38,43,0))" },
    { opacity: 1, transform: "scale(1)", offset: 0.55 }, { opacity: 0.25, offset: 0.68 }, { opacity: 1, offset: 0.78 }, { opacity: 0.4, offset: 0.86 },
    { opacity: 1, transform: "scale(1)", filter: "drop-shadow(0 0 10px rgba(224,38,43,.75))" }], { duration: 820, delay: 1560, easing: "cubic-bezier(.2,.9,.25,1)" });
  tl.after(1980, () => o.sfx("lock"));

  // wordmark wipes in, then the red peak drops into the A, then a metal sheen
  const word = L("word");
  if (word) word.style.opacity = "1";
  tl.A(word, [{ transform: "translateX(1.6%)", filter: "blur(5px)" }, { transform: "none", filter: "blur(0)" }], { duration: 1000, delay: 1900 });
  void tl.tween(950, 1900, E.out, (t) => word?.style.setProperty("--w", `${t * 120}%`));
  tl.A(L("peak"), [{ opacity: 0, transform: "translateY(-55%)", filter: "drop-shadow(0 0 0 rgba(224,38,43,0))" },
    { opacity: 1, transform: "none", filter: "drop-shadow(0 0 14px rgba(224,38,43,.9))", offset: 0.7 },
    { opacity: 1, transform: "none", filter: "drop-shadow(0 0 4px rgba(224,38,43,.4))" }], { duration: 800, delay: 2350, easing: "cubic-bezier(.2,1.4,.35,1)" });

  // subtitles open from the centre; red rules extend outward
  ([["sub1", 2450], ["sub2", 2700]] as const).forEach(([k, d]) => tl.A(L(k), [{ opacity: 0, clipPath: "inset(0 50% 0 50%)", transform: "translateY(25%)" },
    { opacity: 1, clipPath: "inset(0 0% 0 0%)", transform: "none" }], { duration: 800, delay: d }));
  tl.A(L("lineL"), [{ opacity: 1, transform: "scaleX(0)" }, { opacity: 1, transform: "scaleX(1)" }], { duration: 700, delay: 2850, easing: "cubic-bezier(.65,0,.15,1)" });
  tl.A(L("lineR"), [{ opacity: 1, transform: "scaleX(0)" }, { opacity: 1, transform: "scaleX(1)" }], { duration: 700, delay: 2850, easing: "cubic-bezier(.65,0,.15,1)" });

  tl.A(els.sheen, [{ opacity: 1, backgroundPosition: "130% 0" }, { opacity: 1, backgroundPosition: "-30% 0" }], { duration: 1100, delay: 3150, easing: "cubic-bezier(.45,0,.2,1)" });
  tl.after(3200, () => o.sfx("shimmer"));

  await tl.wait(3900);
}
