// A page's picture made in a worker (`flat.worker.ts`), so that the main
// thread only puts the finished bitmap on its canvas.  Null where the worker
// cannot draw it (`flat.ts` refuses what it does not know, or the platform
// has no OffscreenCanvas in workers): the page is then drawn the old way.

type Answer = { id: number; bitmap?: ImageBitmap; refused?: string; ms?: number };

let worker: Worker | null | undefined;
let asked = 0;
const waiting = new Map<number, (bitmap: ImageBitmap | null) => void>();

/** `localStorage["sheeets.pictures"] = "here"` makes pictures the old way, on
 *  the main thread: to hold the two against each other in one build
 *  (`tools/turn-white.mjs --here`). */
function madeHere(): boolean {
  try { return localStorage.getItem("sheeets.pictures") === "here"; } catch { return false; }
}

// A worker's fault can take the whole tab with it, not only the worker: Edge
// 160 dies for a FontFace made from a data: url in a worker, which no answer,
// error or timer here can see (NOTES.md, "A tab killed by a font in the
// worker").  So a mark is left while the worker holds pages, and taken away
// when it has none and when the page is left.  A tab that finds it on
// starting died drawing: this browser's pages are made the old way from then
// on, until it is another version (its user agent).  (Two of the app's tabs
// drawing at once could leave a mark the other finds; that costs speed only.)
export const DRAWING = "sheeets.pictures.drawing";
export const CRASHED = "sheeets.pictures.crashed";

function storage(): Storage | null {
  try { return typeof localStorage === "undefined" ? null : localStorage; } catch { return null; }
}

/** The worker was drawing when this browser last died, and it is the same browser. */
function diedDrawing(): boolean {
  const s = storage();
  if (!s) return false;
  try {
    const browser = typeof navigator === "undefined" ? "" : navigator.userAgent;
    if (s.getItem(DRAWING) !== null) { s.removeItem(DRAWING); s.setItem(CRASHED, browser); }
    const died = s.getItem(CRASHED);
    if (died === null) return false;
    if (died === browser) return true;
    s.removeItem(CRASHED);
  } catch { /* nothing kept: the worker is tried */ }
  return false;
}

/** The mark set when the first page goes to the worker, and taken away when the last comes back. */
function mark(on: boolean): void {
  try { const s = storage(); if (on) s?.setItem(DRAWING, String(Date.now())); else s?.removeItem(DRAWING); } catch { /* see diedDrawing */ }
}

function bench(): Worker | null {
  if (worker !== undefined) return worker;
  if (madeHere() || typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined" || typeof ImageBitmap === "undefined") return (worker = null);
  if (diedDrawing()) {
    try { performance.measure?.("pictures made here: the tab died drawing aside", { start: performance.now() }); } catch { /* never worth a page */ }
    return (worker = null);
  }
  try {
    worker = new Worker(new URL("./flat.worker.ts", import.meta.url), { type: "module" });
  } catch {
    return (worker = null);
  }
  worker.onmessage = (e: MessageEvent<Answer>) => {
    const { id, bitmap, refused, ms } = e.data;
    // The page is answered first: nothing below may keep it waiting.  (0.7.4
    // measured a refusal with `detail` alone, which the User Timing spec makes
    // a TypeError; the throw came before the answer, and every refused page
    // stayed blank in Play for good.)
    const done = waiting.get(id);
    waiting.delete(id);
    if (!waiting.size) mark(false);
    heard();
    done?.(bitmap ?? null);
    try {
      const now = performance.now();
      if (refused) performance.measure?.("picture refused", { start: now, detail: refused });
      else if (ms !== undefined) performance.measure?.("picture drawn aside", { start: now - ms, end: now, detail: ms });
    } catch { /* a measure is never worth a page */ }
  };
  // A worker that cannot start (its script refused, say) is not asked again.
  worker.onerror = () => giveUp();
  // (left with pages still out: not a death; back from the page cache with them, marked again)
  if (typeof addEventListener === "function") {
    addEventListener("pagehide", () => mark(false));
    addEventListener("pageshow", () => { if (waiting.size) mark(true); });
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
  mark(false);
  for (const done of all) done(null);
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
  const id = ++asked;
  return new Promise((done) => {
    if (!waiting.size) mark(true);
    waiting.set(id, done);
    if (watch === undefined) heard();
    try { w.postMessage({ id, svg, width, height }); } catch { giveUp(); }
  });
}

/** For tests: forget the worker so the next page starts a new one. */
export function resetPictures(): void {
  clearTimeout(watch);
  watch = undefined;
  worker?.terminate();
  worker = undefined;
  waiting.clear();
  mark(false);
}
