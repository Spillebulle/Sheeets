// Where things are on an engraved page, and what a selection covers: pure
// functions over the places Verovio drew the staves and the notes at
// (`Geo`, measured once for each drawing by `components/edit/Sheet.svelte`).
//
// A place in the music is a staff of the score (counted from the top), a bar
// and a time in it in quarter notes.  Times are fractions: a triplet's are
// not decimals, and the server compares them exactly.
import { positionAt, type Bar, type Ev } from "./editor";

// --------------------------------------------------------------- fractions

export type Frac = readonly [number, number];
export const ZERO: Frac = [0, 1];

const gcd = (a: number, b: number): number => (b ? gcd(b, a % b) : Math.abs(a) || 1);
export function frac(n: number, d = 1): Frac {
  const by = gcd(n, d) * (d < 0 ? -1 : 1);
  return [n / by, d / by];
}
// (the same few hundred texts are read over and over, a thousand times in one press; a fraction is never changed)
const read = new Map<string | number, Frac>();
export function parse(text: string | number): Frac {
  const had = read.get(text);
  if (had) return had;
  const [n, d] = String(text).split("/"), got = frac(Number(n) || 0, Number(d ?? 1) || 1);
  if (read.size > 4000) read.clear();
  read.set(text, got);
  return got;
}
export const str = ([n, d]: Frac): string => (d === 1 ? String(n) : `${n}/${d}`);
export const add = (a: Frac, b: Frac): Frac => frac(a[0] * b[1] + b[0] * a[1], a[1] * b[1]);
export const sub = (a: Frac, b: Frac): Frac => add(a, [-b[0], b[1]]);
export const cmp = (a: Frac, b: Frac): number => a[0] * b[1] - b[0] * a[1];
export const num = (a: Frac): number => a[0] / a[1];

const VALUES: Record<string, Frac> = {
  breve: [8, 1], whole: [4, 1], half: [2, 1], quarter: [1, 1], eighth: [1, 2], "16th": [1, 4], "32nd": [1, 8], "64th": [1, 16],
};
/** How long a note value is, with its dots, in quarter notes. */
export function valueOf(type: string, dots = 0): Frac {
  const [n, d] = VALUES[type] ?? VALUES.quarter;
  return frac(n * (2 ** (dots + 1) - 1), d * 2 ** dots);
}

// ------------------------------------------------------------------ places

/** A staff of the score, from the top: which part's, and which of its own. */
export type Row = { p: number; part: string; staff: number };
export type Spot = { row: number; measure: number; at: Frac };
/** A stretch of music on some staves: from a place up to another, the last
 *  one not in it.  `end` null is the end of the last bar. */
export type Range = { top: number; bottom: number; measure: number; at: Frac; last: number; end: Frac | null };

/** Every staff of the score, from any bars that hold all the parts. */
export function rowsOf(bars: Bar[]): Row[] {
  const seen = new Map<number, Bar>();
  for (const bar of bars) if (!seen.has(bar.p)) seen.set(bar.p, bar);
  return [...seen.values()].sort((a, b) => a.p - b.p)
    .flatMap((b) => Array.from({ length: b.staves }, (_, k) => ({ p: b.p, part: b.part, staff: k + 1 })));
}
export const rowOf = (rows: Row[], p: number, staff: number): number => Math.max(0, rows.findIndex((r) => r.p === p && r.staff === staff));

export function eventSpan(rows: Row[], bar: Bar, ev: Ev): Range {
  const at = parse(ev.onset), row = rowOf(rows, bar.p, ev.staff);
  const end = ev.grace ? add(at, [1, 64]) : add(at, parse(ev.length));
  return { top: row, bottom: row, measure: bar.measure, at, last: bar.measure, end };
}

const before = (m: number, a: Frac, n: number, b: Frac) => (m - n || cmp(a, b)) < 0;
/** `end` null is after every place in the bar. */
const ends = (r: Range): [number, Frac] => [r.last, r.end ?? [1_000_000, 1]];

/** The smallest range that holds both. */
export function joined(a: Range, b: Range): Range {
  const first = before(b.measure, b.at, a.measure, a.at) ? b : a;
  const last = before(...ends(a), ...ends(b)) ? b : a;
  return { top: Math.min(a.top, b.top), bottom: Math.max(a.bottom, b.bottom), measure: first.measure, at: first.at, last: last.last, end: last.end };
}

/** Whole bars, on the staves given. */
export function barsRange(top: number, bottom: number, first: number, last: number): Range {
  return { top: Math.min(top, bottom), bottom: Math.max(top, bottom), measure: Math.min(first, last), at: ZERO, last: Math.max(first, last), end: null };
}

/** Whether a drawn span of bars (`first` to `last`) holds any of the bars
 *  chosen, `from` up to `to` (one bar where `to` is not given). */
export function spanChosen(first: number, last: number, from: number | null, to?: number | null): boolean {
  return from !== null && first <= (to ?? from) && from <= last;
}

/** A range that reaches the end of its last bar says so, so that it stays
 *  whole bars when the bar's length changes. */
export function settledRange(range: Range, bars: Bar[], rows: Row[]): Range {
  const bar = bars.find((b) => b.measure === range.last && b.p === rows[range.top]?.p);
  return bar && range.end && cmp(range.end, lengthOf(bar)) >= 0 ? { ...range, end: null } : range;
}
export const lengthOf = (bar: Bar): Frac => { const held = parse(bar.length), full = parse(bar.expected); return bar.pickup || cmp(held, full) > 0 || !full[0] ? held : full; };
export const wholeBars = (range: Range): boolean => range.at[0] === 0 && range.end === null;

/** What the server is told of a range (`passages._range`). */
export function rangeFields(range: Range, rows: Row[]): Record<string, unknown> {
  const top = rows[range.top], bottom = rows[range.bottom];
  return { part: top.part, staff: top.staff, to_part: bottom.part, to_staff: bottom.staff,
    measure: range.measure, onset: str(range.at), to_measure: range.last, ...(range.end ? { to_onset: str(range.end) } : {}) };
}

/** The notes and rests that begin in a range, in the order they are read. */
export function within(bars: Bar[], rows: Row[], range: Range): string[] {
  const out: string[] = [];
  for (const bar of bars.filter((b) => b.measure >= range.measure && b.measure <= range.last).sort((a, b) => a.measure - b.measure || a.p - b.p)) {
    for (const ev of bar.events) {
      const row = rowOf(rows, bar.p, ev.staff), at = parse(ev.onset);
      if (row < range.top || row > range.bottom || before(bar.measure, at, range.measure, range.at)) continue;
      if (!before(bar.measure, at, ...ends(range))) continue;
      out.push(ev.id);
    }
  }
  return out;
}

/** What a selection of single notes covers, as a range: its staves, from the
 *  first of them to the end of the last. */
export function spanOf(bars: Bar[], rows: Row[], ids: string[]): Range | null {
  let out: Range | null = null;
  for (const bar of bars) for (const ev of bar.events) {
    if (!ids.includes(ev.id)) continue;
    const one = ev.whole_bar ? barsRange(rowOf(rows, bar.p, ev.staff), rowOf(rows, bar.p, ev.staff), bar.measure, bar.measure) : eventSpan(rows, bar, ev);
    out = out ? joined(out, one) : one;
  }
  return out && settledRange(out, bars, rows);
}

// --------------------------------------------------------------- the drawing

export type Rect = { x: number; y: number; w: number; h: number };
/** One staff of one drawn bar; `upTo` is the bar after the last it stands
 *  for (a multi-bar rest is drawn as one). */
export type StaffBox = { row: number; measure: number; upTo: number; ys: number[]; left: number; right: number;
  /** Where the music begins, after a clef, a key and a time. */
  inner?: number };
export type Geo = { space: number; staves: StaffBox[]; heads: Map<string, Rect> };

const mid = (r: Rect) => r.x + r.w / 2;

/** The staff under a point, and the height as a place on it. */
export function staffAt(geo: Geo, bars: Bar[], rows: Row[], x: number, y: number, reach = 5): { box: StaffBox; bar: Bar; staff: number; position: number } | null {
  let best: StaffBox | null = null, gap = Infinity;
  for (const s of geo.staves) {
    if (x < s.left || x > s.right) continue;
    const top = s.ys[0], bottom = s.ys[s.ys.length - 1];
    const d = y < top ? top - y : y > bottom ? y - bottom : 0;
    if (d < gap) { gap = d; best = s; }
  }
  if (!best || gap > reach * geo.space) return null;
  const row = rows[best.row], bar = bars.find((b) => b.p === row?.p && b.measure === best!.measure);
  if (!bar) return null;
  return { box: best, bar, staff: row.staff, position: positionAt(y, best.ys, bar.tops[String(row.staff)] ?? 38, geo.space) };
}

/**
 * The note whose head a point is on or near: by the box round the whole head,
 * its hollow too, grown by `margin` on every side, and of two the one whose
 * box is nearer (then whose middle is).  Not by the drawing's own pixels: a
 * tap in the hole of a half note fell through to the paper (the owner,
 * 2026-12-05: "if I click in the hole of a half note, I don't select it").
 */
export function headUnder(geo: Pick<Geo, "heads" | "space">, x: number, y: number, margin: number, skip?: (id: string) => boolean): string | null {
  let best: string | null = null, gap = Infinity, centre = Infinity;
  for (const [id, r] of geo.heads) {
    if ((!r.w && !r.h) || skip?.(id)) continue;
    // a head is at least a space wide and tall to aim at, however it is drawn
    const w = Math.max(r.w, geo.space), h = Math.max(r.h, geo.space), left = r.x + r.w / 2 - w / 2, top = r.y + r.h / 2 - h / 2;
    const d = Math.hypot(Math.max(left - x, 0, x - left - w), Math.max(top - y, 0, y - top - h));
    if (d > margin) continue;
    const c = Math.hypot(r.x + r.w / 2 - x, r.y + r.h / 2 - y);
    if (d < gap - 1e-6 || (Math.abs(d - gap) <= 1e-6 && c < centre)) { best = id; gap = d; centre = c; }
  }
  return best;
}

/** Times of a bar and where they stand across it, every staff's together. */
function stops(geo: Geo, bars: Bar[], box: StaffBox): { at: Frac; x: number }[] {
  const seen = new Map<string, { at: Frac; x: number }>();
  let first = Infinity;
  const here = bars.filter((b) => b.measure === box.measure);
  for (const bar of here) for (const ev of bar.events) {
    const r = geo.heads.get(ev.id);
    if (!r || ev.grace) continue;
    if (!ev.whole_bar) {
      const was = seen.get(ev.onset);
      if (!was || mid(r) < was.x) seen.set(ev.onset, { at: parse(ev.onset), x: mid(r) });
      first = Math.min(first, mid(r));
    }
  }
  const out = [...seen.values()].sort((a, b) => cmp(a.at, b.at));
  const begins = box.inner ?? box.left;
  const pad = Math.min((box.right - begins) / 6, 1.6 * geo.space);
  if (!out.length || cmp(out[0].at, ZERO) > 0) out.unshift({ at: ZERO, x: Math.min(first, begins + pad) });
  const length = here.map(lengthOf).sort((a, b) => cmp(b, a))[0] ?? [4, 1];
  if (cmp(out[out.length - 1].at, length) < 0) out.push({ at: length, x: Math.max(box.right - pad / 3, out[out.length - 1].x) });
  return out;
}

export function xOf(geo: Geo, bars: Bar[], box: StaffBox, at: Frac): number {
  const all = stops(geo, bars, box);
  const t = num(at);
  for (let k = 1; k < all.length; k++) {
    const a = all[k - 1], b = all[k];
    if (t <= num(b.at)) return a.x + ((t - num(a.at)) / Math.max(num(b.at) - num(a.at), 1e-9)) * (b.x - a.x);
  }
  return all[all.length - 1].x;
}

function timeAt(geo: Geo, bars: Bar[], box: StaffBox, x: number): number {
  const all = stops(geo, bars, box);
  for (let k = 1; k < all.length; k++) {
    const a = all[k - 1], b = all[k];
    if (x <= b.x || k === all.length - 1) return num(a.at) + Math.min(1, Math.max(0, (x - a.x) / Math.max(b.x - a.x, 1e-9))) * (num(b.at) - num(a.at));
  }
  return 0;
}

/**
 * Where a tap in a bar writes: at a note or rest of that staff, or at a step
 * of the chosen length into one that is longer, whichever is nearest.
 */
export function writeAt(geo: Geo, bars: Bar[], bar: Bar, box: StaffBox, staff: number, layer: number, x: number, step: Frac): Frac {
  const held = bar.events.filter((e) => e.staff === staff && e.layer === layer && !e.grace && !e.chord)
    .map((e) => ({ at: parse(e.onset), end: add(parse(e.onset), parse(e.length)) }));
  const length = lengthOf(bar);
  if (!held.length) held.push({ at: ZERO, end: length });
  let best: Frac = ZERO, gap = Infinity;
  const t = timeAt(geo, bars, box, x);
  for (const { at, end } of held) {
    for (let here = at, k = 0; cmp(here, end) < 0 && k < 256; here = add(here, step), k++) {
      const d = Math.abs(xOf(geo, bars, box, here) - x);
      // Between two that stand as near, the one the tap is after.
      if (d < gap - 0.5 || (Math.abs(d - gap) <= 0.5 && num(here) <= t)) { gap = d; best = here; }
    }
  }
  return best;
}

/** The place a drag is at: the note under it or before it on its staff. */
export function spotSpan(geo: Geo, bars: Bar[], rows: Row[], box: StaffBox, x: number): Range {
  const row = rows[box.row], bar = bars.find((b) => b.p === row.p && b.measure === box.measure);
  const whole = barsRange(box.row, box.row, box.measure, box.upTo - 1);
  if (!bar) return whole;
  const on = bar.events.filter((e) => e.staff === row.staff && !e.grace && !e.chord && !e.whole_bar)
    .map((e) => eventSpan(rows, bar, e)).sort((a, b) => cmp(a.at, b.at));
  let found: Range | null = null;
  for (const one of on) {
    if (!found || xOf(geo, bars, box, one.at) <= x + geo.space * 0.6) found = one;
  }
  return found ? settledRange(found, bars, rows) : whole;
}

/** The boxes a range is shown as, one for each line of music it is on. */
export function boxesOf(geo: Geo, bars: Bar[], range: Range): Rect[] {
  const out: (Rect & { row: number })[] = [];
  const inside = geo.staves.filter((s) => s.row >= range.top && s.row <= range.bottom && s.upTo > range.measure && s.measure <= range.last)
    .sort((a, b) => a.row - b.row || a.measure - b.measure);
  for (const s of inside) {
    const pad = 1.6 * geo.space;
    const top = s.ys[0] - pad, bottom = s.ys[s.ys.length - 1] + pad;
    const left = s.measure === range.measure && range.at[0] ? xOf(geo, bars, s, range.at) - geo.space : s.left;
    const right = s.measure === range.last && range.end ? Math.max(left + geo.space * 1.5, xOf(geo, bars, s, range.end) - geo.space * 0.9) : s.right;
    const held = out.find((r) => r.row === s.row && Math.abs(r.y - top) < geo.space && Math.abs(r.x + r.w - left) < 3 * geo.space);
    if (held) held.w = right - held.x;
    else out.push({ row: s.row, x: left, y: top, w: right - left, h: bottom - top });
  }
  // Staves under one another on the same line are one box.
  const merged: (Rect & { row: number })[] = [];
  for (const r of out.sort((a, b) => a.row - b.row || a.y - b.y)) {
    const over = merged.find((m) => m.row === r.row - 1 && Math.abs(m.x - r.x) < 2 && Math.abs(m.w - r.w) < 2 && r.y > m.y
      && !out.some((o) => o.row === r.row && o !== r && o.y > m.y && o.y < r.y));
    if (over) { over.h = r.y + r.h - over.y; over.row = r.row; }
    else merged.push({ ...r });
  }
  return merged.map(({ x, y, w, h }) => ({ x, y, w, h }));
}

/** The place after a note: in the next bar where this one is full, and at the
 *  end of the last bar (where a note written adds one) after the last. */
export function after(bar: Bar, at: Frac, length: Frac, measures: number): { measure: number; at: Frac } {
  const next = add(at, length), full = lengthOf(bar);
  if (cmp(next, full) < 0) return { measure: bar.measure, at: next };
  return bar.measure + 1 < measures ? { measure: bar.measure + 1, at: sub(next, full) } : { measure: bar.measure, at: full };
}
