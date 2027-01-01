// A page's picture made in a worker (`flat.worker.ts`), so that the main
// thread only puts the finished bitmap on its canvas.  Null where the worker
// cannot draw it (`flat.ts` refuses what it does not know, or the platform
// has no OffscreenCanvas in workers): the page is then drawn the old way.

import { pictureCoarse, pictureSize } from "../pages";
import type { MarksAsk, Seen } from "./flat.worker";
import { boxesKnown, type Boxes } from "./stack";

type Answer = { id: number; bitmap?: ImageBitmap; glow?: ImageBitmap; staves?: Boxes | null; refused?: string; ms?: number; kept?: boolean; aspect?: number; span?: string; seen?: Seen[] };

let worker: Worker | null | undefined;
let asked = 0;
const waiting = new Map<number, (bitmap: ImageBitmap | null, answer: Answer | null) => void>();
/** The pages out with the worker, by name (`nameOf`). */
const out = new Map<number, string>();

/** `localStorage["sheeets.pictures"] = "here"` makes pictures the old way, on
 *  the main thread: to hold the two against each other in one build
 *  (`tools/turn-white.mjs --here`). */
function madeHere(): boolean {
  try { return localStorage.getItem("sheeets.pictures") === "here"; } catch { return false; }
}

// A worker's fault can take the whole tab with it, not only the worker: Edge
// 160 dies for a FontFace made from a data: url in a worker, which no answer,
// error or timer here can see (NOTES.md, "A tab killed by a font in the
// worker").  So a mark is left while the worker holds pages, naming them, and
// taken away when it has none and when the page is left or put away.  A tab
// that finds the mark on starting died while something was being drawn.
//
// That alone says little: an app updated, stopped or killed in that moment
// leaves the same mark.  One such death used to turn the worker off until the
// browser was another version, and on the owner's tablet it had: every page
// was then 290-890 ms of the main thread (trace of 2026-12-21).  So a page the
// tab died with twice is drawn the old way, and the worker is given up on only
// after three deaths with not one page drawn between them.  (Two of the app's
// tabs drawing at once could leave a mark the other finds; that costs little.)
export const DRAWING = "sheeets.pictures.drawing";
export const DEATHS = "sheeets.pictures.deaths";
/** What an app up to 0.8.1 kept after one death: no longer believed. */
export const CRASHED = "sheeets.pictures.crashed";
const PAGE_DEATHS = 2, ALL_DEATHS = 3, PAGES_KEPT = 24;

/** `run`: deaths since a page was last drawn; `pages`: how often the tab died with each out. */
type Deaths = { browser: string; run: number; pages: Record<string, number> };
let deaths: Deaths | null = null;

function storage(): Storage | null {
  try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; }
}

/** A short name for a drawing: a few dozen of its letters, not all 400,000. */
function nameOf(svg: string): string {
  let h = svg.length | 0;
  for (let k = 0, by = Math.max(1, Math.floor(svg.length / 97)); k < svg.length; k += by) h = (Math.imul(h, 31) + svg.charCodeAt(k)) | 0;
  return `${svg.length.toString(36)}.${(h >>> 0).toString(36)}`;
}

function keepDeaths(): void {
  try {
    const s = storage();
    if (deaths && (deaths.run || Object.keys(deaths.pages).length)) s?.setItem(DEATHS, JSON.stringify(deaths));
    else s?.removeItem(DEATHS);
  } catch { /* nothing kept: the worker is tried */ }
}

/** Read once as the worker is first wanted: what earlier tabs died of. */
function countDeaths(): Deaths {
  const browser = typeof navigator === "undefined" ? "" : navigator.userAgent;
  const none: Deaths = { browser, run: 0, pages: {} };
  deaths = none;
  const s = storage();
  if (!s) return none;
  try {
    s.removeItem(CRASHED);
    let had: Partial<Deaths> | null = null;
    try { had = JSON.parse(s.getItem(DEATHS) ?? "null"); } catch { /* not ours */ }
    if (had?.browser === browser && typeof had.run === "number" && had.pages) deaths = { browser, run: had.run, pages: { ...had.pages } };
    const mark = s.getItem(DRAWING);
    if (mark !== null) {
      s.removeItem(DRAWING);
      deaths.run += 1;
      let out: unknown = null;
      try { out = JSON.parse(mark); } catch { /* an older app's */ }
      if (Array.isArray(out)) for (const page of out) deaths.pages[String(page)] = (deaths.pages[String(page)] ?? 0) + 1;
      const names = Object.keys(deaths.pages);
      for (const old of names.slice(0, Math.max(0, names.length - PAGES_KEPT))) delete deaths.pages[old];
    }
    if (mark !== null || had) keepDeaths();
  } catch { /* nothing kept: the worker is tried */ }
  return deaths;
}

/** A page came back: the worker draws in this browser, this page among them. */
function drewIt(name: string): void {
  if (!deaths || (!deaths.run && !(name in deaths.pages))) return;
  deaths.run = 0;
  delete deaths.pages[name];
  keepDeaths();
}

/** The mark set as a page goes to the worker, and taken away when the last comes back. */
function mark(on: boolean): void {
  try { const s = storage(); if (on) s?.setItem(DRAWING, JSON.stringify([...out.values()])); else s?.removeItem(DRAWING); } catch { /* see countDeaths */ }
}

/** Pages asked of the worker there is now. */
let done = 0;
let ending: ReturnType<typeof setTimeout> | undefined, listens = false;

function bench(): Worker | null {
  clearTimeout(ending);
  if (worker !== undefined) return worker;
  done = 0;
  if (madeHere() || typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined" || typeof ImageBitmap === "undefined") return (worker = null);
  if (countDeaths().run >= ALL_DEATHS) {
    try { performance.measure?.("pictures made here: the tab died drawing aside", { start: performance.now() }); } catch { /* never worth a page */ }
    return (worker = null);
  }
  try {
    worker = new Worker(new URL("./flat.worker.ts", import.meta.url), { type: "module" });
  } catch {
    return (worker = null);
  }
  worker.onmessage = (e: MessageEvent<Answer>) => {
    const { id, bitmap, refused, ms, kept } = e.data;
    // The page is answered first: nothing below may keep it waiting.  (0.7.4
    // measured a refusal with `detail` alone, which the User Timing spec makes
    // a TypeError; the throw came before the answer, and every refused page
    // stayed blank in Play for good.)
    const answer = waiting.get(id);
    done += 1;
    const name = out.get(id);
    waiting.delete(id);
    out.delete(id);
    if (!waiting.size) mark(false);
    if (name) drewIt(name);
    heard();
    answer?.(bitmap ?? null, e.data);
    try {
      const now = performance.now();
      if (refused) performance.measure?.("picture refused", { start: now, detail: refused });
      else if (ms !== undefined) performance.measure?.(name && name.includes("|") ? "picture got ready" : kept ? "picture decoded aside" : "picture drawn aside", { start: now - ms, end: now, detail: ms });
    } catch { /* a measure is never worth a page */ }
  };
  // A worker that cannot start (its script refused, say) is not asked again.
  worker.onerror = () => giveUp();
  // (left with pages still out: not a death; back from the page cache with them, marked again)
  if (typeof addEventListener === "function" && !listens) {
    listens = true;
    addEventListener("pagehide", () => mark(false));
    addEventListener("pageshow", () => { if (waiting.size) mark(true); });
    // (put away: the system may end the app there, and its timers stand still.
    // Brought back, the worker's silence is counted from now)
    addEventListener("visibilitychange", () => {
      const away = document.visibilityState === "hidden";
      if (!waiting.size) return;
      mark(!away);
      if (away) { clearTimeout(watch); watch = undefined; } else heard();
    });
  }
  return worker;
}

/** The worker is let go and every page waiting on it is drawn the old way;
 *  it is not asked again this session. */
function giveUp(): void {
  clearTimeout(watch);
  watch = undefined;
  worker?.terminate();
  worker = null;
  const all = [...waiting.values()];
  waiting.clear();
  out.clear();
  mark(false);
  for (const done of all) done(null, null);
}

/** A worker that stays silent this long while pages wait for it is taken to
 *  be stuck.  It answers a page in 85-440 ms on the owner's tablet; a whole
 *  part queued at once is a few seconds, and each answer starts the clock again. */
export const SILENCE_MS = 5000;
let watch: ReturnType<typeof setTimeout> | undefined;
function heard(): void {
  clearTimeout(watch);
  watch = waiting.size ? setTimeout(giveUp, SILENCE_MS) : undefined;
}

/** Started ahead, so that the first page does not wait for the worker's script. */
export function warmPictures(): void {
  bench();
}

/** The page's picture at this size, drawn in the worker; it comes as null
 *  where the worker could not draw it.  Null at once where there is no
 *  worker: the old way is then begun in the same task, as before. */
export function flatPicture(svg: string, width: number, height: number): Promise<ImageBitmap | null> | null {
  const w = bench();
  if (!w) return null;
  const name = nameOf(svg);
  if ((deaths?.pages[name] ?? 0) >= PAGE_DEATHS) return null;
  // (got ready ahead and turned to before it came: one drawing answers both)
  const same = drawing.find((d) => d.svg === svg && d.width === width && d.height === height);
  if (same) return same.come;
  const id = ++asked;
  const come = new Promise<ImageBitmap | null>((done) => {
    // (where its bars are comes with it: known before the picture is put on)
    waiting.set(id, (bitmap, a) => { drawing = drawing.filter((d) => d.id !== id); if (bitmap && a?.staves) boxesKnown(svg, a.staves); done(bitmap); });
    out.set(id, name);
    mark(true);
    if (watch === undefined) heard();
    try { w.postMessage({ id, svg, width, height }); } catch { giveUp(); }
  });
  if (waiting.has(id)) drawing.push({ id, svg, width, height, come });
  return come;
}
let drawing: { id: number; svg: string; width: number; height: number; come: Promise<ImageBitmap | null> }[] = [];

/** A page got ready: its picture in the worker's memory and on the device
 *  (`flat.worker.ts`), made there if the device has none.  The page is named as
 *  the device keeps its drawing (`kept.ts`, `pageKey`); no text of it passes
 *  this thread.  `aspect` comes back where the page is of another shape, and
 *  so of another size, than asked for.  `how`: "now", it is wanted on the
 *  screen and comes back; "aside", for a piece not open, on the device alone.
 *  Null where there is no worker to do it. */
export type Made = { kept: boolean; bitmap: ImageBitmap | null; aspect?: number; span?: string; staves?: Boxes | null; refused?: boolean };
export function pictureReady(key: string, page: string, width: number, height: number, aspect: number, how?: "now" | "aside"): Promise<Made | null> | null {
  return askFor(key, { keep: { key, page, width, height, aspect, how } })?.then(({ bitmap, a }) => (a ? { kept: !!a.kept, bitmap, aspect: a.aspect, span: a.span, staves: a.staves, refused: !!a.refused } : null)) ?? null;
}
function askFor(key: string, what: object): Promise<{ bitmap: ImageBitmap | null; a: Answer | null }> | null {
  const w = bench();
  if (!w || (deaths?.pages[key] ?? 0) >= PAGE_DEATHS) return null;
  const id = ++asked;
  return new Promise((done) => {
    waiting.set(id, (bitmap, a) => done({ bitmap, a }));
    out.set(id, key);
    mark(true);
    if (watch === undefined) heard();
    try { w.postMessage({ id, ...what }); } catch { giveUp(); }
  });
}
/** A page's finished picture found by what its drawing is called on the
 *  device (`KeptStore.idOf`), nothing of the drawing read; null where none is
 *  kept at that size.  One asked for twice is made once. */
type WholeOne = { bitmap: ImageBitmap; span: string; staves?: Boxes | null };
export function wholePicture(page: string, width: number, height: number): Promise<WholeOne | null> {
  const name = `${page}|${width}x${height}`, had = wholes.get(name);
  if (had) return had;
  const come = (askFor(name, { whole: { page, width, height } }) ?? Promise.resolve(null)).then((got) => (got?.bitmap ? { bitmap: got.bitmap, span: got.a?.span ?? "", ...(got.a?.staves ? { staves: got.a.staves } : {}) } : null)).finally(() => wholes.delete(name));
  wholes.set(name, come);
  return come;
}
const wholes = new Map<string, Promise<WholeOne | null>>();
/** A page's markings painted in the worker; null where it cannot: they are painted here. */
export function marksPicture(ask: MarksAsk): Promise<{ ink: ImageBitmap; glow: ImageBitmap | null } | null> | null {
  return askFor("markings", { marks: ask })?.then((got) => (got?.bitmap ? { ink: got.bitmap, glow: got.a?.glow ?? null } : null)) ?? null;
}
/** The picture of a page of a piece not open, `width` across the screen from the
 *  page's shape: made and kept on the device, true once it is. */
export async function pictureMade(key: string, page: string, width: (aspect: number) => number, density: number): Promise<boolean> {
  for (let k = 0; k < 2; k++) {
    const { width: w, height: h } = pictureSize(width(shape), shape, density);
    // (laid out where it is shown, not a picture)
    if (w < 2 || pictureCoarse(width(shape), width(shape) * shape, density)) return false;
    const got = await pictureReady(key, page, w, h, shape, "aside");
    if (!got || got.kept || got.aspect === undefined) return !!got?.kept;
    shape = got.aspect;
  }
  return false;
}
/** The shape of the page made last: most are of one. */
let shape = 1.414;
/** What the device knows of the pages of these names, those it has pictures of. */
export async function glancesOf(pages: string[]): Promise<Seen[]> {
  return (await askFor("glances", { glances: pages }))?.a?.seen ?? [];
}
/** Their finished pictures taken into the worker's memory, in this order. */
export async function loadPictures(pages: { page: string; size: string }[]): Promise<void> { if (pages.length) await askFor("glances", { load: pages }); }
/** The code that draws them: one made by another is made again. */
declare const __DRAWER__: string;
export const GLANCED_BY = typeof __DRAWER__ === "string" ? __DRAWER__ : "";
/** Those of drawings the device no longer keeps let go. */
export async function tidyGlances(pages: string[]): Promise<void> { await askFor("glances", { tidy: pages }); }
export type { Seen };

/** The piece's screen has gone: what the worker has in memory for it is let
 *  go, and the worker itself unless a piece is opened soon: what its work left
 *  is not collected while it has nothing to do. */
export const LET_GO = 8000;
export function letPicturesGo(): void {
  if (!worker) return;
  worker.postMessage({ let: "go" });
  clearTimeout(ending);
  ending = setTimeout(() => stopWorker(), LET_GO);
}
function stopWorker(): boolean {
  if (!worker || waiting.size) return false;
  worker.terminate();
  worker = undefined;
  return true;
}

/** Nothing has been pressed for long and every page is ready: a worker that
 *  has got many ready is changed for a new one, which holds nothing.  (The
 *  pictures it made are on the device; read from there in 2-4 ms.) */
export const RENEWED_AFTER = 8;
export function renewPictures(): boolean { return done >= RENEWED_AFTER && stopWorker() && !!bench(); }

/** Signed out, or no copy wanted on this device: every picture kept is let go. */
export async function clearPictures(): Promise<void> {
  const w = bench();
  if (!w) { try { indexedDB.deleteDatabase("sheeets-pictures"); } catch { /* none here */ } return; }
  const id = ++asked;
  await new Promise<void>((done) => { waiting.set(id, () => done()); if (watch === undefined) heard(); w.postMessage({ let: "all", id }); });
}

/** For tests: forget the worker so the next page starts a new one, as in the
 *  next tab; `died`: this one ended with its pages still out. */
export function resetPictures(how: { died?: boolean } = {}): void {
  clearTimeout(watch);
  watch = undefined;
  worker?.terminate();
  worker = undefined;
  waiting.clear();
  out.clear();
  drawing = [];
  deaths = null;
  listens = false;
  if (!how.died) mark(false);
}
