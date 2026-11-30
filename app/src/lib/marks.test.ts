import { describe, expect, it } from "vitest";
import {
  anchorAt, barIn, barNumbered, barRect, bounds, firstBarOn, laidOut, movedTo, pageOfBar, place, resolve,
  scaledBy, SCAN_UNIT, spanBetween, topAt, touches,
  type Ink, type PageIndex, type ScoreAnchor, type ScoreView, type Span, type Stamp, type Text,
} from "./marks";

// Two pages.  Page 1: bars 0-1 on one system, bars 2-3 on the next.  Page 2: bar 4, then a
// multi-bar rest drawn as bar 5 (bars 6 and 7 are inside it), then bar 8.
const index: PageIndex = {
  pages: 2, width: 21000, height: 29700, unit: 0.04, numbers: ["1", "2", "3", "4", "5", "6", "7", "8", "9"],
  boxes: [
    [1, 0, 0, 0.1, 0.5, 0.1, 0.14], [1, 1, 0, 0.5, 0.9, 0.1, 0.14],
    [1, 2, 0, 0.1, 0.4, 0.3, 0.34], [1, 3, 0, 0.4, 0.9, 0.3, 0.34],
    [2, 4, 0, 0.1, 0.3, 0.1, 0.14], [2, 5, 0, 0.3, 0.6, 0.1, 0.14], [2, 8, 0, 0.6, 0.9, 0.1, 0.14],
  ],
};
const view: ScoreView = { surface: "score", version: "v1", index, maps: {} };
// The same music after a bar was put in before bar 2 (so old bar 2 is new bar 3) and old bar 1 taken out.
const later: ScoreView = {
  surface: "score", version: "v2", maps: { v1: [0, null, 3, 4, 5, 6, 7, 8, 9] },
  index: {
    ...index, boxes: [
      [1, 0, 0, 0.1, 0.9, 0.1, 0.14],
      [1, 2, 0, 0.1, 0.3, 0.3, 0.34], [1, 3, 0, 0.3, 0.7, 0.3, 0.34], [1, 4, 0, 0.7, 0.9, 0.3, 0.34],
      [2, 5, 0, 0.1, 0.9, 0.1, 0.14],
    ],
  },
};

const at = (measure: number, fx = 0.5, sy = 0.5): ScoreAnchor => ({ surface: "score", version: "v1", measure, staff: 0, fx, sy });
const stamp = (anchor: Stamp["anchor"], size = 1): Stamp => ({ id: "s1", kind: "stamp", layer: "mine", colour: "red", anchor, stamp: "ring", size });

describe("an anchor on the engraving", () => {
  it("is made from the nearest staff of the nearest bar", () => {
    expect(anchorAt(view, 1, 0.3, 0.12)).toEqual({ surface: "score", version: "v1", measure: 0, staff: 0, fx: 0.5, sy: 0.5 });
    // above the second system, nearer to it than to the first: belongs to bar 3, a negative height
    const high = anchorAt(view, 1, 0.65, 0.26) as ScoreAnchor;
    expect(high.measure).toBe(3);
    expect(high.sy).toBeCloseTo(-1);
    expect(high.fx).toBeCloseTo(0.5);
    expect(anchorAt(view, 3, 0.5, 0.5)).toBeNull();
  });

  it("comes back to the same point", () => {
    for (const [page, x, y] of [[1, 0.3, 0.12], [1, 0.65, 0.26], [2, 0.95, 0.5], [1, 0.02, 0.02]] as const) {
      const spot = resolve(anchorAt(view, page, x, y)!, view)!;
      expect(spot.page).toBe(page);
      expect(spot.x).toBeCloseTo(x, 4);
      expect(spot.y).toBeCloseTo(y, 4);
      expect(spot.unit).toBe(0.04);
    }
  });

  it("follows its bar to where another version draws it, and does not stretch", () => {
    const m = stamp(at(2, 0.5, -0.5));
    const here = place(m, view)!, there = place(m, later)!;
    expect(here.page).toBe(1);
    expect(here.x).toBeCloseTo(0.25);
    expect(here.y).toBeCloseTo(0.28);
    expect(barIn(later, m.anchor as ScoreAnchor)).toBe(3);
    expect(there.x).toBeCloseTo(0.5);            // the middle of bar 3 as v2 draws it
    expect(there.y).toBeCloseTo(0.28);
    const a = bounds(here), b = bounds(there);
    expect(a.x1 - a.x0).toBeCloseTo(b.x1 - b.x0);    // the same size, though the bar is wider
  });

  it("has no place where its bar has no partner, and is listed, not dropped", () => {
    const lost = stamp(at(1)), kept = { ...stamp(at(0)), id: "s2" };
    expect(place(lost, later)).toBeNull();
    const out = laidOut([lost, kept], later);
    expect(out.unplaced).toEqual([lost]);
    expect(out.pages.get(1)!.map((p) => p.m.id)).toEqual(["s2"]);
  });

  it("inside a multi-bar rest is at the bar the rest is drawn as", () => {
    const spot = resolve(at(7, 0.5, 0), view)!;
    expect(spot.page).toBe(2);
    expect(spot.x).toBeCloseTo(0.45);
    expect(pageOfBar(index, 6)).toBe(2);
  });

  it("on a one-line staff counts from where a five-line staff's top line would be", () => {
    const one: ScoreView = { ...view, index: { ...index, boxes: [[1, 0, 0, 0.1, 0.9, 0.5, 0.5]] } };
    const anchor = anchorAt(one, 1, 0.5, 0.5) as ScoreAnchor;
    expect(anchor.sy).toBeCloseTo(0.5);           // on the line: the middle of a nominal staff
    expect(resolve(anchor, one)!.y).toBeCloseTo(0.5);
  });
});

describe("an anchor on a scan", () => {
  it("is the page and the point, and is not shown on the engraving", () => {
    const anchor = anchorAt({ surface: "scan" }, 3, 0.25, 0.75)!;
    expect(anchor).toEqual({ surface: "scan", page: 3, x: 0.25, y: 0.75 });
    expect(resolve(anchor, { surface: "scan" })).toEqual({ page: 3, x: 0.25, y: 0.75, unit: SCAN_UNIT });
    expect(resolve(anchor, view)).toBeNull();
    // and it is not "unplaced" there either: it belongs to the other kind of page
    expect(laidOut([stamp(anchor)], view)).toEqual({ pages: new Map(), unplaced: [] });
  });
});

describe("touching a marking", () => {
  const ink: Ink = { id: "i1", kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.1,
    anchor: { surface: "scan", page: 1, x: 0.5, y: 0.5 }, points: [-1, 0, 0.5, 1, 0, 0.5] };
  const placedInk = place(ink, { surface: "scan" })!;

  it("is by distance from a stroke's line", () => {
    expect(touches(placedInk, 0.5, 0.5 + 0.004, 0.005)).toBe(true);
    expect(touches(placedInk, 0.5, 0.5 + 0.02, 0.005)).toBe(false);
    expect(touches(placedInk, 0.5 + SCAN_UNIT * 1.5, 0.5, 0.005)).toBe(false);
  });

  it("is by its box for a stamp and for text, and the one on top is the one drawn last", () => {
    const ring = place(stamp({ surface: "scan", page: 1, x: 0.5, y: 0.5 }), { surface: "scan" })!;
    const box = bounds(ring);
    expect(box.x1 - box.x0).toBeCloseTo(1.26 * SCAN_UNIT);
    expect(touches(ring, 0.5, 0.5, 0)).toBe(true);
    expect(touches(ring, 0.6, 0.5, 0.002)).toBe(false);
    const text: Text = { id: "t1", kind: "text", layer: "mine", colour: "red", text: "watch!", size: 0.7,
      anchor: { surface: "scan", page: 1, x: 0.5, y: 0.5 } };
    const placedText = place(text, { surface: "scan" })!;
    expect(topAt([ring, placedText], 0.505, 0.505, 0.002)).toBe(placedText);
    expect(topAt([placedText, ring], 0.505, 0.505, 0.002)).toBe(ring);
    expect(topAt([ring, placedText], 0.9, 0.9, 0.002)).toBeNull();
  });
});

describe("a span", () => {
  const like = { stamp: "cresc", size: 0.8, colour: "red", layer: "mine" };

  it("is anchored at both ends, so each follows its own bar", () => {
    const span = spanBetween(view, 1, 0.2, 0.36, 0.8, 0.36, like)!;
    expect((span.anchor as ScoreAnchor).measure).toBe(2);
    expect((span.to as ScoreAnchor).measure).toBe(3);
    expect(span.d[0]).toBeCloseTo(0.6 / 0.04);
    const here = place(span, view)!;
    expect(here.x).toBeCloseTo(0.2);
    expect(here.x2).toBeCloseTo(0.8);
    // in v2 the two bars are bars 3 and 4, drawn at other places: both ends moved with them
    const there = place(span, later)!;
    expect(there.x).toBeCloseTo(0.3 + (1 / 3) * 0.4);
    expect(there.x2).toBeCloseTo(0.7 + 0.8 * 0.2);
  });

  it("whose far end is on another page keeps the length it was drawn", () => {
    const span: Span = { ...spanBetween(view, 1, 0.5, 0.36, 0.8, 0.36, like)!, to: at(4) };
    const placed = place(span, view)!;
    expect(placed.x2).toBeCloseTo(0.8);
    expect(placed.y2).toBeCloseTo(0.36);
  });

  it("is touched along its line", () => {
    const placed = place(spanBetween({ surface: "scan" }, 1, 0.2, 0.5, 0.8, 0.5, like)!, { surface: "scan" })!;
    expect(touches(placed, 0.5, 0.505, 0.002)).toBe(true);
    expect(touches(placed, 0.5, 0.56, 0.002)).toBe(false);
  });
});

describe("moving and resizing", () => {
  it("make a new marking and leave the old one as it was", () => {
    const old = stamp(at(0));
    const moved = movedTo(old, at(3)) as Stamp;
    expect(moved.id).not.toBe(old.id);
    expect((moved.anchor as ScoreAnchor).measure).toBe(3);
    expect((old.anchor as ScoreAnchor).measure).toBe(0);
    const bigger = scaledBy(old, 2) as Stamp;
    expect(bigger.size).toBe(2);
    expect(old.size).toBe(1);
    expect((scaledBy(old, 100) as Stamp).size).toBe(5);       // one resize is at most five times
  });

  it("scale a stroke's points and width but not its pressure", () => {
    const ink: Ink = { id: "i1", kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.1,
      anchor: at(0), points: [1, 2, 0.5, -1, 0, 0.9] };
    const scaled = scaledBy(ink, 2) as Ink;
    expect(scaled.points).toEqual([2, 4, 0.5, -2, 0, 0.9]);
    expect(scaled.width).toBe(0.2);
  });
});

describe("finding a bar", () => {
  it("by its printed number, and its page by its place in the file", () => {
    expect(barNumbered(index, " 5 ")).toBe(4);
    expect(barNumbered(index, "99")).toBeNull();
    expect(barNumbered({ ...index, numbers: ["1", "2", "1", "2"] }, "2", 2)).toBe(3);
    expect(pageOfBar(index, 4)).toBe(2);
    expect(firstBarOn(index, 2)).toBe(4);
    expect(firstBarOn(index, 9)).toBeNull();
  });

  it("as a rectangle over every staff it has", () => {
    const two: PageIndex = { ...index, boxes: [[1, 0, 0, 0.1, 0.5, 0.1, 0.14], [1, 0, 1, 0.1, 0.5, 0.2, 0.24]] };
    expect(barRect(two, 0)).toEqual({ page: 1, x0: 0.1, x1: 0.5, y0: 0.1, y1: 0.24 });
    expect(barRect(two, 5)).toBeNull();
  });
});
