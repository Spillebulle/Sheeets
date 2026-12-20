import { describe, expect, it } from "vitest";
import type { Bar } from "./editor";
import { ENTRY, keyWrites, lengthAt, loadEntry, writtenShift } from "./entry";
import { drumAt } from "./kit";
import { KIT_PLACES } from "./entry";

const bar = (clef: [string, number, number], fifths = 0, lines = 5): Bar => ({ clefs: { "1": clef }, keys: { "1": fifths }, tops: { "1": 38 }, lines: { "1": lines } } as unknown as Bar);

describe("what a key writes", () => {
  it("a glockenspiel's key is written two octaves under what it sounds, unless keys are set to be what is written", () => {
    const w = keyWrites(bar(["G", 2, 0]), 1, 84, "Glockenspiel", ENTRY);
    expect(w).toMatchObject({ step: "C", octave: 4, alter: 0 });          // C6 sounds, C4 is written
    expect(keyWrites(bar(["G", 2, 0]), 1, 84, "Glockenspiel", { ...ENTRY, keys: "written" })).toMatchObject({ octave: 6 });
    expect(writtenShift("Xylophone", ["G", 2, 0])).toBe(12);
    expect(writtenShift("Glock.", ["G", 2, 1])).toBe(0);           // the clef says the octave
    expect(writtenShift("Marimba", ["G", 2, 0])).toBe(0);
  });
  it("a black key in a flat key is a flat", () => {
    expect(keyWrites(bar(["G", 2, 0], -2), 1, 70, "Marimba", ENTRY)).toMatchObject({ step: "B", octave: 4, alter: -1, label: "B♭4" });
  });
  it("a General MIDI drum stands at its place in the kit with its head, and says so", () => {
    expect(keyWrites(bar(["percussion", 0, 0]), 1, 38, "Drum kit", ENTRY)).toMatchObject({ step: "C", octave: 5, head: "normal", label: "Snare drum" });
    expect(keyWrites(bar(["percussion", 0, 0]), 1, 42, "Drum kit", ENTRY)).toMatchObject({ step: "G", octave: 5, head: "x", label: "Hi-hat" });
    expect(keyWrites(bar(["percussion", 0, 0]), 1, 36, "Drum kit", ENTRY)).toMatchObject({ step: "F", octave: 4, label: "Bass drum" });
    expect(keyWrites(bar(["percussion", 0, 0]), 1, 56, "Drum kit", ENTRY)).toHaveProperty("refused");
  });
  it("every drum's place is read back as that drum (the reverse of the player's)", () => {
    const names: Record<string, string> = { kick: "Bass drum", kitsnare: "Snare drum", kitrim: "Snare drum", kitcross: "Cross-stick", kitfloor: "Floor tom", kittom: "Low tom",
      kitmidtom: "Mid tom", kithightom: "High tom", pedal: "Hi-hat pedal", hat: "Hi-hat", openhat: "Open hi-hat", ride: "Ride cymbal", ridebell: "Ride bell",
      crash: "Crash cymbal", china: "Crash cymbal", splash: "Crash cymbal" };
    for (const [sound, [steps, head]] of Object.entries(KIT_PLACES)) expect(drumAt(steps, head)).toBe(names[sound]);
  });
  it("by height, a key is the place it has on a treble staff", () => {
    expect(keyWrites(bar(["percussion", 0, 0]), 1, 65, "Drum kit", { ...ENTRY, drums: "height" })).toMatchObject({ step: "F", octave: 4, label: "Bass drum" });
  });
  it("any key on a one-line staff is the line", () => {
    expect(keyWrites(bar(["percussion", 0, 0], 0, 1), 1, 50, "Triangle", ENTRY)).toMatchObject({ position: 38, label: "Triangle" });
  });
  it("a knob turns through the lengths, and settings are read back sound", () => {
    expect([0, 30, 64, 127].map(lengthAt)).toEqual(["whole", "half", "eighth", "32nd"]);
    expect(loadEntry({ getItem: () => '{"keys":"nonsense"}' })).toEqual(ENTRY);
  });
});
