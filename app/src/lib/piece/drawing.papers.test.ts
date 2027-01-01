// @vitest-environment jsdom
// The live drawing of a piece of several printed parts, laid out one after
// another like the original (`papers.ts`).
import { afterEach, expect, it } from "vitest";
import type { Op, Preview } from "../editor";
import { Drawing, type DeskLike } from "./drawing.svelte";
import { memoryStore, pageKey } from "./kept";
import type { Sheet } from "./papers";

/** Three parts of 40, 30 and 20 bars, ten to a page. */
const LONG = [40, 30, 20];
function pageOf(n: number, lengths = LONG, was: Record<number, (number | null)[]> = {}): Preview {
  const starts = lengths.flatMap((bars) => Array.from({ length: Math.ceil(bars / 10) }, (_, k) => k * 10));
  const whose = lengths.flatMap((bars, k) => Array.from({ length: Math.ceil(bars / 10) }, () => k));
  const sheets: Sheet[] = lengths.map((bars, k) => ({ parts: [`P${k + 1}`], staff: k, first: 0, bars, numbers: Array.from({ length: bars }, (_, m) => String(m + 1)),
    origins: was[k] ?? Array.from({ length: bars }, (_, m) => m) }));
  const own = sheets[whose[n - 1]], first = starts[n - 1];
  return { pages: starts.length, page: n, svg: `<svg data-page="${n}" data-first="${whose[n - 1]}.${first}"/>`, bars: [], measures: own.bars, parts: ["P1", "P2", "P3"],
    numbers: own.numbers, origins: own.origins, flags: [], said: [], through: whose[n] === whose[n - 1] ? starts[n] : own.bars, names: [], shorts: [], scan_pages: [], starts, whose, sheets,
    select: [`n-${whose[n - 1]}-${first + 5}-0`] };
}
const made: Drawing[] = [];
afterEach(() => made.splice(0).forEach((d) => d.close()));
async function open(unsent: Op[] = [], kept = memoryStore()) {
  const asked: number[] = [];
  const desk = { async open() {}, ready: () => true, async quick() { return null; }, async saved() {},
    async post(_v: string, _w: string, body: { page?: number }) { asked.push(body.page ?? 1); return pageOf(body.page ?? 1); } };
  const d = new Drawing({ desk: desk as unknown as DeskLike, kept, version: "v1", unsent: () => unsent, view: {}, againQuiet: 1e6 });
  made.push(d);
  for (let p = 1; p <= 9; p++) await d.want(p);
  return { d, kept, asked };
}

it("a bar is on a page of its own part", async () => {
  const { d } = await open();
  expect([d.pageOf(25), d.pageOf(25, 1), d.pageOf(15, 2)]).toEqual([3, 7, 9]);
});
it("a bar put into one part leaves the others' pages as they are, those after it too", async () => {
  const unsent: Op[] = [], { d } = await open(unsent);
  unsent.push({ op: "insert-bar", measure: 12, alone: ["P2"] });
  const origins = [...Array.from({ length: 13 }, (_, m) => m), null, ...Array.from({ length: 16 }, (_, m) => m + 13)];
  d.edited(pageOf(6, LONG, { 1: origins }), { parts: ["P2"] });
  expect([...d.shown.keys()].sort()).toEqual([1, 2, 3, 4, 5, 6, 8, 9]);   // (page 7 is that part's, after the bar)
  expect(d.now(9)!.origins).toHaveLength(20);                            // each page says its own part's bars still
  expect(d.now(1)!.origins).toHaveLength(40);
  expect([d.now(4)!.through, d.now(9)!.through]).toEqual([40, 20]);
});
it("an edit of the whole piece leaves only the pages before it", async () => {
  const unsent: Op[] = [], { d } = await open(unsent);
  unsent.push({ op: "front", field: "title", text: "Another" });
  d.edited(pageOf(6), { parts: null });
  expect([...d.shown.keys()].filter((p) => p > 6)).toEqual([]);
});
it("saved, the pages of the parts nobody touched are on the device under the new version", async () => {
  const unsent: Op[] = [], { d, kept } = await open(unsent);
  await new Promise((done) => setTimeout(done, 5));
  const ids = [1, 9].map((p) => kept.idOf(pageKey("v1", "page", p)));
  unsent.push({ op: "insert-bar", measure: 2, alone: ["P2"] });
  d.edited(pageOf(5), { parts: ["P2"] });
  unsent.length = 0;
  await d.saved("v2");
  expect(ids.every(Boolean)).toBe(true);
  expect([1, 9].map((p) => kept.idOf(pageKey("v2", "page", p)))).toEqual(ids);      // (and so are their pictures)
  const page = await kept.get(pageKey("v2", "page", 9));
  expect(page!.origins).toHaveLength(20);
});
