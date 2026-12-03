import { describe, expect, it } from "vitest";
import sounds from "./sounds.json";
import { barAt, clicks, firstFrom, MADE, standIn, startOf, type Sound } from "./player";

// bars 0 and 1 played twice, then bar 3 (bar 2 is the first ending)
const sound: Sound = {
  seconds: 10, parts: [], strokes: [], rolls: [],
  notes: [[0, 1, 60, 70, 0, "piano"], [2, 1, 60, 70, 0, "piano"], [2, 1, 64, 70, 0, "piano"], [5, 1, 60, 70, 0, "piano"]],
  bars: [[0, 0, 2, 4], [1, 2, 4, 4], [0, 4, 6, 4], [1, 6, 8, 4], [3, 8, 10, 2]],
};

describe("where in a piece it plays", () => {
  it("starts a bar the first time it is played, and a bar that is left out at the next", () => {
    expect([0, 1, 2, 3, 9].map((m) => startOf(sound, m))).toEqual([0, 2, 8, 8, 0]);
  });
  it("knows the bar that sounds, also the second time", () => {
    expect([0, 1.9, 2, 4.5, 9, 99].map((t) => barAt(sound, t))).toEqual([0, 0, 1, 2, 4, 4]);
  });
  it("clicks every beat and marks a bar's first", () => {
    const all = clicks(sound);
    expect(all.length).toBe(18);
    expect(all.slice(0, 5)).toEqual([[0, true], [0.5, false], [1, false], [1.5, false], [2, true]]);
    expect(all[17]).toEqual([9, false]);
  });
  it("finds the first note that is not over", () => {
    expect([0, 0.1, 2, 3, 6].map((t) => firstFrom(sound.notes, t))).toEqual([0, 1, 1, 3, 4]);
  });
});

describe("a recording that is not to be had", () => {
  it("has something that is made here in its place, every one", () => {
    expect([...Object.keys(sounds.sounds), ...Object.keys(sounds.like)].filter((k) => !MADE.includes(standIn(k)))).toEqual([]);
    expect(["crotalesbow", "bassoon", "tamtamscrape", "cymbalbell", "slit5"].map(standIn)).toEqual(["bell", "wind", "gong", "cymbal", "wood"]);
  });
});
