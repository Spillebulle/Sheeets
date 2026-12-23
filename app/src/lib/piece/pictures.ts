// Pages drawn as flat pictures, kept after their page leaves the stand's
// reach.  Rasterizing a Verovio page is done on the main thread (a long task
// two frames after a turn, which lands on the next one at x6); turning back
// and forth made the same page again on every turn.  A picture kept is put
// back with one copy.  (Task 12 fix round 1; figures in NOTES.md.)
//
// Keyed by the drawing's text itself (the drawing hands back the same text
// for a page not changed; a changed page is other text), then by size.  The
// text is not copied into a longer key: hashing a page's text anew on each
// look-up would cost what is saved.

/** About 9 MB each at 1200 x 1920: the page shown, those a turn reaches, the
 *  next few the way the pages are being turned and one behind (`nearby.ts`).
 *  Six at least, whatever their size (a large screen's are larger).  Every
 *  other page of the piece is kept compressed, in the worker. */
export const KEPT_BYTES = 6 * 1200 * 1920 * 4;

const kept = new Map<string, Map<string, ImageBitmap>>();
let held = 0;
const bytes = (b: ImageBitmap) => (b.width || 0) * (b.height || 0) * 4;
const order: [string, string][] = [];        // the one used longest ago first

function touch(svg: string, size: string) {
  const at = order.findIndex(([s, z]) => s === svg && z === size);
  if (at >= 0) order.splice(at, 1);
  order.push([svg, size]);
}

/** A picture kept for this drawing at this size, or null. */
export function keptPicture(svg: string, width: number, height: number): ImageBitmap | null {
  const size = `${width}x${height}`, got = kept.get(svg)?.get(size) ?? null;
  if (got) touch(svg, size);
  return got;
}

/** A picture kept for this drawing at any size, the last one used: shown for
 *  the page itself while that is being laid out behind it (`Page.svelte`). */
export function anyPicture(svg: string): ImageBitmap | null {
  const all = kept.get(svg);
  return all?.size ? [...all.values()].at(-1)! : null;
}

/** Keep a picture just painted; the one used longest ago goes. */
export function keepPicture(svg: string, width: number, height: number, from: CanvasImageSource): Promise<ImageBitmap | null> {
  if (typeof createImageBitmap !== "function") return Promise.resolve(null);
  return createImageBitmap(from as ImageBitmapSource).then((bitmap) => { keepBitmap(svg, width, height, bitmap); return bitmap; }, () => null);
}

/** A picture put on a page's canvas.  The canvas is not drawn on: it is handed
 *  the bitmap, which it then shares with the one kept (a second handle on one
 *  picture, no copy: it comes before the next frame).  Drawn on it instead, a
 *  picture was on the graphics chip twice, and once more for every page
 *  turned to (`flat.worker.ts`, `texture`).  `still`: it is wanted still. */
export function putPicture(canvas: HTMLCanvasElement, picture: ImageBitmap, still: () => boolean = () => true): Promise<void> {
  const ctx = canvas.getContext("bitmaprenderer");
  const drawn = () => {
    if (!still()) return;
    canvas.width = picture.width; canvas.height = picture.height;
    canvas.getContext("2d")?.drawImage(picture, 0, 0);
  };
  if (!ctx?.transferFromImageBitmap || typeof createImageBitmap !== "function") { drawn(); return Promise.resolve(); }
  return createImageBitmap(picture).then((one) => {
    if (!still()) { one.close(); return; }
    if (canvas.width !== one.width || canvas.height !== one.height) { canvas.width = one.width; canvas.height = one.height; }
    ctx.transferFromImageBitmap(one);
  });
}

/** A page's canvas done with: its picture given back soon, not when the
 *  garbage is next collected, which in Play it is not for minutes.  Two
 *  things, both seen in Chromium's own count of its memory (`what-holds.mjs`,
 *  12 canvases of 9 MB):
 *  - told to hold no picture (`transferFromImageBitmap(null)`) a canvas lays
 *    out an empty one of its own size, 9 MB again: it is made small first;
 *  - whatever it is told, what puts pages on the glass keeps its last picture
 *    until the canvas is drawn with another or collected.  So once pages are
 *    no longer being turned the canvases taken out are drawn once more, one
 *    pixel large with nothing on it. */
export function emptyCanvas(canvas: HTMLCanvasElement): void {
  const ctx = canvas.getContext("bitmaprenderer");
  const had = canvas.width > 1;
  canvas.width = canvas.height = 1;
  if (!ctx?.transferFromImageBitmap) { canvas.width = canvas.height = 0; return; }
  if (!had || typeof OffscreenCanvas === "undefined") return;
  done.push(canvas);
  clearTimeout(clearing);
  clearing = setTimeout(clearAway, CLEARED);
}
/** How long after the last canvas was done with. */
const CLEARED = 400;
let done: HTMLCanvasElement[] = [], clearing: ReturnType<typeof setTimeout> | undefined;
function clearAway(): void {
  const all = done.filter((c) => !c.isConnected);
  done = [];
  if (!all.length) return;
  const room = document.createElement("div");
  room.setAttribute("aria-hidden", "true");
  // (not made invisible: what is not drawn keeps its picture)
  room.style.cssText = "position:fixed;left:0;top:0;width:1px;height:1px;overflow:hidden;pointer-events:none";
  for (const canvas of all) {
    const one = new OffscreenCanvas(1, 1);
    one.getContext("2d");
    canvas.getContext("bitmaprenderer")?.transferFromImageBitmap(one.transferToImageBitmap());
    canvas.style.cssText = "position:absolute;left:0;top:0;width:1px;height:1px";
    room.append(canvas);
  }
  document.body.append(room);
  const gone = () => { clearTimeout(late); room.remove(); };
  const late = setTimeout(gone, 1000);               // (no frame comes to a screen nobody sees)
  requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(gone)));
}

/** Nothing has been pressed for long: only these pages' pictures stay, the
 *  others are in the worker, compressed (`nearby.ts`). */
export function keepOnly(svgs: ReadonlySet<string>): void {
  for (let k = order.length - 1; k >= 0; k--) {
    const [s, z] = order[k];
    if (svgs.has(s)) continue;
    order.splice(k, 1);
    const of = kept.get(s), old = of?.get(z);
    if (old) { held -= bytes(old); old.close(); }
    of?.delete(z);
    if (of && !of.size) kept.delete(s);
  }
}

/** A picture nobody here wants any more: closed, unless another who asked for it keeps it (`flatPicture` answers both with one). */
export function dropPicture(bitmap: ImageBitmap): void {
  setTimeout(() => { for (const sizes of kept.values()) for (const one of sizes.values()) if (one === bitmap) return; bitmap.close(); }, 0);
}

/** Keep a picture made as a bitmap (in the worker, `flatpic.ts`): kept as it is, not copied. */
export function keepBitmap(svg: string, width: number, height: number, bitmap: ImageBitmap): void {
  const size = `${width}x${height}`;
  const sizes = kept.get(svg) ?? new Map<string, ImageBitmap>();
  const had = sizes.get(size);
  if (had) held -= bytes(had);
  if (had && had !== bitmap) had.close();
  sizes.set(size, bitmap);
  kept.set(svg, sizes);
  touch(svg, size);
  held += bytes(bitmap);
  while (held > KEPT_BYTES && order.length > 6) {
    const [s, z] = order.shift()!, of = kept.get(s), old = of?.get(z);
    if (old) { held -= bytes(old); old.close(); }
    of?.delete(z);
    if (of && !of.size) kept.delete(s);
  }
}

// The pages of the piece small, some 200 px across (0.25 MB each): what is
// shown of a page turned to before its own picture is here (a jump far off).
// Named by what the device calls the page's own drawing (`KeptStore.idOf`),
// another each time a page is drawn: no page is found by another's name.
export const SMALLS = 80;
const smalls = new Map<string, { bitmap: ImageBitmap; sizes: string[] }>();
export function smallPicture(key: string): ImageBitmap | null { return smalls.get(key)?.bitmap ?? null; }
/** The small picture is here and the page's own at this size is kept (`nearby.ts`: that page is ready). */
export function smallOf(key: string, width: number, height: number): boolean { return !!smalls.get(key)?.sizes.includes(`${width}x${height}`); }
export function keepSmall(key: string, sizes: string[], bitmap: ImageBitmap): void {
  forgetSmall(key);
  smalls.set(key, { bitmap, sizes });
  for (const [old, one] of smalls) { if (smalls.size <= SMALLS) break; one.bitmap.close(); smalls.delete(old); }
}
export function forgetSmall(key: string): void { smalls.get(key)?.bitmap.close(); smalls.delete(key); }
export function forgetSmalls(prefix = ""): void { for (const key of [...smalls.keys()]) if (key.startsWith(prefix)) forgetSmall(key); }
/** A small picture put on a canvas, which is stretched to its page. */
export function putSmall(canvas: HTMLCanvasElement, small: ImageBitmap): void {
  canvas.width = small.width; canvas.height = small.height;
  canvas.getContext("2d")?.drawImage(small, 0, 0);
}

/** Says so when the graphics chip lost what it held (its driver ended, or
 *  the system took the memory from an app in the background): the pictures
 *  held are textures there, and every page would stay white.  Told by a canvas
 *  of its own, and as the screen is seen again by a texture that has to be
 *  black still.  Returns what stops it. */
export function watchChip(lost: () => void): () => void {
  if (typeof OffscreenCanvas === "undefined" || typeof document === "undefined") return () => {};
  const SIDE = 300;                                  // (a smaller canvas is not put on the chip)
  let mark: ImageBitmap | null = null;
  const lay = () => {
    try {
      const canvas = new OffscreenCanvas(SIDE, SIDE);
      canvas.getContext("2d")?.fillRect(0, 0, SIDE, SIDE);
      mark = canvas.transferToImageBitmap();
    } catch { mark = null; }
  };
  const whole = (): boolean => {
    if (!mark) return true;
    try {
      const read = new OffscreenCanvas(1, 1).getContext("2d", { willReadFrequently: true })!;
      read.drawImage(mark, 0, 0, 1, 1);
      return read.getImageData(0, 0, 1, 1).data[3] > 0;
    } catch { return true; }
  };
  const again = () => { mark?.close(); lay(); lost(); };
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = SIDE;
  canvas.getContext("2d")?.fillRect(0, 0, SIDE, SIDE);
  const seen = () => { if (document.visibilityState === "visible" && !whole()) again(); };
  canvas.addEventListener("contextrestored", again);
  document.addEventListener("visibilitychange", seen);
  lay();
  return () => {
    canvas.removeEventListener("contextrestored", again);
    document.removeEventListener("visibilitychange", seen);
    canvas.width = canvas.height = 0;
    mark?.close();
    mark = null;
  };
}

/** The piece's screen has gone: every picture is let go (about 9 MB each). */
export function forgetPictures(): void {
  for (const sizes of kept.values()) for (const bitmap of sizes.values()) bitmap.close();
  kept.clear();
  order.length = 0;
  held = 0;
  forgetSmalls();
}
