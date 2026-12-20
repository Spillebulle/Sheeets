import { describe, expect, it } from "vitest";
import { byBeat, follow, gridOf, positionOf, quantise, quantiseWithDoubts, recordOp, type GridBar, type Options, type Played } from "./take";

const BAR = { seconds: 2, quarters: 4, beat: 1 };                 // 4/4 at 120
const four = (many = 4): GridBar[] => gridOf([BAR], 1, many);
const O: Options = { grid: 0.25, triplets: false, voices: 1, drums: false };
const at = (q: number, len = 1, key = 60): Played => ({ key, on: q * 0.5, off: (q + len) * 0.5 - 0.02, velocity: 80 });

describe("a take on the grid", () => {
  it("a second of the take is a place in quarters, bar after bar", () => {
    const g = gridOf([{ seconds: 2, quarters: 4, beat: 1 }, { seconds: 1.5, quarters: 3, beat: 1 }], 1, 3);
    expect(positionOf(g, 1)).toBeCloseTo(2);
    expect(positionOf(g, 2.75)).toBeCloseTo(5.5);
    expect(positionOf(g, 5.25)).toBeCloseTo(10.5);
    expect(gridOf([BAR], 2, 1)[0].seconds).toBe(1);              // played twice as fast
  });

  it("notes played a little early and late land on their places, held to the next as played legato", () => {
    const q = quantise([{ ...at(0), on: 0.03 }, { ...at(1), on: 0.47 }, { ...at(2, 2), on: 1.02 }], four(1), O);
    expect(q.notes.map((n) => [n.at, n.length])).toEqual([[0, 1], [1, 1], [2, 2]]);
    expect(q.bars).toBe(1);
    expect(q.length).toBe(4);
  });

  it("keys struck together are a chord, and a short note leaves a rest", () => {
    const q = quantise([at(0, 0.5, 60), { ...at(0, 0.5, 64), on: 0.012 }, at(2, 1, 67)], four(1), O);
    expect(q.notes).toEqual([{ at: 0, length: 0.5, layer: 1, keys: [60, 64] }, { at: 2, length: 1, layer: 1, keys: [67] }]);
  });

  it("triplets are written only when they are switched on", () => {
    const thirds = [0, 1 / 3, 2 / 3, 1].map((x) => at(x, x === 1 ? 1 : 1 / 3));
    expect(quantise(thirds, four(1), { ...O, triplets: true }).tuplets).toEqual([[0, 1]]);
    const off = quantiseWithDoubts(thirds, four(1), O);
    expect(off.tuplets).toEqual([]);
    expect(off.unsure[0]?.why).toMatch(/played as a triplet/);
  });

  it("a beat between straight and triplet is a close call, with the other way to write it", () => {
    // eighths swung half way between straight (0.5) and a triplet (0.667)
    const swung = [0, 0.58, 1, 1.58].map((x) => at(x, 0.4));
    const q = quantiseWithDoubts(swung, four(1), { ...O, triplets: true });
    expect(q.unsure.length).toBe(1);
    expect(q.unsure[0].notes.length).toBe(q.notes.length);
    expect(q.unsure[0].said).not.toBe("");
  });

  it("drums last to the next hit or the end of their beat, the feet in the second voice", () => {
    const q = quantise([at(0, 0.1, 36), at(0, 0.1, 42), at(0.5, 0.1, 42), at(2, 0.1, 38)], four(1),
      { ...O, drums: true, voices: 2, lower: (k) => k === 36 });
    expect(q.notes).toEqual([
      { at: 0, length: 0.5, layer: 1, keys: [42] }, { at: 0, length: 0.5, layer: 2, keys: [36] },
      { at: 0.5, length: 0.5, layer: 1, keys: [42] }, { at: 2, length: 1, layer: 1, keys: [38] }]);
  });

  it("a note held under moving notes goes in the second voice", () => {
    const q = quantise([at(0, 4, 48), at(0, 1, 72), at(1, 1, 74), at(2, 1, 76), at(3, 1, 77)], four(1), { ...O, voices: 2 });
    expect(q.notes.filter((n) => n.layer === 2)).toEqual([{ at: 0, length: 4, layer: 2, keys: [48] }]);
    expect(q.notes.filter((n) => n.layer === 1).map((n) => n.keys[0])).toEqual([72, 74, 76, 77]);
  });

  it("becomes one record operation, with the close calls as bars to offer", () => {
    const swung = [0, 0.58, 1, 1.58].map((x) => at(x, 0.4));
    const g = four(2), q = quantiseWithDoubts(swung, g, { ...O, triplets: true });
    const op = recordOp(q, { part: "P1", measure: 3, staff: 1 }, (k) => ["C", 4, k === 61 ? 1 : 0, null], g, q.unsure);
    expect(op).toMatchObject({ op: "record", part: "P1", measure: 3, onset: "0", length: "4", layers: [1] });
    expect((op.unsure as { bar: number; other: { length: string } }[])[0]).toMatchObject({ bar: 0, other: { length: "4" } });
  });
});

describe("following the player's tempo", () => {
  it("a bar whose middle beats were played late is found beat by beat", () => {
    // sixteenths at 0.6 s a beat, slowing in each bar and catching up by its end: 50 ms late mid-bar
    const late = (q: number) => q * 0.6 + 0.05 * Math.abs(Math.sin((Math.PI * q) / 4));
    const ons = Array.from({ length: 33 }, (_, k) => late(k / 4)).filter((t) => t < 0.6 * 8);
    const bars: GridBar[] = [{ start: 0, seconds: 2.4, quarters: 4, beat: 1 }, { start: 2.4, seconds: 2.4, quarters: 4, beat: 1 }];
    const found = byBeat(ons, bars, 0.25);
    expect(found[0].inner?.length).toBe(3);
    // evenly spaced, the middle of the bar is a third of a sixteenth out
    expect(Math.abs(positionOf(bars, late(2)) - 2)).toBeGreaterThan(0.08);
    for (const q of [1.75, 2, 2.5, 5.75, 6]) expect(Math.abs(positionOf(found, late(q)) - q)).toBeLessThan(0.04);
  });
  it("a grid with beats found reads a time inside a beat in proportion", () => {
    const g: GridBar[] = [{ start: 0, seconds: 2, quarters: 4, beat: 1, inner: [0.4, 1, 1.5] }];
    expect(positionOf(g, 0.2)).toBeCloseTo(0.5);
    expect(positionOf(g, 0.7)).toBeCloseTo(1.5);
    expect(positionOf(g, 1.75)).toBeCloseTo(3.5);
  });

  it("a steady player at another tempo than the piece's is followed within a beat or two", () => {
    // the piece says 120 (0.5 s a beat); quarters played at 100 (0.6 s)
    const played = Array.from({ length: 16 }, (_, k) => ({ key: 60, on: 1 + k * 0.6, off: 1 + k * 0.6 + 0.5, velocity: 80 }));
    const g = follow(played, 0.5, [{ quarters: 4, beat: 1 }], 4);
    const q = quantise(played, g, O);
    expect(q.notes.map((n) => n.at)).toEqual(Array.from({ length: 16 }, (_, k) => k));
  });
});
