import { describe, expect, it } from "vitest";
import { bendOf, gmDrumOf, gmProgramOf, loadOut, partChannels, saveOut, ScoreOut, scoreGoesOut } from "./midiout";

const memory = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }; };

describe("MIDI out", () => {
  it("a drum goes to its General MIDI note, the bass drum to 36 and not 35", () => {
    expect(gmDrumOf("kick")).toBe(36);
    expect(gmDrumOf("kitsnare")).toBe(38);
    expect(gmDrumOf("hat")).toBe(42);
    expect(gmDrumOf("triangle")).toBe(81);
  });

  it("a struck sound General MIDI has no note for goes to the note of what stands in for it", () => {
    expect(gmDrumOf("snare")).toBe(38);        // orchestral snare: the kit's snare
    expect(gmDrumOf("suspended")).toBe(49);    // a cymbal
    expect(gmDrumOf("tamtam")).toBe(52);
    expect(gmDrumOf("temple3")).toBe(76);
    expect(gmDrumOf("nosuchthing")).toBe(38);
  });

  it("pitched percussion asks for its own General MIDI instrument", () => {
    expect([gmProgramOf("marimbasoft"), gmProgramOf("vibraphonebow"), gmProgramOf("xylophone"), gmProgramOf("glockenspiel"), gmProgramOf("timpani"), gmProgramOf("chimes")])
      .toEqual([12, 11, 13, 9, 47, 14]);
    expect(gmProgramOf("imp:x/0")).toBe(0);
  });
  it("the 0.8.0 recordings ask for theirs, a longer name before a shorter one", () => {
    expect([gmProgramOf("harpsichord"), gmProgramOf("harp"), gmProgramOf("violinspizz"), gmProgramOf("violins"), gmProgramOf("cellostrem"), gmProgramOf("cellosolo"),
      gmProgramOf("organrenaissance"), gmProgramOf("saxophonebaritone"), gmProgramOf("saxophonealto"), gmProgramOf("trumpetmute"), gmProgramOf("guitar")])
      .toEqual([6, 46, 45, 48, 44, 42, 19, 67, 65, 59, 24]);
  });

  it("parts get channels in order and none of them the drums' 10", () => {
    const c = partChannels(17);
    expect(c.slice(0, 10)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 11]);
    expect(c).not.toContain(10);
    expect(c[15]).toBe(1);
  });

  it("a bend is 14 bits round the middle", () => {
    expect(bendOf(1, 0)).toEqual([0xe0, 0, 64]);
    expect(bendOf(2, 1)).toEqual([0xe1, 0x7f, 0x7f]);
    expect(bendOf(1, -1)).toEqual([0xe0, 0, 0]);
  });

  it("settings are kept, the offset within its limits, and score playback asks without parsing", () => {
    const s = memory();
    expect(scoreGoesOut(s)).toBe(false);
    saveOut({ ...loadOut(s), port: "loopMIDI Port", score: true, offset: 9000 }, s);
    expect(loadOut(s).offset).toBe(500);
    expect(scoreGoesOut(s)).toBe(true);
  });

  it("a piece going out sends its program once, each note's end when its time comes near, and everything off on stop", () => {
    const sent: [number[], number | undefined][] = [];
    const out = new ScoreOut((d, at) => sent.push([d, at]), [{ sound: "marimba" }, { sound: "kit" }], { programs: true });
    out.note(1000, 500, 60, 80, 0, "marimba");
    out.note(1200, 500, 64, 80, 0, "marimba");
    out.stroke(1100, "kick", 100);
    expect(sent.map(([d, at]) => [d[0], d[1], at])).toEqual([[0xc0, 12, 1000], [0x90, 60, 1000], [0x90, 64, 1200], [0x99, 36, 1100]]);
    out.flush(1400);                           // only the kick's end is due
    expect(sent.slice(4).map(([d, at]) => [d[0], d[1], at])).toEqual([[0x89, 36, 1160]]);
    sent.length = 0;
    out.stop(2000);
    const now = sent.filter(([, at]) => at === undefined).map(([d]) => d), later = sent.filter(([, at]) => at === 2350).map(([d]) => d);
    expect(now).toContainEqual([0x80, 60, 0]);
    expect(now).toContainEqual([0x80, 64, 0]);
    expect(now).toContainEqual([0xb0, 123, 0]);
    expect(later).toContainEqual([0xb9, 123, 0]);
  });

  it("a note sounding again on its key first ends the one before", () => {
    const sent: number[][] = [];
    const out = new ScoreOut((d) => sent.push(d), [{ sound: "piano" }], { programs: false });
    out.note(0, 1000, 60, 80, 0, "piano");
    out.note(500, 1000, 60, 80, 0, "piano");
    expect(sent).toEqual([[0x90, 60, 80], [0x80, 60, 0], [0x90, 60, 80]]);
  });
});
