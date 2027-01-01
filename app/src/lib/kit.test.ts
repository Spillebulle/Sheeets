import { describe, expect, it } from "vitest";
import type { Bar } from "./editor";
import { beatName, drumAt, headAt, nextDrum, overBottom, placeName, staffKind } from "./kit";

const bar = (clef: string, lines = 5, more: Partial<Bar> = {}): Bar => ({
  id: "m-0-0", part: "P1", p: 0, measure: 0, was: 0, edited: false, number: "1", time: [4, 4], keys: { "1": 0 },
  clefs: { "1": [clef, 2, 0] }, tops: { "1": 38 - 2 * (5 - lines) }, lines: { "1": lines }, staves: 1, expected: "4", length: "4", adds_up: true,
  voices: [], events: [], texts: [], signs: [], barlines: { right: "normal", repeat_start: false, repeat_end: 0, ending: "" }, multi_rest: 0, pickup: false, ...more,
});

describe("a place on a drum staff", () => {
  const drums = bar("percussion");
  it("is the drum the player hears there, as playback has it", () => {
    expect(staffKind(drums, 1)).toBe("drums");
    expect(overBottom(drums, 1, 35)).toBe(5);               // C5, the third space
    expect([drumAt(1, "normal"), drumAt(5, "normal"), drumAt(5, "x"), drumAt(9, "x"), drumAt(8, "x"), drumAt(10, "x")])
      .toEqual(["Bass drum", "Snare drum", "Cross-stick", "Hi-hat", "Ride cymbal", "Crash cymbal"]);
  });
  it("is the rim with a ring round the head", () => {
    expect([drumAt(5, "circled"), drumAt(7, "circled")]).toEqual(["Rim", "Rim"]);
  });
  it("gets a cross where a cymbal is, unless a head was chosen, and only on drums", () => {
    expect(headAt(drums, 1, 39, "normal")).toBe("x");       // G5, the hi-hat
    expect(headAt(drums, 1, 35, "normal")).toBe("normal");
    expect(headAt(drums, 1, 39, "triangle")).toBe("triangle");
    expect(headAt(bar("G"), 1, 39, "normal")).toBe("normal");
  });
  it("goes up and down from drum to drum, and stops at the ends", () => {
    expect(nextDrum(5, 1)).toBe(6);
    expect(nextDrum(1, -1)).toBe(-1);
    expect(nextDrum(2, 1)).toBe(3);
    expect(nextDrum(10, 1)).toBeNull();
  });
});

describe("what is said of a place", () => {
  it("names a note as the key makes it", () => {
    expect(placeName(bar("G", 5, { keys: { "1": 2 } }), 1, 38, "normal", "Xylophone")).toBe("F♯5");
    expect(placeName(bar("G", 5, { keys: { "1": -1 } }), 1, 34, "normal", "Xylophone")).toBe("B♭4");
  });
  it("names a one-line staff by its instrument, and above and below it", () => {
    const line = bar("percussion", 1);
    expect(staffKind(line, 1)).toBe("line");
    expect(placeName(line, 1, 30, "normal", "Snare drum")).toBe("Snare drum");
    expect(placeName(line, 1, 32, "normal", "Snare drum")).toBe("Snare drum, above");
  });
  it("says where in the bar as it is counted", () => {
    const four = bar("G"), six = bar("G", 5, { time: [6, 8] });
    expect([beatName(four, [0, 1]), beatName(four, [3, 2]), beatName(four, [9, 4]), beatName(four, [1, 3])])
      .toEqual(["Beat 1", "Beat 2 and", "Beat 3 e", "Beat 1 trip"]);
    expect(beatName(six, [3, 2])).toBe("Beat 4");
  });
});
