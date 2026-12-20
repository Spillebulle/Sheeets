import { describe, expect, it } from "vitest";
import { existsSync } from "node:fs";
import { levelAt, struck } from "./player";
import { beside, choose, layers, named, stretches, wantedBy, type Clip, type Recordings } from "./samples";
import made from "./sounds.json";

const all = made as unknown as Recordings;
const clips: Clip[] = [
  [0, 1, 32, 0, 60, 1], [2, 1, 32, 0, 60.1, 1], [4, 1, 32, 0, 64, 1], [6, 1, 95, 0, 60, 1], [8, 1, 95, 0, 64, 1],
  [10, 4, 32, 1, 60, 1], [15, 4, 95, 1, 60, 1],
];

describe("which recording a note is", () => {
  it("is the nearest layer, and of that the nearest pitch, with all that are the same", () => {
    expect(choose(clips, false, 40, 61).map((c) => c[0])).toEqual([0, 2]);
    expect(choose(clips, false, 100, 63).map((c) => c[0])).toEqual([8]);
    expect(choose(clips, true, 100, 63).map((c) => c[0])).toEqual([15]);
    expect(choose(clips.filter((c) => !c[3]), true, 100, null)).toEqual([]);
  });
  it("is every other time the one beside it where there is only one, if that is no more than two half tones off", () => {
    expect(beside(clips, clips[3], 62)![0]).toBe(8);
    // three off: a bar a fourth away was heard as another instrument every other stroke
    expect(beside(clips, clips[3], 61)).toBe(null);
    expect(beside(clips, clips[3], 70)).toBe(null);
  });
  it("is a share of two where a roll is between them", () => {
    expect(layers(clips, 32)).toEqual({ low: 32, high: 32, share: 0 });
    expect(layers(clips, 63.5)).toEqual({ low: 32, high: 95, share: 0.5 });
    expect(layers(clips, 127)).toEqual({ low: 95, high: 95, share: 0 });
  });
});

describe("a recording that goes on for longer than it is", () => {
  it("is played in stretches that fade into each other and cover it all", () => {
    const of = stretches(4, 11);
    expect(of[0]).toEqual([0, 0, 4]);
    for (let k = 1; k < of.length; k++) expect(of[k][0]).toBeCloseTo(of[k - 1][0] + of[k - 1][2] - 0.22, 6);
    const last = of[of.length - 1];
    expect(last[0] + last[2]).toBeGreaterThanOrEqual(11 - 1e-6);
    for (const [, from, lasts] of of) expect(from + lasts).toBeLessThanOrEqual(4 + 1e-6);
  });
  it("is cut where it is long enough", () => expect(stretches(4, 1.5)).toEqual([[0, 0, 1.5]]));
});

describe("a roll", () => {
  it("is as loud as the line says in between", () => {
    const line: [number, number][] = [[0, 40], [1, 80], [2, 60]];
    expect([0, 0.5, 1, 1.5, 9].map((t) => levelAt(line, t))).toEqual([40, 60, 80, 70, 60]);
  });
  it("is thirteen strokes a second where it was never recorded, the second hand between the first", () => {
    const one = struck(2, [[0, 60], [2, 100]], 0), other = struck(2, [[0, 60], [2, 100]], 0.5);
    expect(one.length).toBe(26);
    expect(other[0][0]).toBeCloseTo(1 / 26, 6);
    expect(one[25][1]).toBeGreaterThan(one[1][1] + 25);
  });
});

describe("the recordings there are", () => {
  it("are each in a file, and lie in it one after another", () => {
    for (const [name, is] of Object.entries(all.sounds)) {
      expect(existsSync(`public/sounds/${name}.ogg`), name).toBe(true);
      is.clips.reduce((end, c) => { expect(c[0], name).toBeGreaterThanOrEqual(end); return c[0] + c[1]; }, 0);
    }
    for (const [name, [of]] of Object.entries(all.like)) expect(all.sounds[of], name).toBeTruthy();
  });
  it("are asked for once each", () => {
    expect(named(all, "floor")).toEqual({ key: "tomlow", off: -5 });
    const asked = wantedBy(all, { notes: [[0, 1, 60, 70, 0, "marimba"], [0, 1, 60, 70, 0, "voice"]], strokes: [[0, "floor", 60, 0, 0], [0, "tom", 60, 0, 0]],
      rolls: [[0, 1, "snare", null, [[0, 50]], 0, 0, 0]] });
    expect(asked.sort()).toEqual(["marimba", "snare", "tomlow"]);
  });
});
