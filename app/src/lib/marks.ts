// Markings on a page: what one is, where it is anchored, and where that puts
// it on the page being shown.  Pure functions.
//
// Two kinds of page.  On a **scan** a marking is anchored to the page: x and
// y as fractions of the page's width.  On the **engraving** it is anchored to
// the music: the version it was drawn on, the bar (counted from 0 in that
// version's file), the staff of the system, how far across the bar (0 to 1)
// and how far below the staff's top line (in staff heights).  That is what
// lets it follow its bar to another page size or another version.
//
// A marking's own shape (a stroke's points, a stamp's size) is in *units*: a
// staff height on the engraving, a nominal one on a scan.  It never stretches
// with the bar; only its anchor moves.
import { distance, unflat, type Pt } from "./ink";
import { stampDef, UNKNOWN, type Box } from "./stamps";

export type ScanAnchor = { surface: "scan"; page: number; x: number; y: number };
export type ScoreAnchor = { surface: "score"; version: string; measure: number; staff: number; fx: number; sy: number };
export type Anchor = ScanAnchor | ScoreAnchor;

type Base = { id: string; layer: string; anchor: Anchor; colour: string };
export type Ink = Base & { kind: "ink"; tool: "pen" | "highlighter"; width: number; points: number[] };
export type Stamp = Base & { kind: "stamp"; stamp: string; size: number };
export type Span = Base & { kind: "span"; stamp: string; size: number; to: Anchor; d: [number, number] };
export type Text = Base & { kind: "text"; text: string; size: number };
export type Marking = Ink | Stamp | Span | Text;

/** The size of a unit on a scan page, as a fraction of its width: about a
 *  staff on a part with ten or twelve staves to the page.  Nothing knows
 *  where a scan's staves are, so it is a fixed guess. */
export const SCAN_UNIT = 0.032;

/** A version's pages at one page size, as the server describes them. */
export type PageIndex = {
  pages: number; width: number; height: number; unit: number;
  boxes: [number, number, number, number, number, number, number][];   // page, bar, staff, left, right, top, bottom
  numbers: string[];
  drawn?: string;       // how these pages were drawn (`pages.scorePath`); an older server does not say
  /** By page, the first bar after it, where known (the live drawing's pages,
   *  `Places.indexOf`): a bar is never taken for the multi-bar rest before it
   *  across the end of its page, so a bar on a page not measured yet is in no
   *  place rather than in the last bar of the page before (Task 21 review). */
  ends?: Record<number, number>;
  /** Of a piece of several printed parts one after another: which of them each page is of,
   *  and each one's first staff, counted over the whole piece as the boxes' staves are. */
  whose?: number[]; sheets?: { staff: number; numbers?: (string | null)[] }[];
};

export type ScoreView = { surface: "score"; version: string; index: PageIndex; maps: Record<string, (number | null | undefined)[]> };
export type ScanView = { surface: "scan" };
export type View = ScoreView | ScanView;

export type Spot = { page: number; x: number; y: number; unit: number };

type BoxRow = PageIndex["boxes"][number];
type Lookup = { by: Map<string, BoxRow>; bars: number[]; first: Map<number, BoxRow> };
const lookups = new WeakMap<PageIndex, Lookup[]>();

/** The printed part a page is of, and the one a staff is in: 0 in a piece like any other. */
const paperAt = (index: PageIndex, page: number): number => index.whose?.[page - 1] ?? 0;
function paperIn(index: PageIndex, staff: number): number {
  let at = 0;
  for (let k = 1; k < (index.sheets?.length ?? 0); k++) if (index.sheets![k].staff <= staff) at = k;
  return at;
}

/** The boxes of one printed part, by bar: each counts its bars from its own first. */
function lookup(index: PageIndex, paper: number): Lookup {
  const every = lookups.get(index) ?? [];
  let found = every[paper];
  if (!found) {
    const by = new Map<string, BoxRow>(), first = new Map<number, BoxRow>();
    for (const box of index.boxes) {
      if (paperAt(index, box[0]) !== paper) continue;
      by.set(`${box[1]}/${box[2]}`, box);
      if (!first.has(box[1])) first.set(box[1], box);
    }
    found = { by, first, bars: [...first.keys()].sort((a, b) => a - b) };
    every[paper] = found;
    lookups.set(index, every);
  }
  return found;
}

/** A one-line staff has no height of its own: it is given the page's. */
function band(box: BoxRow, unit: number): [number, number] {
  return box[6] - box[5] > unit * 0.2 ? [box[5], box[6]] : [box[5] - unit / 2, box[5] + unit / 2];
}

/** The box a bar is drawn in.  A bar inside a multi-bar rest is not drawn by
 *  itself: it is at the bar the rest is drawn as, the nearest one before. */
function boxOf(index: PageIndex, measure: number, staff: number): BoxRow | null {
  const { by, first, bars } = lookup(index, paperIn(index, staff));
  let at = measure;
  if (!first.has(at)) {
    let lo = 0, hi = bars.length - 1, best = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (bars[mid] <= measure) { best = mid; lo = mid + 1; } else hi = mid - 1;
    }
    if (best < 0) return null;
    at = bars[best];
    const end = index.ends?.[first.get(at)![0]];
    if (end !== undefined && measure >= end) return null;
  }
  return by.get(`${at}/${staff}`) ?? first.get(at) ?? null;
}

/** Which bar and staff of the version shown an anchor's are: themselves on the
 *  version it was drawn on, their partners on another, null where they have none.
 *  A piece of several printed parts has a map for each staff, two entries to a
 *  bar: the staff it is on now, and the bar (`part_maps.sent` on the server). */
export function placeIn(view: ScoreView, anchor: ScoreAnchor): { measure: number; staff: number } | null {
  if (anchor.version === view.version) return anchor;
  const own = view.maps[`${anchor.version}/${anchor.staff}`];
  const measure = own ? own[2 * anchor.measure + 1] : view.maps[anchor.version]?.[anchor.measure];
  return measure === null || measure === undefined ? null : { measure, staff: own ? own[2 * anchor.measure] ?? anchor.staff : anchor.staff };
}

/** The bar alone. */
export function barIn(view: ScoreView, anchor: ScoreAnchor): number | null {
  return placeIn(view, anchor)?.measure ?? null;
}

/** Whether nothing is known of where an anchor's bar is in the version shown, not even that it is gone. */
export function untold(view: ScoreView, anchor: Anchor): boolean {
  if (anchor.surface !== "score" || anchor.version === view.version) return false;
  const own = view.maps[`${anchor.version}/${anchor.staff}`];
  return (own ? own[2 * anchor.measure + 1] : view.maps[anchor.version]?.[anchor.measure]) === undefined;
}

/** Where an anchor is on the pages shown, or null where it has no place
 *  there (the other kind of page, or a bar this version does not have). */
export function resolve(anchor: Anchor, view: View): Spot | null {
  if (anchor.surface !== view.surface) return null;
  if (anchor.surface === "scan") return { page: anchor.page, x: anchor.x, y: anchor.y, unit: SCAN_UNIT };
  const score = view as ScoreView;
  const at = placeIn(score, anchor);
  if (!at) return null;
  const box = boxOf(score.index, at.measure, at.staff);
  if (!box) return null;
  const unit = score.index.unit;
  const [top] = band(box, unit);
  return { page: box[0], x: box[3] + anchor.fx * (box[4] - box[3]), y: top + anchor.sy * unit, unit };
}

/** The anchor for a point on a page being shown (x, y as fractions of the
 *  page's width): the page itself on a scan, the nearest staff of the
 *  nearest bar on the engraving. */
export function anchorAt(view: View, page: number, x: number, y: number): Anchor | null {
  if (view.surface === "scan") return { surface: "scan", page, x: round(x), y: round(y) };
  const unit = view.index.unit;
  let best: BoxRow | null = null, cost = Infinity;
  for (const box of view.index.boxes) {
    if (box[0] !== page) continue;
    const [top, bottom] = band(box, unit);
    const dy = y < top ? top - y : y > bottom ? y - bottom : 0;
    const dx = x < box[3] ? box[3] - x : x > box[4] ? x - box[4] : 0;
    const c = dx + dy;
    if (c < cost) { cost = c; best = box; }
  }
  if (!best) return null;
  const [top] = band(best, unit);
  return {
    surface: "score", version: view.version, measure: best[1], staff: best[2],
    fx: round((x - best[3]) / Math.max(best[4] - best[3], 1e-6)), sy: round((y - top) / unit),
  };
}

const round = (v: number) => Math.round(v * 1e5) / 1e5;

/** The size of a unit on the pages shown. */
export function unitOf(view: View): number {
  return view.surface === "scan" ? SCAN_UNIT : view.index.unit;
}

/** A marking where it is on the pages shown; (x2, y2) is a span's far end. */
export type Placed = { m: Marking; page: number; x: number; y: number; unit: number; x2: number; y2: number };

export function place(m: Marking, view: View): Placed | null {
  const spot = resolve(m.anchor, view);
  if (!spot) return null;
  let x2 = spot.x, y2 = spot.y;
  if (m.kind === "span") {
    const end = resolve(m.to, view);
    // The far end follows its own bar while it is on the same page; where
    // it is not (or its bar is gone) the span keeps the length it was drawn.
    if (end && end.page === spot.page) { x2 = end.x; y2 = end.y; }
    else { x2 = spot.x + m.d[0] * spot.unit; y2 = spot.y + m.d[1] * spot.unit; }
  }
  return { m, ...spot, x2, y2 };
}

/** The markings that have a place on the pages shown, by page, and those
 *  that have none there (drawn on a bar this version does not have). */
export function laidOut(markings: Iterable<Marking>, view: View): { pages: Map<number, Placed[]>; unplaced: Marking[] } {
  const pages = new Map<number, Placed[]>(), unplaced: Marking[] = [];
  for (const m of markings) {
    if (m.anchor.surface !== view.surface) continue;
    const placed = place(m, view);
    if (!placed) { unplaced.push(m); continue; }
    const list = pages.get(placed.page);
    if (list) list.push(placed); else pages.set(placed.page, [placed]);
  }
  return { pages, unplaced };
}

export type Rect = { x0: number; y0: number; x1: number; y1: number };

export function stampBox(m: Stamp): Box { return (stampDef(m.stamp) ?? UNKNOWN).box; }

/** How wide a text marking is taken to be: nothing here can measure type, so
 *  it is counted in characters.  Used for touching it, not for drawing it. */
export function textSize(m: Text): [number, number] {
  const lines = m.text.split("\n");
  return [Math.max(1, ...lines.map((l) => l.length)) * m.size * 0.55, lines.length * m.size * 1.25];
}

/** The box round a placed marking, in fractions of the page's width. */
export function bounds(p: Placed): Rect {
  const { m, x, y, unit } = p;
  if (m.kind === "ink") {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let i = 0; i + 2 < m.points.length; i += 3) {
      x0 = Math.min(x0, m.points[i]); x1 = Math.max(x1, m.points[i]);
      y0 = Math.min(y0, m.points[i + 1]); y1 = Math.max(y1, m.points[i + 1]);
    }
    const pad = m.width / 2;
    return { x0: x + (x0 - pad) * unit, y0: y + (y0 - pad) * unit, x1: x + (x1 + pad) * unit, y1: y + (y1 + pad) * unit };
  }
  if (m.kind === "stamp") {
    const [bx, by, bw, bh] = stampBox(m);
    const k = m.size * unit;
    return { x0: x + bx * k, y0: y + by * k, x1: x + (bx + bw) * k, y1: y + (by + bh) * k };
  }
  if (m.kind === "text") {
    const [w, h] = textSize(m);
    return { x0: x, y0: y, x1: x + w * unit, y1: y + h * unit };
  }
  const pad = (m.size * unit) / 2;
  return { x0: Math.min(x, p.x2) - pad, y0: Math.min(y, p.y2) - pad, x1: Math.max(x, p.x2) + pad, y1: Math.max(y, p.y2) + pad };
}

/** Whether a point (fractions of the page's width) touches a marking,
 *  within `reach`. */
export function touches(p: Placed, x: number, y: number, reach: number): boolean {
  const { m } = p;
  if (m.kind === "ink") {
    const points: Pt[] = unflat(m.points);
    return distance(points, (x - p.x) / p.unit, (y - p.y) / p.unit) * p.unit <= reach + (m.width * p.unit) / 2;
  }
  if (m.kind === "span") {
    return distance([[p.x, p.y, 0], [p.x2, p.y2, 0]], x, y) <= reach + (m.size * p.unit) / 2;
  }
  const b = bounds(p);
  return x >= b.x0 - reach && x <= b.x1 + reach && y >= b.y0 - reach && y <= b.y1 + reach;
}

/** The marking on top at a point: the last drawn that the point touches. */
export function topAt(placed: Placed[], x: number, y: number, reach: number): Placed | null {
  for (let i = placed.length - 1; i >= 0; i--) if (touches(placed[i], x, y, reach)) return placed[i];
  return null;
}

let counter = 0;
/** An id no other device will make: time, a count and chance. */
export function newId(): string {
  const chance = Math.floor(Math.random() * 36 ** 6).toString(36).padStart(6, "0");
  return `${Date.now().toString(36)}${(counter++ % 1296).toString(36).padStart(2, "0")}${chance}`;
}

/** A marking is never changed: the same thing somewhere else, or another
 *  size, is a new marking (and the old one removed). */
export function movedTo(m: Marking, anchor: Anchor, to?: Anchor): Marking {
  if (m.kind === "span") return { ...m, id: newId(), anchor, to: to ?? m.to };
  return { ...m, id: newId(), anchor };
}

export function scaledBy(m: Marking, factor: number): Marking {
  const k = Math.max(0.2, Math.min(5, factor));
  if (m.kind === "ink") {
    const points = m.points.map((v, i) => (i % 3 === 2 ? v : Math.round(v * k * 1e4) / 1e4));
    return { ...m, id: newId(), points, width: Math.round(m.width * k * 1e4) / 1e4 };
  }
  if (m.kind === "span") return { ...m, id: newId(), size: clampSize(m.size * k) };
  return { ...m, id: newId(), size: clampSize(m.size * k) };
}

export function clampSize(size: number): number {
  return Math.round(Math.max(0.25, Math.min(8, size)) * 1000) / 1000;
}

/** A span between two points on a page being shown. */
export function spanBetween(view: View, page: number, x1: number, y1: number, x2: number, y2: number,
    like: Pick<Span, "stamp" | "size" | "colour" | "layer">): Span | null {
  const anchor = anchorAt(view, page, x1, y1), to = anchorAt(view, page, x2, y2);
  if (!anchor || !to) return null;
  const unit = unitOf(view);
  return { ...like, kind: "span", id: newId(), anchor, to, d: [round((x2 - x1) / unit), round((y2 - y1) / unit)] };
}

/** Where a marking is put on a page, as fractions of its width ((x2, y2): a span's far end), and the unit its shape was drawn in. */
export type Put = { m: Marking; page: number; x: number; y: number; x2: number; y2: number; unit: number };

/** A marking put at a place is anchored there, and keeps its name.  Null where no bar is known on that page.
 *  A stroke drawn in another unit (the page's staves were not known yet) is the size it was seen in. */
export function anchored({ m, page, x, y, x2, y2, unit }: Put, view: View): Marking | null {
  if (m.kind === "span") {
    const made = spanBetween(view, page, x, y, x2, y2, m);
    return made && { ...made, id: m.id };
  }
  const anchor = anchorAt(view, page, x, y), k = unit / unitOf(view);
  if (!anchor) return null;
  if (m.kind !== "ink" || Math.abs(k - 1) < 1e-6) return { ...m, anchor };
  return { ...m, anchor, width: m.width * k, points: m.points.map((v, i) => (i % 3 === 2 ? v : Math.round(v * k * 1e4) / 1e4)) };
}

/** The page a bar is on, for "go to bar": by its place in the file. */
export function pageOfBar(index: PageIndex, measure: number, staff = 0): number | null {
  return boxOf(index, measure, staff)?.[0] ?? null;
}

/** The bars drawn on a page, in order.  A multi-bar rest is drawn as one and
 *  stands for the bars up to the next one drawn. */
export function spansOf(index: PageIndex, page: number): { first: number; last: number }[] {
  const paper = paperAt(index, page), { first, bars } = lookup(index, paper);
  const end = index.ends?.[page] ?? Infinity, numbers = index.sheets?.[paper]?.numbers ?? index.numbers;
  return bars.map((bar, k) => ({ first: bar, last: Math.max(bar, Math.min(bars[k + 1] ?? numbers.length, end) - 1) }))
    .filter((span) => first.get(span.first)![0] === page);
}

/** The bar that is drawn for one: itself, or the multi-bar rest it is in. */
export function drawnFor(index: PageIndex, measure: number, paper = 0): number | null {
  const { bars } = lookup(index, paper);
  let best: number | null = null;
  for (const bar of bars) if (bar <= measure) best = bar; else break;
  return best;
}
/** The bar drawn at a place on a page (in page widths, down too), or the nearest
 *  over or under it: a finger that falls between two lines means one of them. */
export function barUnder(index: PageIndex, page: number, x: number, y: number): number | null {
  let best: number | null = null, near = 0.06;
  for (const span of spansOf(index, page)) {
    const r = barRect(index, span.first, paperAt(index, page));
    if (!r || x < r.x0 || x > r.x1) continue;
    const off = Math.max(r.y0 - y, y - r.y1, 0);
    if (off < near) { best = span.first; near = off; }
  }
  return best;
}

/** The first bar drawn on a page, to come back to the same music at another
 *  page size. */
export function firstBarOn(index: PageIndex, page: number): number | null {
  let best: number | null = null;
  for (const box of index.boxes) if (box[0] === page && (best === null || box[1] < best)) best = box[1];
  return best;
}

/** How far from the amount asked for the cut of a part turn may move to
 *  miss a line of music, as a fraction of the page's height. */
export const FOLD_REACH = 0.12;

/**
 * Where to cut for a part turn, as a fraction of the page's height.  `target`
 * is what the player asked for (0.5: half a page).  The cut is moved, by at
 * most `FOLD_REACH` either way, to the height that is clear of the staves of
 * both the page being left (its lower part stays) and the page coming (its
 * upper part shows), so that no line of music is cut through.  Exactly at
 * the target where nothing is known about the pages (a scan), where no
 * height in reach is clear, or where the player asked for the exact amount
 * (`snap` false).
 */
export function foldAt(index: PageIndex | null, page: number, next: number, target = 0.5, snap = true): number {
  target = Math.max(0.1, Math.min(0.9, target));
  if (!snap || !index || !index.width || !index.height) return target;
  // Measured on a thirteen-staff page: the two pages' staves are a few
  // millimetres apart in height, and what is clear of both is 1.6 staff
  // heights.  Asking for 0.9 either side of the cut found nothing there.
  const tall = index.height / index.width, least = index.unit * 0.4;
  const bands = index.boxes.filter((b) => b[0] === page || b[0] === next).map((b) => band(b, index.unit));
  let best = target, room = -Infinity;
  for (let f = target - FOLD_REACH; f <= target + FOLD_REACH + 0.0001; f += 0.005) {
    const y = f * tall;
    let clear = Infinity;
    for (const [top, bottom] of bands) {
      const d = y < top ? top - y : y > bottom ? y - bottom : -1;
      if (d < clear) clear = d;
    }
    // a little more room is not worth going far from the middle for
    const score = Math.min(clear, index.unit * 1.5) - Math.abs(f - target) * index.unit * 0.5;
    if (clear >= least && score > room) { room = score; best = f; }
  }
  return Math.round(best * 1000) / 1000;
}

/** Every staff box of a bar on its page, as one rectangle (for marking a
 *  doubtful bar). */
export function barRect(index: PageIndex, measure: number, paper = 0): (Rect & { page: number }) | null {
  let out: (Rect & { page: number }) | null = null;
  for (const box of index.boxes) {
    if (box[1] !== measure || paperAt(index, box[0]) !== paper) continue;
    const [top, bottom] = band(box, index.unit);
    if (!out) out = { page: box[0], x0: box[3], x1: box[4], y0: top, y1: bottom };
    else if (box[0] === out.page) { out.y0 = Math.min(out.y0, top); out.y1 = Math.max(out.y1, bottom); }
  }
  return out;
}
