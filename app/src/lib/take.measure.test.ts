// How well a take is put on the grid, measured on made-up performances: a
// known rhythm played with its onsets moved by a normal spread of so many
// milliseconds (the jitter), held 90 % of each note.  Prints a table
// (`npx vitest run src/lib/take.measure.test.ts`); the figures are in
// NOTES.md, "MIDI entry: step entry and recorded takes".  Made-up playing is
// a ceiling: a person's timing is not a normal spread round the beat.
import { describe, expect, it } from "vitest";
import { follow, gridOf, quantiseWithDoubts, type Options, type Played } from "./take";

function rng(seed: number) {
  let a = seed >>> 0;
  const next = () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const normal = () => Math.sqrt(-2 * Math.log(1 - next())) * Math.cos(2 * Math.PI * next());
  return { next, normal };
}

// rhythms of one beat, in quarters: the onsets and lengths
const STRAIGHT = [[1], [0.5, 0.5], [0.5, 0.25, 0.25], [0.25, 0.25, 0.5], [0.25, 0.25, 0.25, 0.25], [0.75, 0.25], [-1]];
const TRIPLET = [[1 / 3, 1 / 3, 1 / 3], [2 / 3, 1 / 3]];

type Truth = { at: number; length: number; triplet: boolean };

function piece(seed: number, bars: number, triplets: boolean): Truth[] {
  const r = rng(seed), out: Truth[] = [];
  for (let beat = 0; beat < bars * 4; beat++) {
    const three = triplets && r.next() < 0.3;
    const pick = three ? TRIPLET[Math.floor(r.next() * TRIPLET.length)] : STRAIGHT[Math.floor(r.next() * STRAIGHT.length)];
    let at = beat;
    for (const l of pick) { if (l > 0) out.push({ at, length: l, triplet: three }); at += Math.abs(l); }
  }
  return out;
}

/** Played: `secondsAt(q)` gives where quarter q falls in seconds. */
function play(truth: Truth[], secondsAt: (q: number) => number, jitter: number, seed: number): Played[] {
  const r = rng(seed * 7 + 1);
  return truth.map((n, k) => {
    const on = secondsAt(n.at) + (r.normal() * jitter) / 1000;
    return { key: 60 + (k % 12), on, off: on + (secondsAt(n.at + n.length) - secondsAt(n.at)) * 0.9, velocity: 80 };
  });
}

type Score = { notes: number; onsets: number; lengths: number; bars: number; barsRight: number; flagged: number; flaggedRight: number; wrongBars: number };

function score(truth: Truth[], played: Played[], grid: ReturnType<typeof gridOf>, o: Options, bars: number): Score {
  const q = quantiseWithDoubts(played, grid, o);
  const got = q.notes.map((n) => ({ at: n.at, length: n.length }));
  const near = (a: number, b: number) => Math.abs(a - b) < 1e-6;
  let onsets = 0, lengths = 0;
  for (const t of truth) {
    const g = got.find((x) => near(x.at, t.at));
    if (g) { onsets++; if (near(g.length, t.length)) lengths++; }
  }
  const flaggedBars = new Set(q.unsure.map((u) => u.bar));
  let barsRight = 0, flaggedRight = 0, wrongBars = 0, caught = 0;
  for (let b = 0; b < bars; b++) {
    const inT = truth.filter((t) => t.at >= b * 4 && t.at < b * 4 + 4), inG = got.filter((x) => x.at >= b * 4 && x.at < b * 4 + 4);
    const right = inT.length === inG.length && inT.every((t, k) => near(t.at, inG[k].at) && near(t.length, inG[k].length));
    if (right) { barsRight++; if (flaggedBars.has(b)) flaggedRight++; } else { wrongBars++; if (flaggedBars.has(b)) caught++; }
  }
  return { notes: truth.length, onsets, lengths, bars, barsRight, flagged: caught, flaggedRight, wrongBars };
}

function run(name: string, many: number, make: (seed: number) => { truth: Truth[]; played: Played[]; grid: ReturnType<typeof gridOf> }, o: Options) {
  const sum: Score = { notes: 0, onsets: 0, lengths: 0, bars: 0, barsRight: 0, flagged: 0, flaggedRight: 0, wrongBars: 0 };
  for (let seed = 1; seed <= many; seed++) {
    const { truth, played, grid } = make(seed);
    const s = score(truth, played, grid, o, 8);
    if (process.env.TAKE_DEBUG && name.includes(process.env.TAKE_DEBUG)) console.log(seed, s.onsets, s.notes, grid.slice(0, 8).map((g) => g.seconds.toFixed(2)).join(' '), grid[0].start.toFixed(3), played[0].on.toFixed(3));
    for (const k of Object.keys(sum) as (keyof Score)[]) sum[k] += s[k];
  }
  const pc = (a: number, b: number) => (b ? `${((100 * a) / b).toFixed(1)}%` : "-");
  console.log(`${name.padEnd(46)} onsets ${pc(sum.onsets, sum.notes).padStart(6)}  lengths ${pc(sum.lengths, sum.notes).padStart(6)}  bars right ${pc(sum.barsRight, sum.bars).padStart(6)}  wrong bars with a doubt ${sum.flagged}/${sum.wrongBars}  right bars with a doubt ${sum.flaggedRight}/${sum.barsRight}`);
  return sum;
}

const O: Options = { grid: 0.25, triplets: false, voices: 1, drums: false };
const BAR = { seconds: 2.4, quarters: 4, beat: 1 };            // 4/4 at 100
const steady = (q: number) => q * 0.6;

describe("putting made-up takes on the grid (printed)", () => {
  it("to a click: straight sixteenths, and triplets switched on, at five spreads of timing", () => {
    const out: Record<string, Score> = {};
    for (const jitter of [0, 10, 20, 30, 40]) {
      out[`s${jitter}`] = run(`click, straight, jitter ${jitter} ms`, 40, (seed) => {
        const truth = piece(seed, 8, false);
        return { truth, played: play(truth, steady, jitter, seed), grid: gridOf([BAR], 1, 10) };
      }, O);
    }
    for (const jitter of [0, 10, 20, 30]) {
      out[`t${jitter}`] = run(`click, triplets on, jitter ${jitter} ms`, 40, (seed) => {
        const truth = piece(seed + 100, 8, true);
        return { truth, played: play(truth, steady, jitter, seed), grid: gridOf([BAR], 1, 10) };
      }, { ...O, triplets: true });
    }
    expect(out.s10.onsets / out.s10.notes).toBeGreaterThan(0.97);
    expect(out.t10.onsets / out.t10.notes).toBeGreaterThan(0.9);
  });

  it("swung eighths, triplets off and on", () => {
    const swing = (seed: number) => {
      const truth: Truth[] = [];
      for (let b = 0; b < 32; b++) { truth.push({ at: b, length: 2 / 3, triplet: true }, { at: b + 2 / 3, length: 1 / 3, triplet: true }); }
      return { truth, played: play(truth, steady, 15, seed), grid: gridOf([BAR], 1, 10) };
    };
    run("swung eighths (2:1), triplets off, 15 ms", 20, swing, O);
    const on = run("swung eighths (2:1), triplets on, 15 ms", 20, swing, { ...O, triplets: true });
    expect(on.onsets / on.notes).toBeGreaterThan(0.9);
  });

  it("with no click, following the player", () => {
    const sets: [string, (q: number) => number][] = [
      ["steady at the piece's tempo", steady],
      ["steady, a sixth slower than the piece", (q) => q * 0.72],
      ["speeding up 10 % over 8 bars", (q) => { let t = 0; for (let k = 0; k < q; k += 1 / 48) t += (0.6 / (1 + (0.1 * k) / 32)) / 48; return t; }],
      ["rubato, tempo swaying 6 % every 2 bars", (q) => q * 0.6 + 0.6 * 0.06 * (8 / (2 * Math.PI)) * Math.sin((2 * Math.PI * q) / 8)],
    ];
    for (const [name, at] of sets) for (const jitter of [10, 20]) {
      run(`follow, ${name}, jitter ${jitter} ms`, 30, (seed) => {
        const truth = piece(seed + 300, 8, false);
        // the first note falls on the first beat: a beat of rest first would be no take
        if (truth[0].at !== 0) truth.unshift({ at: 0, length: 0.25, triplet: false });
        const played = play(truth, at, jitter, seed);
        return { truth, played, grid: follow(played, 0.6, [{ quarters: 4, beat: 1 }], 10) };
      }, O);
    }
  });
});
