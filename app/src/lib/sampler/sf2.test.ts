import { describe, expect, it } from "vitest";
import { parseSf2 } from "./sf2";

// A soundfont made byte by byte: two samples, one instrument of two zones
// (with a global zone), a piano preset and a drum preset.
const ascii = (s: string, n = s.length) => { const b = new Uint8Array(n); for (let k = 0; k < Math.min(n, s.length); k++) b[k] = s.charCodeAt(k); return b; };
function chunk(id: string, body: Uint8Array): Uint8Array {
  const out = new Uint8Array(8 + body.length + (body.length & 1));
  out.set(ascii(id), 0); new DataView(out.buffer).setUint32(4, body.length, true); out.set(body, 8);
  return out;
}
const join = (...a: Uint8Array[]) => { const out = new Uint8Array(a.reduce((s, x) => s + x.length, 0)); let p = 0; for (const x of a) { out.set(x, p); p += x.length; } return out; };
const list = (kind: string, ...chunks: Uint8Array[]) => chunk("LIST", join(ascii(kind), ...chunks));
function records(size: number, rows: ((v: DataView, b: Uint8Array) => void)[]) {
  const out = new Uint8Array(size * rows.length);
  rows.forEach((f, k) => f(new DataView(out.buffer, size * k, size), out.subarray(size * k)));
  return out;
}
const gens = (pairs: [number, number][]) => records(4, pairs.map(([op, amount]) => (v) => { v.setUint16(0, op, true); v.setInt16(2, amount, true); }));
const range = (lo: number, hi: number) => lo | (hi << 8);

function soundfont(compressed = false): Uint8Array {
  const smpl = new Uint8Array(2 * 300);
  new DataView(smpl.buffer).setInt16(2 * 10, 1234, true);
  const shdr = records(46, [
    (v, b) => { b.set(ascii("low", 20)); v.setUint32(20, 0, true); v.setUint32(24, 100, true); v.setUint32(28, 20, true); v.setUint32(32, 80, true); v.setUint32(36, 22050, true); v.setUint8(40, 48); v.setInt8(41, -7); v.setUint16(44, compressed ? 0x11 : 1, true); },
    (v, b) => { b.set(ascii("high", 20)); v.setUint32(20, 150, true); v.setUint32(24, 250, true); v.setUint32(28, 160, true); v.setUint32(32, 240, true); v.setUint32(36, 44100, true); v.setUint8(40, 72); v.setUint16(44, 1, true); },
    (_, b) => b.set(ascii("EOS", 20)),
  ]);
  // instrument zones: global (release, attenuation), then two sample zones
  const igen = gens([[38, 0], [48, 100], [43, range(0, 59)], [54, 1], [53, 0], [43, range(60, 127)], [58, 70], [17, -500], [57, 3], [53, 1]]);
  const ibag = records(4, [0, 2, 5, 10].map((g) => (v) => v.setUint16(0, g, true)));
  const inst = records(22, [(v, b) => { b.set(ascii("Piano", 20)); v.setUint16(20, 0, true); }, (v, b) => { b.set(ascii("EOI", 20)); v.setUint16(20, 3, true); }]);
  // presets: piano (velocity limited, +1 half tone), drums on bank 128 (same instrument)
  const pgen = gens([[44, range(10, 100)], [51, 1], [41, 0], [41, 0]]);
  const pbag = records(4, [0, 3, 4].map((g) => (v) => v.setUint16(0, g, true)));
  const phdr = records(38, [
    (v, b) => { b.set(ascii("Grand", 20)); v.setUint16(20, 0, true); v.setUint16(22, 0, true); v.setUint16(24, 0, true); },
    (v, b) => { b.set(ascii("Kit", 20)); v.setUint16(20, 0, true); v.setUint16(22, 128, true); v.setUint16(24, 1, true); },
    (v, b) => { b.set(ascii("EOP", 20)); v.setUint16(24, 2, true); },
  ]);
  const body = join(ascii("sfbk"),
    list("INFO", chunk("INAM", ascii("Test font\0")), chunk("ICOP", ascii("CC0\0"))),
    list("sdta", chunk("smpl", smpl)),
    list("pdta", chunk("phdr", phdr), chunk("pbag", pbag), chunk("pmod", new Uint8Array(10)), chunk("pgen", pgen),
      chunk("inst", inst), chunk("ibag", ibag), chunk("imod", new Uint8Array(10)), chunk("igen", igen), chunk("shdr", shdr)));
  return chunk("RIFF", body);
}

describe("SoundFont", () => {
  it("makes each preset an instrument of its zones, the preset's values added", () => {
    const got = parseSf2(soundfont());
    expect(got.format).toBe("sf2");
    expect(got.says).toBe("Test font\nCopyright: CC0");
    expect(got.warnings).toEqual([]);
    expect(got.instruments.map((i) => [i.name, i.pitched, i.program])).toEqual([["Grand", true, [0, 0]], ["Kit", false, [128, 0]]]);
    const [low, high] = got.instruments[0].zones;
    expect(low).toMatchObject({ sample: "#0", lokey: 0, hikey: 59, lovel: 10, hivel: 100, key: 48, tune: 93, loop: "continuous", loopStart: 20, loopEnd: 79, end: 100, rate: 22050 });
    expect(low.volume).toBeCloseTo(-4);
    expect(low.env.release).toBeCloseTo(1);
    expect(high).toMatchObject({ sample: "#1", lokey: 60, hikey: 127, key: 70, pan: -1, group: 3, offBy: 3, loopStart: 10, loopEnd: 89, end: 100, loop: "none" });
    expect(got.instruments[1].zones[0].lovel).toBe(0);
  });

  it("leaves the samples where they lie in the file, as 16-bit sound", () => {
    const got = parseSf2(soundfont());
    expect(got.embedded!.map((e) => [e.name, e.rate, e.pcm!.length])).toEqual([["low", 22050, 100], ["high", 44100, 100]]);
    expect(got.embedded![0].pcm![10]).toBe(1234);
  });

  it("gives a compressed sample's bytes to be decoded, and its loop from its own start", () => {
    const got = parseSf2(soundfont(true));
    expect(got.format).toBe("sf3");
    expect(got.embedded![0].encoded!.length).toBe(100);
    expect(got.embedded![0].pcm).toBeUndefined();
    expect(got.instruments[0].zones[0]).toMatchObject({ loopStart: 20, loopEnd: 79, end: null });
  });

  it("refuses a file that is not a soundfont", () => {
    expect(() => parseSf2(new Uint8Array(20), "x.sf2")).toThrow(/not a SoundFont/);
  });
});
