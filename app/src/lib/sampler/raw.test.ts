import { describe, expect, it } from "vitest";
import { KONTAKT, layOut, looksPitched, readName, zonesOf } from "./raw";

describe("plain recordings laid out by their names", () => {
  it("reads a note name, a loudness word and a round robin take", () => {
    expect(readName("Lib/Marimba_C4_ff_rr2.wav")).toEqual({ note: 60, level: 107, take: 2 });
    expect(readName("vib c#3 mp.aif")).toMatchObject({ note: 49, level: 104 });
    expect(readName("Glock-Db5-v3.flac")).toMatchObject({ note: 73, level: 3 });
    expect(readName("Xylo_Fs4_soft.wav")).toMatchObject({ note: 66 });
  });

  it("takes a bare number as a MIDI note only where no note name is in the name", () => {
    expect(readName("vibes 060 v2.wav").note).toBe(60);
    expect(readName("Cymbal C5 72.wav").note).toBe(72);
    expect(readName("Kick 02.wav").note).toBeNull();
  });

  it("numbers layers from the softest, whatever words or numbers name them", () => {
    const rows = layOut(["m_C4_ff.wav", "m_C4_pp.wav", "m_C4_mf.wav", "m_C5_pp.wav"]);
    expect(rows.map((r) => [r.note, r.layer])).toEqual([[60, 3], [60, 1], [60, 2], [72, 1]]);
  });

  it("lays recordings with no key in their names on pads from C2 up", () => {
    const rows = layOut(["Kick.wav", "Snare hit.wav", "Clap.wav"]);
    expect(rows.map((r) => r.note)).toEqual([36, 37, 38]);
    expect(looksPitched(rows)).toBe(false);
  });

  it("lets each recorded key reach halfway to the next, shares the velocities among the layers and makes takes a round robin", () => {
    const zones = zonesOf([
      { path: "a", note: 60, layer: 1, take: 1 }, { path: "b", note: 64, layer: 1, take: 1 }, { path: "c", note: 60, layer: 2, take: 1 },
      { path: "d", note: 60, layer: 2, take: 2 },
    ], true);
    const a = zones.find((z) => z.sample === "a")!, b = zones.find((z) => z.sample === "b")!, d = zones.find((z) => z.sample === "d")!;
    expect([a.lokey, a.hikey, a.lovel, a.hivel, a.key]).toEqual([0, 62, 1, 64, 60]);
    expect([b.lokey, b.hikey]).toEqual([63, 127]);
    expect([d.lovel, d.hivel, d.seq]).toEqual([65, 127, [2, 2]]);
  });

  it("plays a pad's recording on its own key, at the pitch it was recorded", () => {
    const [z] = zonesOf([{ path: "kick", note: 36, layer: 1, take: 1 }], false);
    expect([z.lokey, z.hikey, z.key]).toEqual([36, 36, null]);
  });

  it("knows Kontakt's own files when it sees them", () => {
    expect(["a.nki", "b.nkx", "c.ncw", "Library.nicnt"].every((p) => KONTAKT.test(p))).toBe(true);
    expect(KONTAKT.test("a.wav")).toBe(false);
  });
});
