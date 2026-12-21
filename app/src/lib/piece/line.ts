// One line of the page shown, drawn again before the page is (2026-12-22).
//
// A press's page took 0.6-1.3 s on the owner's tablet, nearly all of it the
// engraver laying out twelve lines and the Python round it.  The line pressed
// is drawn on its own in a tenth of that (`desk.Desk.line`, `boot.line`) and
// put into the page's drawing here, by its bars; the page follows and
// replaces all of it.  Where the lines did not have to be broken again the
// line drawn alone is the page's own, unit for unit, but for how far down it
// stands.
//
// Pure: strings in, a drawing out.  Anything not certain is null, and the
// page is waited for as before.

import { closing, drawingId, glyphsOf, shifted, splitBars } from "./patch";

/** What `boot.line` answers: the line's bars as they were drawn, the glyphs
 *  they use and what those are named after, and the bars pressed as the
 *  editor needs them. */
export type Line<B = unknown> = { svg: string; defs: string; id: string; first: number; bars: B[] };
/** The bars on the screen: the line's and the page's, `end` and `through` not included. */
export type LineWhere = { first: number; end: number; from: number; through: number };

const SYSTEM = /<g\b[^>]*\bclass="system"[^>]*>/g;
const BAR = /<g\b[^>]*\bid="m-\d+-(\d+)"[^>]*\bclass="measure"[^>]*>/g;

/** The line of the page that holds every bar of `measures`; null where no
 *  one line does. */
export function lineOf(svg: string, measures: Iterable<number>, through: number): LineWhere | null {
  const starts: number[] = [];
  SYSTEM.lastIndex = 0;
  for (let s = SYSTEM.exec(svg); s; s = SYSTEM.exec(svg)) {
    BAR.lastIndex = SYSTEM.lastIndex;
    const bar = BAR.exec(svg);
    if (!bar) return null;
    starts.push(Number(bar[1]));
  }
  if (!starts.length || starts.some((b, k) => k > 0 && b <= starts[k - 1])) return null;
  let at = -1;
  for (const m of measures) {
    let k = -1;
    while (k + 1 < starts.length && starts[k + 1] <= m) k++;
    if (k < 0 || m >= through || (at >= 0 && k !== at)) return null;
    at = k;
  }
  return at < 0 ? null : { first: starts[at], end: starts[at + 1] ?? through, from: starts[0], through };
}

/** Where the lines of each staff of a bar begin: x and y. */
function staves(bar: string): [number, number][] | null {
  const out: [number, number][] = [];
  const staff = /<g\b[^>]*\bclass="staff"[^>]*>/g;
  for (let s = staff.exec(bar); s; s = staff.exec(bar)) {
    const line = /^\s*<path d="M(-?\d+) (-?\d+) L/.exec(bar.slice(staff.lastIndex, staff.lastIndex + 120));
    if (!line) return null;
    out.push([Number(line[1]), Number(line[2])]);
  }
  return out.length ? out : null;
}

/** The page's drawing with the line `at` as `line` draws it, as far down as
 *  it stands on the page; null where that cannot be done for certain: a line
 *  that begins elsewhere, staves not as far apart as on the page, or
 *  something whose place is not read (`shifted`).  Its bars are put in one by
 *  one where they are the bars that stood there, so that all round them stays
 *  as it is; where they are not (a note written into a rest of several bars,
 *  which are then bars of their own), they are put in together. */
export function withLine(page: string, line: Line, at: LineWhere): string | null {
  const name = drawingId(page), drawn = splitBars(line.svg);
  if (!name || !line.id || !drawn) return null;
  // Where the line's bars stand on the page.
  const stood: { id: string; open: number; end: number }[] = [];
  BAR.lastIndex = 0;
  for (let b = BAR.exec(page); b; b = BAR.exec(page)) {
    const m = Number(b[1]);
    if (m < at.first) continue;
    if (m >= at.end) break;
    const end = b[0].endsWith("/>") ? -1 : closing(page, BAR.lastIndex);
    if (end < 0) return null;
    stood.push({ id: /\bid="([^"]+)"/.exec(b[0])![1], open: b.index, end });
    BAR.lastIndex = end;
  }
  if (!stood.length || stood[0].id !== drawn.bars[0].id) return null;
  const was = staves(page.slice(stood[0].open, stood[0].end)), now = staves(drawn.bars[0].text);
  if (!was || !now || was.length !== now.length || was[0][0] !== now[0][0]) return null;
  const by = was[0][1] - now[0][1];
  if (was.some(([, y], k) => y - now[k][1] !== by)) return null;
  const texts: string[] = [];
  for (const bar of drawn.bars) {
    const text = shifted(bar.text, by);
    if (text === null) return null;
    texts.push(text.replaceAll(line.id, name));
  }
  let out = page.slice(0, stood[0].open);
  if (stood.length === texts.length && stood.every((b, k) => b.id === drawn.bars[k].id)) {
    stood.forEach((b, k) => { out += texts[k] + page.slice(b.end, stood[k + 1]?.open ?? page.length); });
  } else out += texts.join("") + page.slice(stood.at(-1)!.end);
  // The glyphs it uses that the page has none of.
  const mine = glyphsOf(`<defs>${line.defs}</defs>`), there = out.indexOf("</defs>");
  if (!mine || there < 0) return null;
  let more = "";
  for (const [glyph, text] of mine.glyphs) {
    const had = out.indexOf(`<g id="${glyph.replaceAll(line.id, name)}">`);
    if (had < 0 || had > there) more += text.replaceAll(line.id, name);
  }
  return more ? out.slice(0, there) + more + out.slice(there) : out;
}
