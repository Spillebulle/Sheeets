import { describe, expect, it } from "vitest";
import type { Bar, Ev } from "./editor";
import {
  add, after, barsRange, boxesOf, cmp, frac, joined, parse, rangeFields, rowsOf, settledRange, spanChosen, spanOf, spotSpan, staffAt, str, sub, valueOf,
  wholeBars, within, writeAt, xOf, type Geo, type Rect, type StaffBox,
} from "./select";

type Note = [onset: string, length: string, more?: Partial<Ev>];
function bar(p: number, measure: number, notes: Note[], more: Partial<Bar> = {}): Bar {
  return {
    id: `m-${p}-${measure}`, part: `P${p + 1}`, p, measure, was: measure, edited: false, number: String(measure + 1), time: [4, 4],
    keys: {}, clefs: { "1": ["G", 2, 0] }, tops: { "1": 38, "2": 26 }, lines: { "1": 5 }, staves: 1, expected: "4", length: "4", adds_up: true,
    voices: [], texts: [], signs: [], barlines: { right: "normal", repeat_start: false, repeat_end: 0, ending: "" }, multi_rest: 0, pickup: false,
    events: notes.map(([onset, length, m], i) => ({ id: `n-${p}-${measure}-${i}`, i, onset, length, staff: 1, layer: 1, voice: "1", grace: false,
      chord: false, whole_bar: false, rest: false, ...m }) as Ev), ...more,
  };
}
const FOUR: Note[] = [["0", "1"], ["1", "1"], ["2", "1"], ["3", "1"]];

/** Two bars of one staff, 100 wide, their notes 20 apart from 20 on. */
function drawn(bars: Bar[]): Geo {
  const staves: StaffBox[] = bars.map((b) => ({ row: b.p, measure: b.measure, upTo: b.measure + 1, left: b.measure * 100, right: b.measure * 100 + 100,
    ys: [0, 10, 20, 30, 40].map((y) => y + b.p * 100) }));
  const heads = new Map<string, Rect>();
  for (const b of bars) for (const e of b.events) {
    if (!e.whole_bar) heads.set(e.id, { x: b.measure * 100 + 15 + 20 * Number(parse(e.onset)[0] / parse(e.onset)[1]), y: 15, w: 10, h: 10 });
  }
  return { space: 10, staves, heads };
}

describe("fractions", () => {
  it("keep a triplet exact", () => {
    const third = parse("1/3");
    expect(str(add(add(third, third), third))).toBe("1");
    expect(str(sub(parse("1"), third))).toBe("2/3");
    expect(cmp(frac(2, 6), third)).toBe(0);
    expect(str(valueOf("quarter", 1))).toBe("3/2");
    expect(str(valueOf("16th", 2))).toBe("7/16");
  });
});

describe("a selection", () => {
  const bars = [bar(0, 0, FOUR), bar(0, 1, FOUR), bar(0, 2, [["0", "4", { whole_bar: true, rest: true }]])];
  const rows = rowsOf(bars);

  it("of single notes covers from the first to the end of the last", () => {
    const span = spanOf(bars, rows, ["n-0-0-2", "n-0-1-1"])!;
    expect(rangeFields(span, rows)).toEqual({ part: "P1", staff: 1, to_part: "P1", to_staff: 1, measure: 0, onset: "2", to_measure: 1, to_onset: "2" });
    expect(within(bars, rows, span)).toEqual(["n-0-0-2", "n-0-0-3", "n-0-1-0", "n-0-1-1"]);
  });

  it("that reaches the end of its bars is whole bars", () => {
    expect(wholeBars(spanOf(bars, rows, ["n-0-0-0", "n-0-1-3"])!)).toBe(true);
    expect(wholeBars(spanOf(bars, rows, ["n-0-0-1", "n-0-1-3"])!)).toBe(false);
    expect(wholeBars(spanOf(bars, rows, ["n-0-2-0"])!)).toBe(true);
    expect(rangeFields(barsRange(0, 0, 2, 1), rows)).toEqual({ part: "P1", staff: 1, to_part: "P1", to_staff: 1, measure: 1, onset: "0", to_measure: 2 });
  });

  it("is the same whichever end it was begun at", () => {
    const a = spanOf(bars, rows, ["n-0-0-1"])!, b = spanOf(bars, rows, ["n-0-1-2"])!;
    expect(joined(a, b)).toEqual(joined(b, a));
    expect(joined(barsRange(0, 0, 1, 1), a)).toMatchObject({ measure: 0, last: 1, end: null });
  });

  it("goes over the staves of a piano and the parts under one another", () => {
    const piano = bar(0, 0, [["0", "4"], ["0", "4", { staff: 2 }]], { staves: 2 }), drum = bar(1, 0, FOUR);
    const all = rowsOf([drum, piano]);
    expect(all).toEqual([{ p: 0, part: "P1", staff: 1 }, { p: 0, part: "P1", staff: 2 }, { p: 1, part: "P2", staff: 1 }]);
    expect(within([piano, drum], all, barsRange(1, 2, 0, 0))).toEqual(["n-0-0-1", "n-1-0-0", "n-1-0-1", "n-1-0-2", "n-1-0-3"]);
  });
});

describe("a tap", () => {
  const bars = [bar(0, 0, FOUR), bar(0, 1, [["0", "4", { whole_bar: true, rest: true }]]), bar(0, 2, [["0", "2"], ["2", "2"]])];
  const geo = drawn(bars), rows = rowsOf(bars);

  it("is on the staff it is nearest to, and at a line or space of it", () => {
    expect(staffAt(geo, bars, rows, 50, 20)).toMatchObject({ staff: 1, position: 34 });
    expect(staffAt(geo, bars, rows, 50, 45)!.position).toBe(29);
    expect(staffAt(geo, bars, rows, 50, 200)).toBeNull();
  });

  it("writes at the note it is nearest to", () => {
    expect(str(writeAt(geo, bars, bars[0], geo.staves[0], 1, 1, 43, [1, 1]))).toBe("1");
    expect(str(writeAt(geo, bars, bars[0], geo.staves[0], 1, 1, 31, [1, 2]))).toBe("1/2");
  });

  it("writes into an empty bar by steps of the chosen length", () => {
    const at = (x: number, step: readonly [number, number]) => str(writeAt(geo, bars, bars[1], geo.staves[1], 1, 1, x, step));
    expect([at(104, [1, 1]), at(140, [1, 1]), at(196, [1, 1])]).toEqual(["0", "1", "3"]);
    expect(at(196, [2, 1])).toBe("2");
  });

  it("writes inside a longer note", () => {
    expect(str(writeAt(geo, bars, bars[2], geo.staves[2], 1, 1, xOf(geo, bars, geo.staves[2], [1, 1]), [1, 1]))).toBe("1");
  });

  it("begins a drag at the note under it, or at an empty bar", () => {
    expect(spotSpan(geo, bars, rows, geo.staves[0], 62)).toMatchObject({ measure: 0, at: [2, 1], end: [3, 1] });
    expect(spotSpan(geo, bars, rows, geo.staves[1], 150)).toEqual(barsRange(0, 0, 1, 1));
  });
});

describe("bars chosen in Check", () => {
  it("bars selected together are all outlined, a multi-bar rest among them too, and one bar alone is outlined alone", () => {
    // spans as Check draws them: bars 0, 1, a rest of 2 to 5, 6
    const spans: [number, number][] = [[0, 0], [1, 1], [2, 5], [6, 6]];
    const outlined = (from: number | null, to?: number | null) => spans.filter(([a, b]) => spanChosen(a, b, from, to)).map(([a]) => a);
    expect(outlined(1, 3)).toEqual([1, 2]);
    expect(outlined(0, 6)).toEqual([0, 1, 2, 6]);
    expect(outlined(4)).toEqual([2]);
    expect(outlined(1, null)).toEqual([1]);
    expect(outlined(null, 3)).toEqual([]);
  });
});

describe("what is shown of a selection", () => {
  it("is one box along a line of music", () => {
    const bars = [bar(0, 0, FOUR), bar(0, 1, FOUR)];
    const boxes = boxesOf(drawn(bars), bars, settledRange(barsRange(0, 0, 0, 1), bars, rowsOf(bars)));
    expect(boxes).toEqual([{ x: 0, y: -16, w: 200, h: 72 }]);
  });

  it("is one box over staves under one another", () => {
    const bars = [bar(0, 0, FOUR), bar(1, 0, FOUR)];
    expect(boxesOf(drawn(bars), bars, barsRange(0, 1, 0, 0))).toHaveLength(1);
  });
});

describe("the place after a note", () => {
  it("is in the next bar where this one is full, and at the end of the last", () => {
    expect(after(bar(0, 0, FOUR), [3, 1], [1, 2], 2)).toEqual({ measure: 0, at: [7, 2] });
    expect(after(bar(0, 0, FOUR), [3, 1], [1, 1], 2)).toEqual({ measure: 1, at: [0, 1] });
    expect(after(bar(0, 0, FOUR), [3, 1], [2, 1], 2)).toEqual({ measure: 1, at: [1, 1] });
    expect(after(bar(0, 1, FOUR), [3, 1], [1, 1], 2)).toEqual({ measure: 1, at: [4, 1] });
  });
});
