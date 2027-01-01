import { expect, it, test } from "vitest";
import type { Preview } from "../editor";
import { barsOn, originsOf, ownOf, pageWith, paperOf, paperWith, partSaid, storedIn, type Laid, type Sheet } from "./papers";
import { spanIn, spanText } from "./spans";
import { barRect, drawnFor, pageOfBar, resolve, spansOf, type PageIndex } from "../marks";

const sheet = (parts: string[], staff: number, first: number, bars: number) =>
  ({ parts, staff, first, bars, numbers: Array.from({ length: first + bars }, (_, k) => String(k + 1)), origins: Array.from({ length: first + bars }, (_, k) => k) });
/** Three printed parts: two pages, one page that begins at its bar 11, one page. */
const three: Laid = { starts: [0, 30, 11, 0], whose: [0, 0, 1, 2], origins: [], sheets: [sheet(["P1", "P2"], 0, 0, 50), sheet(["P3"], 2, 11, 20), sheet(["P4"], 3, 0, 9)] };
const plain: Laid = { starts: [0, 20], origins: Array.from({ length: 33 }, (_, k) => k) };

it("a page's bars end with its own part, not where the next part's begin", () => {
  expect([1, 2, 3, 4, 5].map((p) => barsOn(three, p))).toEqual([[0, 30], [30, 50], [11, 31], [0, 9], null]);
  expect([1, 2, 3].map((p) => barsOn(plain, p))).toEqual([[0, 20], [20, 33], null]);
});
it("a bar is on a page of its own part", () => {
  expect([pageWith(three, 29), pageWith(three, 30), pageWith(three, 49), pageWith(three, 29, 1), pageWith(three, 8, 2), pageWith(three, 29, 2)]).toEqual([1, 2, 2, 3, 4, 4]);
  expect([pageWith(plain, 0), pageWith(plain, 19), pageWith(plain, 20)]).toEqual([1, 1, 2]);
  expect([paperOf(three, 3), paperOf(plain, 2), paperOf(null, 1)]).toEqual([1, 0, 0]);
});
it("a part is found by its id or its place in the file", () => {
  const l = { ...three, parts: ["P1", "P2", "P3", "P4"] };
  expect([paperWith(l, "P2"), paperWith(l, 2), paperWith(l, "P4"), paperWith(l, null), paperWith(plain, "P2")]).toEqual([0, 1, 2, 0, 0]);
  expect(originsOf(three, 2)).toHaveLength(9);
  expect(ownOf(three, 3)).toMatchObject({ measures: 31 });
  expect(ownOf(plain, 1)).toBeNull();
});
it("the stored bars of each printed part, in the version the page is counted from and in the one saved of it, and in no other", () => {
  // (a bar put in behind the first of the second part)
  const second = { ...sheet(["P2"], 1, 0, 4), origins: [0, null, 1, 2] };
  const p = { page: 1, whose: [0, 1], sheets: [sheet(["P1"], 0, 0, 2), second], origins: [0, 1], of: "v1", is: "v2" } as unknown as Preview;
  expect([storedIn(p, "v1"), storedIn(p, "v1", 1), storedIn(p, "v2"), storedIn(p, "v2", 1)]).toEqual([[0, 1], [0, null, 1, 2], [0, 1], [0, 1, 2, 3]]);
  expect([storedIn(p, "v0"), storedIn(p, "v0", 1)]).toEqual([[null, null], [null, null, null, null]]);
  expect(storedIn({ page: 1, origins: [0, null, 1], of: "v1" } as unknown as Preview, "v1")).toEqual([0, null, 1]);
});
it("what the store says of a page's bars is the same read from its text", () => {
  for (const page of [1, 2, 3, 4]) {
    const own = { ...three, ...ownOf(three, page), page };
    expect(spanText(three, page)).toBe(spanIn(JSON.stringify(own)));
    expect(spanText(own, page)).toBe(spanText(three, page));
  }
  expect(spanText(three, 4)).not.toBe(spanText({ starts: [0], origins: Array(9).fill(0) }, 1));      // another part's first page with as many bars
  expect(spanText(plain, 2)).toBe("20-33");
  expect(spanText(undefined, 1)).toBe("");
});

/** Two printed parts, a page each: bars 0, 1 and 4 of the first (1 to 3 a rest drawn as one), 0 to 2 of the second. */
const index: PageIndex = { pages: 2, width: 1, height: 1.4, unit: 0.03, numbers: [], whose: [0, 1], sheets: [{ staff: 0 }, { staff: 1 }], ends: { 1: 5, 2: 3 },
  boxes: [[1, 0, 0, 0, .1, .1, .13], [1, 1, 0, .1, .2, .1, .13], [1, 4, 0, .2, .3, .1, .13], [2, 0, 1, 0, .1, .5, .53], [2, 1, 1, .1, .2, .5, .53], [2, 2, 1, .2, .3, .5, .53]] };
it("a marking, a doubt and the bar heard are on the page of their own part", () => {
  const at = (measure: number, staff: number) => resolve({ surface: "score", version: "v", measure, staff, fx: 0, sy: 0 }, { surface: "score", version: "v", index, maps: {} })?.page;
  expect([at(0, 0), at(0, 1), at(2, 0), at(2, 1), at(4, 0), at(4, 1)]).toEqual([1, 2, 1, 2, 1, undefined]);
  expect([pageOfBar(index, 1), pageOfBar(index, 1, 1)]).toEqual([1, 2]);
  expect([drawnFor(index, 3), drawnFor(index, 2, 1)]).toEqual([1, 2]);
  expect([barRect(index, 1)?.page, barRect(index, 1, 1)?.page, barRect(index, 4, 1)]).toEqual([1, 2, null]);
  expect(spansOf(index, 2)).toEqual([{ first: 0, last: 0 }, { first: 1, last: 1 }, { first: 2, last: 2 }]);
  expect(spansOf(index, 1)).toEqual([{ first: 0, last: 0 }, { first: 1, last: 3 }, { first: 4, last: 4 }]);
});

test("a doubt names the printed part as the original does, and says which of two alike", () => {
  const s = (parts: string[], name: string, title?: string): Sheet => ({ parts, name, title, staff: 0, first: 0, bars: 1, numbers: [], origins: [] });
  expect(partSaid(null, "P2")).toBe("part 2");
  expect(partSaid({ sheets: [s(["P1"], "Timpani"), s(["P2", "P3"], "Marimba")] }, "P1")).toBe("Timpani");
  expect(partSaid({ sheets: [s(["P1"], "Timpani"), s(["P2", "P3"], "Marimba")] }, "P3")).toBe("Marimba, staff 2");
  expect(partSaid({ sheets: [s(["P1"], "Drums", "One"), s(["P2"], "Drums", "Two")] }, "P2")).toBe("Drums, Two");
  expect(partSaid({ sheets: [s(["P1"], "Drums"), s(["P2"], "Drums")] }, "P2")).toBe("Drums, part 2");
});
