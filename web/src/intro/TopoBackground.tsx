"use client";
// Contour background of the intro (from the prototype): value noise + marching squares on 16 px
// cells, redrawn every 2nd frame. Draws only while `on`; on unmount the loop stops and the canvas
// is released (0x0), so nothing of it runs once the story is up.
import { useEffect, useRef, type RefObject } from "react";

const P = new Uint8Array(512);
{
  const p = [...Array(256).keys()];
  for (let i = 255; i > 0; i--) {
    const j = ((((Math.sin(i * 91.7) * 43758.5453) % 1) + 1) % 1 * (i + 1)) | 0;
    [p[i], p[j]] = [p[j], p[i]];
  }
  for (let i = 0; i < 512; i++) P[i] = p[i & 255];
}
const fade = (t: number) => t * t * (3 - 2 * t);
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const hv = (x: number, y: number) => P[P[x & 255] + (y & 255)] / 255;
const vn = (x: number, y: number) => {
  const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi, u = fade(xf), v = fade(yf);
  return lerp(lerp(hv(xi, yi), hv(xi + 1, yi), u), lerp(hv(xi, yi + 1), hv(xi + 1, yi + 1), u), v);
};
const fbm = (x: number, y: number) => vn(x, y) * 0.6 + vn(x * 2.1 + 7, y * 2.1 + 3) * 0.28 + vn(x * 4.3 + 1, y * 4.3 + 9) * 0.12;
const SEGS: Record<number, string[]> = {
  1: ["l", "t"], 2: ["t", "r"], 3: ["l", "r"], 4: ["r", "b"], 5: ["l", "t", "r", "b"], 6: ["t", "b"], 7: ["l", "b"], 8: ["b", "l"],
  9: ["t", "b"], 10: ["t", "r", "b", "l"], 11: ["r", "b"], 12: ["r", "l"], 13: ["t", "r"], 14: ["l", "t"],
};
const LEVELS = [0.3, 0.36, 0.42, 0.48, 0.54, 0.6, 0.66, 0.72];

export default function TopoBackground({ on, canvasRef }: { on: boolean; canvasRef: RefObject<HTMLCanvasElement | null> }) {
  const onRef = useRef(on);
  useEffect(() => {
    onRef.current = on;
  }, [on]);
  useEffect(() => {
    const cv = canvasRef.current;
    const g = cv?.getContext("2d");
    if (!cv || !g) return;
    let W = 0, H = 0, frame = 0, raf = 0;
    const size = () => {
      W = cv.width = Math.ceil(window.innerWidth);
      H = cv.height = Math.ceil(window.innerHeight);
    };
    size();
    window.addEventListener("resize", size);
    const draw = (now: number) => {
      raf = requestAnimationFrame(draw);
      if (!onRef.current || frame++ % 2) return;
      const cs = 16, cols = Math.ceil(W / cs) + 1, rows = Math.ceil(H / cs) + 1, t = now * 0.000018, sc = 0.0032;
      const f = new Float32Array(cols * rows);
      for (let j = 0; j < rows; j++) for (let i = 0; i < cols; i++) f[j * cols + i] = fbm(i * cs * sc + t * 3, j * cs * sc - t * 2);
      g.clearRect(0, 0, W, H);
      g.lineWidth = 1;
      LEVELS.forEach((L, k) => {
        g.strokeStyle = k === 5 ? "rgba(224,38,43,.16)" : `rgba(170,190,215,${k % 2 ? 0.07 : 0.1})`;
        g.beginPath();
        for (let j = 0; j < rows - 1; j++) {
          for (let i = 0; i < cols - 1; i++) {
            const a = f[j * cols + i], b = f[j * cols + i + 1], c = f[(j + 1) * cols + i + 1], d = f[(j + 1) * cols + i];
            const idx = (a > L ? 1 : 0) | ((b > L ? 1 : 0) << 1) | ((c > L ? 1 : 0) << 2) | ((d > L ? 1 : 0) << 3);
            if (idx === 0 || idx === 15) continue;
            const x = i * cs, y = j * cs, I = (p: number, q: number) => (L - p) / (q - p);
            const pts: Record<string, [number, number]> = { t: [x + cs * I(a, b), y], r: [x + cs, y + cs * I(b, c)], b: [x + cs * I(d, c), y + cs], l: [x, y + cs * I(a, d)] };
            const s = SEGS[idx];
            for (let k2 = 0; k2 < s.length; k2 += 2) {
              const p = pts[s[k2]], q = pts[s[k2 + 1]];
              g.moveTo(p[0], p[1]);
              g.lineTo(q[0], q[1]);
            }
          }
        }
        g.stroke();
      });
    };
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", size);
      cv.width = cv.height = 0; // release the backing store
    };
  }, [canvasRef]);
  return <canvas ref={canvasRef} className="intro-bg" aria-hidden />;
}
