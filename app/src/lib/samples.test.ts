import { afterEach, describe, expect, it, vi } from "vitest";
import { existsSync } from "node:fs";
import { levelAt, struck } from "./player";
import { choose, forgetHeld, holding, layers, named, needsOf, prepareNames, whenPlaced, partsWantedBy, placeOf, prepare, setListed, setMost, stretches, wantedBy, type Clip, type Recordings } from "./samples";
import { forgetOpened, setWays } from "./soundfiles";
import made from "./sounds.json";

const all = made as unknown as Recordings;
const clips: Clip[] = [
  [0, 1, 32, 0, 60, 1], [2, 1, 32, 0, 60.1, 1], [4, 1, 32, 0, 64, 1], [6, 1, 95, 0, 60, 1], [8, 1, 95, 0, 64, 1],
  [10, 4, 32, 1, 60, 1], [15, 4, 95, 1, 60, 1],
];

describe("which recording a note is", () => {
  it("is the nearest layer, and of that the nearest pitch, with all that are the same", () => {
    expect(choose(clips, false, 40, 61).map((c) => c[0])).toEqual([0, 2]);
    expect(choose(clips, false, 100, 63).map((c) => c[0])).toEqual([8]);
    expect(choose(clips, true, 100, 63).map((c) => c[0])).toEqual([15]);
    expect(choose(clips.filter((c) => !c[3]), true, 100, null)).toEqual([]);
  });
  it("is a share of two where a roll is between them", () => {
    expect(layers(clips, 32)).toEqual({ low: 32, high: 32, share: 0 });
    expect(layers(clips, 63.5)).toEqual({ low: 32, high: 95, share: 0.5 });
    expect(layers(clips, 127)).toEqual({ low: 95, high: 95, share: 0 });
  });
});

describe("a recording that goes on for longer than it is", () => {
  it("is played in stretches that fade into each other and cover it all", () => {
    const of = stretches(4, 11);
    expect(of[0]).toEqual([0, 0, 4]);
    for (let k = 1; k < of.length; k++) expect(of[k][0]).toBeCloseTo(of[k - 1][0] + of[k - 1][2] - 0.22, 6);
    const last = of[of.length - 1];
    expect(last[0] + last[2]).toBeGreaterThanOrEqual(11 - 1e-6);
    for (const [, from, lasts] of of) expect(from + lasts).toBeLessThanOrEqual(4 + 1e-6);
  });
  it("is cut where it is long enough", () => expect(stretches(4, 1.5)).toEqual([[0, 0, 1.5]]));
});

describe("a roll", () => {
  it("is as loud as the line says in between", () => {
    const line: [number, number][] = [[0, 40], [1, 80], [2, 60]];
    expect([0, 0.5, 1, 1.5, 9].map((t) => levelAt(line, t))).toEqual([40, 60, 80, 70, 60]);
  });
  it("is thirteen strokes a second where it was never recorded, the second hand between the first", () => {
    const one = struck(2, [[0, 60], [2, 100]], 0), other = struck(2, [[0, 60], [2, 100]], 0.5);
    expect(one.length).toBe(26);
    expect(other[0][0]).toBeCloseTo(1 / 26, 6);
    expect(one[25][1]).toBeGreaterThan(one[1][1] + 25);
  });
});

describe("the recordings there are", () => {
  it("are each in a file the app does not carry, and lie in it one after another", () => {
    for (const [name, is] of Object.entries(all.sounds)) {
      // fetched from the server by its sum and kept (`soundfiles.ts`): the app ships small
      expect(existsSync(`public/sounds/${name}.ogg`) || existsSync(`public/sounds/${name}.flac`), name).toBe(false);
      is.clips.reduce((end, c) => { expect(c[0], name).toBeGreaterThanOrEqual(end); return c[0] + c[1]; }, 0);
    }
    for (const [name, [of]] of Object.entries(all.like)) expect(all.sounds[of], name).toBeTruthy();
  });
  it("are asked for once each", () => {
    expect(named(all, "floor")).toEqual({ key: "tomlow", off: -5 });
    const asked = wantedBy(all, { notes: [[0, 1, 60, 70, 0, "marimba"], [0, 1, 60, 70, 0, "voice"]], strokes: [[0, "floor", 60, 0, 0], [0, "tom", 60, 0, 0]],
      rolls: [[0, 1, "snare", null, [[0, 50]], 0, 0, 0]] });
    expect(asked.sort()).toEqual(["marimba", "snare", "tomlow"]);
  });
});

// ------------------------------------------------------------------ in parts

// A sound of two layers, three notes each, two takes of each, in three parts.
const tone = (at: number, level: number, pitch: number, length = 2): Clip => [at, length, level, 0, pitch, 1];
const parted: Recordings = { like: {}, sounds: {
  bells: { sum: "b".repeat(64), channels: 2, release: 0.5, clips: [tone(0, 40, 60), tone(2.1, 40, 60), tone(4.2, 40, 64), tone(6.3, 40, 64), tone(8.4, 40, 67), tone(10.5, 40, 67),
    tone(12.6, 100, 60), tone(14.7, 100, 60), tone(16.8, 100, 64), tone(18.9, 100, 64), tone(21, 100, 67), tone(23.1, 100, 67)],
  parts: [["1".repeat(64), 10, [[0, 0], [1, 2.1], [2, 4.2], [3, 6.3]]], ["2".repeat(64), 10, [[4, 0], [5, 2.1]]],
    ["3".repeat(64), 10, [[6, 0], [7, 2.1], [8, 4.2], [9, 6.3], [10, 8.4], [11, 10.5]]]] },
  gong: { sum: "g".repeat(64), release: 1, clips: [[0, 6, 64, 0, null, 1], [6.1, 6, 64, 0, null, 1]] },
} };

describe("what a piece plays of its recordings", () => {
  it("is of a struck note its length, ring and release, of a stroke all of it, and more where it goes slower", () => {
    const need = needsOf(parted, { notes: [[3, 0.5, 60, 40, 0, "bells"]], strokes: [[1, "gong", 64, 0, 0]], rolls: [] });
    const bells = need.get("bells")!, c = parted.sounds.bells.clips;
    expect([...bells.keys()]).toEqual([c[0], c[1]]);          // both takes: either may be chosen
    expect(bells.get(c[0])![0]).toBeCloseTo(0.5 + 0.5 * 1.8 + 0.03, 6);
    expect(bells.get(c[0])![1]).toBe(3);
    expect([...need.get("gong")!.values()].map(([s]) => s)).toEqual([Infinity, Infinity]);
    const slow = needsOf(parted, { notes: [[3, 0.5, 60, 40, 0, "bells"]], strokes: [], rolls: [] }, 0.5);
    expect(slow.get("bells")!.get(c[0])![0]).toBeCloseTo(1 + 0.9 + 0.03, 6);
  });
  it("leaves out the layers a part's shaping mutes", () => {
    const need = needsOf(parted, { notes: [[0, 1, 64, 40, 0, "bells"]], strokes: [], rolls: [] }, 1, () => ({ attack: 0, decay: 0, sustain: 1, release: null, muted: [40] }));
    expect([...need.get("bells")!.keys()].map((c) => c[2])).toEqual([100, 100]);
  });
  it("comes in the parts its notes choose and no others", () => {
    expect(partsWantedBy(parted, { notes: [[0, 1, 67, 40, 0, "bells"], [1, 1, 66, 30, 0, "bells"]], strokes: [], rolls: [] }).map((p) => p.sha)).toEqual(["2".repeat(64)]);
  });
});

describe("having a piece's parts", () => {
  afterEach(() => { forgetHeld(); setMost(300e6); setListed(null); vi.unstubAllGlobals(); });
  function decoder() {
    const asked: string[] = [];
    forgetOpened();
    forgetHeld();
    setListed(parted);
    setWays({ fetch: async (path) => { asked.push(path.split("/").pop()!.slice(0, 1)); return new Response(path); }, digest: async (bytes) => new TextDecoder().decode(bytes).split("/").pop()! });
    const buffer = (length: number) => { const data = [new Float32Array(length), new Float32Array(length)]; data[0].forEach((_, k) => (data[0][k] = k)); return { numberOfChannels: 2, length, sampleRate: 100, getChannelData: (ch: number) => data[ch] }; };
    vi.stubGlobal("OfflineAudioContext", function () { return { decodeAudioData: async () => buffer(1300), createBuffer: (_: number, length: number) => buffer(length) }; });
    return asked;
  }
  it("decodes only the parts wanted, and keeps of them only what is played, sample for sample", async () => {
    const asked = decoder(), all = parted, c = all.sounds.bells.clips;
    await prepare({ notes: [[0, 0.5, 64, 40, 0, "bells"]], strokes: [], rolls: [] } as never, 100, { speed: 1 });
    expect(asked).toEqual(["1"]);
    // the two takes of 64, (0.5 + 0.9 + 0.03) s each of 2, end to end; not 60's
    const p = placeOf(all, "bells", c[2])!, q = placeOf(all, "bells", c[3])!;
    expect(placeOf(all, "bells", c[0])).toBeNull();
    expect([p.at, p.length, q.length]).toEqual([0, 1.43, 1.43]);
    expect(q.at).toBeCloseTo(1.43 + 0.64, 6);
    expect(p.buffer.getChannelData(0)[0]).toBe(420);        // where 64's first take starts in its part, 4.2 s at 100 a second
    expect(holding()).toMatchObject({ bytes: p.buffer.length * 2 * 4, parts: 1 });
  });
  it("lets go of the parts used longest ago past the limit, but not those of the piece being played", async () => {
    decoder();
    setMost(1);
    await prepare({ notes: [[0, 0.5, 64, 40, 0, "bells"]], strokes: [], rolls: [] } as never, 100);
    await prepare({ notes: [[0, 0.5, 64, 100, 0, "bells"]], strokes: [], rolls: [] } as never, 100);
    expect(placeOf(parted, "bells", parted.sounds.bells.clips[2])).toBeNull();
    expect(placeOf(parted, "bells", parted.sounds.bells.clips[8])).not.toBeNull();
  });
  it("starts a piece only once every part it plays is decoded, saying how far it is", async () => {
    decoder();
    const seen: number[] = [];
    const got = await prepare({ notes: [[0, 1, 60, 40, 0, "bells"], [200, 1, 67, 100, 0, "bells"]], strokes: [], rolls: [] } as never, 100, { told: (h) => seen.push(h.got / h.total) });
    expect(got.missing).toEqual([]);
    const c = parted.sounds.bells.clips;
    expect(placeOf(parted, "bells", c[0])).not.toBeNull();
    expect(placeOf(parted, "bells", c[10])).not.toBeNull();         // played 200 s in: decoded before it starts too
    expect(seen[seen.length - 1]).toBe(1);
  });
  it("says which sounds could not be had, and plays nothing in their place", async () => {
    decoder();
    setWays({ fetch: async () => new Response("{}", { status: 404 }) });
    const got = await prepare({ notes: [[0, 1, 60, 40, 0, "bells"]], strokes: [], rolls: [] } as never, 100);
    expect(got.missing).toEqual(["bells"]);
    expect(placeOf(parted, "bells", parted.sounds.bells.clips[0])).toBeNull();
  });
  it("downloads all of an instrument before it is played live, and decodes a key's part when it is pressed", async () => {
    const asked = decoder(), seen: number[] = [];
    const got = await prepareNames(["bells"], 100, (h) => seen.push(h.got), 0);
    expect(got.missing).toEqual([]);
    expect(asked.sort()).toEqual(["1", "2", "3"]);
    expect(seen[seen.length - 1]).toBe(30);
    const c = parted.sounds.bells.clips;
    expect(placeOf(parted, "bells", c[8])).toBeNull();               // nothing read ahead (`ahead` 0)
    expect(await whenPlaced(parted, "bells", c[8], 100)).toBe(true);
    expect(placeOf(parted, "bells", c[8])?.length).toBeCloseTo(2.1, 6);
  });
});
