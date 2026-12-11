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

function bench(): Worker | null {
  if (worker !== undefined) return worker;
  if (madeHere() || typeof Worker === "undefined" || typeof OffscreenCanvas === "undefined" || typeof ImageBitmap === "undefined") return (worker = null);
  try {
    worker = new Worker(new URL("./flat.worker.ts", import.meta.url), { type: "module" });
  } catch {
    return (worker = null);
  }
  worker.onmessage = (e: MessageEvent<Answer>) => {
    const { id, bitmap, refused, ms } = e.data;
    if (refused) performance.measure?.("picture refused", { detail: refused });
    else if (ms !== undefined) performance.measure?.("picture drawn aside", { start: performance.now() - ms, detail: ms });
    waiting.get(id)?.(bitmap ?? null);
    waiting.delete(id);
  };
  // A worker that cannot start (its script refused, say) is not asked again.
  worker.onerror = () => {
    worker?.terminate();
    worker = null;
    for (const done of waiting.values()) done(null);
    waiting.clear();
  };
  return worker;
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
    waiting.set(id, done);
    w.postMessage({ id, svg, width, height });
  });
}
