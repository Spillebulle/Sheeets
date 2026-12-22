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

import { closing, compared, drawingId, glyphsOf, shifted, splitBars, splitSystems, tell, whole, type Patch } from "./patch";

/** What `boot.line` answers: the line's bars as they were drawn, the glyphs
 *  they use and what those are named after, and the bars pressed as the
 *  editor needs them. */
export type Line<B = unknown> = { svg: string; defs: string; id: string; first: number; bars: B[]; page?: Standing<B> };
/** How the page stands with that line on it (`desk.Desk.settle`): how far
 *  down each line is, what the next question is asked with, and what the
 *  editor is told where `quick` told nothing; or what is needed to say so. */
export type Standing<B = unknown> = { tops?: number[]; frame?: unknown; told?: { bars: B[] }; need?: "was" | "plain" | "page" };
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

/** The bar each line of a drawing begins with, and how far down its first
 *  staff stands; null where that cannot be read. */
export function linesOf(svg: string): { lines: number[]; tops: number[] } | null {
  const lines: number[] = [], tops: number[] = [], staff = /<g\b[^>]*\bclass="staff"[^>]*>\s*<path d="M-?\d+ (-?\d+) L/g;
  SYSTEM.lastIndex = 0;
  for (let s = SYSTEM.exec(svg); s; s = SYSTEM.exec(svg)) {
    BAR.lastIndex = staff.lastIndex = SYSTEM.lastIndex;
    const bar = BAR.exec(svg), at = staff.exec(svg);
    if (!bar || !at) return null;
    lines.push(Number(bar[1])); tops.push(Number(at[1]));
  }
  return lines.length ? { lines, tops } : null;
}

/** The numbers of the bars drawn in `svg`. */
export const barsIn = (svg: string): Set<number> => new Set([...svg.matchAll(BAR)].map((m) => Number(m[1])));

/** The page as it is drawn whole, made of the page before the press and the
 *  line pressed: that line put in, and every line stood as far down as it
 *  then is (`tops`, where they stood at `stood`).  What is new on it is known by that and
 *  told (`patch.tell`).  Null where any of it is not certain. */
export function settledPage(page: string, line: Line, at: LineWhere, stood: number[], tops: number[]): string | null {
  const s = splitSystems(page), name = drawingId(page), drawn = splitBars(line.svg);
  if (!s || !name || !line.id || !drawn || s.systems.length !== stood.length || stood.length !== tops.length) return null;
  const by = tops.map((y, k) => y - stood[k]);
  const starts = s.systems.map((text) => { BAR.lastIndex = 0; return Number(BAR.exec(text)?.[1] ?? NaN); }), k = starts.indexOf(at.first);
  if (k < 0) return null;
  const own = splitBars(s.systems[k]);
  if (!own || own.bars[0].id !== drawn.bars[0].id) return null;
  const was = staves(own.bars[0].text), now = staves(drawn.bars[0].text);
  if (!was || !now || was.length !== now.length || was[0][0] !== now[0][0]) return null;
  const down = was[0][1] - now[0][1];
  if (was[0][1] !== stood[k] || was.some(([, y], i) => y - now[i][1] !== down)) return null;
  const texts: string[] = [];
  for (const bar of drawn.bars) {
    const text = shifted(bar.text, down + by[k]);
    if (text === null) return null;
    texts.push(text.replaceAll(line.id, name));
  }
  const moved = s.systems.map((text, j) => (j === k ? text : shifted(text, by[j])));
  if (moved.includes(null)) return null;
  // The line's own system: what stands round its bars, moved, and the bars in it.
  const alike = own.bars.length === texts.length && own.bars.every((b, i) => b.id === drawn.bars[i].id);
  let round = shifted(own.frame, by[k]);
  if (round === null) return null;
  if (alike) round = round.replace(/\u0000(\d+)\u0000/g, (_, i: string) => texts[Number(i)]);
  else {
    const from = round.indexOf("\u0000"), to = round.lastIndexOf("\u0000") + 1;
    round = round.slice(0, from) + texts.join("") + round.slice(to);
  }
  moved[k] = round;
  // The glyphs it uses that the page has none of.
  const mine = glyphsOf(`<defs>${line.defs}</defs>`), there = s.head.indexOf("</defs>");
  if (!mine || there < 0) return null;
  const glyphs: string[] = [];
  for (const [glyph, text] of mine.glyphs) if (!s.head.includes(`<g id="${glyph.replaceAll(line.id, name)}">`)) glyphs.push(text.replaceAll(line.id, name));
  const svg = s.head.slice(0, there) + glyphs.join("") + s.head.slice(there) + moved.join("") + s.tail;
  // What it took: nothing has to be compared to put it on the screen.
  const steps = by.flatMap((d, j) => (d && (alike || j !== k) ? [{ system: j, by: d }] : []));
  const bars = alike ? drawn.bars.flatMap((b, i) => {
    const old = shifted(own.bars[i].text, by[k]);
    return old !== null && compared(old, name) === compared(texts[i], name) ? [] : [{ id: b.id, text: texts[i] }];
  }) : [];
  if (alike && !steps.length) tell(page, svg, { bars, glyphs });
  else if (alike || whole(round)) {
    const patch: Patch = { bars, glyphs, had: s.systems.length, systems: alike ? [] : [{ from: k, to: k + 1, count: 1, text: round }], ...(steps.length ? { moved: steps } : {}) };
    tell(page, svg, patch);
  }
  return svg;
}
