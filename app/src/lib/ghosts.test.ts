import { describe, expect, it } from "vitest";
import { ghostsOf } from "./drawn";
import type { Bar, Ev } from "./editor";
import { parse, rowsOf, type Geo, type Rect, type StaffBox } from "./select";

type Note = [onset: string, length: string, more?: Partial<Ev>];
function bar(measure: number, notes: Note[]): Bar {
  return {
    id: `m-0-${measure}`, part: "P1", p: 0, measure, was: measure, edited: false, number: String(measure + 1), time: [4, 4],
    keys: {}, clefs: { "1": ["G", 2, 0] }, tops: { "1": 38 }, lines: { "1": 5 }, staves: 1, expected: "4", length: "4", adds_up: true,
    voices: [], texts: [], signs: [], barlines: { right: "normal", repeat_start: false, repeat_end: 0, ending: "" }, multi_rest: 0, pickup: false,
    events: notes.map(([onset, length, m], i) => ({ id: `n-0-${measure}-${i}`, i, onset, length, staff: 1, layer: 1, voice: "1", grace: false,
      chord: false, whole_bar: false, rest: false, type: "quarter", ...m }) as Ev),
  };
}
/** One bar 100 wide, its staff lines 10 apart from 0, notes 20 apart from 20. */
function geo(bars: Bar[]): Geo {
  const staves: StaffBox[] = bars.map((b) => ({ row: 0, measure: b.measure, upTo: b.measure + 1, left: 0, right: 100, inner: 5, ys: [0, 10, 20, 30, 40] }));
  const heads = new Map<string, Rect>();
  for (const b of bars) for (const e of b.events) heads.set(e.id, { x: 15 + 20 * (parse(e.onset)[0] / parse(e.onset)[1]), y: 15, w: 10, h: 10 });
  return { space: 10, staves, heads };
}
const FOUR: Note[] = [["0", "1"], ["1", "1", { rest: true }], ["2", "1"], ["3", "1"]];

describe("a note shown before its page is drawn", () => {
  const bars = [bar(0, FOUR)], rows = rowsOf(bars), at = geo(bars);
  it("stands where the note written at a time will stand, on its line, and dims what it writes over", () => {
    const { ghosts, over } = ghostsOf(at, bars, rows, [{ op: "write", part: "P1", measure: 0, staff: 1, layer: 1, onset: "1", type: "half", step: "E", octave: 5 }]);
    // E5 stands over the middle line: its stem goes down, as a note's would
    expect(ghosts).toEqual([{ x: 40, y: 5, filled: false, rest: false, head: "normal", space: 10, stem: -1 }]);
    expect(over).toEqual(["n-0-0-1"]);
  });
  it("is a rest on the middle line for a rest, and a cross for a cross notehead", () => {
    const rest = ghostsOf(at, bars, rows, [{ op: "write", part: "P1", measure: 0, staff: 1, onset: "0", type: "quarter", rest: true }]);
    expect(rest.ghosts[0]).toMatchObject({ x: 20, y: 20, rest: true });
    const cross = ghostsOf(at, bars, rows, [{ op: "write", part: "P1", measure: 0, staff: 1, onset: "2", type: "eighth", step: "G", octave: 5, head: "x" }]);
    expect(cross.ghosts[0]).toMatchObject({ x: 60, y: -5, head: "x", filled: true });
  });
  it("goes beside the note it is put in after, and over it in a chord", () => {
    const after = ghostsOf(at, bars, rows, [{ op: "insert", part: "P1", measure: 0, after: 0, step: "D", octave: 5 }]);
    expect(after.ghosts[0]).toMatchObject({ x: 42, y: 10 });
    const chord = ghostsOf(at, bars, rows, [{ op: "insert", part: "P1", measure: 0, after: 2, chord: true, step: "A", octave: 5 }]);
    expect(chord.ghosts[0]).toMatchObject({ x: 60, y: -10 });
  });
  it("is not drawn for a bar that is not on the page", () => {
    expect(ghostsOf(at, bars, rows, [{ op: "write", part: "P1", measure: 7, staff: 1, onset: "0", step: "C", octave: 5 }]).ghosts).toEqual([]);
  });
});
