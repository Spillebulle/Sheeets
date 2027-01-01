// Pages drawn as pictures off the main thread (`flat.ts`, `flatpic.ts`), and
// the pictures kept (`picshelf.ts`): a page drawn once is only decoded after,
// which is quick enough for a page turned to every quarter of a second.
//
// Two things are asked of it.  A page's picture now (`svg`): decoded where it
// is kept, else drawn.  And a page of the open piece got ready (`keep`): the
// page is read from the device's own store of drawings, so that not even its
// text passes the main thread, and its picture is made if it was not and taken
// into memory as runs (`runs.ts`), out of which a page is had in a few ms.
import { drawing, facesIn, fontBytes } from "./flat";
import { onDevice, pictureName, PicShelf, type Shot } from "./picshelf";
import { aspectOf, forgetBoxes, svgBoxes, type Boxes } from "./stack";
import { markSteps, type Fonts as MarkFonts } from "../markcanvas";
import type { Placed } from "../marks";
import type { Paper } from "../viewer";
import type { Body } from "./kept";
import { fromRuns, runsSize, toRuns } from "./runs";
import { spanIn, spanText } from "./spans";
import { unpack } from "../offline/shelf";

declare const __DRAWER__: string;

type Ask = { id: number; svg: string; width: number; height: number };
/** `page`: what the store of drawings calls the page's drawing (`KeptStore.idOf`). */
type Keep = { id: number; keep: { key: string; page: string; width: number; height: number; aspect: number;
  /** `now`: it is wanted on the screen, and comes back; `aside`: for a piece not open, on the device alone. */
  how?: "now" | "aside" } };
/** A finished picture found by that name alone. */
type Whole = { id: number; whole: { page: string; width: number; height: number } };
/** What is known of these pages: their shape, their bars, the sizes they are kept in. */
type Glances = { id: number; glances: string[] };
/** Finished pictures taken into memory, those the device has. */
type Load = { id: number; load: { page: string; size: string }[] };
type Tidy = { id: number; tidy: string[] };
/** A page's markings painted, for a page a turn may bring (`markpics.ts`). */
export type MarksAsk = { items: Placed[]; highlights: boolean; width: number; height: number; K: number; aspect: number; night: boolean; paper?: Paper;
  fonts: MarkFonts; face: { family: string; url: string } | null };
type Marks = { id: number; marks: MarksAsk };
export type Seen = { page: string; aspect: number; span: string; sizes: string[]; staves?: Boxes | null };
type Done = { id: number; bitmap?: ImageBitmap; glow?: ImageBitmap; staves?: Boxes | null; refused?: string; ms?: number; kept?: boolean; aspect?: number; span?: string; seen?: Seen[] };
type Fonts = { add(face: FontFace): void };
const say = (what: Done, transfer: Transferable[] = []) => (self as unknown as Worker).postMessage(what, transfer);

// Drawn by another build's code or another browser, a picture may differ: it is another's.
const browser = /(?:Edg|Chrome|Firefox|Version)\/(\d+)/.exec(navigator.userAgent)?.[0] ?? "";
const DRAWER = `${__DRAWER__}.${browser}`;
const shelf = typeof crypto !== "undefined" && crypto.subtle ? new PicShelf(onDevice(), DRAWER) : null;

// The fonts drawings carry, loaded once each: by their source, so that two
// drawings carrying different fonts under one name do not share one.
const loaded = new Map<string, string>();

// A page takes the tablet 85-170 ms to draw and a finished one 9 ms to show,
// and one asked for while another was drawn waited for all of it: turned to at
// once after an edit, two pages that were ready came 0.2 s late behind the one
// just edited (2026-12-24).  So a drawing stops between two bars, every few
// ms, for what is asked meanwhile: finished pages, and, where it is of a page
// only got ready, for a page wanted now too.
const BREATH = 8;
let quick = 0;                                   // finished pages asked for and not answered
const unquick: (() => void)[] = [];
const ticks = new MessageChannel(), ticked: (() => void)[] = [];
ticks.port1.onmessage = () => ticked.shift()?.();
const tick = () => new Promise<void>((go) => { ticked.push(go); ticks.port2.postMessage(0); });
async function breath(aside: boolean): Promise<void> {
  await tick();
  while (quick) await new Promise<void>((go) => unquick.push(go));
  if (aside) await free();
}
/** One page at a time of those wanted now, and one of the others. */
const lines: Record<"now" | "aside", Promise<unknown>> = { now: Promise.resolve(), aside: Promise.resolve() };

/** The page's pixels; `name`: what its picture is called, found in `drew` by who asks next. */
function drawn(svg: string, width: number, height: number, name: string, how: "now" | "aside"): Promise<ImageData> {
  const mine = lines[how].then(async () => {
    const had = drew.get(name) ?? await pixelsOf(svg, width, height, how === "aside");
    if (name && how === "now") drew.set(name, had);
    return had;
  });
  lines[how] = mine.catch(() => {});
  return mine;
}
async function pixelsOf(svg: string, width: number, height: number, aside: boolean): Promise<ImageData> {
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
  // (its pixels are read: not on the graphics chip, from which they would have to come back)
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) throw new Error("no 2d canvas in a worker");
  try {
    let since = performance.now();
    for (const _ of drawing(svg, ctx, width, height, names)) if (performance.now() - since > BREATH) { await breath(aside); since = performance.now(); }
    return ctx.getImageData(0, 0, width, height);
  } finally { letGo(canvas); }
}

// A page with a colour in it is not kept as runs but as WebP, which at quality
// 1 is lossless in Chrome; a browser that has no WebP to write gives a PNG.
const decode = (bytes: ArrayBuffer) => createImageBitmap(new Blob([bytes]));
async function packed(image: ImageData): Promise<ArrayBuffer> {
  const canvas = new OffscreenCanvas(image.width, image.height);
  canvas.getContext("2d")!.putImageData(image, 0, 0);
  try { return await (await canvas.convertToBlob({ type: "image/webp", quality: 1 })).arrayBuffer(); } finally { letGo(canvas); }
}

// A page's picture as the page shows it: a texture, not a decoded image.  An
// image drawn on a canvas the graphics chip has is copied to the chip, and
// Chromium keeps that copy however soon the image is closed, 9 MB for each
// page turned to: 165 MB on the owner's tablet after fifteen pages there and
// back (2026-12-22, `tools/what-holds.mjs`: "cc/image_memory").  Plain pixels
// written on a canvas are not kept, and the bitmap that canvas hands over is
// the texture itself, which every holder shares and which goes with the last.
let pixels: Uint8ClampedArray<ArrayBuffer> | null = null, letPixels: ReturnType<typeof setTimeout> | undefined;
let writing: Promise<unknown> = Promise.resolve();
const roomFor = (width: number, height: number) => {
  clearTimeout(letPixels);
  letPixels = setTimeout(() => { pixels = null; }, 2000);
  return pixels?.length === width * height * 4 ? pixels : (pixels = new Uint8ClampedArray(width * height * 4));
};
function put(image: ImageData): ImageBitmap {
  const canvas = new OffscreenCanvas(image.width, image.height);
  canvas.getContext("2d")!.putImageData(image, 0, 0);
  const made = canvas.transferToImageBitmap();
  letGo(canvas);
  return made;
}
async function texture(bytes: ArrayBuffer, width: number, height: number): Promise<ImageBitmap | null> {
  const runs = new Uint8Array(bytes), size = runsSize(runs);
  if (size) {
    if (size.width !== width || size.height !== height) return null;
    const room = roomFor(width, height);
    return fromRuns(runs, new Uint32Array(room.buffer)) ? put(new ImageData(room, width, height)) : null;
  }
  if (typeof ImageDecoder === "undefined") return decode(bytes);
  const reader = new ImageDecoder({ data: bytes, type: new Uint8Array(bytes, 0, 1)[0] === 0x52 ? "image/webp" : "image/png" });
  try {
    const { image } = await reader.decode();
    try {
      if (image.displayWidth !== width || image.displayHeight !== height) return null;
      const room = roomFor(width, height);
      await image.copyTo(room, { format: "RGBA", layout: [{ offset: 0, stride: width * 4 }] });
      return put(new ImageData(room, width, height));
    } finally { image.close(); }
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

/** The picture as it is kept. */
const shotOf = async (image: ImageData, staves: Boxes | null): Promise<Shot> =>
  ({ staves, full: toRuns(new Uint32Array(image.data.buffer), image.width, image.height)?.buffer ?? await packed(image) });

/** Where the bars are on a page, out of its drawing's text (remembered: `svgBoxes`); the page's number is put in by who knows it. */
let lastStaves: { svg: string; staves: Boxes | null } | null = null;
function stavesIn(svg: string): Boxes | null {
  if (lastStaves?.svg === svg) return lastStaves.staves;
  let staves: Boxes | null = null;
  try { staves = svgBoxes(svg, 0); } catch { /* worked out where it is shown */ }
  forgetBoxes();               // (it would keep the drawings' texts)
  lastStaves = { svg, staves };
  return staves;
}

/** Pictures asked for now and not answered: getting others ready waits for them. */
let urgent = 0;
const waiting: (() => void)[] = [];
const free = (): Promise<void> => (urgent ? new Promise((go) => waiting.push(go)) : Promise.resolve());

async function picture({ id, svg, width, height }: Ask) {
  urgent += 1;
  let made: ImageData | null = null, name = "";
  try {
    const began = performance.now();
    name = shelf ? await pictureName(DRAWER, svg, width, height) : "";
    const here = drew.get(name);
    if (here) { const bitmap = put(here); say({ id, bitmap, staves: stavesIn(svg), kept: true, ms: performance.now() - began }, [bitmap]); return; }
    const had = name ? await shelf!.get(name) : null;
    if (had) {
      const bitmap = await textureOf(had.full, width, height).catch(() => null);
      if (bitmap && bitmap.width === width && bitmap.height === height) { say({ id, bitmap, staves: had.staves ?? stavesIn(svg), kept: true, ms: performance.now() - began }, [bitmap]); return; }
      bitmap?.close();
    }
    // (drawn by its name meanwhile: `keep`)
    made = drew.get(name) ?? await drawn(svg, width, height, name, "now");
    const bitmap = put(made);
    say({ id, bitmap, staves: stavesIn(svg), ms: performance.now() - began }, [bitmap]);
  } catch (error) {
    say({ id, refused: error instanceof Error ? error.message : String(error) });
    made = null;
  } finally {
    urgent -= 1;
    if (!urgent) for (const go of waiting.splice(0)) go();
  }
  if (made && name) later(name, made, stavesIn(svg));
}

// Making the runs is 35 ms of the tablet (WebP was 330), and nothing can be
// drawn meanwhile: a page drawn waits with it until no page is asked for now,
// and is found here if it is asked for again before.  (Drawn for the page
// itself and once more by its name, as they were, every page of a piece not
// got ready was late at four turns a second, 2026-12-24.)  Four at most, 9 MB
// each: then the oldest is done at once.
const DREW = 4;
const drew = new Map<string, ImageData>();
const drewStaves = new Map<string, Boxes | null>();
function later(name: string, image: ImageData, staves: Boxes | null): void {
  drew.set(name, image);
  drewStaves.set(name, staves);
  if (drew.size > DREW) void one();
  void compress();
}
async function one(): Promise<void> {
  const [next] = drew;
  if (!next) return;
  const [name, image] = next;
  try {
    const shot = await shotOf(image, drewStaves.get(name) ?? null);
    const kept = shelf!.put(name, shot);       // (in memory at once: found there from now on)
    drew.delete(name); drewStaves.delete(name);
    await kept;
  } catch { drew.delete(name); drewStaves.delete(name); /* drawn again next time */ }
}
let going: Promise<void> = Promise.resolve();
const compress = (): Promise<void> => (going = going.then(async () => { while (drew.size) { await free(); await one(); } }));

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
  if (!("packed" in body)) return { svg: body.svg, span: spanText(body, body.page) };
  const text = new TextDecoder().decode(await unpack(body.packed));
  return { svg: (JSON.parse(text) as { svg: string }).svg, span: spanIn(text) };
}

async function keep({ id, keep: { key, page, width, height, aspect, how } }: Keep) {
  if (how === "now") urgent += 1;
  // (one wanted now waits for nobody)
  const turn = () => (how === "now" ? Promise.resolve() : free());
  try {
    await turn();
    const began = performance.now(), size = `${width}x${height}`;
    const [seen] = shelf ? await shelf.glances([page]) : [null];
    const answer = async (shot: Shot | null, span: string) => {
      const bitmap = how === "now" && shot ? await textureOf(shot.full, width, height) : null;
      say({ id, kept: true, span, staves: shot?.staves ?? seen?.staves, ms: performance.now() - began, ...(bitmap ? { bitmap } : {}) }, bitmap ? [bitmap] : []);
    };
    // (made before: nothing of the page is read)
    if (seen && Math.abs(seen.aspect - aspect) > 1e-9) { say({ id, kept: false, aspect: seen.aspect }); return; }
    const called = seen?.names[size];
    if (called && how === "aside" && await shelf!.has(called)) { await answer(null, seen.span); return; }
    const had = called && how !== "aside" ? await shelf!.get(called) : null;
    if (had) { await answer(had, seen!.span); return; }
    const text = shelf ? await textOf(key) : null;
    if (!text) { say({ id, kept: false }); return; }
    const { svg, span } = text;
    // (a page of another shape is another size: asked again with it)
    const own = aspectOf(svg) ?? 1.414;
    if (Math.abs(own - aspect) > 1e-9) { say({ id, kept: false, aspect: own }); return; }
    const name = await pictureName(DRAWER, svg, width, height), staves = stavesIn(svg);
    if (how !== "now") await compress();
    let shot = await shelf!.get(name);
    if (!shot && how === "now") {
      const image = drew.get(name) ?? await drawn(svg, width, height, name, "now"), bitmap = put(image);
      say({ id, kept: true, bitmap, span, staves, ms: performance.now() - began }, [bitmap]);
      // (named first: where its picture is not kept after all, it is made again)
      void shelf!.glance(page, { aspect: own, span, staves, names: { ...seen?.names, [size]: name } });
      later(name, image, staves);
      return;
    }
    if (!shot) {
      await turn();
      shot = await shotOf(await drawn(svg, width, height, name, "aside"), staves);
      await shelf!.put(name, shot, how === "aside");
    }
    await shelf!.glance(page, { aspect: own, span, staves, names: { ...seen?.names, [size]: name } });
    await answer({ ...shot, staves }, span);
  } catch (error) { say({ id, refused: error instanceof Error ? error.message : String(error) }); } finally {
    if (how === "now") { urgent -= 1; if (!urgent) for (const go of waiting.splice(0)) go(); }
  }
}

async function whole({ id, whole: { page, width, height } }: Whole) {
  urgent += 1; quick += 1;
  try {
    const began = performance.now(), [seen] = shelf ? await shelf.glances([page]) : [null], name = seen?.names[`${width}x${height}`];
    const had = name ? await shelf!.get(name) : null, bitmap = had ? await textureOf(had.full, width, height).catch(() => null) : null;
    if (bitmap && bitmap.width === width && bitmap.height === height) say({ id, bitmap, kept: true, span: seen!.span, staves: seen!.staves ?? had!.staves, ms: performance.now() - began }, [bitmap]);
    else { bitmap?.close(); say({ id }); }
  } catch { say({ id }); } finally {
    urgent -= 1; quick -= 1;
    if (!quick) for (const go of unquick.splice(0)) go();
    if (!urgent) for (const go of waiting.splice(0)) go();
  }
}

async function glances({ id, glances: pages }: Glances) {
  const seen: Seen[] = [];
  try {
    const got = shelf ? await shelf.glances(pages) : [];
    got.forEach((g, k) => { if (g) seen.push({ page: pages[k], aspect: g.aspect, span: g.span, sizes: Object.keys(g.names), staves: g.staves }); });
  } catch { /* those that came */ }
  say({ id, seen });
}

// A page's markings painted here as the page itself is: 239 of them are 60-75
// ms of the tablet's main thread at once, and painted there a few at a time
// they came after their page (the owner, 2027-01-01: "Drawn notes sometimes
// takes a bit of time to pop up after a page turn").
let faced: Promise<boolean> | null = null;
const faceOf = (face: MarksAsk["face"]): Promise<boolean> => (!face ? Promise.resolve(true) : (faced ??= (async () => {
  // (from its bytes: see `fontBytes`)
  const got = await fetch(face.url);
  if (!got.ok) return false;
  const font = new FontFace(face.family, await got.arrayBuffer(), { weight: "100 900" });
  await font.load();
  (self as unknown as { fonts: Fonts }).fonts.add(font);
  return true;
})().catch(() => { faced = null; return false; })));
async function marks({ id, marks: m }: Marks) {
  quick += 1;
  try {
    if (!(await faceOf(m.face))) { say({ id, refused: "the markings' font did not load" }); return; }
    const pass = (which: "ink" | "highlight"): ImageBitmap => {
      const canvas = new OffscreenCanvas(m.width, m.height), ctx = canvas.getContext("2d")!;
      for (const _ of markSteps(ctx, m.items, { K: m.K, sx: m.width / m.K, sy: m.height / (m.K * m.aspect), night: m.night, paper: m.paper, pass: which, fonts: m.fonts })) { /* all */ }
      const made = canvas.transferToImageBitmap();
      letGo(canvas);
      return made;
    };
    const bitmap = pass("ink"), glow = m.highlights ? pass("highlight") : undefined;
    say({ id, bitmap, glow }, glow ? [bitmap, glow] : [bitmap]);
  } catch (error) { say({ id, refused: error instanceof Error ? error.message : String(error) }); } finally {
    quick -= 1;
    if (!quick) for (const go of unquick.splice(0)) go();
  }
}

async function load({ id, load: pages }: Load) {
  try {
    const seen = shelf ? await shelf.glances(pages.map((p) => p.page)) : [];
    for (let k = 0; k < seen.length; k++) { const name = seen[k]?.names[pages[k].size]; if (name) { await free(); await shelf!.get(name); } }
  } catch { /* read when they are wanted */ }
  say({ id });
}

self.onmessage = (e: MessageEvent<Ask | Keep | Whole | Glances | Load | Tidy | Marks | { let: "go" | "all"; id?: number }>) => {
  const m = e.data;
  if ("let" in m) { if (m.let === "go") { shelf?.close(); drew.clear(); drewStaves.clear(); lastStaves = null; } else void (shelf?.clear() ?? Promise.resolve()).finally(() => say({ id: m.id ?? 0 })); return; }
  if ("keep" in m) void keep(m);
  else if ("marks" in m) void marks(m);
  else if ("whole" in m) void whole(m);
  else if ("glances" in m) void glances(m);
  else if ("load" in m) void load(m);
  else if ("tidy" in m) void (shelf?.tidy(new Set(m.tidy)) ?? Promise.resolve()).finally(() => say({ id: m.id }));
  else void picture(m);
};
