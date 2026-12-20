// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { decibels, parseDspreset } from "./dspreset";

const set = (...paths: string[]) => new Map(paths.map((p) => [p, new Blob(["x"])]));

describe("Decent Sampler presets", () => {
  it("inherits from groups to group to sample, multiplying volumes and adding tunings", () => {
    const got = parseDspreset(`<DecentSampler><groups attack="0.01" release="0.8" volume="0.5" globalTuning="0.5" pan="20">
  <group volume="-6dB" groupTuning="-0.25" seqMode="round_robin" seqLength="2" tags="hat" release="1.2">
    <sample path="Samples/C4.wav" rootNote="60" loNote="58" hiNote="62" loVel="0" hiVel="90" seqPosition="2" tuning="0.1" volume="1" silencedByTags="pedal"/>
  </group>
  <group tags="pedal"><sample path="samples/d4.wav" rootNote="62" loopEnabled="true" loopStart="10" loopEnd="99" trigger="release"/></group>
</groups></DecentSampler>`, "Lib/inst.dspreset", set("Lib/Samples/C4.wav", "Lib/Samples/D4.wav"));
    const [a, b] = got.instruments[0].zones;
    expect(a).toMatchObject({ sample: "Lib/Samples/C4.wav", lokey: 58, hikey: 62, key: 60, hivel: 90, seq: [2, 2], pan: 0.2, group: 1, offBy: 2 });
    expect(a.tune).toBeCloseTo(35);
    expect(a.volume).toBeCloseTo(-12.02, 1);
    expect(a.env).toMatchObject({ attack: 0.01, release: 1.2 });
    expect(b).toMatchObject({ sample: "Lib/Samples/D4.wav", loop: "continuous", loopStart: 10, loopEnd: 99, release: true, group: 2, offBy: 0 });
    expect(b.env.release).toBe(0.8);
  });

  it("reads a volume in decibels or linear", () => {
    expect(decibels("-3dB")).toBe(-3);
    expect(decibels("0.5")).toBeCloseTo(-6.02, 1);
    expect(decibels(undefined)).toBe(0);
  });

  it("counts a round robin's length where the preset leaves it to be counted", () => {
    const got = parseDspreset(`<DecentSampler><groups seqMode="round_robin"><group>
<sample path="a.wav" rootNote="60" seqPosition="1"/><sample path="a.wav" rootNote="60" seqPosition="2"/><sample path="a.wav" rootNote="60" seqPosition="3"/>
</group></groups></DecentSampler>`, "x.dspreset", set("a.wav"));
    expect(got.instruments[0].zones.map((z) => z.seq)).toEqual([[3, 1], [3, 2], [3, 3]]);
  });

  it("leaves out a group switched off and says which samples are missing", () => {
    const got = parseDspreset(`<DecentSampler><groups><group enabled="false"><sample path="a.wav" rootNote="60"/></group>
<group><sample path="gone.wav" rootNote="60"/></group></groups></DecentSampler>`, "x.dspreset", set("a.wav"));
    expect(got.instruments).toEqual([]);
    expect(got.warnings).toEqual(["1 sample is not in the set: gone.wav."]);
  });

  it("refuses what is not a preset", () => {
    expect(() => parseDspreset("<html/>", "x.dspreset", new Map())).toThrow(/not a Decent Sampler preset/);
  });
});
