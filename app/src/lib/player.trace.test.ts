import { createHash } from "node:crypto";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { forgetContext } from "./audio";
import { Player, type Sound } from "./player";
import { ScoreOut } from "./midiout";
import { changeOf, fresh } from "./variants";
import * as otherwise from "./otherwise";
import { forgetOpened, setWays } from "./soundfiles";
import { forgetHeld } from "./samples";
import recordings from "./sounds.json";

// which sound's part a file is, by its sum, and how long it is: the recordings are named in the trace by it
type Index = { sounds: Record<string, { sum: string; clips: [number, number][]; parts?: [string, number, [number, number][]][] }> };
const bySum = new Map(Object.entries((recordings as unknown as Index).sounds).flatMap(([k, v]) =>
  (v.parts ?? []).map(([sha, , where], n) => [sha, { name: `${k}.${n}`, seconds: Math.max(...where.map(([c, at]) => at + v.clips[c][1] + 0.1)) }] as const)));

// Score playback written down call by call, so that moving its voices out to
// be shared with live playing (`instrument.ts`) can be shown to change
// nothing: every node made, every value set, every start and stop, in order,
// with the browser's randomness fixed.  The hashes below were taken from the
// player as it was before the voices were moved (0.7.16, 8c9172d).
// Three were taken again when the 0.8.0 recordings came in (`sounds.json`,
// more-sounds): with the old `sounds.json` and `instruments.json` put back,
// the merged player gives all six hashes of 0.7.16 unchanged, so what moved
// is the recordings, not the code.  Old: f781ed9b86651ba5, bbae381a30ba342c,
// 2b0f6a1f6ce5bc0b; same line counts.
// The same three again for release-sound (0.8.0): each recording session its
// own sound again and every clip's gain evened across the keys
// (`make_sounds.even_keys`).  With the sounds.json before that put back, the
// new code (the live vibrato's detune input, `beside` within two half tones)
// gives the three hashes before unchanged: 3cbb0452ea11e91a (216 lines),
// 5b3edf88a2428c11, 8dac1c5dc327080c (963 lines).  Then two again when the
// velocity layers were made one instrument's each (a suspended cymbal's soft
// roll was another cymbal's: 18 lines fewer in the rolls).  All four again on
// 2026-12-21 (release-sound2): no neighbouring note's recording every other
// stroke, a struck note struck again stops its ringing voice (the
// glockenspiel's repeated 84 and its roll of single strokes: 585 -> 1155
// lines in the rolls), the glockenspiel and marimba one layer each (the
// marimba's recorded roll is now the yarn marimba's), the choked cymbal one
// recording (the strokes' hash: the same 179 lines, its random detune now
// drawn), and every recording rebuilt with its hiss turned down.  Then the master volume
// (audio.overall): one gain at 1 between the player and the output, two lines more each.
// Three again on 2026-12-22 (sound-delivery): takes of one stroke chosen at
// random instead of in turn (the owner: "Fully random").  Dumped before and
// after (SHEEETS_TRACE_DUMP), the same 3,056 lines; the only lines that differ
// are a source's start (which take), the gain set with it (that take's gain)
// and a stroke's playback rate (its small random detune, drawn one later).
// Old: 999f25ef22ce3226, f02a30d6e86e31b3, 8d0607372063a37f.
// All four again the same day: score playback goes out through the context's
// one way out (`audio.overall`: volume, limiter, rounded edge), shared with
// live keys and the metronome, instead of the browser's compressor as it
// comes.  With node ids taken out, each trace before and after differs only
// there: 'squeeze->g' and 'g->out' gone; the limiter's five settings, the
// edge's curve and oversampling, 'squeeze->edge', 'edge->out' and 'g->g'
// new (eight lines more each).  The fake context now traces a compressor's
// settings and writes a curve as its length and three of its values.
// Old: dbff5ad6978d9617 (224), 46ef2397d224f2ae (181), 662d6baff66671ce
// (1157), c2a1067bc362c476 (1184).
// All four again on 2026-12-22, the merge of the sound branches (keys, strings,
// brass, winds, mallets, kits, freesound, takes): with sound-delivery's
// sounds.json put back the merged code gives sound-delivery's four hashes, so
// only sounds.json moved.  Dumped before and after: the same 3,104 lines; what
// differs is a clip's gain (132 setValueAtTime lines, 46 ramps after them),
// where a clip starts in its file (11) and a playback rate (4), as the sounds
// were made again (stereo kept, each side measured by power, TinySOL's flute,
// the timpani one session, takes that were other strokes left out).  (Counted
// against a build where fifteen kit pieces took their close microphone alone;
// with them mixed again the kick's gain moves in struck and fourth, one line
// each: 0.424 to 0.421, 0.427 to 0.416.)
// (The branches' own retakes of these hashes, against their own sounds.json
// alone, are superseded.)  Old: 15b0b29c125c4aaa, 0bd064434199c91e,
// a18e15622419d8ec, 2c787782ce0d2d2c.
// All four again on 2026-12-23 (sound-memory): a sound is fetched and decoded
// in parts, and of each part only the clips a piece plays, each as long as it
// is played, end to end (`samples.needsOf`).  Dumped before and after, the
// same 3,104 lines; with each source's buffer and its start's offset and
// duration taken out, nothing differs, in all six traces.  What differs: the
// buffer a source plays (a part's kept clips, not the whole sound's file;
// 128 lines), where in it the clip starts and how long the source may play
// (79 starts).  Six starts are shorter than before (a piano note's 4.5 s to
// 0.8 s), and each of those sources is stopped at 0.89 s, before 0.92 where
// what is kept of it ends.  Old: e452fe52c5db3361, 6850f8e69e98f9c0,
// d2ffdb3e8d1d754c, 2415e26c57201c12.

type Rec = { lines: string[] };
const fmt = (v: unknown): string => v instanceof Float32Array ? `f32[${v.length}:${v[0]},${v[v.length >> 2]},${v[v.length - 1]}]` : typeof v === "number" ? (Number.isInteger(v) ? String(v) : v.toPrecision(12))
  : v && typeof v === "object" && "__id" in (v as object) ? (v as { __id: string }).__id : Array.isArray(v) ? `[${v.map(fmt).join(",")}]` : String(v);

function fakeContext(rec: Rec, rate: number) {
  let n = 0;
  const node = (kind: string): object => {
    const id = `${kind}${n++}`, params: Record<string, object> = {};
    const param = (name: string) => params[name] ??= new Proxy({ __id: `${id}.${name}` } as Record<string, unknown>, {
      get: (t, p) => p === "__id" ? t.__id : p === "value" ? t.value : (...a: unknown[]) => { rec.lines.push(`${id}.${name}.${String(p)}(${a.map(fmt).join(",")})`); },
      set: (t, p, v) => { t[p as string] = v; rec.lines.push(`${id}.${name}.${String(p)}=${fmt(v)}`); return true; },
    });
    const own: Record<string, unknown> = { __id: id, numberOfChannels: 1 };
    return new Proxy(own, {
      get: (t, p) => {
        if (p === "__id" || p === "numberOfChannels") return t[p as string];
        if (p === "onended") return t.onended;
        if (["gain", "playbackRate", "pan", "frequency", "detune", "Q", "threshold", "knee", "ratio", "attack", "release"].includes(p as string)) return param(p as string);
        if (p === "connect") return (to: { __id: string }) => { rec.lines.push(`${id}->${to.__id}`); return to; };
        if (p === "getChannelData") return () => new Float32Array(Math.round(rate * 1.5));
        if (p === "then") return undefined;
        return (...a: unknown[]) => { rec.lines.push(`${id}.${String(p)}(${a.map(fmt).join(",")})`); };
      },
      set: (t, p, v) => { t[p as string] = v; if (p !== "onended") rec.lines.push(`${id}.${String(p)}=${fmt(v)}`); return true; },
    });
  };
  return {
    currentTime: 0, sampleRate: rate, destination: { __id: "out" },
    resume() {}, close() { rec.lines.push("close"); },
    createGain: () => node("g"), createDynamicsCompressor: () => node("squeeze"), createConvolver: () => node("walls"),
    createBufferSource: () => node("src"), createStereoPanner: () => node("pan"), createOscillator: () => node("osc"),
    createBiquadFilter: () => node("filter"), createBuffer: () => node("buf"), createWaveShaper: () => node("edge"),
  };
}

/** A piece played to its end, the clock moved on 40 ms at a time. */
async function traced(sound: Sound, change?: (p: Player, step: number) => void, before?: (p: Player) => void, keep?: string[]): Promise<{ hash: string; lines: number }> {
  const rec: Rec = { lines: [] }, context = fakeContext(rec, 8000);
  let seed = 12345;
  vi.spyOn(Math, "random").mockImplementation(() => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648));
  vi.stubGlobal("AudioContext", function () { return context; });
  // a sound's file is its address, its sum checked as the one asked for (`soundfiles.ts`)
  forgetOpened();
  forgetHeld();
  setWays({ fetch: async (path) => new Response(path), digest: async (bytes) => new TextDecoder().decode(bytes).split("/").pop()! });
  let packed = 0;
  const buffer = (__id: string, length: number) => ({ __id, numberOfChannels: 1, length, sampleRate: 8000, getChannelData: () => new Float32Array(length) });
  vi.stubGlobal("OfflineAudioContext", function () {
    return {
      decodeAudioData: async (bytes: ArrayBuffer) => { const of = bySum.get(new TextDecoder().decode(bytes).split("/").pop()!)!; return buffer(`rec:${of.name}`, Math.round(of.seconds * 8000)); },
      // what is kept of a part: its clips as long as they are played, end to end
      createBuffer: (_: number, length: number) => buffer(`kept${packed++}`, length),
    };
  });
  vi.useFakeTimers();
  const player = new Player({ bar: (b) => rec.lines.push(`bar ${b}`) });
  player.wake();
  before?.(player);
  await player.prepare(sound);
  rec.lines.push("--- play");
  player.play(sound, 0);
  for (let step = 0; player.playing && step < 40000; step++) {
    change?.(player, step);
    context.currentTime += 0.04;
    vi.advanceTimersByTime(40);
  }
  vi.advanceTimersByTime(5000);
  if (process.env.SHEEETS_TRACE_DUMP) (await import("node:fs")).appendFileSync(process.env.SHEEETS_TRACE_DUMP, rec.lines.join("\n") + "\n=====\n");
  keep?.push(...rec.lines);
  return { hash: createHash("sha256").update(rec.lines.join("\n")).digest("hex").slice(0, 16), lines: rec.lines.length };
}

const part = (sound: string) => ({ name: sound, sound });
const pieces: Record<string, Sound> = {
  pitched: {
    seconds: 8, tempos: [[0, 120, "quarter"]], bars: [[0, 0, 2, 4], [1, 2, 4, 4], [2, 4, 6, 4], [3, 6, 8, 4]],
    parts: [part("piano"), part("marimba"), part("violins"), part("glockenspiel"), part("nothingrecorded")],
    notes: [[0, 0.5, 60, 80, 0, "piano"], [0, 0.5, 64, 80, 0, "piano"], [0.5, 2, 55, 40, 1, "marimba"], [0.5, 0.25, 77, 110, 1, "marimba"],
      [1, 3.5, 62, 64, 2, "violins"], [1.2, 0.2, 69, 64, 2, "violins"], [2, 1, 84, 100, 3, "glockenspiel"], [2.5, 1, 84, 100, 3, "glockenspiel"],
      [3, 1, 60, 70, 4, "nothingrecorded"], [3.5, 0.5, 72, 50, 4, "flute"], [4, 2, 48, 90, 2, "cellos"], [5, 1, 66, 90, 0, "crotalesbow"]],
    strokes: [], rolls: [],
  },
  struck: {
    seconds: 6, tempos: [], bars: [[0, 0, 3, 3], [1, 3, 6, 3]], parts: [part("kit"), part("percussion")],
    notes: [],
    strokes: [[0, "kick", 100, 0, 0], [0, "openhat", 80, 0, 0], [0.5, "pedal", 60, 0, 0], [0.5, "kitsnare", 110, 0, 0], [1, "kitsnare", 110, 0, 0],
      [1, "kitsnare", 110, 0, 0], [1.5, "triangle", 70, 1, 0], [1.6, "triangleshut", 70, 1, 0], [2, "floor", 90, 0, 0], [2, "saucer", 90, 1, 0],
      [2.5, "nosuchdrum", 90, 1, 0], [3, "fingercymbal", 90, 1, 0], [3, "fingercymbal", 90, 1, 0], [3.5, "snare", 30, 1, 2], [4, "crash", 127, 0, 0],
      [4.2, "cymbalshut", 100, 0, 0], [4.5, "wood", 70, 1, -3], [5, "gong", 50, 1, 0]],
    rolls: [],
  },
  rolled: {
    seconds: 9, tempos: [], bars: [[0, 0, 4.5, 4], [1, 4.5, 9, 4]], parts: [part("snare"), part("timpani"), part("glockenspiel")],
    notes: [], strokes: [],
    rolls: [[0, 2, "snare", null, [[0, 30], [2, 110]], 0, 0, 0], [0.5, 3, "timpani", 45, [[0, 90], [1.5, 40], [3, 100]], 1, 0, 0],
      [3, 1.5, "glockenspiel", 84, [[0, 70]], 2, 0, 0.5], [4, 1, "claves", null, [[0, 60]], 0, 0, 0], [5, 2, "suspended", null, [[0, 20], [2, 120]], 0, 0, 0]],
  },
};

describe("score playback, call by call", () => {
  afterEach(() => { forgetContext(); vi.unstubAllGlobals(); vi.useRealTimers(); vi.restoreAllMocks(); });
  it("plays notes, held notes and stand-ins as before", async () => expect(await traced(pieces.pitched)).toEqual({ hash: "b4242008d1375d83", lines: 232 }));
  it("plays strokes, stops what a stroke stops, and stand-in drums as before", async () => expect(await traced(pieces.struck)).toEqual({ hash: "74012a95720e2463", lines: 189 }));
  it("plays recorded rolls and rolls of single strokes as before", async () => expect(await traced(pieces.rolled)).toEqual({ hash: "f3a980c57f1d2cc3", lines: 1165 }));
  it("goes faster, mutes and clicks as before", async () => {
    expect(await traced({ ...pieces.pitched, strokes: pieces.struck.strokes, rolls: pieces.rolled.rolls, parts: [...pieces.pitched.parts, part("x"), part("y")] }, (p, step) => {
      if (step === 0) p.click = true;
      if (step === 20) p.setRate(1.5);
      if (step === 40) p.mute(2, true);
      if (step === 60) p.mute(2, false);
    })).toEqual({ hash: "b00c279de604d37d", lines: 1192 });
  });
  it("plays a part changed by a variant through its own way out, its notes moved, and leaves the other parts as they were", async () => {
    const lines: string[] = [];
    await traced(pieces.pitched, undefined, (p) => (p.otherwise = otherwise, p.change(new Map([[1, changeOf({ ...fresh("marimba", "Marimba", []), transpose: 12, volume: -6, pan: 0.5, attack: 0.2 }, "marimba")]]))), lines);
    expect(lines.some((l) => /^pan\d+\.pan\.value=0\.5/.test(l))).toBe(true);
    expect(lines.some((l) => /linearRampToValueAtTime/.test(l))).toBe(true);
    // marimba's 55 is played an octave up: a recording at a speed of about 2 (or of a recording nearer 67)
    expect(lines.filter((l) => l.startsWith("bar")).length).toBeGreaterThan(0);
  });
  it("sends a piece over MIDI instead of sounding its notes, the click still sounding here", async () => {
    const sent: number[][] = [], lines: string[] = [];
    vi.stubGlobal("performance", { now: () => 0 });
    await traced(pieces.struck, (p, step) => { if (step === 0) p.click = true; }, (p) => { p.otherwise = otherwise; p.out = { to: new ScoreOut((d) => sent.push(d), pieces.struck.parts, { programs: true }), offset: 0 }; }, lines);
    expect(sent.filter((d) => d[0] === 0x99).length).toBe(pieces.struck.strokes.length);
    expect(lines.filter((l) => /^src\d+\.start/.test(l)).length).toBe(0);
    expect(lines.filter((l) => /^osc\d+\.start/.test(l)).length).toBeGreaterThan(0);
  });
  // Real pieces' sounds (`sounding.sound` of a real part, kept outside the
  // repository): SHEEETS_TRACE_SOUNDS=<dir of *.sound.json>.
  const dir = process.env.SHEEETS_TRACE_SOUNDS;
  if (dir) for (const f of readdirSync(dir).filter((f) => f.endsWith(".sound.json"))) {
    it(`real: ${f}`, async () => { console.log(`TRACE ${f}`, JSON.stringify(await traced(JSON.parse(readFileSync(join(dir, f), "utf8"))))); });
  }
});
