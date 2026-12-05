import { describe, expect, it } from "vitest";
import type { Drawn } from "../drawn";
import { leaves, screens, type Leaf } from "../viewer";
import { aspectOf, boxesOf, READY_MOST, readyPages, spanRect, spots, type Ready } from "./stack";

const single = (n: number) => screens(leaves([n]), false);
const twos = (n: number) => screens(leaves([n]), true);
const leaves10: Leaf[] = leaves([10]);
const leaves120: Leaf[] = leaves([120]);

/** Ready pages of one piece by their leaf indices, each its own screen. */
const readyOf = (at: number[]): Ready[] => at.map((leaf) => ({ kind: "page", entry: 0, page: leaf + 1, leaf, screen: leaf }));
const sizes = (width: number, height: number) => new Map(Array.from({ length: 20 }, (_, k) => [k, { width, height }]));

// Two bars on one line of one staff, measured on a page 700 px wide.
const drawnTwoBars: Drawn = {
  space: 7,
  staves: [
    { row: 0, measure: 0, upTo: 1, ys: [70, 77, 84, 91, 98], left: 35, inner: 70, right: 350 },
    { row: 0, measure: 1, upTo: 2, ys: [70, 77, 84, 91, 98], left: 350, right: 665 },
  ],
  heads: new Map(), signs: [],
};

describe("the pages kept ready", () => {
  it("a single-page stand keeps the page shown and the one either side ready", () =>
    expect(readyPages(single(10), leaves10, 4, false).map((l) => l.page)).toEqual([5, 4, 6]));
  it("two pages a screen keep six ready and no more", () => expect(readyPages(twos(10), leaves10, 2, false)).toHaveLength(6));
  it("a half turn on a one-page stand keeps the next page as its other half, and no more", () => {
    const ready = readyPages(single(10), leaves10, 4, true);
    expect(ready.map((l) => l.page)).toEqual([5, 4, 6]); expect(ready).toHaveLength(3);   // the half-turn page is page 6, already the next
  });
  it("with only the page shown switched on, nothing either side is kept ready", () =>
    expect(readyPages(twos(10), leaves10, 2, false, true)).toHaveLength(2));
  it("a 600-bar piece keeps no more pages ready than a short one", () =>
    expect(readyPages(single(120), leaves120, 60, false)).toHaveLength(3));
  it("each page kept ready says its leaf and its screen, the shown screen's first", () =>
    expect(readyPages(twos(10), leaves10, 2, false).map((l) => [l.leaf, l.screen])).toEqual([[4, 2], [5, 2], [2, 1], [3, 1], [6, 3], [7, 3]]));
  it("at the first page there is nothing before it to keep", () =>
    expect(readyPages(single(10), leaves10, 0, false).map((l) => l.page)).toEqual([1, 2]));
  it("a set list's card between two pieces is kept ready as a leaf of its own", () => {
    const all = leaves([2, 2]), list = screens(all, false);
    expect(readyPages(list, all, 1, false).map((l) => l.kind)).toEqual(["page", "page", "card"]);
  });
  it("never more than the most there can be", () => expect(READY_MOST).toBe(6));
});

describe("where the pages stand", () => {
  const stage = { width: 800, height: 1200 };

  it("the desk shows the page Play showed, alone, at the same width", () => {
    const s = spots("desk", readyOf([4, 5, 6]), [5], sizes(700, 990), { width: 800, height: 1200 }, null);
    expect(s.filter((x) => x.visible).map((x) => [x.leaf, x.width])).toEqual([[5, 700]]);
  });
  it("the desk shows the left page of two, at the top of its box, in the middle across", () => {
    const ready: Ready[] = [{ kind: "page", entry: 0, page: 1, leaf: 0, screen: 0 }, { kind: "page", entry: 0, page: 2, leaf: 1, screen: 0 }];
    const shown = spots("desk", ready, [0, 1], sizes(390, 550), stage, null).filter((x) => x.visible);
    expect(shown).toEqual([{ leaf: 0, left: 205, top: 0, width: 390, height: 550, visible: true, clip: null }]);
  });
  it("the stand shows one page in the middle of the stage", () => {
    const s = spots("stand", readyOf([4, 5, 6]), [5], sizes(700, 990), stage, null).find((x) => x.leaf === 5)!;
    expect([s.left, s.top, s.visible]).toEqual([50, 105, true]);
  });
  it("the stand puts two pages side by side with a gap between", () => {
    const ready: Ready[] = [{ kind: "page", entry: 0, page: 1, leaf: 0, screen: 0 }, { kind: "page", entry: 0, page: 2, leaf: 1, screen: 0 }];
    const s = spots("stand", ready, [0, 1], sizes(390, 550), { width: 800, height: 600 }, null);
    expect(s.map((x) => [x.left, x.top])).toEqual([[6, 25], [404, 25]]);
  });
  it("a page waiting either side stands where it will stand when turned to, and is hidden", () => {
    const s = spots("stand", readyOf([4, 5, 6]), [5], sizes(700, 990), stage, null);
    expect(s.map((x) => [x.leaf, x.left, x.visible])).toEqual([[4, 50, false], [5, 50, true], [6, 50, false]]);
  });
  it("a half turn shows the top of the next page down to the cut", () => {
    const s = spots("stand", readyOf([4, 5, 6]), [5], sizes(700, 990), stage, 600);
    const next = s.find((x) => x.leaf === 6)!;
    expect([next.visible, next.clip]).toEqual([true, 495]);   // the cut 600 px down the stage, the page 105 px down
    expect(s.find((x) => x.leaf === 4)!.visible).toBe(false);
  });
  it("a page as wide as the stage and taller than it starts at its top", () => {
    const s = spots("stand", readyOf([0]), [0], sizes(800, 1600), stage, null);
    expect([s[0].left, s[0].top]).toEqual([0, 0]);
  });
});

describe("a drawn page as fractions", () => {
  it("a drawn page's bars become fractions of the page", () => expect(boxesOf(drawnTwoBars, 3, 700)[0].slice(0, 2)).toEqual([3, 0]));
  it("each staff of each bar is a box from its left to its right and its top line to its bottom line", () =>
    expect(boxesOf(drawnTwoBars, 3, 700)[1]).toEqual([3, 1, 0, 0.5, 0.95, 0.1, 0.14]));
  it("a bar's place on the page from its boxes", () => {
    const r = spanRect(boxesOf(drawnTwoBars, 3, 700), 1, 0.04)!;
    expect([r.x0, r.x1, r.y0, r.y1]).toEqual([0.5, 0.95, 0.1, 0.14]);
    expect(spanRect(boxesOf(drawnTwoBars, 3, 700), 9, 0.04)).toBeNull();
  });
  it("a page's shape is read off its drawing's view box", () => {
    expect(aspectOf('<svg viewBox="0 0 2100 2970">')).toBeCloseTo(1.414, 3);
    expect(aspectOf("<svg>")).toBeNull();
  });
});
