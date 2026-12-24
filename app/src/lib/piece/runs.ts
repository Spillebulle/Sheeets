// A page's finished picture as runs: what the picture worker keeps pages in
// (`picshelf.ts`).  A page is black ink on nothing, so a pixel is how dark it
// is, one byte, and nearly all of them are the same as the one before or the
// one above.  Every pixel comes back as it was.
//
// It is for the reading: at 1200 x 1914 on the PC 1.6 ms and 0.7 to put it on
// a canvas, where the same page as lossless WebP was 6.9 to decode, 3.3 to
// copy out and 3.5 to put, and 35-60 to decode alone on the owner's tablet.
// Pages flicked by came later than the turns did, and were seen blurred
// meanwhile ("The half resolution stuff looks horrible", 2026-12-24).
// 213 KB a page against 151, 84 once packed for the device.
//
// The bytes: 1, the width and the height (two bytes each, the low one first),
// then runs.  A run's first byte has its kind in the low two bits and its
// length less one in the others; 63 there says that more follows, seven bits
// a byte, the low ones first.

const CLEAR = 0, INK = 1, OWN = 2, ABOVE = 3;      // OWN: its bytes follow
const BLACK = 0xff000000, HEAD = 5;
/** The first byte of a picture kept so (a WebP begins with an R, a PNG with 0x89). */
export const RUNS = 1;

/** Null for a picture with anything but black in it.  `pixels`: RGBA, as `ImageData` has them. */
export function toRuns(pixels: Uint32Array, width: number, height: number): Uint8Array<ArrayBuffer> | null {
  const n = width * height, a = new Uint8Array(n);
  if (pixels.length !== n || width > 0xffff || height > 0xffff) return null;
  for (let i = 0; i < n; i++) { const p = pixels[i]; if (p & 0xffffff) return null; a[i] = p >>> 24; }
  let out = new Uint8Array(1 << 18), at = 0;
  const room = (more: number) => { if (at + more <= out.length) return; const was = out; out = new Uint8Array(Math.max(was.length * 2, at + more)); out.set(was); };
  const run = (kind: number, length: number) => {
    room(8);
    let v = length - 1;
    if (v < 63) { out[at++] = kind | (v << 2); return; }
    out[at++] = kind | (63 << 2);
    for (v -= 63; v > 127; v >>>= 7) out[at++] = (v & 127) | 128;
    out[at++] = v;
  };
  out.set([RUNS, width & 255, width >> 8, height & 255, height >> 8]);
  at = HEAD;
  let own = -1;
  const flush = (to: number) => { if (own < 0) return; run(OWN, to - own); room(to - own); out.set(a.subarray(own, to), at); at += to - own; own = -1; };
  for (let k = 0; k < n;) {
    const v = a[k];
    let same = k, flat = k;
    if (k >= width) while (same < n && a[same] === a[same - width]) same++;
    if (v === 0 || v === 255) while (flat < n && a[flat] === v) flat++;
    const long = Math.max(same, flat) - k;
    if (long < 4 && !(long >= 2 && own < 0)) { if (own < 0) own = k; k++; continue; }
    flush(k);
    if (flat >= same) run(v ? INK : CLEAR, long); else run(ABOVE, long);
    k += long;
  }
  flush(n);
  return out.slice(0, at);
}

/** How large the picture is, or null where these are not runs. */
export function runsSize(bytes: Uint8Array): { width: number; height: number } | null {
  return bytes.length > HEAD && bytes[0] === RUNS ? { width: bytes[1] | (bytes[2] << 8), height: bytes[3] | (bytes[4] << 8) } : null;
}

/** The picture put in `to`, which has room for just it; false where the bytes are not whole. */
export function fromRuns(bytes: Uint8Array, to: Uint32Array): boolean {
  const size = runsSize(bytes), n = bytes.length;
  if (!size || to.length !== size.width * size.height) return false;
  const w = size.width;
  let at = 0;
  for (let k = HEAD; k < n;) {
    const first = bytes[k++], kind = first & 3;
    let length = (first >> 2) + 1;
    if (length === 64) for (let shift = 0, more = 128; more & 128 && k < n; shift += 7) { more = bytes[k++]; length += (more & 127) << shift; }
    const end = at + length;
    if (end > to.length || (kind === ABOVE && at < w) || (kind === OWN && k + length > n)) return false;
    // (a short run by hand: calling out for each costs more than it saves)
    if (kind === OWN) { while (at < end) to[at++] = bytes[k++] << 24; continue; }
    if (length < 24) { if (kind === ABOVE) for (; at < end; at++) to[at] = to[at - w]; else for (const v = kind === INK ? BLACK : 0; at < end; at++) to[at] = v; continue; }
    if (kind !== ABOVE) to.fill(kind === INK ? BLACK : 0, at, end);
    else for (let from = at; from < end; from += w) to.copyWithin(from, from - w, Math.min(from, end - w));
    at = end;
  }
  return at === to.length;
}
