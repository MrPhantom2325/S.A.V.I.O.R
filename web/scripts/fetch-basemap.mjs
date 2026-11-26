#!/usr/bin/env node
/**
 * Offline basemap: Protomaps PMTiles extracts (world, India, Assam, Wayanad), MapLibre glyphs and
 * sprites -> web/public/basemap/. Needs network once; the page then loads everything locally.
 *
 *   npm run basemap                    (BUILD=YYYYMMDD to pick another daily build)
 *
 * Tiles are read from the public daily build with the `pmtiles` library (HTTP range requests)
 * and written as small PMTiles v3 archives by the writer below. Existing files are kept.
 * Data: (c) OpenStreetMap contributors, ODbL; schema and assets: Protomaps (BSD-3 / OFL fonts).
 */
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import crypto from "node:crypto";
import { PMTiles, zxyToTileId } from "pmtiles";

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");
const OUT = path.join(ROOT, "public", "basemap");
const BUILD = process.env.BUILD || "20261120";
const SRC = `https://build.protomaps.com/${BUILD}.pmtiles`;
const ASSETS = "https://protomaps.github.io/basemaps-assets";

const EXTRACTS = [
  // name, [W, S, E, N], maxzoom, minzoom
  ["world", [-180, -85, 180, 85], 3],
  ["india", [66.0, 5.5, 99.0, 37.5], 6],
  // mid zooms around both chapters: a camera flying in or out passes z7-11 over the surroundings
  // of the two small detailed extracts; without these the map there is empty during the flight
  ["ne", [90.4, 24.7, 95.1, 28.3], 10, 7],
  ["kerala", [73.9, 9.5, 78.4, 13.5], 10, 7],
  ["assam", [92.55, 26.35, 93.2, 26.9], 14],
  ["wayanad", [75.95, 11.3, 76.32, 11.65], 15],
];
const FONTS = ["Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic", "Noto Sans Devanagari Regular v1"];

const lon2x = (lon, z) => Math.floor(((lon + 180) / 360) * 2 ** z);
const lat2y = (lat, z) => {
  const r = (lat * Math.PI) / 180;
  return Math.floor(((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * 2 ** z);
};
const clampT = (v, z) => Math.max(0, Math.min(2 ** z - 1, v));

// ---------------------------------------------------------------- PMTiles v3 writer
function varint(n, out) {
  while (n >= 0x80) {
    out.push((n % 0x80) | 0x80);
    n = Math.floor(n / 0x80);
  }
  out.push(n);
}
function serializeDir(entries) {
  const b = [];
  varint(entries.length, b);
  let last = 0;
  for (const e of entries) { varint(e.tileId - last, b); last = e.tileId; }
  for (const e of entries) varint(e.runLength, b);
  for (const e of entries) varint(e.length, b);
  entries.forEach((e, i) => {
    const p = entries[i - 1];
    varint(i > 0 && e.offset === p.offset + p.length ? 0 : e.offset + 1, b);
  });
  return zlib.gzipSync(Buffer.from(b));
}
function buildDirs(entries) {
  let root = serializeDir(entries);
  if (127 + root.length <= 16384) return { root, leaves: Buffer.alloc(0) };
  for (let size = 4096; ; size *= 2) {                    // root -> leaf directories
    const leafBufs = [], rootEntries = [];
    let off = 0;
    for (let i = 0; i < entries.length; i += size) {
      const chunk = entries.slice(i, i + size);
      const buf = serializeDir(chunk);
      rootEntries.push({ tileId: chunk[0].tileId, runLength: 0, length: buf.length, offset: off });
      leafBufs.push(buf);
      off += buf.length;
    }
    root = serializeDir(rootEntries);
    if (127 + root.length <= 16384) return { root, leaves: Buffer.concat(leafBufs) };
  }
}
function writePmtiles(file, tiles, meta, bbox, minzoom, maxzoom) {
  tiles.sort((a, b) => a.tileId - b.tileId);
  const entries = [], blobs = [], seen = new Map();
  let off = 0;
  for (const t of tiles) {
    const h = crypto.createHash("sha1").update(t.data).digest("hex");
    const prev = entries[entries.length - 1];
    if (prev && seen.get(h) === prev.offset && prev.tileId + prev.runLength === t.tileId) { prev.runLength++; continue; }
    if (seen.has(h)) {
      entries.push({ tileId: t.tileId, runLength: 1, length: t.data.length, offset: seen.get(h) });
      continue;
    }
    seen.set(h, off);
    entries.push({ tileId: t.tileId, runLength: 1, length: t.data.length, offset: off });
    blobs.push(t.data);
    off += t.data.length;
  }
  const { root, leaves } = buildDirs(entries);
  const metaBuf = zlib.gzipSync(Buffer.from(JSON.stringify(meta)));
  const data = Buffer.concat(blobs);
  const H = Buffer.alloc(127);
  H.write("PMTiles", 0, "ascii");
  H.writeUInt8(3, 7);
  let p = 127;
  const u64 = (pos, v) => H.writeBigUInt64LE(BigInt(v), pos);
  u64(8, p); u64(16, root.length); p += root.length;
  u64(24, p); u64(32, metaBuf.length); p += metaBuf.length;
  u64(40, p); u64(48, leaves.length); p += leaves.length;
  u64(56, p); u64(64, data.length);
  u64(72, tiles.length); u64(80, entries.length); u64(88, blobs.length);
  H.writeUInt8(1, 96);          // clustered
  H.writeUInt8(2, 97);          // internal compression: gzip
  H.writeUInt8(2, 98);          // tile compression: gzip
  H.writeUInt8(1, 99);          // tile type: MVT
  H.writeUInt8(minzoom, 100);
  H.writeUInt8(maxzoom, 101);
  const e7 = (v) => Math.round(v * 1e7);
  H.writeInt32LE(e7(bbox[0]), 102); H.writeInt32LE(e7(bbox[1]), 106);
  H.writeInt32LE(e7(bbox[2]), 110); H.writeInt32LE(e7(bbox[3]), 114);
  H.writeUInt8(Math.max(minzoom, maxzoom - 2), 118);
  H.writeInt32LE(e7((bbox[0] + bbox[2]) / 2), 119); H.writeInt32LE(e7((bbox[1] + bbox[3]) / 2), 123);
  fs.writeFileSync(file, Buffer.concat([H, root, metaBuf, leaves, data]));
}

async function pool(items, n, fn) {
  let i = 0;
  await Promise.all(Array.from({ length: n }, async () => {
    while (i < items.length) { const k = i++; await fn(items[k], k); }
  }));
}

async function extract(pm, meta, name, bbox, maxzoom, minzoom = 0) {
  const file = path.join(OUT, "tiles", `${name}.pmtiles`);
  if (fs.existsSync(file) && fs.statSync(file).size > 0) { console.log(`keep ${name}`); return; }
  const jobs = [];
  for (let z = minzoom; z <= maxzoom; z++) {
    const [x0, x1] = [clampT(lon2x(bbox[0], z), z), clampT(lon2x(bbox[2], z), z)];
    const [y0, y1] = [clampT(lat2y(bbox[3], z), z), clampT(lat2y(bbox[1], z), z)];
    for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) jobs.push([z, x, y]);
  }
  const tiles = [];
  let done = 0;
  await pool(jobs, 16, async ([z, x, y]) => {
    for (let attempt = 0; ; attempt++) {
      try {
        const r = await pm.getZxy(z, x, y);
        if (r?.data) tiles.push({ tileId: zxyToTileId(z, x, y), data: zlib.gzipSync(Buffer.from(r.data)) });
        break;
      } catch (e) {
        if (attempt >= 4) throw e;
        await new Promise((res) => setTimeout(res, 1000 * (attempt + 1)));
      }
    }
    if (++done % 500 === 0) console.log(`  ${name}: ${done}/${jobs.length}`);
  });
  writePmtiles(file, tiles, { ...meta, savior_extract: { name, bbox, minzoom, maxzoom, build: BUILD } }, bbox, minzoom, maxzoom);
  console.log(`${name}: ${tiles.length} tiles, ${(fs.statSync(file).size / 1e6).toFixed(1)} MB`);
}

async function download(url, dest) {
  if (fs.existsSync(dest)) return true;
  for (let attempt = 0; attempt < 4; attempt++) {
    const r = await fetch(url).catch(() => null);
    if (r?.status === 404) return false;
    if (r?.ok) {
      fs.mkdirSync(path.dirname(dest), { recursive: true });
      fs.writeFileSync(dest, Buffer.from(await r.arrayBuffer()));
      return true;
    }
    await new Promise((res) => setTimeout(res, 1000 * (attempt + 1)));
  }
  throw new Error(`download failed: ${url}`);
}

async function main() {
  fs.mkdirSync(path.join(OUT, "tiles"), { recursive: true });
  const pm = new PMTiles(SRC);
  const header = await pm.getHeader();
  const meta = await pm.getMetadata();
  console.log(`source ${SRC}: z${header.minZoom}-${header.maxZoom}`);
  for (const [name, bbox, maxzoom, minzoom] of EXTRACTS) await extract(pm, meta, name, bbox, maxzoom, minzoom);

  for (const s of ["dark", "dark@2x"]) for (const ext of ["json", "png"])
    await download(`${ASSETS}/sprites/v4/${s}.${ext}`, path.join(OUT, "sprites", `${s}.${ext}`));
  const ranges = Array.from({ length: 256 }, (_, i) => `${i * 256}-${i * 256 + 255}`);
  const missing = {};
  for (const font of FONTS) {
    missing[font] = [];
    fs.mkdirSync(path.join(OUT, "fonts", font), { recursive: true });
    await pool(ranges, 12, async (r) => {
      const ok = await download(`${ASSETS}/fonts/${encodeURIComponent(font)}/${r}.pbf`, path.join(OUT, "fonts", font, `${r}.pbf`));
      if (!ok) missing[font].push(r);
    });
  }
  // MapLibre requests every range a label needs; an absent range gets an empty (valid,
  // glyph-less) PBF so an offline page never sees a 404.
  for (const font of FONTS) for (const r of missing[font]) fs.writeFileSync(path.join(OUT, "fonts", font, `${r}.pbf`), Buffer.alloc(0));
  fs.writeFileSync(path.join(OUT, "build.json"), JSON.stringify({
    build: BUILD, source: SRC, extracts: EXTRACTS, fonts: FONTS,
    license: "Map data (c) OpenStreetMap contributors (ODbL); basemap schema and assets by Protomaps",
    urls: ["https://www.openstreetmap.org/copyright", "https://docs.protomaps.com/basemaps/downloads"],
  }, null, 1));
  console.log("missing glyph ranges (written empty):", Object.fromEntries(Object.entries(missing).map(([k, v]) => [k, v.length])));
}
main().catch((e) => { console.error(e); process.exit(1); });
