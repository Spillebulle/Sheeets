// The music font's signs as plain outlines where they stand (2026-12-22).
//
// Verovio draws every head, flag, rest and sign as a `<use>` of a glyph, moved
// and scaled.  Chromium keeps a place in space for each of them and another
// for the glyph turned over inside it, and draws each by itself: 555 signs on
// a page were more than a thousand pieces to go through at any change to it,
// 9 ms of every frame on the owner's tablet, and 0.7 with the same outlines
// written where they stand.  They look the same: the outline's numbers are
// moved and scaled here instead of by the browser.
//
// `data-at` keeps what the `<use>` said of its place, for what reads places
// off the page (`instant.ts`), and `data-glyph` which sign it is.

/** What `<use>`s refer to, by name: a glyph's outline, y up. */
export type Outlines = (id: string) => string | null | undefined;

const USE = /<use xlink:href="#([^"]+)" transform="translate\((-?[\d.]+), (-?[\d.]+)\) scale\(([\d.]+), ([\d.]+)\)"\s*(?:\/>|><\/use>)/g;
const GLYPH = /<g id="([^"]+)">\s*<path transform="scale\(1,\s*-1\)" d="([^"]*)"\s*(?:\/>|><\/path>)\s*<\/g>/g;

/** The outlines a text defines (a drawing, or glyphs by themselves). */
export function outlinesIn(text: string, into = new Map<string, string>()): Map<string, string> {
  for (const [, id, d] of text.matchAll(GLYPH)) into.set(id, d);
  return into;
}
/** The outlines defined in the document, looked up as they are asked for. */
export function outlinesOf(defs: Element | null): Outlines {
  return (id) => {
    const g = defs && [...defs.children].find((c) => c.id === id), path = g?.firstElementChild;
    return path && g.children.length === 1 && /^scale\(1,\s*-1\)$/.test(path.getAttribute("transform") ?? "") ? path.getAttribute("d") : null;
  };
}

const near = (n: number) => Math.round(n * 100) / 100;
type Scaled = { x: number; y: number; rest: string } | null;
const known = new Map<string, Scaled>();

/** An outline scaled and turned over: where it begins, and all after that told
 *  from there, so that it is moved by its first two numbers. */
function scaled(d: string, kx: number, ky: number): Scaled {
  const key = `${kx} ${ky} ${d}`, had = known.get(key);
  if (had !== undefined) return had;
  let out: Scaled = null, from: [number, number] = [0, 0], rest = "", bad = false, begun = false;
  for (const [, c, text] of d.matchAll(/([a-zA-Z])([^a-zA-Z]*)/g)) {
    const v = (text.match(/-?(?:\d+\.?\d*|\.\d+)/g) ?? []).map(Number);
    if (c === "M") {
      // (each part of an outline is closed before the next: the next begins from where this one did)
      if (v.length !== 2 || (begun && !/z$/.test(rest))) { bad = true; break; }
      if (!begun) out = { x: v[0] * kx, y: -v[1] * ky, rest: "" };
      else rest += `m${near((v[0] - from[0]) * kx)} ${near(-(v[1] - from[1]) * ky)}`;
      from = [v[0], v[1]];
      begun = true;
    } else if (!begun) { bad = true; break; }
    else if (c === "z" || c === "Z") rest += "z";
    else if (c === "h") rest += `h${v.map((n) => near(n * kx)).join(" ")}`;
    else if (c === "v") rest += `v${v.map((n) => near(-n * ky)).join(" ")}`;
    else if ("lcsqt".includes(c)) rest += c + v.map((n, k) => near(k % 2 ? -n * ky : n * kx)).join(" ");
    else { bad = true; break; }
  }
  const got = bad || !out ? null : { ...out, rest };
  known.set(key, got);
  return got;
}

/** A sign's outline where it stands; null where it cannot be told for certain. */
export function outlineAt(d: string, x: number, y: number, kx: number, ky: number): string | null {
  const s = scaled(d, kx, ky);
  return s && `M${near(x + s.x)} ${near(y + s.y)}${s.rest}`;
}

/** A drawing's text (or a piece of one) with its signs as outlines.  One that
 *  cannot be made so stays the `<use>` it is, which draws the same. */
export function asOutlines(text: string, outlines: Outlines): string {
  return text.replace(USE, (whole, id: string, x: string, y: string, kx: string, ky: string) => {
    const d = outlines(id), at = d && outlineAt(d, Number(x), Number(y), Number(kx), Number(ky));
    // (the browser drew the line round it as much smaller as the sign)
    return at ? `<path data-glyph="${id}" data-at="translate(${x}, ${y}) scale(${kx}, ${ky})" stroke-width="${kx}" d="${at}"/>` : whole;
  });
}
