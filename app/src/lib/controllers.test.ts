import { describe, expect, it } from "vitest";
import { bindings, detect, GENERAL, HID_ROLES, isDawPort, KNOB_ROLES, knobSteps, learn, loadLearnt, octaveOf, PROFILES, roleOf, ROLES, saveLearnt, stepOf } from "./controllers";
import { M32_CONTROLS } from "./hid/driver";
import { hidControls, hidLabel, learnHid } from "./hid/bindings";
import { tapped } from "./playing";
import { identityOf, parse } from "./midi";

const cc = (n: number, v: number, ch = 1) => parse([0xb0 + ch - 1, n, v], 0, "p");

describe("knowing a controller", () => {
  it("knows the M32 by the name Windows gives its port", () => {
    expect(detect("KOMPLETE KONTROL M32 MIDI").id).toBe("ni-kk-m32");
    expect(detect("Komplete Kontrol M32").id).toBe("ni-kk-m32");
  });
  it("knows the M32 by its identity reply alone, where the port has another name", () => {
    const id = identityOf([0xf0, 0x7e, 0x7f, 0x06, 0x02, 0x00, 0x21, 0x09, 0x60, 0x18, 0x20, 0x00, 5, 4, 0, 0, 0xf7]);
    expect(detect("USB MIDI Device", id).id).toBe("ni-kk-m32");
  });
  it("takes a maker's identity for its only profile, and a maker of several for none", () => {
    expect(detect("USB", { manufacturer: [0x47], family: 1, model: 2, version: [] }).id).toBe("akai-mpk-mini");
    expect(detect("USB", { manufacturer: [0x00, 0x20, 0x6b], family: 1, model: 2, version: [] })).toBe(GENERAL);
  });
  it("knows other makers' keyboards by name, and anything else as a MIDI keyboard", () => {
    expect(detect("Launchkey Mini MK3 MIDI").id).toBe("novation-launchkey");
    expect(detect("MPK mini 3").id).toBe("akai-mpk-mini");
    expect(detect("Minilab3 MIDI").id).toBe("arturia-minilab3");
    expect(detect("Some USB keyboard")).toBe(GENERAL);
  });
  it("tells a maker's second (DAW) port from the keys' port", () => {
    expect(isDawPort("Komplete Kontrol M DAW")).toBe(true);
    expect(isDawPort("KOMPLETE KONTROL")).toBe(true);
    expect(isDawPort("KOMPLETE KONTROL M32 MIDI")).toBe(false);
  });
  it("gives every profile a source and a note, and roles only from the vocabulary", () => {
    const roles = new Set<string>([...ROLES.map((r) => r.role), "pitchBend", "modulation"]);
    for (const p of [...PROFILES, GENERAL]) {
      expect(p.notes.length).toBeGreaterThan(10);
      expect(p.source.length).toBeGreaterThan(5);
      for (const c of p.controls) if (c.role) expect(roles.has(c.role), `${p.id} ${c.id}`).toBe(true);
    }
  });
});

describe("what a control does", () => {
  it("is the profile's, then what was learnt over it", () => {
    const m32 = PROFILES.find((p) => p.id === "ni-kk-m32")!;
    expect(roleOf(cc(64, 127), m32, {})).toBe("sustain");
    expect(roleOf(parse([0xe0, 0, 64], 0, "p"), m32, {})).toBe("pitchBend");
    // knobs 1 to 8 are controllers 14 to 21, read off the owner's keyboard (2026-12-20)
    expect([14, 15, 16, 17, 18, 19, 20, 21].map((n) => roleOf(cc(n, 3), m32, {}))).toEqual(["volume", "brightness", "reverb", "velocity", "bpm", "click", "length", null]);
    expect(roleOf(cc(1, 3), m32, {})).toBe("modulation");
    const learnt = learn({}, cc(20, 3), "volume", m32);
    expect(roleOf(cc(20, 90), m32, learnt)).toBe("volume");
    expect(roleOf(cc(20, 90, 2), m32, learnt)).toBe("volume");
    expect(roleOf(cc(14, 90), m32, learnt)).toBeNull();          // learnt away from knob 1
  });
  it("gives a role to one control only, and lets a learnt nothing hide the profile's", () => {
    let learnt = learn({}, cc(14, 3), "volume");
    learnt = learn(learnt, cc(15, 3), "volume");
    expect(learnt).toEqual({ "cc 15": "volume" });
    expect(roleOf(cc(64, 127), GENERAL, { "cc 64": null })).toBeNull();
  });
  it("lists each role's control, what was learnt first", () => {
    const b = bindings(GENERAL, learn({}, cc(20, 1), "volume"));
    expect(b.get("volume")).toEqual({ input: "cc 20", label: "Controller 20", learnt: true });
    expect(b.get("brightness")?.input).toBe("cc 74");
  });
  it("keeps what was learnt per controller", () => {
    const kept = new Map<string, string>(), store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
    saveLearnt("M32", { "cc 14": "reverb" }, store);
    expect(loadLearnt("M32", store)).toEqual({ "cc 14": "reverb" });
    expect(loadLearnt("Other", store)).toEqual({});
  });
  it("reads a turn of each kind of encoder", () => {
    expect([stepOf(1, "signed7", null), stepOf(65, "signed7", null), stepOf(127, "twos7", null), stepOf(66, "binOffset", null)]).toEqual([1, -1, -1, 2]);
    expect([stepOf(10, "abs7", null), stepOf(12, "abs7", 10), stepOf(9, "abs7", 10)]).toEqual([0, 2, -1]);
  });
  it("puts no octave and no instrument on a knob out of the box: the M32 has buttons for both", () => {
    expect(KNOB_ROLES).not.toContain("octave");
    expect(KNOB_ROLES).not.toContain("instrument");
  });
  it("steps a list once every six values a knob moves, and starts afresh on a turn back", () => {
    let kept = 0, steps = 0;
    for (let k = 0; k < 13; k++) { const r = knobSteps(kept, 1); kept = r.kept; steps += r.steps; }
    expect(steps).toBe(2);
    expect(kept).toBe(1);
    expect(knobSteps(5, -1)).toEqual({ steps: 0, kept: -1 });
    expect(knobSteps(0, -6)).toEqual({ steps: -1, kept: 0 });
  });
  it("turns a knob's level into an octave from -3 to +3", () => {
    expect([0, 64, 127].map(octaveOf)).toEqual([-3, 0, 3]);
  });
});

describe("a keyboard's own buttons (the HID tier)", () => {
  const base = M32_CONTROLS;
  it("offers every role the M32's buttons have for learning", () => {
    const offered = new Set(HID_ROLES.map((r) => r.role));
    for (const c of M32_CONTROLS) if (c.role) expect(offered.has(c.role), c.id).toBe(true);
  });
  it("leaves the spare buttons unbound and the transport bound out of the box", () => {
    const now = hidControls(base, {});
    expect(now.find((c) => c.in === "hid scale")?.role).toBeNull();
    expect(now.find((c) => c.in === "hid play")?.role).toBe("play");
  });
  it("moves a role to a learnt spare button and takes it from the button that had it", () => {
    const learnt = learnHid({}, "hid scale", "metronome", base);
    const now = hidControls(base, learnt);
    expect(now.find((c) => c.in === "hid scale")?.role).toBe("metronome");
    expect(now.find((c) => c.in === "hid metro")?.role).toBeNull();
    expect(now.filter((c) => c.role === "metronome")).toHaveLength(1);
  });
  it("lets a learnt button be learnt again to something else, freeing the first role", () => {
    const once = learnHid({}, "hid arp", "undo", base), twice = learnHid(once, "hid arp", "redo", base);
    const now = hidControls(base, twice);
    expect(now.find((c) => c.in === "hid arp")?.role).toBe("redo");
    expect(now.find((c) => c.in === "hid undo")?.role).toBe(null);
  });
  it("forgets a button: nothing does its role then", () => {
    const now = hidControls(base, { "hid loop": null });
    expect(now.find((c) => c.in === "hid loop")?.role).toBeNull();
  });
  it("names an input in words, a shifted one too", () => {
    expect([hidLabel("hid play"), hidLabel("hid shift+undo"), hidLabel("hid shift+scale")]).toEqual(["Play", "Redo (Shift + Undo)", "Shift + Scale"]);
  });
});

describe("a tempo tapped", () => {
  it("is the median gap of the last taps, and nothing from one tap or after a pause", () => {
    expect(tapped([0, 500, 1000, 1500])).toBe(120);
    expect(tapped([0, 600, 1100, 1700])).toBe(100);
    expect(tapped([1000])).toBeNull();
    expect(tapped([0, 5000])).toBeNull();
    expect(tapped([0, 400, 5000, 5500, 6000])).toBe(120);
  });
});
