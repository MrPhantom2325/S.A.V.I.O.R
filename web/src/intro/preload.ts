// The loading bar is real: it follows a preload manifest (public/data/intro-manifest.json, written
// by scripts/sync-data.mjs with each file's size), weighted by bytes. Files are fetched and counted
// as they stream (the map and the story then read them from the HTTP cache); the intro layers and
// rasters are also decoded. Virtual items report their own progress: the map's first idle at the
// hero camera (tiles loaded / tiles wanted until it settles), the fonts (document.fonts.ready) and
// the sound module. The label is the first group still loading.
import { asset } from "@/lib/core";
import { sound } from "@/lib/sound";

interface FileItem { url: string; bytes: number }
interface Group { label: string; files?: FileItem[]; decode?: boolean; virtual?: "map-idle" | "fonts-sound"; bytes?: number }
export interface Progress { pct: number; label: string; done: boolean }

type TileMgr = { _inViewTiles?: { getAllTiles: () => { hasData: () => boolean }[] } };
type SaviorWin = Window & { __savior?: { map: { style?: { tileManagers?: Record<string, TileMgr> } } }; __saviorSettled?: boolean };

async function streamed(url: string, onBytes: (n: number) => void): Promise<void> {
  const r = await fetch(asset(url));
  if (!r.ok || !r.body) return;
  const reader = r.body.getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    onBytes(value.byteLength);
  }
}

function decodeImage(url: string): Promise<void> {
  const im = new Image();
  im.src = asset(url);
  return im.decode().catch(() => {});
}

/** Map tiles in view that have data, over all basemap sources (0..1); 1 once the scene settled. */
function mapProgress(): number {
  const w = window as SaviorWin;
  if (w.__saviorSettled) return 1;
  const tm = w.__savior?.map.style?.tileManagers;
  if (!tm) return 0;
  let n = 0, ok = 0;
  for (const id of Object.keys(tm)) {
    if (!id.startsWith("pm-")) continue;
    for (const t of tm[id]._inViewTiles?.getAllTiles() ?? []) {
      n++;
      if (t.hasData()) ok++;
    }
  }
  return n ? Math.min(0.95, ok / n) : 0;
}

/** Load everything the first chapter needs; calls onProgress on every animation frame. */
export async function runManifest(onProgress: (p: Progress) => void, signal: { cancelled: boolean }): Promise<void> {
  const m = (await fetch(asset("data/intro-manifest.json")).then((r) => r.json()).catch(() => ({ groups: [] }))) as { groups: Group[] };
  const groups = m.groups;
  const weight = groups.map((g) => g.files?.reduce((a, f) => a + f.bytes, 0) ?? g.bytes ?? 0);
  const total = Math.max(1, weight.reduce((a, b) => a + b, 0));
  const got = groups.map(() => 0);
  const frac = groups.map(() => 0);
  const finished = groups.map(() => false);
  // the intro's own layers (group 0) load first: the motion graphic needs them before anything else
  let firstDone: () => void = () => {};
  const first = new Promise<void>((r) => (firstDone = r));

  groups.forEach(async (g, i) => {
    if (g.files) {
      if (i > 0) await first;
      await Promise.all(g.files.map(async (f) => {
        let n = 0;
        await streamed(f.url, (b) => {
          const add = Math.min(b, f.bytes - n);
          n += add;
          got[i] += add;
        }).catch(() => {});
        got[i] += f.bytes - n; // a failed or short file still completes its share
        if (g.decode) await decodeImage(f.url);
      }));
    } else if (g.virtual === "fonts-sound") {
      await document.fonts?.ready;
      void sound.available(); // the sound module ships with the page: nothing to fetch
    } else if (g.virtual === "map-idle") {
      await new Promise<void>((res) => {
        const tick = () => {
          if (signal.cancelled) return res();
          frac[i] = mapProgress();
          if (frac[i] >= 1) res();
          else window.setTimeout(tick, 100);
        };
        tick();
      });
    }
    finished[i] = true;
    if (i === 0) firstDone();
  });
  if (!groups.length || !groups[0].files) firstDone();

  await new Promise<void>((res) => {
    const frame = () => {
      if (signal.cancelled) return res();
      let have = 0;
      groups.forEach((g, i) => {
        have += finished[i] ? weight[i] : g.files ? got[i] : weight[i] * frac[i];
      });
      const doneAll = finished.every(Boolean);
      const k = finished.findIndex((f) => !f);
      onProgress({ pct: doneAll ? 100 : Math.min(99, (have / total) * 100), label: doneAll ? "Ready" : groups[k]?.label ?? "Ready", done: doneAll });
      if (doneAll) res();
      else requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
  });
}
