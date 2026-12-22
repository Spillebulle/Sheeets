import { afterEach, describe, expect, it, vi } from "vitest";
import sounds from "./sounds.json";
import { forgetContext } from "./audio";
import { catalogue, drumOf, fromKept, GM_DRUMS, KIT } from "./catalogue";
import { cornerOf, curved, Live, touchless, wheelName, wheelOf } from "./instrument";
import { BUILT_IN, loadPlaying, median, savePlaying, stepped } from "./playing";
import { isBlack, layout, shown, typed, velocityAt } from "./playkeys";
import { forgetHeld, settled, type Recordings } from "./samples";
import { forgetOpened, setWays } from "./soundfiles";

const all = sounds as unknown as Recordings;

describe("the instruments there are", () => {
  const list = catalogue(all);
  it("are every recording, and the bowed glockenspiel besides", () => {
    expect(list.length).toBe(Object.keys(all.sounds).length + 1);
    expect(list.find((i) => i.key === "glockenspielbow")).toMatchObject({ name: "Glockenspiel, bowed", pitched: true, held: true });
  });
  it("each have a name of words, not their key, and a family", () => {
    for (const i of list) {
      expect(i.family, i.key).not.toBe("Other");
      expect(i.name, i.key).toMatch(/^[A-Z]/);
    }
    expect(new Set(list.map((i) => i.name)).size).toBe(list.length);
  });
  it("say what the recordings reach", () => {
    // marimba: VCSL's alone again, its roll Iowa's yarn marimba's (one recording session to a sound, 2026-12-21)
    expect(list.find((i) => i.key === "marimba")).toMatchObject({ pitched: true, held: false, layers: 1 });
    // Iowa's yarn marimba: every note it recorded (2026-12-21, were C, E, G and Bb)
    expect(list.find((i) => i.key === "marimbasoft")).toMatchObject({ pitched: true, low: 32, high: 100, held: true });
    expect(list.find((i) => i.key === "violins")).toMatchObject({ pitched: true, held: true });
    expect(list.find((i) => i.key === "snare")).toMatchObject({ pitched: false, low: 0, high: 0 });
  });
  it("play the kit's drums by General MIDI's keys, and one sound on every key", () => {
    const gm = GM_DRUMS as Record<string, string>;
    expect([drumOf(KIT, 36, gm), drumOf(KIT, 42, gm), drumOf(KIT, 20, gm)]).toEqual(["kick", "hat", null]);
    expect(drumOf("tamtam", 61, gm)).toBe("tamtam");
    for (const what of Object.values(gm)) expect(all.sounds[what] || all.like[what], what).toBeTruthy();
  });
});

describe("touch and the wheel", () => {
  it("leaves touch out on what has none, and gives what rings a tremolo, not a vibrato", () => {
    expect(["organ", "organquiet", "organrenaissance", "harpsichord", "accordion", "piano"].map(touchless)).toEqual([true, true, true, true, true, false]);
    expect(["glockenspiel", "piano", "violins", "vibraphone", "snare"].map((k) => wheelName(wheelOf(k, k !== "snare")))).toEqual(["Tremolo", "Tremolo", "Vibrato", "Motor", ""]);
  });
});

describe("keys", () => {
  it("lays white and black keys out, beginning and ending on a white one", () => {
    const k = layout(61, 66);
    expect(k[0]).toEqual({ note: 60, black: false, at: 0 });
    expect(k.filter((x) => x.black).map((x) => x.note)).toEqual([61, 63, 66]);
    expect(k[k.length - 1].note).toBe(67);
    expect(isBlack(-1)).toBe(false);
  });
  it("plays a computer's home row from middle C, an octave at a time", () => {
    expect([typed("KeyA", 0), typed("KeyW", 0), typed("KeyK", 0), typed("KeyA", -1), typed("KeyQ", 0)]).toEqual([60, 61, 72, 48, null]);
  });
  it("is harder further down a key", () => {
    expect([velocityAt(0), velocityAt(1), velocityAt(2)]).toEqual([30, 127, 127]);
  });
  it("shows at least two octaves", () => {
    expect(shown(84, 96)).toEqual([78, 102]);
    expect(shown(41, 99)).toEqual([41, 99]);
  });
});

describe("touch and the sound's settings", () => {
  it("makes a soft curve louder and a hard one softer, and fixed the same for every key", () => {
    expect(curved(64, "normal")).toBe(64);
    expect(curved(64, "soft")).toBeGreaterThan(64);
    expect(curved(64, "hard")).toBeLessThan(64);
    expect([curved(1, "fixed", 90), curved(127, "fixed", 90)]).toEqual([90, 90]);
    expect(curved(0, "normal")).toBe(1);
  });
  it("opens the filter from 300 Hz to 20 kHz", () => expect([cornerOf(0), cornerOf(1)]).toEqual([300, 20000]));
  it("keeps the tab's settings, and a damaged copy is the built-in", () => {
    const kept = new Map<string, string>(), store = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
    savePlaying({ ...BUILT_IN, instrument: "marimba", octave: 9 }, store);
    expect(loadPlaying(store)).toMatchObject({ instrument: "marimba", octave: 4 });
    kept.set("sheeets.instruments", "{");
    expect(loadPlaying(store)).toEqual(BUILT_IN);
  });
  it("steps round a list, and takes a middle", () => {
    expect([stepped(["a", "b", "c"], "c", 1), stepped(["a", "b", "c"], "a", -1), stepped(["a"], "x", 1)]).toEqual(["a", "c", "a"]);
    expect([median([3, 1, 2]), median([1, 2, 3, 4]), median([])]).toEqual([2, 2.5, null]);
  });
});

// A context that keeps what was started and stopped, enough for the engine.
function fake() {
  const started: { at: number; offset: number; lasts: number; rate: number }[] = [], stopped: number[] = [];
  const param = () => ({ value: 0, setValueAtTime() {}, linearRampToValueAtTime() {}, setTargetAtTime() {}, cancelAndHoldAtTime() {}, exponentialRampToValueAtTime() {}, cancelScheduledValues() {} });
  const node = (): Record<string, unknown> => {
    const n: Record<string, unknown> = { gain: param(), frequency: param(), pan: param(), playbackRate: param(), detune: param(), threshold: param(), knee: param(), ratio: param(), attack: param(),
      release: param(), connect: (to: unknown) => to, disconnect() {}, getChannelData: () => new Float32Array(8) };
    n.start = (at: number, offset = 0, lasts = 0) => started.push({ at, offset, lasts, rate: (n.playbackRate as { value: number }).value });
    n.stop = (at: number) => stopped.push(at);
    return n;
  };
  const c = { currentTime: 0, sampleRate: 8000, state: "running", baseLatency: 0.01, outputLatency: 0.02, destination: {}, resume() {},
    createGain: node, createDynamicsCompressor: node, createConvolver: node, createBufferSource: node, createStereoPanner: node, createWaveShaper: node,
    createOscillator: () => ({ ...node(), start() {}, stop() {} }), createBiquadFilter: node, createBuffer: node };
  return { c, started, stopped };
}

describe("playing live", () => {
  afterEach(() => { forgetContext(); vi.unstubAllGlobals(); vi.useRealTimers(); });
  async function ready(names: string[]) {
    const f = fake();
    vi.stubGlobal("AudioContext", function () { return f.c; });
    // every sound's file there and as its sum says (`soundfiles.ts`)
    forgetOpened();
    forgetHeld();
    setWays({ fetch: async (path) => new Response(path), digest: async (bytes) => new TextDecoder().decode(bytes).split("/").pop()! });
    // (each part 30 s long: what is decoded of a clip live is all of it)
    vi.stubGlobal("OfflineAudioContext", function () { return { decodeAudioData: async () => ({ numberOfChannels: 2, length: 8000 * 30, sampleRate: 8000 }) }; });
    vi.useFakeTimers();
    const live = new Live();
    await live.load(names);
    await settled();          // what is read ahead decoded (a key pressed before waits for its part: `Voices.later`)
    return { live, ...f };
  }
  it("rings a struck note until the key is let go, then as a written note ends", async () => {
    const { live, started, stopped } = await ready(["marimba"]);
    live.press(60, "marimba", 60, 100);
    expect(started.length).toBe(1);
    expect(stopped).toEqual([]);
    live.release(60);
    expect(stopped.length).toBe(1);
    expect(live.latency()).toEqual({ base: 10, output: 20 });
  });
  it("holds a bowed note for as long as the key, pass after pass, and lets it die away", async () => {
    const { live, c, started, stopped } = await ready(["violins"]);
    live.press(62, "violins", 62, 64);
    const clip = all.sounds.violins.clips.find((k) => Math.abs(k[4]! - 62) < 3)!;
    for (let t = 0; t < 20; t += 0.03) { c.currentTime = t; vi.advanceTimersByTime(30); }
    expect(started.length).toBeGreaterThan(20 / clip[1]);
    for (let k = 1; k < started.length; k++) expect(started[k].at).toBeLessThan(started[k - 1].at + clip[1]);       // each before the last ends
    const before = started.length;
    live.release(62);
    for (let t = 20; t < 25; t += 0.03) { c.currentTime = t; vi.advanceTimersByTime(30); }
    expect(started.length).toBeLessThanOrEqual(before + 2);
    expect(stopped.length).toBeGreaterThan(0);
  });
  it("keeps what is let go under the pedal until the pedal comes up", async () => {
    const { live, stopped } = await ready(["piano"]);
    live.sustain(true);
    live.press(60, "piano", 60, 90);
    live.release(60);
    expect(stopped).toEqual([]);
    expect(live.sounding).toBe(1);
    live.sustain(false);
    expect(stopped.length).toBe(1);
    expect(live.sounding).toBe(0);
  });
  it("bends what is held, and stops everything at once", async () => {
    const { live } = await ready(["piano", "snare"]);
    live.press(60, "piano", 60, 90);
    live.press(61, "snare", null, 90);
    live.bend(1);
    live.panic();
    expect(live.sounding).toBe(0);
    expect(live.sustaining).toBe(false);
  });
});

describe("brought-in instruments in the list", () => {
  const z = (lokey: number, hikey: number, hivel = 127, key: number | null = 60) => ({ lokey, hikey, lovel: 1, hivel, loop: "none", key });
  it("a pitched one reaches from its lowest zone to its highest, with its layers by top velocity", () => {
    const i = fromKept("imp:s/0", "Library", { name: "Celesta", pitched: true, zones: [z(48, 59, 64), z(60, 84, 64), z(48, 84, 127)] });
    expect(i).toMatchObject({ key: "imp:s/0", family: "Library", pitched: true, low: 48, high: 84, layers: 2, levels: [64, 127] });
  });
  it("a soundfont's drum bank gets a pad a key, named as General MIDI names them", () => {
    const i = fromKept("imp:s/1", "Font", { name: "Standard kit", pitched: false, program: [128, 0], zones: [z(36, 36, 127, null), z(38, 38, 127, null)] });
    expect(i.pads).toEqual([{ note: 36, name: "Kick" }, { note: 38, name: "Snare" }]);
  });
  it("one struck sound over every key is one pad", () => {
    expect(fromKept("imp:s/2", "Lib", { name: "Gong", pitched: false, zones: [z(0, 127, 127, null)] }).pads).toEqual([{ note: 60, name: "Gong" }]);
  });
});
