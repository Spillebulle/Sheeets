// Pages drawn as pictures off the main thread (`flat.ts`, `flatpic.ts`), and
// the pictures kept (`picshelf.ts`): a page drawn once is only decoded after,
// which is quick enough for a page turned to every quarter of a second.
//
// Two things are asked of it.  A page's picture now (`svg`): decoded where it
// is kept, else drawn.  And a page of the open piece got ready (`keep`): the
// page is read from the device's own store of drawings, so that not even its
// text passes the main thread, and its compressed picture is made if it was
// not and taken into memory; what comes back is the page small.
import { drawFlat, facesIn, fontBytes } from "./flat";
import { onDevice, pictureName, PicShelf, type Shot } from "./picshelf";
import { aspectOf } from "./stack";
import type { Body } from "./kept";
import { spanIn, spanText } from "./spans";
import { unpack } from "../offline/shelf";

declare const __DRAWER__: string;

type Ask = { id: number; svg: string; width: number; height: number };
/** `page`: what the store of drawings calls the page's drawing (`KeptStore.idOf`). */
type Keep = { id: number; keep: { key: string; page: string; width: number; height: number; aspect: number } };
/** A finished picture found by that name alone. */
type Whole = { id: number; whole: { page: string; width: number; height: number } };
/** Pages small, as many as are kept. */
type Glances = { id: number; glances: string[] };
/** A page's small one made, for a piece not open. */
type Small = { id: number; glance: { key: string; page: string } };
type Tidy = { id: number; tidy: string[] };
export type Seen = { page: string; bitmap: ImageBitmap; aspect: number; span: string; sizes: string[] };
type Done = { id: number; bitmap?: ImageBitmap; refused?: string; ms?: number; kept?: boolean; aspect?: number; span?: string; seen?: Seen[] };
type Fonts = { add(face: FontFace): void };
const say = (what: Done, transfer: Transferable[] = []) => (self as unknown as Worker).postMessage(what, transfer);

// Drawn by another build's code or another browser, a picture may differ: it is another's.
const browser = /(?:Edg|Chrome|Firefox|Version)\/(\d+)/.exec(navigator.userAgent)?.[0] ?? "";
const DRAWER = `${__DRAWER__}.${browser}`;
const shelf = typeof crypto !== "undefined" && crypto.subtle ? new PicShelf(onDevice(), DRAWER) : null;
const SMALL = 200;

// The fonts drawings carry, loaded once each: by their source, so that two
// drawings carrying different fonts under one name do not share one.
const loaded = new Map<string, string>();

async function drawn(svg: string, width: number, height: number): Promise<OffscreenCanvas> {
  if (typeof OffscreenCanvas === "undefined") throw new Error("no OffscreenCanvas in a worker");
  const names: Record<string, string> = {};
  for (const face of facesIn(svg)) {
    let name = loaded.get(face.src);
    if (!name) {
      name = `carried${loaded.size}`;
      // (from its bytes, never its data: url, which kills the tab in Edge 160: `fontBytes`)
      const font = new FontFace(name, fontBytes(face.src));
      await font.load();
      (self as unknown as { fonts: Fonts }).fonts.add(font);
      loaded.set(face.src, name);
    }
    names[face.family] = name;
  }
  const canvas = new OffscreenCanvas(width, height);
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("no 2d canvas in a worker");
  drawFlat(svg, ctx, width, height, names);
  return canvas;
}

// WebP at quality 1 is lossless in Chrome (every byte the same after, held
// on the PC), half a PNG's size and as quick to decode: a page
// 160 KB against 310, 35-60 ms against 40-60 on the tablet.  A browser that
// has no WebP to write gives a PNG, which decodes the same way.
const packed = async (canvas: OffscreenCanvas) => (await canvas.convertToBlob({ type: "image/webp", quality: 1 })).arrayBuffer();
const decode = (bytes: ArrayBuffer) => createImageBitmap(new Blob([bytes]));

// A page's picture as the page shows it: a texture, not a decoded image.  An
// image drawn on a canvas the graphics chip has is copied to the chip, and
// Chromium keeps that copy however soon the image is closed, 9 MB for each
// page turned to: 165 MB on the owner's tablet after fifteen pages there and
// back (2026-12-22, `tools/what-holds.mjs`: "cc/image_memory").  Plain pixels
// written on a canvas are not kept, and the bitmap that canvas hands over is
// the texture itself, which every holder shares and which goes with the last.
let pixels: Uint8ClampedArray<ArrayBuffer> | null = null, letPixels: ReturnType<typeof setTimeout> | undefined;
let writing: Promise<unknown> = Promise.resolve();
async function texture(bytes: ArrayBuffer, width: number, height: number): Promise<ImageBitmap | null> {
  if (typeof ImageDecoder === "undefined") return decode(bytes);
  const reader = new ImageDecoder({ data: bytes, type: new Uint8Array(bytes, 0, 1)[0] === 0x52 ? "image/webp" : "image/png" });
  try {
    const { image } = await reader.decode();
    try {
      if (image.displayWidth !== width || image.displayHeight !== height) return null;
      if (pixels?.length !== width * height * 4) pixels = new Uint8ClampedArray(width * height * 4);
      await image.copyTo(pixels, { format: "RGBA", layout: [{ offset: 0, stride: width * 4 }] });
    } finally { image.close(); }
    const canvas = new OffscreenCanvas(width, height), ctx = canvas.getContext("2d")!;
    ctx.putImageData(new ImageData(pixels, width, height), 0, 0);
    const made = canvas.transferToImageBitmap();
    letGo(canvas);
    clearTimeout(letPixels);
    letPixels = setTimeout(() => { pixels = null; }, 2000);
    return made;
  } finally { reader.close(); }
}
/** One at a time (they share the pixels' room); the plain way where this one fails. */
const textureOf = (bytes: ArrayBuffer, width: number, height: number): Promise<ImageBitmap | null> => {
  const mine = writing.then(() => texture(bytes, width, height)).catch(() => decode(bytes));
  writing = mine.catch(() => {});
  return mine;
};

/** A canvas done with: its 9 MB given back now, not when the worker next collects its garbage (which, idle, it does not). */
const letGo = (canvas: OffscreenCanvas) => { canvas.width = canvas.height = 0; };

/** The picture compressed, and small; the canvas is given up. */
async function shotOf(canvas: OffscreenCanvas): Promise<Shot> {
  const small = new OffscreenCanvas(SMALL, Math.max(1, Math.round((SMALL * canvas.height) / canvas.width))), ctx = small.getContext("2d")!;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(canvas, 0, 0, small.width, small.height);
  try { return { small: await packed(small), full: await packed(canvas) }; } finally { letGo(small); letGo(canvas); }
}

/** Pictures asked for now and not answered: getting others ready waits for them. */
let urgent = 0;
const waiting: (() => void)[] = [];
const free = (): Promise<void> => (urgent ? new Promise((go) => waiting.push(go)) : Promise.resolve());

async function picture({ id, svg, width, height }: Ask) {
  urgent += 1;
  let made: OffscreenCanvas | null = null, name = "";
  try {
    const began = performance.now();
    name = shelf ? await pictureName(DRAWER, svg, width, height) : "";
    const had = name ? await shelf!.get(name) : null;
    if (had) {
      const bitmap = await textureOf(had.full, width, height).catch(() => null);
      if (bitmap && bitmap.width === width && bitmap.height === height) { say({ id, bitmap, kept: true, ms: performance.now() - began }, [bitmap]); return; }
      bitmap?.close();
    }
    made = await drawn(svg, width, height);
    const bitmap = shelf ? await createImageBitmap(made) : made.transferToImageBitmap();
    say({ id, bitmap, ms: performance.now() - began }, [bitmap]);
  } catch (error) {
    say({ id, refused: error instanceof Error ? error.message : String(error) });
    made = null;
  } finally {
    urgent -= 1;
    if (!urgent) for (const go of waiting.splice(0)) go();
  }
  if (!made) return;
  if (!name || drew.length >= 2) { if (shelf) letGo(made); return; }
  drew.push({ name, canvas: made });
  clearTimeout(rest);
  rest = setTimeout(() => void compress(), RESTED);
}

// Compressing takes 330 ms of the tablet and nothing can be drawn meanwhile:
// begun after each page drawn, it had the next page of somebody turning four
// a second waiting behind it.  So the pages drawn wait, two at most (9 MB
// each; the others are drawn again when they are got ready), until none has
// been asked for a while, or until the pages are got ready anyway.
const RESTED = 600;
const drew: { name: string; canvas: OffscreenCanvas }[] = [];
let rest: ReturnType<typeof setTimeout> | undefined, going: Promise<void> = Promise.resolve();
const compress = (): Promise<void> => (going = going.then(async () => {
  for (;;) {
    await free();
    const one = drew.shift();
    if (!one) return;
    try { await shelf!.put(one.name, await shotOf(one.canvas)); } catch { /* drawn again next time */ }
  }
}));

// The device's store of drawings (`kept.ts`), read here and never written.
let drawings: Promise<IDBDatabase | null> | null = null;
const opened = () => (drawings ??= new Promise((ok) => {
  const q = indexedDB.open("sheeets-drawings");
  // (not made yet: `kept.ts` makes it, not this)
  q.onupgradeneeded = () => q.transaction!.abort();
  q.onsuccess = () => { q.result.onversionchange = () => { q.result.close(); drawings = null; }; ok(q.result); };
  q.onerror = () => { drawings = null; ok(null); };
}));
async function textOf(key: string): Promise<{ svg: string; span: string } | null> {
  const db = await opened();
  if (!db) return null;
  const body = await new Promise<Body | undefined>((ok, no) => { const q = db.transaction("pages").objectStore("pages").get(key); q.onsuccess = () => ok(q.result as Body | undefined); q.onerror = () => no(q.error); });
  if (!body) return null;
  if (!("packed" in body)) return { svg: body.svg, span: spanText(body.starts, body.origins?.length, body.page) };
  const text = new TextDecoder().decode(await unpack(body.packed));
  return { svg: (JSON.parse(text) as { svg: string }).svg, span: spanIn(text) };
}

async function keep({ id, keep: { key, page, width, height, aspect } }: Keep) {
  try {
    await free();
    const began = performance.now(), size = `${width}x${height}`;
    // (made before: nothing of the page is read)
    const [seen] = shelf ? await shelf.glances([page]) : [null];
    if (seen && Math.abs(seen.aspect - aspect) > 1e-9) { say({ id, kept: false, aspect: seen.aspect }); return; }
    if (seen?.names[size] && await shelf!.has(seen.names[size])) {
      const bitmap = await decode(seen.small);
      say({ id, kept: true, bitmap, span: seen.span, ms: performance.now() - began }, [bitmap]);
      return;
    }
    const text = shelf ? await textOf(key) : null;
    if (!text) { say({ id, kept: false }); return; }
    const { svg, span } = text;
    // (a page of another shape is another size: asked again with it)
    const own = aspectOf(svg) ?? 1.414;
    if (Math.abs(own - aspect) > 1e-9) { say({ id, kept: false, aspect: own }); return; }
    const name = await pictureName(DRAWER, svg, width, height);
    if (drew.length) await compress(); else await going;
    let shot = await shelf!.get(name);
    if (!shot) {
      await free();
      shot = await shotOf(await drawn(svg, width, height));
      await shelf!.put(name, shot);
    }
    await shelf!.glance(page, { small: shot.small, aspect: own, span, names: { ...seen?.names, [size]: name } });
    const bitmap = await decode(shot.small);
    say({ id, kept: true, bitmap, span, ms: performance.now() - began }, [bitmap]);
  } catch (error) { say({ id, refused: error instanceof Error ? error.message : String(error) }); }
}

async function whole({ id, whole: { page, width, height } }: Whole) {
  urgent += 1;
  try {
    const began = performance.now(), [seen] = shelf ? await shelf.glances([page]) : [null], name = seen?.names[`${width}x${height}`];
    const had = name ? await shelf!.get(name) : null, bitmap = had ? await textureOf(had.full, width, height).catch(() => null) : null;
    if (bitmap && bitmap.width === width && bitmap.height === height) say({ id, bitmap, kept: true, span: seen!.span, ms: performance.now() - began }, [bitmap]);
    else { bitmap?.close(); say({ id }); }
  } catch { say({ id }); } finally {
    urgent -= 1;
    if (!urgent) for (const go of waiting.splice(0)) go();
  }
}

async function glances({ id, glances: pages }: Glances) {
  const seen: Seen[] = [];
  try {
    const got = shelf ? await shelf.glances(pages) : [];
    await Promise.all(got.map(async (g, k) => { if (g) seen.push({ page: pages[k], bitmap: await decode(g.small), aspect: g.aspect, span: g.span, sizes: Object.keys(g.names) }); }));
  } catch { /* those that came */ }
  say({ id, seen }, seen.map((s) => s.bitmap));
}

/** Drawn at twice its size and shrunk, as the others are, but not as large as a page: a third of the work. */
async function glance({ id, glance: { key, page } }: Small) {
  try {
    await free();
    const [seen] = shelf ? await shelf.glances([page]) : [null];
    if (seen) { say({ id, kept: true }); return; }
    const text = shelf ? await textOf(key) : null;
    if (!text) { say({ id, kept: false }); return; }
    const aspect = aspectOf(text.svg) ?? 1.414, canvas = await drawn(text.svg, 3 * SMALL, Math.round(3 * SMALL * aspect));
    const small = new OffscreenCanvas(SMALL, Math.max(1, Math.round(SMALL * aspect))), ctx = small.getContext("2d")!;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(canvas, 0, 0, small.width, small.height);
    letGo(canvas);
    await shelf!.glance(page, { small: await packed(small), aspect, span: text.span, names: {} });
    letGo(small);
    say({ id, kept: true });
  } catch (error) { say({ id, refused: error instanceof Error ? error.message : String(error) }); }
}

self.onmessage = (e: MessageEvent<Ask | Keep | Whole | Glances | Small | Tidy | { let: "go" | "all"; id?: number }>) => {
  const m = e.data;
  if ("let" in m) { if (m.let === "go") { shelf?.close(); clearTimeout(rest); for (const one of drew.splice(0)) letGo(one.canvas); } else void (shelf?.clear() ?? Promise.resolve()).finally(() => say({ id: m.id ?? 0 })); return; }
  if ("keep" in m) void keep(m);
  else if ("whole" in m) void whole(m);
  else if ("glances" in m) void glances(m);
  else if ("glance" in m) void glance(m);
  else if ("tidy" in m) void (shelf?.tidy(new Set(m.tidy)) ?? Promise.resolve()).finally(() => say({ id: m.id }));
  else void picture(m);
};
