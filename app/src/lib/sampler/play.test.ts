import { describe, expect, it } from "vitest";
import { anyTake, envelopeOf, importedKey, importedOf, picked, rateOf } from "./play";
import { zone } from "./zones";

const counter = () => { const n = new Map<string, number>(); return (slot: string) => { const k = n.get(slot) ?? 0; n.set(slot, k + 1); return k; }; };

describe("playing a brought-in instrument", () => {
  it("names a brought-in instrument and reads the name back", () => {
    expect(importedOf(importedKey("abc", 3))).toEqual({ set: "abc", n: 3 });
    expect(importedOf("marimba")).toBeNull();
  });

  it("takes the takes of a round robin in turn", () => {
    const zones = [1, 2, 3].map((p) => zone({ sample: `t${p}`, seq: [3, p] }));
    const turn = counter();
    expect([0, 1, 2, 3].map(() => picked(zones, 60, 100, turn, 0.5).map((z) => z.sample))).toEqual([["t1"], ["t2"], ["t3"], ["t1"]]);
  });

  it("plays a library's round robin as the built-in sounds are: any take each time, at random", () => {
    const zones = [1, 2, 3].map((k) => zone({ sample: `t${k}`, seq: [3, k] }));
    let seed = 7;
    const turn = anyTake(() => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648));
    const heard = Array.from({ length: 300 }, () => picked(zones, 60, 100, turn, 0.5).map((z) => z.sample).join());
    // every take, about as often as each other, one at a time, and the same twice running too
    for (const t of ["t1", "t2", "t3"]) expect(heard.filter((h) => h === t).length).toBeGreaterThan(70);
    expect(heard.every((h) => ["t1", "t2", "t3"].includes(h))).toBe(true);
    expect(heard.some((h, k) => k > 0 && h === heard[k - 1])).toBe(true);
    expect(anyTake(() => 0.999999)("x", 3)).toBe(2);
    expect(anyTake(() => 0)("x", 1)).toBe(0);
  });
  it("takes a random take by where the dice fall", () => {
    const zones = [zone({ sample: "a", rand: [0, 0.5] }), zone({ sample: "b", rand: [0.5, 1] })];
    expect(picked(zones, 60, 100, counter(), 0.2).map((z) => z.sample)).toEqual(["a"]);
    expect(picked(zones, 60, 100, counter(), 0.7).map((z) => z.sample)).toEqual(["b"]);
  });

  it("leaves a muted layer out, but not when it is all that answers", () => {
    const zones = [zone({ sample: "soft", hivel: 64 }), zone({ sample: "loud", lovel: 65 })];
    expect(picked(zones, 60, 30, counter(), 0, [64]).map((z) => z.sample)).toEqual(["soft"]);
    expect(picked([...zones, zone({ sample: "soft2", hivel: 64 })], 60, 30, counter(), 0, [64]).length).toBe(2);
  });

  it("leaves out a layer its crossfade has faded to nothing at this velocity", () => {
    const zones = [zone({ sample: "p", fadeOut: [40, 80] }), zone({ sample: "f", fadeIn: [40, 80] })];
    expect(picked(zones, 60, 20, counter(), 0).map((z) => z.sample)).toEqual(["p"]);
    expect(picked(zones, 60, 60, counter(), 0).map((z) => z.sample)).toEqual(["p", "f"]);
    expect(picked(zones, 60, 100, counter(), 0).map((z) => z.sample)).toEqual(["f"]);
  });

  it("sounds release recordings only when the key is let go", () => {
    const zones = [zone({ sample: "note" }), zone({ sample: "damper", release: true })];
    expect(picked(zones, 60, 100, counter(), 0).map((z) => z.sample)).toEqual(["note"]);
    expect(picked(zones, 60, 100, counter(), 0, [], true).map((z) => z.sample)).toEqual(["damper"]);
  });

  it("plays a zone's own envelope unless a variant says otherwise", () => {
    const z = zone({ sample: "a", env: { attack: 0.01, hold: 0, decay: 1, sustain: 0.5, release: 0.8 } });
    expect(envelopeOf(z, null)).toEqual(z.env);
    expect(envelopeOf(z, { attack: 0, decay: 0.3, sustain: 1, release: 2, muted: [] })).toEqual({ attack: 0.01, hold: 0, decay: 1, sustain: 0.5, release: 2 });
    expect(envelopeOf(z, { attack: 0.5, decay: 0.2, sustain: 0.1, release: null, muted: [] })).toMatchObject({ attack: 0.5, decay: 0.2, sustain: 0.1, release: 0.8 });
  });

  it("reads the rate a WAV, a FLAC and an Ogg Vorbis file were made at", () => {
    const wav = new Uint8Array(44), dv = new DataView(wav.buffer);
    wav.set([..."RIFF"].map((c) => c.charCodeAt(0)), 0); wav.set([..."WAVEfmt "].map((c) => c.charCodeAt(0)), 8);
    dv.setUint32(16, 16, true); dv.setUint32(24, 48000, true);
    expect(rateOf(wav)).toBe(48000);
    const flac = new Uint8Array(42);
    flac.set([..."fLaC"].map((c) => c.charCodeAt(0)), 0);
    // 44100 = 0x0AC44 in the top 20 bits of bytes 18-20
    flac[18] = 0x0a; flac[19] = 0xc4; flac[20] = 0x40;
    expect(rateOf(flac)).toBe(44100);
    const ogg = new Uint8Array(64);
    ogg.set([..."OggS"].map((c) => c.charCodeAt(0)), 0);
    ogg[28] = 1; ogg.set([..."vorbis"].map((c) => c.charCodeAt(0)), 29);
    new DataView(ogg.buffer).setUint32(40, 22050, true);
    expect(rateOf(ogg)).toBe(22050);
    expect(rateOf(new Uint8Array(16))).toBeNull();
  });
});
