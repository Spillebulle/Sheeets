import { describe, expect, it } from "vitest";
import { isPitched, parseSfz, tokens, wavLoop } from "./sfz";
import { crossfade, zone } from "./zones";

const set = (...paths: string[]) => new Map(paths.map((p) => [p, new Blob(["x"])]));

describe("SFZ", () => {
  it("lets a region take what it leaves unsaid from its group, master and global", async () => {
    const got = await parseSfz(`<global> volume=-6 ampeg_release=0.5
<master> tune=10
<group> lovel=1 hivel=64 pan=-50
<region> sample=a.wav key=60
<region> sample=b.wav lokey=61 hikey=72 pitch_keycenter=66 volume=-3`, "lib/piano.sfz", set("lib/a.wav", "lib/b.wav"));
    expect(got.warnings).toEqual([]);
    const [a, b] = got.instruments[0].zones;
    expect(a).toMatchObject({ sample: "lib/a.wav", lokey: 60, hikey: 60, key: 60, lovel: 1, hivel: 64, volume: -6, tune: 10, pan: -0.5 });
    expect(a.env.release).toBe(0.5);
    expect(b).toMatchObject({ lokey: 61, hikey: 72, key: 66, volume: -3 });
    expect(got.instruments[0].name).toBe("piano");
    expect(got.instruments[0].pitched).toBe(true);
  });

  it("starts a group afresh at each group header", async () => {
    const got = await parseSfz("<group> lovel=100\n<region> sample=a.wav\n<group> hivel=99\n<region> sample=a.wav", "x.sfz", set("a.wav"));
    expect(got.instruments[0].zones.map((z) => [z.lovel, z.hivel])).toEqual([[100, 127], [0, 99]]);
  });

  it("reads note names, with octave_offset and note_offset", async () => {
    const got = await parseSfz("<control> octave_offset=1 note_offset=2\n<region> sample=a.wav lokey=c3 hikey=c#3 pitch_keycenter=db3", "x.sfz", set("a.wav"));
    expect(got.instruments[0].zones[0]).toMatchObject({ lokey: 62, hikey: 63, key: 63 });
  });

  it("finds a sample by a Windows path in another case, under default_path", async () => {
    const got = await parseSfz("<control> default_path=..\\Samples\\\n<region> sample=Marimba C4.WAV", "Lib/Programs/m.sfz", set("Lib/Samples/marimba c4.wav"));
    expect(got.instruments[0].zones[0].sample).toBe("Lib/Samples/marimba c4.wav");
  });

  it("keeps a sample's name whole when it holds spaces, with opcodes after it", () => {
    expect(tokens("<region>sample=My Piano C4.wav lokey=60")).toEqual([{ header: "region" }, { opcode: "sample", value: "My Piano C4.wav" }, { opcode: "lokey", value: "60" }]);
  });

  it("puts in what #define and #include say, and drops comments", async () => {
    const files = new Map([["k/a.wav", new Blob(["x"])], ["k/inc/regions.sfz", new Blob(["<region> sample=a.wav key=$KEY // a comment"])]]);
    const got = await parseSfz('#define $KEY 48\n/* block\ncomment */\n#include "inc/regions.sfz"', "k/kit.sfz", files);
    expect(got.instruments[0].zones[0]).toMatchObject({ sample: "k/a.wav", lokey: 48, key: 48 });
  });

  it("reads loops, round robin, random choice, release triggers, chokes and the envelope", async () => {
    const got = await parseSfz(`<group> seq_length=3 group=1 off_by=2 loopmode=loop_sustain loopstart=100 loopend=900
<region> sample=a.wav seq_position=2 lorand=0.5 hirand=1 trigger=release ampeg_attack=0.01 ampeg_hold=0.02 ampeg_decay=0.3 ampeg_sustain=40 transpose=12 tune=-5 amplitude=50 offset=10 end=999`,
    "x.sfz", set("a.wav"));
    const z = got.instruments[0].zones[0];
    expect(z).toMatchObject({ seq: [3, 2], rand: [0.5, 1], release: true, group: 1, offBy: 2, loop: "sustain", loopStart: 100, loopEnd: 900, key: 48, tune: -5, offset: 10, end: 1000 });
    expect(z.volume).toBeCloseTo(-6.02, 1);
    expect(z.env).toMatchObject({ attack: 0.01, hold: 0.02, decay: 0.3, sustain: 0.4 });
  });

  it("blends velocity layers that fade into each other, as VCSL's marimba does", async () => {
    const got = await parseSfz(`<region> sample=a.wav xfout_lovel=0 xfout_hivel=83
<region> sample=a.wav xfin_lovel=0 xfin_hivel=83 xfout_lovel=84 xfout_hivel=127
<region> sample=a.wav xfin_lovel=84 xfin_hivel=127`, "x.sfz", set("a.wav"));
    const [soft, med, loud] = got.instruments[0].zones;
    expect([soft.lovel, soft.hivel, med.lovel, med.hivel, loud.lovel, loud.hivel]).toEqual([0, 83, 0, 127, 84, 127]);
    expect(got.warnings).toEqual([]);
    expect(crossfade(soft, 1)).toBeCloseTo(1, 1);
    expect(crossfade(soft, 42) ** 2 + crossfade(med, 42) ** 2).toBeCloseTo(1);
    expect(crossfade(med, 127)).toBe(0);
    expect(crossfade(loud, 127)).toBe(1);
  });

  it("plays one way of a keyswitched instrument, the default, and says so", async () => {
    const got = await parseSfz(`<global> sw_lokey=24 sw_hikey=26 sw_default=25
<group> sw_last=24
<region> sample=a.wav lokey=48 hikey=72
<group> sw_last=25 amp_veltrack=50 trigger=release rt_decay=6
<region> sample=b.wav lokey=48 hikey=72`, "x.sfz", set("a.wav", "b.wav"));
    expect(got.instruments[0].zones.map((z) => [z.sample, z.velTrack, z.releaseDecay])).toEqual([["b.wav", 0.5, 6]]);
    expect(got.warnings).toEqual(["It has 2 ways of playing chosen by keys (keyswitches); only one is played here, the one on 25."]);
  });

  it("names each opcode it does not use once, with how many regions use it", async () => {
    const got = await parseSfz("<region> sample=a.wav amp_velcurve_1=0.2 fil_type=lpf_2p\n<region> sample=a.wav amp_velcurve_127=1 label_cc7=Volume", "x.sfz", set("a.wav"));
    expect(got.warnings).toEqual(["2 regions use amp_velcurve_N, which is not used here.", "1 region uses fil_type, which is not used here."]);
  });

  it("says which samples are missing and which regions are made tones", async () => {
    const got = await parseSfz("<region> sample=*sine\n<region> sample=gone.wav\n<region> sample=a.wav end=-1", "x.sfz", set("a.wav"));
    expect(got.instruments).toEqual([]);
    expect(got.warnings.join(" ")).toMatch(/1 region is a tone.*1 sample is not in the set: gone.wav.*1 region has nothing/);
  });

  it("takes a drum kit for a kit and a chromatically sampled instrument for pitched", () => {
    const kit = [36, 38, 42, 46, 49].map((k) => zone({ sample: "d", lokey: k, hikey: k, key: k }));
    const chromatic = Array.from({ length: 24 }, (_, k) => zone({ sample: "m", lokey: 48 + k, hikey: 48 + k, key: 48 + k }));
    expect(isPitched(kit)).toBe(false);
    expect(isPitched(chromatic)).toBe(true);
    expect(isPitched(chromatic, "Big drum kit")).toBe(false);
    expect(isPitched([zone({ sample: "s", key: null })])).toBe(false);
  });

  it("reads the loop a WAV file carries in its smpl chunk", () => {
    const b = new ArrayBuffer(12 + 8 + 36 + 24), v = new DataView(b);
    v.setUint32(0, 0x52494646); v.setUint32(8, 0x57415645);
    v.setUint32(12, 0x736d706c); v.setUint32(16, 60, true); v.setUint32(20 + 28, 1, true);
    v.setUint32(20 + 36 + 8, 1000, true); v.setUint32(20 + 36 + 12, 5000, true);
    expect(wavLoop(b)).toEqual([1000, 5000]);
    expect(wavLoop(new ArrayBuffer(4))).toBeNull();
  });
});
