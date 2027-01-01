import { describe, expect, it } from "vitest";
import type { Preview } from "../editor";
import { anchorAt, type Marking, type PageIndex } from "../marks";
import type { Entry } from "./entries.svelte";
import { kept, Places, sameIndex } from "./places.svelte";

const SVG1 = '<svg viewBox="0 0 2100 2970"><g class="measure"/></svg>';
const SVG2 = '<svg viewBox="0 0 2100 2970"><g class="measure"/><g class="measure"/></svg>';

const page = (n: number, svg: string): Preview =>
  ({ pages: 2, page: n, svg, bars: [], measures: 4, parts: ["P1"], numbers: [], origins: [0, 1, 2, 3], flags: [], said: [] } as unknown as Preview);
// Two bars a page, one staff: page, bar as drawn, staff, left, right, top, bottom.
const staves = (n: number, at = 0.1) => ({ boxes: [[n, (n - 1) * 2, 1, 0.1, 0.5, at, at + 0.05], [n, (n - 1) * 2 + 1, 1, 0.5, 0.9, at, at + 0.05]] as PageIndex["boxes"], unit: 0.01 });
const stamp = (measure: number): Marking => ({ id: `m${measure}`, layer: "mine", kind: "stamp", stamp: "breath", size: 1, colour: "#000",
  anchor: { surface: "score", version: "v", measure, staff: 1, fx: 0.5, sy: 0.5 } });

const NOWHERE = {};
/** An entry on a drawing whose state and pages can be changed as an edit changes them. */
function entry(shown: Map<number, Preview>, marks: Marking[]) {
  const drawing = { state: "v/a", pages: 2, shown };
  const e = { key: "0:p", n: 0, surface: "score", drawing, rev: 1, hidden: [] as string[], versionId: "v",
    marks: { live: new Map(marks.map((m) => [m.id, m])), knows: () => true, unsure: () => false, loose: [], mapsTo: () => NOWHERE } };
  return { e: e as unknown as Entry, drawing };
}

describe("markings placed by bar on a drawing that is written on", () => {
  it("are not placed again when a write changes the drawing's state and no staff moves", () => {
    const places = new Places();
    const one = page(1, SVG1), two = page(2, SVG1 + " ");
    const { e, drawing } = entry(new Map([[1, one], [2, two]]), [stamp(0), stamp(3)]);
    places.keep(one, staves(1)); places.keep(two, staves(2));
    const before = places.layoutOf(e), index = places.indexOf(e);
    expect(before.pages.get(1)).toHaveLength(1);
    expect(before.pages.get(2)).toHaveLength(1);
    // A note written on page 2: a new state, page 1 held again as a new object with the same
    // drawing (as `Drawing.edited` does), page 2 drawn again and not measured yet.
    const written = page(2, SVG2);
    drawing.state = "v/b";
    drawing.shown = new Map([[1, { ...one }], [2, written]]);
    expect(places.indexOf(e)).toBe(index);
    const after = places.layoutOf(e);
    expect(after.pages.get(1)).toBe(before.pages.get(1));
    expect(after.pages.get(2)).toBe(before.pages.get(2));
    expect(places.has(drawing.shown.get(1)!)).toBe(true);          // held: not measured again
    expect(places.has(written)).toBe(false);                       // drawn again: measured when next shown
    // measured when it is next shown, its staves where they were: still nothing placed again
    places.keep(written, staves(2));
    expect(places.indexOf(e)).toBe(index);
    expect(places.layoutOf(e).pages.get(2)).toBe(before.pages.get(2));
  });

  it("are placed on a page there is only a picture of, whose staves came with it, and stay as its drawing is read", () => {
    // (flicked by, a page is its kept picture alone: its markings came 200 ms after the last turn, 2027-01-01)
    const places = new Places(), { e, drawing } = entry(new Map([[1, page(1, SVG1)]]), [stamp(0), stamp(3)]);
    const only = { ...page(2, ""), through: 4 }, known = new Map([[2, { boxes: staves(0).boxes.map((b, k) => [0, 2 + k, b[2], b[3], b[4], b[5], b[6]]), unit: 0.01 }]]);
    Object.assign(drawing, { placed: 0, stavesOf: (p: number) => known.get(p) ?? null, glimpse: (p: number) => (p === 2 && !drawing.shown.has(2) && known.has(2) ? only : null) });
    places.keep(drawing.shown.get(1)!, staves(1));
    const had = places.layoutOf(e).pages.get(2)!;
    expect(had.map((p) => p.m.id)).toEqual(["m3"]);
    drawing.shown = new Map([...drawing.shown, [2, page(2, SVG2)]]);
    expect(places.layoutOf(e).pages.get(2)).toBe(had);              // (the very list: nothing is painted again)
    expect(places.has(drawing.shown.get(2)!)).toBe(true);           // nor is the page measured
  });
  it("of a page held are placed as soon as its staves come with its picture", () => {
    const places = new Places(), { e, drawing } = entry(new Map([[1, page(1, SVG1)], [2, page(2, SVG2)]]), [stamp(0)]);
    const known = new Map<number, ReturnType<typeof staves>>(), more = { placed: 0, stavesOf: (p: number) => known.get(p) ?? null, glimpse: () => null };
    Object.assign(drawing, more);
    expect(places.layoutOf(e).pages.get(1)).toBeUndefined();
    known.set(1, staves(1)); (drawing as unknown as typeof more).placed = 1;
    expect(places.layoutOf(e).pages.get(1)).toHaveLength(1);
  });
  it("of a page just written are not worked out in the press: they stand where they stood", () => {
    const places = new Places(), one = page(1, SVG1), { e, drawing } = entry(new Map([[1, one]]), [stamp(0)]);
    places.keep(one, staves(1));
    places.layoutOf(e);
    const written = page(1, SVG2);
    drawing.state = "v/b"; drawing.shown = new Map([[1, written]]);
    places.now(e, 1);
    expect(places.has(written)).toBe(false);
  });

  it("are placed again where the page written on turns out to have moved a staff", () => {
    const places = new Places();
    const one = page(1, SVG1), two = page(2, SVG1 + " ");
    const { e, drawing } = entry(new Map([[1, one], [2, two]]), [stamp(3)]);
    places.keep(one, staves(1)); places.keep(two, staves(2));
    const before = places.layoutOf(e).pages.get(2)!;
    const written = page(2, SVG2);
    drawing.state = "v/b";
    drawing.shown = new Map([[1, { ...one }], [2, written]]);
    places.keep(written, staves(2, 0.3));
    const after = places.layoutOf(e).pages.get(2)!;
    expect(after).not.toBe(before);
    expect(after[0].y).toBeGreaterThan(before[0].y);
  });

  it("stay where they stood where a write moved the page's bars, until it is measured; a doubt is not placed meanwhile", () => {
    // Task 21 review: a page drawn again and not measured yet kept its old
    // boxes, so after a bar was put in a marking stood in the bar that used
    // to be there.  A marking in the wrong bar is worse than none: it is placed
    // by the page before until then, which is still the one on the screen.
    const places = new Places();
    // (each page says where it ends: page 1 holds drawn bars 0 and 1, page 2 the rest)
    const one = { ...page(1, SVG1), through: 2 }, two = { ...page(2, SVG1 + " "), through: 4 };
    const { e, drawing } = entry(new Map([[1, one], [2, two]]), [stamp(0), stamp(3)]);
    places.keep(one, staves(1)); places.keep(two, staves(2));
    expect(places.layoutOf(e).pages.get(2)).toHaveLength(1);
    expect(places.doubtsOn({ ...e, doubts: [{ measure: 3, part: null }] } as unknown as Entry, 2)).toHaveLength(1);
    // A bar put in on page 2: its drawn bars now stand for other stored bars.
    const written = { ...page(2, SVG2), measures: 5, origins: [0, 1, null, 2, 3], through: 5 } as Preview;
    drawing.state = "v/b";
    drawing.shown = new Map([[1, { ...one, measures: 5, origins: [0, 1, null, 2, 3] }], [2, written]]);
    expect(places.layoutOf(e).pages.get(2)!.map((p) => p.x)).toEqual([0.7]);
    expect(places.doubtsOn({ ...e, doubts: [{ measure: 3, part: null }] } as unknown as Entry, 2)).toHaveLength(0);
    // page 1, measured, is placed as it was, and the bar not placed on page 2 is not taken
    // for part of page 1's last bar either (a bar is placed in the rest drawn before it)
    expect(places.layoutOf(e).pages.get(1)).toHaveLength(1);
    // measured: placed by its own staves
    places.keep(written, { boxes: [[2, 2, 1, 0.1, 0.3, 0.2, 0.25], [2, 3, 1, 0.3, 0.6, 0.2, 0.25], [2, 4, 1, 0.6, 0.9, 0.2, 0.25]], unit: 0.01 });
    const placed = places.layoutOf(e).pages.get(2)!;
    expect(placed).toHaveLength(1);
    expect(placed[0].x).toBeGreaterThan(0.6);                        // stored bar 3 is drawn bar 4 now
  });

  it("are placed again when the markings change, though the index does not", () => {
    const places = new Places();
    const one = page(1, SVG1);
    const { e } = entry(new Map([[1, one]]), [stamp(0)]);
    places.keep(one, staves(1));
    const before = places.layoutOf(e);
    (e as unknown as { rev: number }).rev = 2;
    (e.marks.live as Map<string, Marking>).set("m1", stamp(1));
    expect(places.layoutOf(e).pages.get(1)).toHaveLength(2);
    expect(places.layoutOf(e)).not.toBe(before);
  });

  it("tells two indexes apart by any staff box", () => {
    const a: PageIndex = { pages: 1, width: 1, height: 1.414, unit: 0.01, boxes: staves(1).boxes, numbers: [] };
    expect(sameIndex(a, { ...a, boxes: staves(1).boxes })).toBe(true);
    expect(sameIndex(a, { ...a, boxes: staves(1, 0.11).boxes })).toBe(false);
    expect(sameIndex(a, { ...a, pages: 2 })).toBe(false);
  });
});

describe("a page measured when a turn brings it into reach", () => {
  it("leaves the markings already placed on the other pages as the same objects, so their pages set nothing anew", () => {
    // Measured on the stress part (2026-12-08): every turn placed all 659 markings again as new
    // objects and each page's list of them reset every item.
    const places = new Places();
    const one = page(1, SVG1), two = page(2, SVG1 + " ");
    const { e } = entry(new Map([[1, one], [2, two]]), [stamp(0), stamp(1)]);
    places.keep(one, staves(1));
    const before = places.layoutOf(e).pages.get(1);
    expect(before).toHaveLength(2);
    places.keep(two, staves(2));
    expect(places.layoutOf(e).pages.get(1)).toBe(before);
  });

  it("keeps each marking that did not move and takes the new one that did", () => {
    const m1 = stamp(0), m2 = stamp(1);
    const a = { m: m1, page: 1, x: 0.1, y: 0.2, unit: 0.01, x2: 0.1, y2: 0.2 }, b = { m: m2, page: 1, x: 0.5, y: 0.2, unit: 0.01, x2: 0.5, y2: 0.2 };
    const moved = { ...b, y: 0.3 };
    const got = kept(new Map([[1, [a, b]]]), new Map([[1, [{ ...a }, moved]]])).get(1)!;
    expect(got[0]).toBe(a);
    expect(got[1]).toBe(moved);
  });
});

// Put in behind bar 1 and saved as v2: the page drawn before the save, and Play asked for its places.
describe("places on a page drawn before a save", () => {
  const V1 = { v1: [0, 1, 3, 4] };                                   // where v1's bars are in v2
  const drawn = (more: Partial<Preview>) => ({ ...page(1, SVG1), pages: 1, measures: 5, origins: [0, 1, null, 2, 3], of: "v1", ...more }) as Preview;
  const row = { boxes: [0, 1, 2, 3, 4].map((m) => [1, m, 1, m / 5, (m + 1) / 5, 0.1, 0.15]) as PageIndex["boxes"], unit: 0.01 };
  const at = (bar: number, version: string): Marking => ({ ...stamp(bar), id: `${version}-${bar}`, anchor: { ...stamp(bar).anchor, version } as Marking["anchor"] });
  function play(shown: Preview[], marks: Marking[], held: Record<string, Record<string, (number | null)[]>>) {
    const places = new Places(), { e, drawing } = entry(new Map(shown.map((p) => [p.page, p])), marks);
    Object.assign(e, { versionId: "v2", marks: { ...e.marks, knows: (v: string) => v in held, mapsTo: (v: string) => held[v] ?? {} } });
    for (const p of shown) places.keep(p, { ...row, boxes: row.boxes.map((b) => [p.page, ...b.slice(1)]) as PageIndex["boxes"] });
    return { places, e, drawing };
  }
  const written = (places: Places, e: Entry, n: number, x: number) => { const a = anchorAt(places.viewOf(e, n)!, n, x, 0.12); return a?.surface === "score" ? [a.version, a.measure] : null; };

  it("a marking stands in its bar, and one drawn is stored on the bar it is drawn on", () => {
    const { places, e } = play([drawn({ is: "v2" })], [at(3, "v1"), at(2, "v2")], { v2: V1 });
    expect(places.layoutOf(e).pages.get(1)!.map((p) => Math.floor(p.x * 5))).toEqual([4, 2]);
    expect(written(places, e, 1, 0.7)).toEqual(["v2", 3]);
    expect(written(places, e, 1, 0.5)).toEqual(["v2", 2]);           // the new bar
  });
  it("also before it is told where the older bars are in the new version: the version before is spoken until then", () => {
    const { places, e } = play([drawn({ is: "v2" })], [at(3, "v1")], { v1: {} });
    expect(places.layoutOf(e).pages.get(1)!.map((p) => Math.floor(p.x * 5))).toEqual([4]);
    expect(written(places, e, 1, 0.7)).toEqual(["v1", 2]);
    expect(places.layoutOf(e).unplaced).toEqual([]);                  // (nothing said to have lost its bar meanwhile)
  });
  it("and on a page of the version before beside one of the new, each by its own", () => {
    const old = { ...drawn({}), page: 2, pages: 2, measures: 4, origins: [0, 1, 2, 3] } as Preview;
    const { places, e } = play([{ ...drawn({ is: "v2" }), pages: 2 }, old], [at(3, "v1")], { v1: {}, v2: V1 });
    expect(written(places, e, 1, 0.7)).toEqual(["v2", 3]);
    expect(written(places, e, 2, 0.7)).toEqual(["v1", 3]);
    expect(places.layoutOf(e).pages.get(1)!.map((p) => Math.floor(p.x * 5))).toEqual([4]);
    expect(places.layoutOf(e).pages.get(2)!.map((p) => Math.floor(p.x * 5))).toEqual([3]);
  });
  it("of several printed parts each by its own bars, which the bar put into another does not move", () => {
    const sheet = (id: string, staff: number, origins: (number | null)[]) => ({ parts: [id], staff, first: 0, bars: origins.length, origins, numbers: origins.map(() => null) });
    const sheets = [sheet("P1", 0, [0, 1, null, 2, 3]), sheet("P2", 1, [0, 1, 2, 3, 4])], both = { whose: [0, 1], sheets, pages: 2, starts: [0, 0] };
    for (const [is, of, first] of [["v2", "v2", 3], [undefined, "v1", 2]] as const) {
      const { places, e } = play([drawn({ ...both, is }), drawn({ ...both, is, page: 2, origins: sheets[1].origins })], [], { v1: {}, v2: V1 });
      Object.assign(e.drawing!, both);
      expect([written(places, e, 1, 0.7), written(places, e, 2, 0.7)]).toEqual([[of, first], [of, 3]]);
    }
  });
  it("a marking stays where it stood while the server has not said where its bar is now, and is not said to have lost it", () => {
    const { places, e, drawing } = play([drawn({ is: "v1", origins: [0, 1, 2, 3, 4] })], [at(3, "v0"), at(1, "v1")], { v1: { v0: [0, 1, 2, 3] } });
    const before = places.layoutOf(e).pages.get(1)!;
    expect(before).toHaveLength(2);
    // another device's version, whose bars are known from v1 only: v0's are for the server to say
    const next = drawn({ is: "v2" });
    drawing.shown = new Map([[1, next]]); drawing.state = "v2/a";
    Object.assign(e.marks, { knows: () => true, unsure: () => true, mapsTo: () => ({ v1: [0, 1, 3, 4] }) });
    places.keep(next, row);
    const now = places.layoutOf(e);
    expect(now.pages.get(1)!.map((p) => p.m.id).sort()).toEqual(["v0-3", "v1-1"]);
    expect(now.pages.get(1)!.find((p) => p.m.id === "v0-3")!.x).toBe(before.find((p) => p.m.id === "v0-3")!.x);
    expect(now.unplaced).toEqual([]);
  });
  it("a doubt is placed by the version whose it is, or not at all", () => {
    const { places, e } = play([drawn({ is: "v2" })], [], { v2: {} });
    const on = (id: string) => places.doubtsOn({ ...e, version: { id }, doubts: [{ measure: 3, part: null }] } as unknown as Entry, 1).map((r) => Math.round(r.x0 * 5));
    expect([on("v1"), on("v2"), on("v0")]).toEqual([[4], [3], []]);
  });
});
