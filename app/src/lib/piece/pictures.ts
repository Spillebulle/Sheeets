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
export function keepPicture(svg: string, width: number, height: number, from: CanvasImageSource): void {
  if (typeof createImageBitmap !== "function") return;
  const size = `${width}x${height}`;
  createImageBitmap(from as ImageBitmapSource).then((bitmap) => keepBitmap(svg, width, height, bitmap), () => {});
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
// Named as the device keeps the page's drawing (`pageKey`: the version with the
// edits not sent, the print, the page), so another version, print or edit has
// none until its own is made; let go where the same name is drawn anew.
export const SMALLS = 80;
const smalls = new Map<string, { bitmap: ImageBitmap; size: string }>();
export function smallPicture(key: string): ImageBitmap | null { return smalls.get(key)?.bitmap ?? null; }
/** The small picture is here and was made with the page's own at this size (`nearby.ts`: that page is ready). */
export function smallOf(key: string, width: number, height: number): boolean { return smalls.get(key)?.size === `${width}x${height}`; }
export function keepSmall(key: string, width: number, height: number, bitmap: ImageBitmap): void {
  forgetSmall(key);
  smalls.set(key, { bitmap, size: `${width}x${height}` });
  for (const [old, one] of smalls) { if (smalls.size <= SMALLS) break; one.bitmap.close(); smalls.delete(old); }
}
/** The page of this name is another drawing now. */
export function forgetSmall(key: string): void { smalls.get(key)?.bitmap.close(); smalls.delete(key); }
export function forgetSmalls(prefix = ""): void { for (const key of [...smalls.keys()]) if (key.startsWith(prefix)) forgetSmall(key); }
/** A small picture put on a canvas, which is stretched to its page. */
export function putSmall(canvas: HTMLCanvasElement, small: ImageBitmap): void {
  canvas.width = small.width; canvas.height = small.height;
  canvas.getContext("2d")?.drawImage(small, 0, 0);
}

/** The piece's screen has gone: every picture is let go (about 9 MB each). */
export function forgetPictures(): void {
  for (const sizes of kept.values()) for (const bitmap of sizes.values()) bitmap.close();
  kept.clear();
  order.length = 0;
  held = 0;
  forgetSmalls();
}
