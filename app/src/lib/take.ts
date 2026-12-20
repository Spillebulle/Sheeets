// A take played on a keyboard, put on a grid.  What comes in is the keys as
// they were played, in seconds on the take's own clock (the audio clock, less
// the delay the player was calibrated to); what goes out is notes at exact
// places in quarter notes from the first bar's start, in voices, with the
// beats to be written as triplets, and the bars where putting them on the grid
// was a close call, each with the other way to write it.  The writing itself
// is the editor's (`record` in `sheeets/record.py`), as one edit.
//
// Two ways to know where the beats are: a click the player follows (the bars'
// times are known), or the player's own playing (`follow`: no click, the
// tempo found from the notes, as Sibelius's Flexi-time does).
import { frac, type Frac } from "./select";

/** A key as it was played: when it went down and up, in seconds. */
export type Played = { key: number; on: number; off: number | null; velocity: number };

/** A bar of the take, laid end to end from its start: when it begins (s),
 *  how long it lasts (s), how many quarter notes it holds and its beat. */
export type GridBar = { start: number; seconds: number; quarters: number; beat: number;
  /** Where each beat after the first begins (s), when the bar's beats are not even (`follow`). */
  inner?: number[] };

export type Options = {
  /** The shortest place a note may begin at, in quarter notes (1/4: sixteenths). */
  grid: number;
  /** Beats may be written as triplets (eighth triplets of the beat). */
  triplets: boolean;
  /** Two voices where notes are held over others (or, on drums, feet apart from hands). */
  voices: 1 | 2;
  /** Drums: a note lasts until the next or the end of its beat, whatever was held. */
  drums: boolean;
  /** Keys written in the second voice on drums (the feet). */
  lower?: (key: number) => boolean;
};

export type Note = { at: number; length: number; layer: number; keys: number[] };
export type Unsure = { bar: number; why: string; said: string; notes: Note[]; tuplets: [number, number][] };
export type Quantised = { notes: Note[]; tuplets: [number, number][]; bars: number; length: number; unsure: Unsure[] };

const EPS = 1e-9;

// ---------------------------------------------------------------- the clock

/** Where in the take (quarter notes from its start) a second of it falls.
 *  Before the first bar and after the last the first's and the last's
 *  tempo go on. */
export function positionOf(grid: GridBar[], t: number): number {
  if (!grid.length) return 0;
  let offset = 0;
  for (let k = 0; k < grid.length; k++) {
    const g = grid[k];
    if (t < g.start + g.seconds || k === grid.length - 1) {
      if (g.inner?.length && t >= g.start && t < g.start + g.seconds) {
        const edges = [g.start, ...g.inner, g.start + g.seconds], n = edges.length - 1;
        let j = 0;
        while (j < n - 1 && t >= edges[j + 1]) j++;
        return offset + ((j + (t - edges[j]) / (edges[j + 1] - edges[j])) * g.quarters) / n;
      }
      return offset + ((t - g.start) / g.seconds) * g.quarters;
    }
    offset += g.quarters;
  }
  return offset;
}

/** The bars of a take, from bars of the piece as `sound` plays them
 *  ([seconds a bar lasts, quarters, beat]), `rate` faster, from second 0; the
 *  last goes on as long as asked. */
export function gridOf(bars: { seconds: number; quarters: number; beat: number }[], rate: number, many: number): GridBar[] {
  const out: GridBar[] = [];
  let at = 0;
  for (let k = 0; k < many; k++) {
    const b = bars[Math.min(k, bars.length - 1)];
    const seconds = b.seconds / rate;
    out.push({ start: at, seconds, quarters: b.quarters, beat: b.beat });
    at += seconds;
  }
  return out;
}

/** The beat counted in a time signature, in quarters: a dotted quarter in
 *  6/8, 9/8, 12/8, else the lower number's note (`streams.spell` counts so). */
export function beatOf(time: [number, number] | null): number {
  if (!time) return 1;
  if (time[1] === 8 && time[0] % 3 === 0 && time[0] > 3) return 1.5;
  return 4 / time[1];
}

// ------------------------------------------------------------ the beats found

/** Where the beats are when no click was heard: the first note is the first
 *  beat, the tempo starts at `beatSeconds` a beat and follows the playing,
 *  as a phase-locked loop does.  Each note within a sixth of a beat of the
 *  beat, its half or its thirds pulls the estimate: a note on a beat moves the
 *  beat towards it by `pull` of the miss, and every one bends the length of a
 *  beat by `bend` of the miss, spread over the beats since the last beat.
 *  Returns the bars as found (`bars`: each bar's quarters and beat). */
export function follow(played: Played[], beatSeconds: number, bars: { quarters: number; beat: number }[], many: number,
  how: { pull?: number; bend?: number; rounds?: number; grid?: number; beats?: boolean } = {}): GridBar[] {
  const ons = [...played].map((p) => p.on).sort((a, b) => a - b);
  // Several first guesses at the tempo, each followed through; the one whose
  // grid the notes fall nearest wins, a little against tempos far from the
  // piece's own.  One guess alone locked a few takes in thirty onto a tempo
  // three quarters of the real one.
  const guesses = [seedOf(ons, beatSeconds), ...[0.6, 0.7, 0.8, 0.9, 1, 1.12, 1.25, 1.4, 1.6].map((f) => beatSeconds * f)];
  let best: GridBar[] = [], cost = Infinity;
  for (const guess of guesses) {
    const found = followFrom(ons, guess, beatSeconds, bars, many, how);
    const c = missOf(ons, found, how.grid ?? 0.25) * (1 + 2 * Math.abs(Math.log(found[0].seconds / found[0].quarters * found[0].beat / beatSeconds)))
      + 0.01 * offBeats(ons, found, how.grid ?? 0.25);
    if (c < cost) { cost = c; best = found; }
  }
  return best;
}

/** How far off the beat the notes are, on average: 0 on a beat, 1/4 on its
 *  half, 1/2 on a quarter of it.  Steady quarters fit a grid where every one
 *  is a beat and a quarter as well as the true one; a reader counts beats. */
export function offBeats(ons: number[], bars: GridBar[], grid: number): number {
  if (!ons.length) return 0;
  return ons.reduce((sum, t) => {
    const p = Math.round(positionOf(bars, t) / grid) * grid, inside = ((p % 1) + 1) % 1;
    return sum + (inside < 1e-6 ? 0 : Math.abs(inside - 0.5) < 1e-6 ? 0.25 : 0.5);
  }, 0) / ons.length;
}

/** How far, in seconds, the notes fall from the grid of some bars: the root of the mean square. */
export function missOf(ons: number[], bars: GridBar[], grid: number): number {
  if (!ons.length) return 0;
  let sum = 0;
  for (const t of ons) {
    const x = positionOf(bars, t), p = Math.round(x / grid) * grid;
    let offset = 0, perQuarter = bars[0].seconds / bars[0].quarters;
    for (const g of bars) { if (x < offset + g.quarters) { perQuarter = g.seconds / g.quarters; break; } offset += g.quarters; }
    sum += ((x - p) * perQuarter) ** 2;
  }
  return Math.sqrt(sum / ons.length);
}

function followFrom(ons: number[], seed: number, beatSeconds: number, bars: { quarters: number; beat: number }[], many: number,
  how: { pull?: number; bend?: number; rounds?: number; grid?: number; beats?: boolean }): GridBar[] {
  const { pull = 0.6, bend = 0.25, rounds = 3, grid = 0.25 } = how;
  const first = ons[0] ?? 0;
  let beat = first, period = seed;
  const beats: number[] = [first];
  for (const t of ons.slice(1)) {
    const x = (t - beat) / period, whole = Math.floor(x);
    const near = [whole, whole + 1 / 3, whole + 0.5, whole + 2 / 3, whole + 1].reduce((a, c) => (Math.abs(c - x) < Math.abs(a - x) ? c : a));
    const miss = (x - near) * period;
    if (near <= 0 || Math.abs(miss) > period / (Number.isInteger(near) ? 4 : 6)) continue;   // between the places: says nothing of the beat
    period = Math.min(beatSeconds * 2.5, Math.max(beatSeconds / 2.5, period + (bend * miss) / Math.max(1, near)));
    if (Number.isInteger(near)) {
      for (let k = 1; k < near; k++) beats.push(beats[beats.length - 1] + (t - miss - beat) / near);
      beat = t - miss + pull * miss;
      beats.push(beat);
    }
  }
  // beats into bars, the last tempo going on past the last note
  let out: GridBar[] = [];
  let b = 0;
  for (let n = 0; n < many; n++) {
    const bar = bars[Math.min(n, bars.length - 1)], count = Math.max(1, Math.round(bar.quarters / bar.beat));
    while (beats.length <= b + count) beats.push(beats[beats.length - 1] + period);
    out.push({ start: beats[b], seconds: beats[b + count] - beats[b], quarters: bar.quarters, beat: bar.beat });
    b += count;
  }
  for (let k = 0; k < rounds; k++) out = refined(ons, out, grid);
  return how.beats === false ? out : byBeat(ons, out, grid);
}

/** The beats of each bar found again the way `refined` finds bars: a player
 *  slowing inside a bar and catching up in the next (rubato) puts its middle
 *  notes a sixteenth off a bar spaced evenly. */
export function byBeat(ons: number[], bars: GridBar[], grid: number): GridBar[] {
  const beats: GridBar[] = [], of: number[] = [];
  bars.forEach((g, k) => {
    const n = Math.max(1, Math.round(g.quarters / g.beat));
    for (let j = 0; j < n; j++) { beats.push({ start: g.start + (j * g.seconds) / n, seconds: g.seconds / n, quarters: g.quarters / n, beat: g.quarters / n }); of.push(k); }
  });
  const found = refined(ons, beats, grid, 1.5);
  if (found === beats) return bars;
  let b = 0;
  return bars.map((g) => {
    const n = Math.max(1, Math.round(g.quarters / g.beat)), mine = found.slice(b, b + n);
    b += n;
    const start = mine[0].start, end = mine[n - 1].start + mine[n - 1].seconds;
    return n > 1 ? { ...g, start, seconds: end - start, inner: mine.slice(1).map((x) => x.start) } : { ...g, start, seconds: end - start };
  });
}

/** The bars found again from where the notes fell on them: each note put on
 *  the grid of the bars as they are, and each bar's start and length fitted
 *  (least squares, time against place) to the notes of it and the bar either
 *  side.  Done a few times, as the places settle. */
export function refined(ons: number[], bars: GridBar[], grid: number, wide = 0.5): GridBar[] {
  if (ons.length < 4 || !bars.length) return bars;
  const starts: number[] = [];
  bars.reduce((at, g) => { starts.push(at); return at + g.quarters; }, 0);
  const pairs = ons.map((t) => {
    const x = positionOf(bars, t), p = Math.round(x / grid) * grid;
    return { p, t, miss: Math.abs(x - p) };
  }).filter((one) => one.miss < grid * 0.3);
  const fits = bars.map((g, k) => {
    const from = starts[k] - g.quarters * wide, to = starts[k] + g.quarters * (1 + wide);
    const here = pairs.filter((one) => one.p >= from && one.p < to);
    const ps = new Set(here.map((one) => one.p));
    if (here.length < 3 || ps.size < 2) return null;
    const mp = here.reduce((s, one) => s + one.p, 0) / here.length, mt = here.reduce((s, one) => s + one.t, 0) / here.length;
    const slope = here.reduce((s, one) => s + (one.p - mp) * (one.t - mt), 0) / here.reduce((s, one) => s + (one.p - mp) ** 2, 0);
    return slope > 0 ? (p: number) => mt + slope * (p - mp) : null;
  });
  // where each barline falls: the two bars beside it agreeing
  const lines = bars.map((g, k) => {
    const a = fits[k - 1], b = fits[k];
    if (a && b) return (a(starts[k]) + b(starts[k])) / 2;
    if (b) return b(starts[k]);
    if (a) return a(starts[k]);
    return g.start;
  });
  const last = bars[bars.length - 1], f = fits[fits.length - 1];
  lines.push(f ? f(starts[bars.length - 1] + last.quarters) : last.start + last.seconds);
  for (let k = 1; k < lines.length; k++) if (lines[k] <= lines[k - 1]) return bars;
  return bars.map((g, k) => ({ ...g, start: lines[k], seconds: lines[k + 1] - lines[k] }));
}

/** A first guess at a beat's length from the playing: the usual time between
 *  the first notes, or twice, half, three times ... it, whichever is nearest
 *  the piece's own beat; the piece's beat where none is within a sixth of
 *  two.  Without it a player a fifth slower than the piece was never caught
 *  (every note fell between the places the loop listens at). */
export function seedOf(ons: number[], beatSeconds: number): number {
  const gaps = ons.slice(1, 12).map((t, k) => t - ons[k]).filter((g) => g > 0.06).sort((a, b) => a - b);
  if (gaps.length < 3) return beatSeconds;
  const m = gaps[gaps.length >> 1];
  const best = [m / 4, m / 2, m, 2 * m, 4 * m].reduce((a, c) => (Math.abs(Math.log(c / beatSeconds)) < Math.abs(Math.log(a / beatSeconds)) ? c : a));
  return Math.abs(Math.log(best / beatSeconds)) < Math.log(1.7) ? best : beatSeconds;
}

// ------------------------------------------------------------- the grid

type Beat = { at: number; length: number; bar: number; triplet: boolean; unsure: string };

/** The beats of the take, with which way each is written. */
function beatsOf(grid: GridBar[]): Beat[] {
  const out: Beat[] = [];
  let offset = 0;
  grid.forEach((g, bar) => {
    const beat = g.beat > g.quarters ? g.quarters : g.beat;
    for (let at = 0; at < g.quarters - EPS; at += beat) out.push({ at: offset + at, length: Math.min(beat, g.quarters - at), bar, triplet: false, unsure: "" });
    offset += g.quarters;
  });
  return out;
}

const snapTo = (x: number, step: number, from: number) => from + Math.round((x - from) / step) * step;
const straightStep = (b: Beat, grid: number) => (b.length / grid) % 1 < EPS || (b.length / grid) % 1 > 1 - EPS ? grid : b.length / Math.max(1, Math.round(b.length / grid));
const stepOf = (b: Beat, grid: number) => (b.triplet ? b.length / 3 : straightStep(b, grid));
/** Whether a beat can hold eighth triplets at all: not a dotted beat (a
 *  6/8 beat is three already), not where the grid is coarser than its half. */
const canTriple = (b: Beat, grid: number) => Math.abs(b.length - 1.5) > EPS && grid <= b.length / 2 + EPS;

/** The beat a place falls in, where a place a hair before a beat is that beat's. */
function beatAt(beats: Beat[], x: number, grid: number): number {
  let low = 0, high = beats.length - 1;
  while (low < high) {
    const middle = (low + high + 1) >> 1;
    if (beats[middle].at <= x + Math.min(grid, beats[middle].length / 3) / 2) low = middle; else high = middle - 1;
  }
  return low;
}

/** A place put on the grid of the beat it is in. */
function snap(beats: Beat[], x: number, grid: number): number {
  const b = beats[beatAt(beats, x, grid)];
  return Math.max(0, snapTo(x, stepOf(b, grid), b.at));
}

const cost = (xs: number[], at: number, step: number) => xs.reduce((sum, x) => sum + (x - snapTo(x, step, at)) ** 2, 0);

/** Which beats are triplets, and where that was a close call. */
function decide(beats: Beat[], ons: number[], o: Options, flip: Set<number> = new Set()) {
  const inBeat = new Map<number, number[]>();
  for (const x of ons) { const k = beatAt(beats, x, o.grid); (inBeat.get(k) ?? inBeat.set(k, []).get(k)!).push(x); }
  for (const [k, xs] of inBeat) {
    const b = beats[k];
    if (!canTriple(b, o.grid)) continue;
    const straight = cost(xs, b.at, straightStep(b, o.grid)), three = cost(xs, b.at, b.length / 3);
    // does either way put a note anywhere but on the beat?
    const offBeat = (step: number) => xs.some((x) => Math.abs(snapTo(x, step, b.at) - b.at) > EPS && Math.abs(snapTo(x, step, b.at) - b.at - b.length) > EPS);
    if (!offBeat(b.length / 3)) continue;
    const better3 = three < straight * 0.5;
    b.triplet = o.triplets && better3;
    // a close call: the worse is not much worse, and the notes are not on the beat alone
    const ratio = Math.max(three, straight) / Math.max(Math.min(three, straight), 1e-6);
    const loose = Math.sqrt(Math.min(three, straight) / xs.length) > b.length * 0.04;
    if (o.triplets && ratio < 2.5 && loose && offBeat(straightStep(b, o.grid))) b.unsure = "triplet";
    else if (!o.triplets && better3 && ratio > 3) b.unsure = "played-triplet";
    if (flip.has(k) && b.unsure) b.triplet = !b.triplet;
  }
}

/** Put a take on the grid. */
export function quantise(played: Played[], grid: GridBar[], o: Options): Quantised {
  return quantiseWith(played, grid, o, new Set(), new Map());
}

function quantiseWith(played: Played[], grid: GridBar[], o: Options, flip: Set<number>, other: Map<number, number>): Quantised {
  const beats = beatsOf(grid);
  const total = grid.reduce((s, g) => s + g.quarters, 0);
  const keys = [...played].sort((a, b) => a.on - b.on || a.key - b.key);
  const ons = keys.map((p) => positionOf(grid, p.on));
  decide(beats, ons, o, flip);
  // where each note begins and ends on the grid; a note between two places a
  // close call, which the other way puts at the other place
  const between: { k: number; bar: number; at: number; alt: number }[] = [];
  const placed = keys.map((p, k) => {
    const x = ons[k], b = beats[beatAt(beats, x, o.grid)], step = stepOf(b, o.grid);
    let at = Math.max(0, snapTo(x, step, b.at));
    const off = x - at;
    if (Math.abs(off) > step * 0.3) {
      const alt = Math.max(0, at + Math.sign(off) * step);
      between.push({ k, bar: b.bar, at, alt });
      if (other.has(k)) at = alt;
    }
    const end = p.off === null ? null : snap(beats, positionOf(grid, p.off), o.grid);
    return { key: p.key, at, end, step };
  }).filter((n) => n.at < total - EPS);
  // chords: keys begun at one place
  const groups: { at: number; keys: { key: number; end: number | null }[] }[] = [];
  for (const n of placed.sort((a, b) => a.at - b.at)) {
    const last = groups[groups.length - 1];
    if (last && Math.abs(last.at - n.at) < EPS) { if (!last.keys.some((k) => k.key === n.key)) last.keys.push({ key: n.key, end: n.end }); }
    else groups.push({ at: n.at, keys: [{ key: n.key, end: n.end }] });
  }
  const notes: Note[] = [];
  const nextOnset = (k: number) => (k + 1 < groups.length ? groups[k + 1].at : total);
  const minimum = (at: number) => stepOf(beats[beatAt(beats, at, o.grid)], o.grid);
  const endOfBeat = (at: number) => { const b = beats[beatAt(beats, at, o.grid)]; return b.at + b.length; };
  const layerFree = [0, 0, 0];                      // where each voice is free from
  groups.forEach((g, k) => {
    const next = nextOnset(k);
    if (o.drums) {
      const length = Math.max(Math.min(next, endOfBeat(g.at) > g.at + EPS ? endOfBeat(g.at) : next) - g.at, minimum(g.at));
      const lower = o.voices === 2 && o.lower ? g.keys.filter((x) => o.lower!(x.key)).map((x) => x.key) : [];
      const upper = g.keys.map((x) => x.key).filter((x) => !lower.includes(x));
      if (upper.length) notes.push({ at: g.at, length: Math.min(length, next - g.at) || minimum(g.at), layer: 1, keys: upper });
      if (lower.length) notes.push({ at: g.at, length: Math.min(length, next - g.at) || minimum(g.at), layer: 2, keys: lower });
      return;
    }
    // how long each key was held, on the grid; held to the next note where it
    // was let go less than a grid place before it (legato)
    const lengths = g.keys.map((x) => {
      const held = x.end === null ? next - g.at : x.end - g.at;
      const own = Math.max(held, minimum(g.at));
      return own < next - g.at && next - g.at - own <= minimum(g.at) + EPS ? next - g.at : own;
    });
    if (o.voices === 2) {
      const longer = g.keys.filter((_, j) => lengths[j] >= next - g.at + 1 - EPS && layerFree[2] <= g.at + EPS && k + 1 < groups.length);
      if (longer.length && longer.length < g.keys.length) {
        const held = Math.max(...g.keys.map((x, j) => (longer.includes(x) ? lengths[j] : 0)));
        const layer2 = Math.min(held, total - g.at);
        notes.push({ at: g.at, length: layer2, layer: 2, keys: longer.map((x) => x.key) });
        layerFree[2] = g.at + layer2;
        const rest = g.keys.map((x, j) => ({ x, j })).filter(({ x }) => !longer.includes(x));
        notes.push({ at: g.at, length: Math.min(Math.max(...rest.map(({ j }) => lengths[j])), next - g.at), layer: 1, keys: rest.map(({ x }) => x.key) });
        return;
      }
    }
    notes.push({ at: g.at, length: Math.min(Math.max(...lengths), next - g.at), layer: 1, keys: g.keys.map((x) => x.key) });
  });
  // a note in the second voice is not cut by the first's
  for (const n of notes) n.length = Math.min(n.length, total - n.at);
  // triplets where a note or its end is on a third of the beat
  const tuplets: [number, number][] = [];
  beats.forEach((b) => {
    if (!b.triplet) return;
    const thirds = notes.some((n) => [n.at, n.at + n.length].some((x) => x > b.at + EPS && x < b.at + b.length - EPS));
    if (thirds) tuplets.push([b.at, b.length]);
    else b.triplet = false;
  });
  // whole bars, from the first to the one the last note ends in
  const lastEnd = notes.reduce((m, n) => Math.max(m, n.at + n.length), 0);
  let bars = 0, length = 0;
  for (const g of grid) { if (length >= lastEnd - EPS && bars) break; length += g.quarters; bars++; }
  // the close calls, by bar
  const unsure: Unsure[] = [];
  const said = new Map<number, string[]>();
  beats.forEach((b, k) => {
    if (b.bar >= bars) return;
    if (b.unsure === "triplet") (said.get(b.bar) ?? said.set(b.bar, []).get(b.bar)!).push(`beat ${beatNumber(beats, k)} could be ${b.triplet ? "straight" : "a triplet"}`);
    if (b.unsure === "played-triplet") (said.get(b.bar) ?? said.set(b.bar, []).get(b.bar)!).push(`beat ${beatNumber(beats, k)} was played as a triplet and written straight, as triplets are off`);
  });
  for (const w of between) if (w.bar < bars) (said.get(w.bar) ?? said.set(w.bar, []).get(w.bar)!).push(`a note was played between two places of the grid`);
  for (const [bar, why] of [...said].sort((a, b) => a[0] - b[0])) unsure.push({ bar, why: unique(why).join("; "), said: "", notes: [], tuplets: [] });
  return { notes: notes.sort((a, b) => a.at - b.at || a.layer - b.layer), tuplets, bars, length, unsure };
}

function beatNumber(beats: Beat[], k: number): number {
  let n = 1;
  for (let j = k - 1; j >= 0 && beats[j].bar === beats[k].bar; j--) n++;
  return n;
}
const unique = (list: string[]) => [...new Set(list)];

/** A take on the grid, with each bar that was a close call written the other
 *  way as well (its notes and triplets, from the bar's start). */
export function quantiseWithDoubts(played: Played[], grid: GridBar[], o: Options): Quantised {
  const main = quantise(played, grid, o);
  if (!main.unsure.length) return main;
  const beats = beatsOf(grid);
  const ons = [...played].sort((a, b) => a.on - b.on || a.key - b.key).map((p) => positionOf(grid, p.on));
  decide(beats, ons, o);
  const starts: number[] = [];
  grid.reduce((at, g) => { starts.push(at); return at + g.quarters; }, 0);
  for (const u of main.unsure) {
    const flip = new Set(beats.map((b, k) => (b.bar === u.bar && b.unsure === "triplet" ? k : -1)).filter((k) => k >= 0));
    const others = new Map<number, number>();
    ons.forEach((x, k) => { const b = beats[beatAt(beats, x, o.grid)]; if (b.bar === u.bar) others.set(k, 1); });
    const flipped = quantiseWith(played, grid, o, flip, others);
    const from = starts[u.bar], to = from + grid[u.bar].quarters;
    u.notes = flipped.notes.filter((n) => n.at >= from - EPS && n.at < to - EPS).map((n) => ({ ...n, at: n.at - from, length: Math.min(n.length, to - n.at) }));
    u.tuplets = flipped.tuplets.filter(([at]) => at >= from - EPS && at < to - EPS).map(([at, l]) => [at - from, l]);
    const triplets = [...flip].length ? (beats.filter((b, k) => flip.has(k)).some((b) => b.triplet) ? "straight" : "as triplets") : "";
    u.said = [triplets && `beats written ${triplets}`, others.size ? "notes at their other places" : ""].filter(Boolean).join(", ") || "the other way";
    if (same(u.notes, main.notes.filter((n) => n.at >= from - EPS && n.at < to - EPS).map((n) => ({ ...n, at: n.at - from, length: Math.min(n.length, to - n.at) })))) u.said = "";
  }
  main.unsure = main.unsure.filter((u) => u.said);
  return main;
}

const same = (a: Note[], b: Note[]) => a.length === b.length && a.every((n, k) => Math.abs(n.at - b[k].at) < EPS && Math.abs(n.length - b[k].length) < EPS && n.keys.join() === b[k].keys.join());

// ------------------------------------------------------------ to an edit

/** A number of quarter notes as the editor writes one ("3/2"): exact for the
 *  grids used here (sixty-fourths and thirds of a beat). */
export function exact(x: number): string {
  const f = frac(Math.round(x * 192), 192);
  return f[1] === 1 ? String(f[0]) : `${f[0]}/${f[1]}`;
}

export type Pitch = [step: string, octave: number, alter: number | null, head: string | null];

/** The `record` operation for a take on a staff, from a bar's start. */
export function recordOp(q: Pick<Quantised, "notes" | "tuplets" | "length">, where: { part: string; measure: number; staff: number },
  write: (key: number) => Pitch | null, bars: GridBar[], unsure: Unsure[] = []): Record<string, unknown> {
  const notes = (list: Note[]) => list.map((n) => [exact(n.at), exact(n.length), n.layer, n.keys.map(write).filter((p): p is Pitch => !!p)] as const)
    .filter((n) => n[3].length)
    .map((n) => [n[0], n[1], n[2], dedupe(n[3])]);
  const layers = [...new Set([1, ...q.notes.map((n) => n.layer)])].sort();
  return {
    op: "record", part: where.part, measure: where.measure, staff: where.staff, onset: "0", length: exact(q.length), layers,
    notes: notes(q.notes), tuplets: q.tuplets.map(([a, l]) => [exact(a), exact(l)]),
    ...(unsure.length ? { unsure: unsure.map((u) => ({ bar: u.bar, why: u.why, said: u.said, other: {
      staff: where.staff, onset: "0", length: exact(bars[u.bar]?.quarters ?? 4), layers,
      notes: notes(u.notes), tuplets: u.tuplets.map(([a, l]) => [exact(a), exact(l)]) } })) } : {}),
  };
}
/** Two keys that spell the same (one key twice, a drum mapped from two keys) are one. */
function dedupe(list: Pitch[]): Pitch[] {
  const seen = new Set<string>();
  return list.filter((p) => { const k = `${p[0]}${p[1]}${p[2] ?? ""}`; if (seen.has(k)) return false; seen.add(k); return true; });
}
