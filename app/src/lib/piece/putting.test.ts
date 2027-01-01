// A page that changes under the pen: what is drawn on it is never dropped (qa, 2027-01-01).
import { describe, expect, it } from "vitest";
import type { Preview } from "../editor";
import type { Ink, Marking, PageIndex, Span, Text } from "../marks";
import { Markings, type Keeper, type Kept } from "../markstore";
import type { Entry } from "./entries.svelte";
import { Places } from "./places.svelte";
import { nowhere, press, put, settle, type Sheet } from "./putting";

// Five bars across the page, one staff; `v2` has a bar put in behind the first.
const preview = (svg: string, more: Partial<Preview>): Preview => ({ pages: 1, page: 1, svg: `<svg viewBox="0 0 2100 2970">${svg}</svg>`, bars: [], measures: 5, numbers: [], through: 5, starts: [0], ...more } as unknown as Preview);
const OLD = preview("old", { origins: [0, 1, 2, 3, 4], of: "v1", is: "v1" }), NEW = preview("new", { origins: [0, 1, 2, 3, 4], of: "v2", is: "v2" });
const row = { boxes: [0, 1, 2, 3, 4].map((m) => [1, m, 1, m / 5, (m + 1) / 5, 0.1, 0.14]) as PageIndex["boxes"], unit: 0.04 };
const V1 = { v1: [0, 2, 3, 4] };

/** A page in the document: the drawing on it, and whether it can be measured. */
function screen(on: Preview | null, measured = true) {
  const s = { on, measured, asked: 0, onScreen: () => s.on, staffBoxes: (of?: string) => { s.asked++; return s.on && s.measured && (of === undefined || of === s.on.svg) ? row : null; } };
  return s;
}
function keeper(): Keeper { const kept: Record<string, Kept> = {}; return { load: (p) => structuredClone(kept[p] ?? { pending: [], refused: [] }), save: (p, k) => { kept[p] = structuredClone(k); } }; }
function play(shown: Preview | null, keep = keeper(), version = "v2") {
  const marks = new Markings("p", keep), places = new Places();
  const drawing = { state: version, pages: 1, shown: new Map(shown ? [[1, shown]] : []), now: (n: number) => drawing.shown.get(n) ?? null };
  const e = { key: "0:p", n: 0, surface: "score", drawing, rev: 1, hidden: [], versionId: version, marks } as unknown as Entry;
  marks.onChange = () => { (e as { rev: number }).rev++; };
  return { e, drawing, marks, places, keep };
}
const told = (marks: Markings, of: string, maps: Record<string, number[]>) => marks.sync(async () => ({ cursor: 1, added: [], removed: [], maps, of }));
const ink = (e: ReturnType<typeof press>, x = 0.5, y = 0.12) => ({ x, y, x2: x, y2: y, unit: e.unit,
  m: { id: "ink", kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.1, points: [-1, 0, 0.5, 1, 0, 0.5], anchor: nowhere(e, x, y) } as Ink });
const bar = (m: Marking | undefined) => (m?.anchor.surface === "score" ? [m.anchor.version, m.anchor.measure] : m?.anchor.surface ?? null);
const nobody = () => {};

describe("what is drawn while the page's new drawing comes", () => {
  it("is anchored by the page it was drawn on, where the new one is known and not on the screen yet", async () => {
    const { e, marks, places } = play(NEW), sheet = screen(OLD);
    await told(marks, "v2", V1);
    const at = press(places, e, 1, sheet, nobody);                     // pen down: the page on the screen is the one before
    sheet.on = NEW; sheet.measured = false;                            // the new one is put on
    put(places, at, sheet, ink(at));
    expect(marks.loose).toEqual([]);
    expect(bar(marks.live.get("ink"))).toEqual(["v1", 2]);
    expect(marks.pending.map((op) => op.op)).toEqual(["add", "action"]);
    const there = () => places.layoutOf(e).pages.get(1)?.map((p) => Math.round(p.x * 100) / 100);
    places.keep(NEW, row);
    expect(there()).toEqual([0.7]);                                    // v1's bar 2 is v2's bar 3
  });
  it("stays in sight where the server has still to say which bar of the new version that is", async () => {
    const { e, marks, places } = play(NEW), sheet = screen(OLD);
    await told(marks, "v2", {});                                       // (no marking was on v1 when it was asked)
    places.keep(NEW, row);
    const at = press(places, e, 1, sheet, nobody);
    put(places, at, sheet, ink(at));
    expect(bar(marks.live.get("ink"))).toEqual(["v1", 2]);
    expect(places.layoutOf(e).pages.get(1)).toMatchObject([{ m: { id: "ink" }, x: 0.5, y: 0.12 }]);
    expect(places.layoutOf(e).unplaced).toEqual([]);
    await told(marks, "v2", V1);
    expect(places.layoutOf(e).pages.get(1)).toMatchObject([{ m: { id: "ink" }, x: expect.closeTo(0.7, 4) }]);
  });
  it("is anchored by the new one where that is on the screen and was measured only for this", async () => {
    const { e, marks, places } = play(NEW), sheet = screen(NEW), kept: Preview[] = [];
    await told(marks, "v2", V1);
    const at = press(places, e, 1, sheet, (on) => kept.push(on));
    expect(kept).toEqual([NEW]);                                       // (and its staves are kept, which places what is on it)
    put(places, at, sheet, ink(at));
    expect(bar(marks.live.get("ink"))).toEqual(["v2", 2]);
  });
  it("lies where it was drawn while no bar is known there, and is put in its bar when one is", async () => {
    const { e, drawing, marks, places } = play(null), sheet = screen(null);
    await told(marks, "v2", V1);
    const at = press(places, e, 1, sheet, nobody);
    put(places, at, sheet, ink(at));
    expect(marks.live.size).toBe(0);
    expect(marks.loose).toMatchObject([{ m: { id: "ink" }, page: 1, x: 0.5, y: 0.12 }]);
    expect(settle(places, e)).toBe(false);
    drawing.shown = new Map([[1, NEW]]); (drawing as { state: string }).state = "v2/a";
    expect(settle(places, e)).toBe(false);                             // drawn, and not measured
    places.keep(NEW, row);
    expect(settle(places, e)).toBe(true);
    expect(marks.loose).toEqual([]);
    const m = marks.live.get("ink") as Ink;
    expect(bar(m)).toEqual(["v2", 2]);
    // as large as it was seen, though the staff turned out another size than thought
    expect([m.width * row.unit, m.points[3] * row.unit]).toEqual([expect.closeTo(0.1 * at.unit, 6), expect.closeTo(at.unit, 6)]);
    expect(places.layoutOf(e).pages.get(1)![0]).toMatchObject({ x: expect.closeTo(0.5, 4), y: expect.closeTo(0.12, 4) });
  });
  it("is there after the app was killed at that moment", () => {
    const first = play(null), at = press(first.places, first.e, 1, screen(null), nobody);
    put(first.places, at, screen(null), ink(at));
    const again = play(NEW, first.keep);
    expect(again.marks.loose.map((one) => one.m.id)).toEqual(["ink"]);
    again.places.keep(NEW, row);
    expect(settle(again.places, again.e)).toBe(true);
    expect(bar(again.marks.live.get("ink"))).toEqual(["v2", 2]);
    expect(play(NEW, first.keep).marks).toMatchObject({ loose: [], pending: [{ op: "add" }, { op: "action" }] });
  });
  it("a word typed, a sign with two ends and a marking moved go the same way", () => {
    const { e, marks, places, drawing } = play(null), none: Sheet = screen(null), at = press(places, e, 1, none, nobody), base = { layer: "mine", colour: "red", size: 1, anchor: nowhere(at, 0.3, 0.1) };
    put(places, at, none, { x: 0.3, y: 0.1, x2: 0.3, y2: 0.1, unit: at.unit, m: { ...base, id: "word", kind: "text", text: "slower" } as Text });
    put(places, at, none, { x: 0.1, y: 0.2, x2: 0.5, y2: 0.2, unit: at.unit, m: { ...base, id: "swell", kind: "span", stamp: "hairpin", to: nowhere(at, 0.5, 0.2), d: [0, 0] } as unknown as Span });
    const [word] = marks.loose;
    put(places, at, none, { ...word, m: { ...word.m, id: "word2" }, x: 0.7 }, [word.m], "move");
    expect(marks.loose.map((one) => [one.m.id, one.x])).toEqual([["swell", 0.1], ["word2", 0.7]]);
    drawing.shown = new Map([[1, NEW]]);
    places.keep(NEW, row);
    settle(places, e);
    expect([...marks.live.keys()].sort()).toEqual(["swell", "word2"]);
    expect(bar(marks.live.get("word2"))).toEqual(["v2", 3]);
    const swell = marks.live.get("swell") as Span;
    expect([bar(swell), swell.to.surface, swell.d]).toEqual([["v2", 0], "score", [10, 0]]);
  });
  it("a marking moved there stays one marking: the old one goes when the new one has its bar", () => {
    const { e, marks, places, drawing } = play(null), at = press(places, e, 1, screen(null), nobody), was = { ...ink(at).m, id: "was" };
    marks.act({ added: [was], removed: [] }, { kind: "ink", label: "", surface: "score", page: 1 } as never);
    put(places, at, screen(null), ink(at), [was], "move");
    expect(marks.live.has("was")).toBe(true);
    expect(marks.loose[0].removed).toEqual(["was"]);
    drawing.shown = new Map([[1, NEW]]);
    places.keep(NEW, row);
    settle(places, e);
    expect([...marks.live.keys()]).toEqual(["ink"]);
  });
  it("costs a press nothing where the page is measured", () => {
    const { e, places } = play(NEW), sheet = screen(NEW);
    places.keep(NEW, row);
    press(places, e, 1, sheet, () => { throw new Error("measured again"); });
    expect(sheet.asked).toBe(0);
  });
  it("on the original goes by the page", () => {
    const { e, marks, places } = play(null);
    (e as { surface: string }).surface = "scan";
    const at = press(places, e, 3, null, nobody);
    put(places, at, null, ink(at));
    expect(marks.live.get("ink")!.anchor).toEqual({ surface: "scan", page: 3, x: 0.5, y: 0.12 });
  });
});
