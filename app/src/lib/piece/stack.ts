// The pages of a piece on the screen, with no screen in it: which pages are
// kept ready, and where each stands in the two arrangements of one set of
// pages.  Pure functions; `PageStack.svelte` is what places them.
//
// Play's stand (one or two pages a screen, turns, half turns) and Edit's and
// Check's desk (one page in a box that scrolls) are the same pages, mounted
// once: changing arrangement changes where they stand and which are seen,
// never which exist.  On the owner's tablet a mode change took 536 ms when it
// drew its page again (2026-12-05); placing what is there costs a frame.
import type { Drawn } from "../drawn";
import type { PageIndex, Rect } from "../marks";
import type { Leaf } from "../viewer";

export type Arrangement = "stand" | "desk";

/** Pages kept ready at most: two either side of a two-page screen and the
 *  two shown (the plan's memory rule).  The half-turn page is always the
 *  next screen's, so it is never a seventh. */
export const READY_MOST = 6;

/** A leaf kept ready: which leaf it is and which screen it is on.  A card
 *  has no page (`page` is there to be asked, and undefined). */
export type Ready = (Extract<Leaf, { kind: "page" }> | (Extract<Leaf, { kind: "card" }> & { page?: undefined })) & { leaf: number; screen: number };

/** The leaves a turn can reach, the shown screen's first: the screen shown,
 *  the screen after, the screen before (the half-turn page, `half`, is the
 *  next screen's first, so it adds nothing).  The next before the one behind:
 *  pages are asked and drawn in this order, and on the tablet the page before
 *  was drawn first and the first turn forward after opening found its page
 *  white for about 750 ms while the main thread was busy (2026-12-11).
 *  `onlyShown`: the screen shown alone (the measuring switch "Only the page
 *  shown kept ready"). */
export function readyPages(list: number[][], all: Leaf[], screen: number, half: boolean, onlyShown = false): Ready[] {
  void half;
  const order = onlyShown ? [screen] : [screen, screen + 1, screen - 1];
  const out: Ready[] = [], seen = new Set<number>();
  for (const s of order) {
    for (const leaf of list[s] ?? []) {
      if (seen.has(leaf) || !all[leaf] || out.length >= READY_MOST) continue;
      seen.add(leaf);
      out.push({ ...all[leaf], leaf, screen: s });
    }
  }
  return out;
}

/** Where one leaf stands on the stage, in px from its top left corner.
 *  `clip`: only so much of it is seen, from its top (the half-turn page). */
export type Spot = { leaf: number; left: number; top: number; width: number; height: number; visible: boolean; clip: number | null };

/** The gap between two pages side by side, as the viewer has it. */
const GAP = 8;

/**
 * Where each ready leaf stands.  On the stand every screen is laid out as it
 * is when shown (side by side, in the middle of the stage, a page taller than
 * the stage from its top), so a turn only moves and shows what is already in
 * place; the screen shown is seen, and with `fold` (px down the stage) the
 * next screen's top is seen down to it.  On the desk the first page shown is
 * seen alone, at the same width, at the top of its box and in the middle
 * across; the others stand hidden in its corner.
 */
export function spots(a: Arrangement, ready: Ready[], shown: number[], sizes: Map<number, { width: number; height: number }>,
  stage: { width: number; height: number }, fold: number | null): Spot[] {
  const size = (leaf: number) => sizes.get(leaf) ?? { width: 0, height: 0 };
  if (a === "desk") {
    const one = ready.find((r) => r.leaf === shown[0]) ?? ready.find((r) => shown.includes(r.leaf));
    return ready.map((r) => {
      const { width, height } = size(r.leaf);
      return r === one
        ? { leaf: r.leaf, left: Math.max(0, Math.round((stage.width - width) / 2)), top: 0, width, height, visible: true, clip: null }
        : { leaf: r.leaf, left: 0, top: 0, width, height, visible: false, clip: null };
    });
  }
  const shownScreen = ready.find((r) => shown.includes(r.leaf))?.screen ?? null;
  const placed = new Map<number, Spot>();
  const byScreen = new Map<number, Ready[]>();
  for (const r of ready) byScreen.set(r.screen, [...(byScreen.get(r.screen) ?? []), r]);
  for (const [s, group] of byScreen) {
    const across = group.reduce((sum, r) => sum + size(r.leaf).width, 0) + GAP * (group.length - 1);
    let left = Math.max(0, Math.round((stage.width - across) / 2));
    for (const r of group) {
      const { width, height } = size(r.leaf);
      const top = Math.max(0, Math.round((stage.height - height) / 2));
      const over = fold !== null && shownScreen !== null && s === shownScreen + 1;
      placed.set(r.leaf, { leaf: r.leaf, left, top, width, height, visible: s === shownScreen || over,
        clip: over ? Math.max(0, fold! - top) : null });
      left += width + GAP;
    }
  }
  return ready.map((r) => placed.get(r.leaf)!);
}

/** A page's shape, height over width, from its drawing's view box. */
export function aspectOf(svg: string): number | null {
  const box = /viewBox="0 0 ([\d.]+) ([\d.]+)"/.exec(svg);
  return box && Number(box[1]) > 0 ? Number(box[2]) / Number(box[1]) : null;
}

/** A drawn page's bars as the server's page index has them: page, bar,
 *  staff, left, right, top, bottom, in fractions of the page's width.
 *  `width` is the width the page was measured at.  For what is placed by
 *  bar on a page drawn here: markings, doubts and the bar heard. */
export function boxesOf(drawn: Drawn, page: number, width: number): PageIndex["boxes"] {
  const f = (v: number) => (width > 0 ? v / width : 0);
  return drawn.staves.map((s) => [page, s.measure, s.row, f(s.left), f(s.right), f(s.ys[0]), f(s.ys[s.ys.length - 1])]);
}

/** The bars drawn as one: a multi-bar rest is several. */
export type Span = { first: number; last: number };
/** What is said about bars, as a colour on them (Check). */
export type Tone = "good" | "critical" | "unclear" | "doubt" | null;

export type Boxes = { boxes: PageIndex["boxes"]; unit: number };
const LINE = /\sd="M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*L\s*(-?[\d.]+)[ ,]+(-?[\d.]+)/;
const TAG = /<(\/?)(svg|g|path)\b([^>]*?)(\/?)>/g;
const attr = (tag: string, name: string): string | null => new RegExp(`\\s${name}="([^"]*)"`).exec(tag)?.[1] ?? null;
/** The pages worked out, by the drawing's text (the same text for a page not
 *  changed, as `pictures.ts` keys its pictures): as many as the piece has
 *  pages and a few changed ones (`keepBoxesFor`), emptied on leaving the
 *  piece (`forgetBoxes`). */
const worked = new Map<string, Boxes | null>();
let kept = 24;
/** Keep the boxes of a piece of `pages` pages, and a few pages changed since. */
export function keepBoxesFor(pages: number): void { kept = Math.max(24, pages + 8); }
export function forgetBoxes(): void { worked.clear(); kept = 24; }

/**
 * A drawn page's staves (as `boxesOf` gives them) read off its drawing's
 * text, with nothing laid out: what Check colours and taps by on a page
 * shown as a flat picture.  Laying a page out aside to measure it is a whole
 * page's layout on the main thread (Task 12, `Page.staffBoxes`); this is the
 * server's own reading of a page (`viewer.page_boxes`), in the page's own
 * view box, its margin added, lengths in page widths.  Null for a drawing
 * with no page view box.
 */
/** Worked out elsewhere (the picture worker, with the page's picture): not again here. */
export function boxesKnown(svg: string, got: Boxes | null): void {
  if (worked.has(svg)) return;
  worked.set(svg, got);
  while (worked.size > kept) worked.delete(worked.keys().next().value!);
}
/** Whether a page's staves are here without working them out. */
export const boxesHere = (svg: string): boolean => worked.has(svg);
export function svgBoxes(svg: string, page: number): Boxes | null {
  const had = worked.get(svg);
  if (had !== undefined) {
    if (!had || !had.boxes.length || had.boxes[0][0] === page) return had;
    return { ...had, boxes: had.boxes.map((b) => [page, ...b.slice(1)] as PageIndex["boxes"][number]) };
  }
  let svgs = 0, width = 0, dx = 0, dy = 0;
  type Open = { kind: "measure"; n: number; row: number } | { kind: "staff"; ys: number[]; xs: number[] } | { kind: "other" };
  const open: Open[] = [];
  const boxes: PageIndex["boxes"] = [];
  for (const m of svg.matchAll(TAG)) {
    const [, closing, name, rest, self] = m;
    if (name === "svg") {
      if (!closing && ++svgs === 2) width = Number((attr(rest, "viewBox") ?? "").split(/[ ,]+/)[2] ?? 0) || 0;
      continue;
    }
    if (name === "path") {
      const top = open[open.length - 1];
      const line = top?.kind === "staff" ? LINE.exec(rest) : null;
      if (line && top?.kind === "staff") { top.xs.push(Number(line[1]), Number(line[3])); top.ys.push(Number(line[2]), Number(line[4])); }
      continue;
    }
    if (closing) {
      const done = open.pop(), parent = open[open.length - 1];
      if (done?.kind === "staff" && parent?.kind === "measure") {
        if (done.xs.length && width) {
          const f = (v: number) => v / width;
          boxes.push([page, parent.n, parent.row, f(Math.min(...done.xs) + dx), f(Math.max(...done.xs) + dx), f(Math.min(...done.ys) + dy), f(Math.max(...done.ys) + dy)]);
        }
        parent.row += 1;
      }
      continue;
    }
    if (self) continue;
    const cls = (attr(rest, "class") ?? "").split(/\s+/), parent = open[open.length - 1];
    if (cls.includes("page-margin")) {
      const t = /translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)/.exec(attr(rest, "transform") ?? "");
      if (t) { dx = Number(t[1]); dy = Number(t[2]); }
    }
    const n = cls.includes("measure") ? /^m-\d+-(\d+)$/.exec(attr(rest, "id") ?? "")?.[1] : undefined;
    if (n !== undefined) open.push({ kind: "measure", n: Number(n), row: 0 });
    else if (cls.includes("staff") && parent?.kind === "measure") {
      // A bar on one line on a staff of five elsewhere keeps the five lines' height.
      const span = (attr(rest, "data-span") ?? "").split(/\s+/).filter(Boolean).map(Number);
      open.push({ kind: "staff", ys: span, xs: [] });
    } else open.push({ kind: "other" });
  }
  const heights = boxes.map((b) => b[6] - b[5]).filter((h) => h > 0).sort((a, b) => a - b);
  const out = width ? { boxes, unit: heights[Math.floor(heights.length / 2)] ?? 0.03 } : null;
  worked.set(svg, out);
  while (worked.size > kept) worked.delete(worked.keys().next().value!);
  return out;
}

/** The bars drawn on a page as spans, in order: a bar runs to the next one
 *  drawn (a multi-bar rest is drawn as one), the last to `through`, the bar
 *  after the page. */
export function pageSpans(boxes: PageIndex["boxes"], through: number): Span[] {
  const bars = [...new Set(boxes.map((b) => b[1]))].sort((a, b) => a - b);
  return bars.map((first, k) => ({ first, last: Math.max(first, (bars[k + 1] ?? through) - 1) }));
}

/** Every staff box of a bar as one rectangle, as `marks.barRect` makes it of
 *  the server's index; `unit` (a staff's height) gives a one-line staff its
 *  height.  Null where the bar is not on the page. */
export function spanRect(boxes: PageIndex["boxes"], first: number, unit: number): Rect | null {
  let out: Rect | null = null;
  for (const box of boxes) {
    if (box[1] !== first) continue;
    const [top, bottom] = box[6] - box[5] > unit * 0.2 ? [box[5], box[6]] : [box[5] - unit / 2, box[5] + unit / 2];
    if (!out) out = { x0: box[3], x1: box[4], y0: top, y1: bottom };
    else { out.y0 = Math.min(out.y0, top); out.y1 = Math.max(out.y1, bottom); }
  }
  return out;
}


const spanned = new WeakMap<PageIndex["boxes"], { through: number; unit: number; spans: Span[]; rects: (Rect | null)[] }>();
/** A page's spans (`pageSpans`) and each one's rectangle (`spanRect`), kept
 *  for the boxes they were worked out of.  Check works them out ahead, in
 *  idle time with the boxes (`svgBoxes`), so that its first entry does not
 *  (Task 21: worked out at the entry, with the bars' tones, they were most of
 *  the first entry's extra script at x6 on the PC). */
export function spannedOf(boxes: PageIndex["boxes"], through: number, unit: number): { spans: Span[]; rects: (Rect | null)[] } {
  const had = spanned.get(boxes);
  if (had && had.through === through && had.unit === unit) return had;
  const spans = pageSpans(boxes, through), rects = spans.map((s) => spanRect(boxes, s.first, unit));
  const made = { through, unit, spans, rects };
  spanned.set(boxes, made);
  // (for app/tools/mode-switch.mjs: none of these may fall inside the first entry into Check)
  performance.mark?.("check spans worked out");
  return made;
}

/** Pages past the ones a turn reaches whose drawings are held, ahead and behind. */
const AHEAD = 5, BEHIND = 2;
/** Pictures finished, with those of the pages a turn reaches: as many as
 *  `pictures.KEPT_BYTES` holds of whole pages, and of pages two to a screen,
 *  which are under half the size. */
const PICTURED = 6, PICTURED_TWO = 10;
/** Pages got ready whatever pieces they are of: a set list of one-page pieces. */
const FAR_AHEAD = 12, FAR_BEHIND = 8;
/** At most, over all. */
const FAR_MOST = 80;

/** What to get ready beyond `readyPages` (`nearby.ts`), pages turned `way`.
 *  `near`: the next pages that way and a few the other, their drawings held,
 *  `picture` for those whose pictures are finished too.  `far`: every page of
 *  the piece shown, of the one before and the one after, and of as many
 *  pieces as twelve pages ahead and eight behind are, the nearest first and
 *  those ahead before those behind.  Counted in pages, not pieces. */
export function aheadPages(list: number[][], all: Leaf[], screen: number, way: 1 | -1): { near: { leaf: number; picture: boolean }[]; far: number[] } {
  const reach = readyPages(list, all, screen, false), have = new Set(reach.map((r) => r.leaf));
  const held = reach.filter((r) => r.kind === "page").length;
  const walk = (dir: 1 | -1, most: number) => {
    const out: number[] = [];
    for (let s = screen + 2 * dir; list[s] && out.length < most; s += dir) {
      for (const leaf of dir === 1 ? list[s] : [...list[s]].reverse()) if (!have.has(leaf) && !out.includes(leaf) && all[leaf]?.kind === "page" && out.length < most) out.push(leaf);
    }
    return out;
  };
  const on = walk(way, AHEAD), back = walk(way === 1 ? -1 : 1, BEHIND);
  // One behind is pictured as well, for a turn back and back again; the rest of the room is ahead's.
  const room = Math.max(0, ((list[screen]?.length ?? 1) > 1 ? PICTURED_TWO : PICTURED) - held), behind = back.length && room > 1 ? 1 : 0;
  const near = [...on.slice(0, 2).map((leaf, k) => ({ leaf, picture: k < room - behind })), ...back.slice(0, 1).map((leaf) => ({ leaf, picture: behind === 1 })),
    ...on.slice(2).map((leaf, k) => ({ leaf, picture: k + 2 < room - behind })), ...back.slice(1).map((leaf) => ({ leaf, picture: false }))];

  const here = all[list[screen]?.[0]]?.entry ?? 0, first = list[screen]?.[0] ?? 0;
  const side = (dir: 1 | -1, most: number) => {
    const out: number[] = [];
    for (let leaf = first + (dir === 1 ? 0 : -1), n = 0; all[leaf]; leaf += dir) {
      const l = all[leaf];
      if (l.kind !== "page") continue;
      if (Math.abs(l.entry - here) > 1 && n >= most) break;
      out.push(leaf); n++;
    }
    return out;
  };
  const after = side(1, FAR_AHEAD), before = side(-1, FAR_BEHIND), far: number[] = [];
  // (two ahead for one behind)
  while ((after.length || before.length) && far.length < FAR_MOST) far.push(...after.splice(0, 2), ...before.splice(0, 1));
  return { near, far: far.slice(0, FAR_MOST) };
}
