import { describe, expect, it } from "vitest";
import sounds from "./sounds.json";
import { catalogue } from "./catalogue";
import type { Recordings } from "./samples";
import { homeOf, KEYBOARD, keysOf, READINGS, readingOf, soundOf } from "./written";

const all = sounds as unknown as Recordings;
const list = catalogue(all);
const pitched = list.filter((i) => i.pitched);
const of = (key: string) => keysOf(list.find((i) => i.key === key)!);

/** Recorded notes (sounding) past the instrument's range, as found on
 *  2026-12-21: the hard and brass glockenspiels hold C5, E5 and E8, past G5 to
 *  C8.  The keys do not reach them.  (The guitar's files under its E2 are left
 *  out since 2026-12-22.) */
// pianohonkytonk: the old player piano has a G#0 under the 88 keys; Iowa's CC tuba was recorded down to C1, under the orchestral D1
const PAST_RANGE: Record<string, number[]> = { pianohonkytonk: [20], violinsolopizz: [101], tubasecond: [24, 25] };

describe("each pitched sound is read as its instrument is written", () => {
  it("has a rule, an octave shift and a range that plays something", () => {
    for (const i of pitched) {
      const r = readingOf(i.key);
      expect(r, `${i.key} has no rule in written.ts`).not.toBeNull();
      expect(Math.abs(r!.shift % 12), i.key).toBe(0);
      const k = keysOf(i);
      if (k.playable) expect(k.playable[0], i.key).toBeLessThanOrEqual(k.playable[1]);
      expect(k.shown[0], i.key).toBeLessThanOrEqual(k.shown[1]);
      // the keys drawn hold every key that plays
      if (k.playable) expect(k.shown[0] <= k.playable[0] && k.shown[1] >= k.playable[1], i.key).toBe(true);
    }
  });

  it("says which sounds hold to no range (sounding as their keys say, as before)", () => {
    const free = pitched.filter((i) => !readingOf(i.key)!.range).map((i) => i.key).sort();
    expect(free).toEqual(["accordion", "balafon", "clarinet", "clarinetbass", "glasses", "harpsichord", "horn", "hornmute", "hornsecond", "kalimba",
      "organ", "organquiet", "organrenaissance", "saxophone", "saxophonealto", "saxophonebaritone", "steelpan", "steelpantenor", "trumpet", "trumpetharmon", "trumpetmute", "trumpetsecond", "trumpetthird", "trumpetvibrato", "tunedgong",
      // the keyboards of 2026-12-22
      "accordionconcert", "harpsichordchromatic", "harpsichordenglish", "harpsichordflemish", "harpsichordflemishhigh", "harpsichorditalian",
      "harpsichordlute", "organrenaissance4",
      "clarineteb", "clarinetsecond", "clarinetthird", "flutealto", "saxophonesoprano", "saxophonesopranovib",
      "saxophonealtosecond", "saxophonealtothird", "saxophonetenorsecond", "saxophonesopranosecond"].sort());
  });

  it("has every recording inside the written range, but those listed", () => {
    for (const i of pitched) {
      const r = readingOf(i.key)!;
      if (!r.range) continue;
      const recorded = all.sounds[i.key] ?? all.sounds[all.like[i.key]?.[0]];
      const off = all.like[i.key]?.[1] ?? 0;
      for (const c of recorded.clips) {
        if (c[4] === null) continue;
        const written = Math.round(c[4] - off - r.shift);
        if (PAST_RANGE[i.key]?.includes(Math.round(c[4]))) continue;
        expect(written >= r.range[0] && written <= r.range[1], `${i.key}: recorded ${c[4]} written ${written}, range ${r.range}`).toBe(true);
      }
    }
  });

  it("plays crotales' written C4 at C6, two octaves up", () => {
    expect(soundOf(of("crotales"), 60)).toBe(84);
    expect(soundOf(of("crotalesbow"), 72)).toBe(96);
  });
  it("plays a glockenspiel two octaves, a xylophone and a celesta one, up", () => {
    for (const key of ["glockenspiel", "glockenspielhard", "glockenspielbrass", "glockenspielbow"]) expect(of(key).shift, key).toBe(24);
    expect(soundOf(of("glockenspiel"), 72)).toBe(96);
    expect(soundOf(of("xylophone"), 72)).toBe(84);
    expect(soundOf(of("celesta"), 60)).toBe(72);
    expect(soundOf(of("piccolo"), 72)).toBe(84);
  });
  it("plays double basses and the guitar an octave down", () => {
    for (const key of ["contrabass", "contrabasspizz", "contrabasstrem", "guitar"]) expect(of(key).shift, key).toBe(-12);
    expect(soundOf(of("contrabass"), 48)).toBe(36);
  });
  it("plays vibraphone, marimba, chimes and piano as written", () => {
    for (const key of ["vibraphone", "vibraphonebow", "marimba", "marimbadead", "chimes", "piano", "timpani", "violins", "cellos"]) expect(of(key).shift, key).toBe(0);
    expect(soundOf(of("marimba"), 60)).toBe(60);
  });
  it("plays nothing past what the instrument has", () => {
    expect(soundOf(of("crotales"), 59)).toBeNull();
    expect(soundOf(of("crotales"), 85)).toBeNull();
    expect(soundOf(of("glockenspiel"), 96)).toBeNull();
    expect(soundOf(of("marimba"), 30)).toBeNull();
    expect(of("crotales").playable).toEqual([60, 84]);
  });
  it("shows a glockenspiel's written keys", () => {
    const k = of("glockenspiel");
    expect(k.playable).toEqual([55, 84]);
    expect(k.shown[0]).toBeLessThanOrEqual(55);
    expect(k.shown[1]).toBeGreaterThanOrEqual(84);
  });
  it("covers a new sound of a family by its name's start", () => {
    expect(readingOf("glockenspielsoft")?.shift).toBe(24);
    expect(readingOf("marimbabass")?.shift).toBe(0);
    expect(readingOf("crotalessoft")?.shift).toBe(24);
    expect(readingOf("piccolosnare")).toBeNull();
    expect(readingOf("clarinetbass")?.range).toBeNull();
    expect(readingOf("harpsichord")?.range).toBeNull();
    expect(readingOf("harp")?.range).toEqual([23, 104]);
  });
  it("leaves a brought-in sound and one with no rule as its keys say", () => {
    const k = keysOf({ key: "imp:x/glockenspiel", pitched: true, low: 40, high: 90, set: "x" });
    expect(k).toEqual({ shift: 0, playable: null, shown: [40, 90], home: 0 });
    expect(soundOf(k, 30)).toBe(30);
  });
  it("matches every rule's pattern to a name from its start", () => {
    for (const [word] of READINGS) expect(word.source.startsWith("^"), word.source).toBe(true);
  });

  it("puts the M32's keys at both octaves 0 where a glockenspiel and crotales really sound", () => {
    const at0 = (key: string, k: number) => { const x = of(key); return soundOf(x, k + x.home); };
    // F3 to C6 as written: the glockenspiel's G3 key sounds G5, its C6 key C8
    expect(of("glockenspiel").home).toBe(0);
    expect(at0("glockenspiel", 55)).toBe(79);
    expect(at0("glockenspiel", 84)).toBe(108);
    expect(at0("glockenspiel", 53)).toBeNull();
    // crotales: written C4 on the keyboard's C4 sounds C6
    expect(of("crotales").home).toBe(0);
    expect(at0("crotales", 60)).toBe(84);
    expect(at0("crotales", 84)).toBe(108);
  });
  it("moves the keyboard by octaves where its keys would miss most of an instrument", () => {
    expect(homeOf([40, 74])).toBe(-12);   // double basses: F2 to C5 written
    expect(of("contrabass").home).toBe(-12);
    expect(of("tuba").home).toBe(-24);
    expect(of("piano").home).toBe(0);
    expect(of("marimba").home).toBe(0);
    expect(of("xylophone").home).toBe(0);   // 32 keys play either way: the fewer octaves
  });
  it("has every pitched sound playing most of the M32's keys at both octaves 0", () => {
    for (const i of pitched) {
      const k = keysOf(i), reach = k.playable ?? [i.low - k.shift, i.high - k.shift];
      const lo = Math.max(reach[0], KEYBOARD[0] + k.home), hi = Math.min(reach[1], KEYBOARD[1] + k.home);
      expect(hi - lo + 1, i.key).toBeGreaterThanOrEqual(Math.min(16, reach[1] - reach[0] + 1));
    }
  });
});
