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

/** About 9 MB each at 1200 x 1920. */
export const KEPT = 6;

const kept = new Map<string, Map<string, ImageBitmap>>();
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

/** Keep a picture made as a bitmap (in the worker, `flatpic.ts`): kept as it is, not copied. */
export function keepBitmap(svg: string, width: number, height: number, bitmap: ImageBitmap): void {
  const size = `${width}x${height}`;
  const sizes = kept.get(svg) ?? new Map<string, ImageBitmap>();
  const had = sizes.get(size);
  if (had && had !== bitmap) had.close();
  sizes.set(size, bitmap);
  kept.set(svg, sizes);
  touch(svg, size);
  while (order.length > KEPT) {
    const [s, z] = order.shift()!, of = kept.get(s);
    of?.get(z)?.close(); of?.delete(z);
    if (of && !of.size) kept.delete(s);
  }
}

/** The piece's screen has gone: every picture is let go (about 9 MB each). */
export function forgetPictures(): void {
  for (const sizes of kept.values()) for (const bitmap of sizes.values()) bitmap.close();
  kept.clear();
  order.length = 0;
}
