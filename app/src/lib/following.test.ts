import { describe, expect, it } from "vitest";
import { Following, instrumentFor } from "./following";
import { KIT } from "./catalogue";
import type { Sound } from "./player";

// Part 0: glockenspiel in bars 0 and 1, rests in bar 2 ("To Xylo."), xylophone
// in bar 3; bars 0 and 1 are played twice.  Part 1: snare and bass drum in bar
// 0, the snare alone in bar 1, a snare roll in bar 3.
const sound: Sound = {
  seconds: 12, parts: [{ name: "Mallets", sound: "glockenspiel" }, { name: "Drums", sound: "snare" }], tempos: [],
  bars: [[0, 0, 2, 4], [1, 2, 4, 4], [0, 4, 6, 4], [1, 6, 8, 4], [2, 8, 10, 4], [3, 10, 12, 4]],
  notes: [[0, 1, 72, 80, 0, "glockenspiel"], [2.5, 1, 74, 80, 0, "glockenspiel"], [4, 1, 72, 80, 0, "glockenspiel"], [10, 1, 72, 80, 0, "xylophone"], [11, 1, 74, 80, 0, "xylophone"]],
  strokes: [[0, "snare", 80, 1, 0], [1, "bass", 80, 1, 0], [2, "snare", 80, 1, 0]],
  rolls: [[10, 2, "snare", null, [[0, 80]], 1, 0, 0]],
};

describe("the sound a part has at a bar, as playback plays it", () => {
  const mallets = new Following(sound, 0), drums = new Following(sound, 1);
  it("is what the part plays in that bar", () => {
    expect([0, 1, 3].map((m) => mallets.at(m))).toEqual(["glockenspiel", "glockenspiel", "xylophone"]);
  });
  it("in a bar of rests after a change is the sound it changes to", () => {
    expect(mallets.at(2)).toBe("xylophone");
  });
  it("past the last bar it plays in is the last one", () => {
    const short = new Following({ ...sound, notes: sound.notes.slice(0, 3) }, 0);
    expect([2, 3].map((m) => short.at(m))).toEqual(["glockenspiel", "glockenspiel"]);
  });
  it("is the drum kit where a bar strikes several drums, the one drum where it strikes one", () => {
    expect([0, 1, 3].map((m) => drums.at(m))).toEqual([KIT, "snare", "snare"]);
  });
  it("lists the sounds of the bars in view, the one they begin with first", () => {
    expect(mallets.along(1, 4)).toEqual(["glockenspiel", "xylophone"]);
    expect(mallets.along(3, 99)).toEqual(["xylophone"]);
  });
  it("is nothing for a part that plays nothing", () => {
    expect(new Following(sound, 5).at(0)).toBe(null);
  });
});

describe("the instrument a sound of playback is played live with", () => {
  const keys = ["glockenspiel", "xylophone", "xylophonesoft", "snare", KIT];
  it("is itself where it is one", () => expect(instrumentFor(keys, "xylophonesoft")).toBe("xylophonesoft"));
  it("is the longest one its name begins with", () => expect(instrumentFor(keys, "xylophonemedium")).toBe("xylophone"));
  it("is none where nothing is like it", () => expect(instrumentFor(keys, "tuba")).toBe(null));
});
