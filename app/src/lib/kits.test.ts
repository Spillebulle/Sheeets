// Whole kits as instruments (`kits.json`): each plays its own recordings by
// General MIDI's drum notes, and the General MIDI kit's where it has none.
import { describe, expect, it } from "vitest";
import { catalogue, drumOf, GM_DRUMS, inKit, isKit, KIT, KIT_ENTRIES, kitNotes, KITS } from "./catalogue";
import recordings from "./sounds.json";
import type { Recordings } from "./samples";

const gm = GM_DRUMS as Record<string, string>;
const all = recordings as unknown as Recordings;

describe("drum kits", () => {
  it("are every one an instrument to choose, the General MIDI kit first", () => {
    expect(KIT_ENTRIES[0].key).toBe(KIT);
    expect(KIT_ENTRIES.map((k) => k.key)).toEqual([KIT, ...Object.keys(KITS)]);
    expect(KIT_ENTRIES.every((k) => isKit(k.key) && !k.pitched && k.family === "Drum kit")).toBe(true);
  });

  it("play only recordings that exist", () => {
    const missing = Object.entries(KITS).flatMap(([key, kit]) => [...Object.values(kit.notes), ...Object.values(kit.also)].filter((w) => !all.sounds[w]).map((w) => `${key}: ${w}`));
    expect(missing).toEqual([]);
  });

  it("play their own drum on a note they have, and the General MIDI kit's on one they do not", () => {
    expect(drumOf("kit:drs", 38, gm)).toBe("drssnare");
    expect(drumOf("kit:drsbrush", 38, gm)).toBe("drsbrush");
    expect(drumOf("kit:naked", 52, gm)).toBe("nakedchina");
    expect(drumOf("kit:drs", 52, gm)).toBe(gm["52"]);
    expect(drumOf("kit:unruly", 63, gm)).toBe("congahigh");
    expect(drumOf(KIT, 38, gm)).toBe("kitsnare");
    expect(drumOf("kit:drs", 20, gm)).toBeNull();
    expect(kitNotes(KIT, gm)).toBe(gm);
  });

  it("take a part's drums over by the note that plays each, for score playback", () => {
    expect(inKit("kit:drs", "kitsnare", gm)).toBe("drssnare");
    expect(inKit("kit:drs", "kitfloor", gm)).toBe("drstom3");
    expect(inKit("kit:naked", "halfhat", gm)).toBe("nakedhalfhat");
    expect(inKit("kit:drs", "triangle", gm)).toBe("triangle");
    expect(inKit("kit:drs", "marimba", gm)).toBe("marimba");
  });

  it("show each of their pieces under the kit it belongs to", () => {
    const pieces = catalogue(all).filter((i) => /^(drs|unruly|naked)/.test(i.key));
    expect(pieces.length).toBeGreaterThan(0);
    expect(pieces.filter((i) => !i.family.startsWith("Drum kit: "))).toEqual([]);
    expect(pieces.find((i) => i.key === "drsbrush")).toMatchObject({ name: "Snare drum (DRSKit brushes)", family: "Drum kit: DRSKit, brushes" });
    expect(pieces.find((i) => i.key === "nakedtom3")).toMatchObject({ name: "Tom 3 (Naked Drums)", family: "Drum kit: Naked Drums" });
  });
});
