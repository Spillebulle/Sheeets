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
 *  the screen before, the screen after (the half-turn page is the next
 *  screen's first).  `onlyShown`: the screen shown alone (the measuring
 *  switch "Only the page shown kept ready"). */
export function readyPages(list: number[][], all: Leaf[], screen: number, half: boolean, onlyShown = false): Ready[] {
  const order = onlyShown ? [screen] : [screen, screen - 1, screen + 1, ...(half ? [screen + 1] : [])];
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
