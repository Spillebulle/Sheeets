// The recordings a piece is played with (made by `tools/make_sounds.py`,
// fetched and kept by `soundfiles.ts`): which of them a note is, and having
// them ready.  A sound's recordings come in parts, each a file of its own
// (the takes of a note or a few neighbouring notes of one layer), and only the
// parts a piece's notes choose are fetched and decoded, and of each clip only
// as much as is played (2026-12-23: decoded, the whole set is 8.2 GB and one
// dense orchestral piece's sounds 1.1 GB).
import type { Sound } from "./player";
import type { Shaping } from "./voices";
import { keptShas, onFetching, soundBytes } from "./soundfiles";

/** Where it lies in the sound's whole file, for how hard a stroke it is (0 to
 *  127), whether it goes on (a roll, a blown note), its pitch, and how much to
 *  turn it up. */
export type Clip = [at: number, length: number, level: number, held: 0 | 1, pitch: number | null, gain: number];
/** A file of some of a sound's clips: its sha256 (what it is fetched by), its
 *  bytes, and where each clip starts in it: [clip's place in `clips`, second]. */
export type Part = [sum: string, bytes: number, clips: [number, number][]];
/** `sum`, `bytes`: the sound's whole file (the measuring tools read it; a
 *  device fetches only `parts`); `channels`: 1 or 2. */
export type Recorded = { sum: string; bytes?: number; channels?: number; release: number; ring?: number; clips: Clip[]; parts?: Part[] };
export type Recordings = { sounds: Record<string, Recorded>; like: Record<string, [string, number]> };

/** The recording a name stands for, and how many half tones off it is. */
export function named(all: Recordings, name: string): { key: string; off: number } | null {
  if (all.sounds[name]) return { key: name, off: 0 };
  const like = all.like[name];
  return like ? { key: like[0], off: like[1] } : null;
}

/** Every recording a piece asks for. */
export function wantedBy(all: Recordings, sound: Pick<Sound, "notes" | "strokes" | "rolls">): string[] {
  const names = new Set<string>();
  for (const n of sound.notes) names.add(n[5]);
  for (const s of sound.strokes) names.add(s[1]);
  for (const r of sound.rolls) names.add(r[2]);
  return [...new Set([...names].map((n) => named(all, n)?.key).filter((k): k is string => !!k))];
}

/** Those of one layer and one pitch: the layer nearest to how loud it is, and
 *  of that the nearest pitch. */
export function choose(clips: Clip[], held: boolean, level: number, pitch: number | null): Clip[] {
  const of = clips.filter((c) => !!c[3] === held);
  if (!of.length) return [];
  const layer = of.reduce((best, c) => (Math.abs(c[2] - level) < Math.abs(best - level) ? c[2] : best), of[0][2]);
  const there = of.filter((c) => c[2] === layer);
  if (pitch === null) return there;
  const near = there.reduce((best, c) => (Math.abs(c[4]! - pitch) < Math.abs(best - pitch) ? c[4]! : best), there[0][4]!);
  return there.filter((c) => Math.abs(c[4]! - near) < 0.5);
}

// No other recording is put between a note's own strokes: the next pitch's
// recording, every other stroke, was heard as another instrument (the owner,
// glockenspiel and celesta, 0.8.0; `tools/sound_alternation.py` measured its
// strokes up to 8 half tones apart in brightness).  Only takes of the same
// note from the same session are chosen among, at random (`choose`, `Voices.take`).

/** The layers under and over a level, and how much of the upper. */
export function layers(clips: Clip[], level: number): { low: number; high: number; share: number } {
  const all = [...new Set(clips.filter((c) => c[3]).map((c) => c[2]))].sort((a, b) => a - b);
  const high = all.find((l) => l >= level) ?? all[all.length - 1], low = [...all].reverse().find((l) => l <= level) ?? all[0];
  return { low, high, share: high === low ? 0 : (level - low) / (high - low) };
}

/** A recording that goes on for longer than it is: the stretches of it that
 *  are played, each fading into the next.  [when, from where in it, for how
 *  long], in seconds of the recording. */
export function stretches(length: number, long: number, fade = 0.22): [when: number, from: number, lasts: number][] {
  if (long <= length || length < 4 * fade) return [[0, 0, Math.min(length, Math.max(long, 0.05))]];
  const out: [number, number, number][] = [[0, 0, length]], from = Math.min(0.35 * length, 1.2);
  for (let over = length; over < long;) {
    const lasts = Math.min(length - from, long - over + fade);
    out.push([over - fade, from, lasts]);
    over += lasts - fade;
    if (lasts <= fade + 0.01) break;
  }
  return out;
}

/** Its clips as the shaping of a part leaves them: the layers it mutes left
 *  out, unless that is all of them (`Voices.shaped`). */
export function shapedClips(clips: Clip[], s: Shaping | null | undefined): Clip[] {
  if (!s?.muted.length) return clips;
  const levels = [...new Set(clips.map((c) => c[2]))], left = levels.filter((l) => !s.muted.includes(l));
  const keep = new Set(left.length ? left : levels);
  return clips.filter((c) => keep.has(c[2]));
}

// ------------------------------------------------------- what a piece plays

/** Of every sound a piece plays, the clips it plays and how much of each (in
 *  seconds of the recording; Infinity: all of it), and the first second of
 *  the piece each is played at.  As `Voices` plays them (`tone`, `stroke`,
 *  `roll`): a struck note is let go after its length, its `ring` and its
 *  release; a held note after its length and twice its release, or is all
 *  of it where it is looped; a stroke rings out whole.  `rate`: how fast the
 *  piece goes (a slower one holds its notes longer). */
export type Needs = Map<string, Map<Clip, [seconds: number, first: number]>>;
const MARGIN = 0.03;

export function needsOf(all: Recordings, sound: Pick<Sound, "notes" | "strokes" | "rolls">, rate = 1, shaping?: (part: number) => Shaping | null): Needs {
  const out: Needs = new Map();
  const add = (key: string, clip: Clip, seconds: number, first: number) => {
    let of = out.get(key);
    if (!of) out.set(key, (of = new Map()));
    const was = of.get(clip), want = Math.min(seconds + MARGIN, Infinity);
    of.set(clip, was ? [Math.max(was[0], want), Math.min(was[1], first)] : [want, first]);
  };
  const found = (what: string, part: number) => {
    const n = named(all, what), is = n && all.sounds[n.key];
    if (!n || !is) return null;
    const s = shaping?.(part) ?? null;
    return { key: n.key, off: n.off, clips: shapedClips(is.clips, s), release: s?.release ?? is.release, ring: is.ring ?? 0 };
  };
  const tone = (what: string, t: number, length: number, pitch: number, level: number, part: number) => {
    const r = found(what, part);
    if (!r) return;
    const hit = choose(r.clips, false, level, pitch), held = hit.length ? [] : choose(r.clips, true, level, pitch);
    for (const c of hit) add(r.key, c, (length + r.ring + r.release * 1.8) * 2 ** ((pitch + r.off - c[4]!) / 12), t);
    for (const c of held) {
      const speed = 2 ** ((pitch + r.off - c[4]!) / 12), long = (length + r.release * 2) * speed;
      add(r.key, c, long > c[1] && c[1] >= 4 * 0.22 ? Infinity : Math.max(long, 0.05), t);
    }
  };
  const stroke = (what: string, t: number, level: number, part: number) => {
    const r = found(what, part);
    if (r) for (const c of choose(r.clips, false, level, null)) add(r.key, c, Infinity, t);
  };
  for (const [t, length, pitch, level, part, what] of sound.notes) tone(what, t, length / rate, pitch, level, part);
  for (const [t, what, level, part] of sound.strokes) stroke(what, t, level, part);
  for (const [t, length, what, pitch, levels, part, shift, hand] of sound.rolls) {
    const r = found(what, part), can = r?.clips.filter((c) => c[3]) ?? [], long = length / rate;
    if (!r || !can.length) {
      for (const [after, level] of rollStrokes(long, levels.map(([a, l]) => [a / rate, l]), hand)) {
        if (pitch === null) stroke(what, t + after, level, part);
        else tone(what, t + after, long / Math.max(1, Math.round(long * 13)), pitch, level, part);
      }
      continue;
    }
    const at = levels.map(([, l]) => l), ends = [...new Set([Math.min(...at), Math.max(...at)].flatMap((l) => { const { low, high } = layers(can, l); return [low, high]; }))].sort((a, b) => a - b);
    for (const layer of [...new Set(can.map((c) => c[2]))].filter((l) => l >= ends[0] && l <= ends[ends.length - 1])) {
      for (const c of choose(can, true, layer, pitch)) {
        const speed = 2 ** (((pitch === null ? shift : pitch - c[4]!) + r.off) / 12), go = (long + r.release * 2) * speed;
        add(r.key, c, go > c[1] && c[1] >= 4 * 0.22 ? Infinity : Math.max(go, 0.05), t);
      }
    }
  }
  return out;
}

// (`voices.struck` and `levelAt`, here so as not to load the voices to count what a piece needs)
function rollStrokes(length: number, levels: [number, number][], hand: number): [number, number][] {
  const at = (when: number) => {
    let k = 0;
    while (k + 1 < levels.length && levels[k + 1][0] <= when) k++;
    const [t, low] = levels[k], next = levels[k + 1];
    return next ? low + ((next[1] - low) * Math.max(0, when - t)) / Math.max(0.001, next[0] - t) : low;
  };
  const times = Math.max(1, Math.round(length * 13)), each = length / times;
  return Array.from({ length: times }, (_, k) => [(k + hand) * each, Math.max(6, at(k * each) - (k ? 5 : 0))]);
}

/** A sound's parts; a sound listed before it had any is one part, its whole file. */
export function partsOf(is: Recorded): Part[] {
  return is.parts ?? [[is.sum, is.bytes ?? 0, is.clips.map((c, k) => [k, c[0]] as [number, number])]];
}

const where = new WeakMap<Recorded, { part: Int32Array; at: Float64Array; index: Map<Clip, number> }>();
/** Which part each clip is in, and where in it. */
function mapOf(is: Recorded) {
  let m = where.get(is);
  if (!m) {
    const part = new Int32Array(is.clips.length).fill(-1), at = new Float64Array(is.clips.length), index = new Map<Clip, number>();
    is.clips.forEach((c, k) => index.set(c, k));
    partsOf(is).forEach(([, , clips], n) => { for (const [k, s] of clips) { part[k] = n; at[k] = s; } });
    where.set(is, (m = { part, at, index }));
  }
  return m;
}

/** The parts of the sounds a piece plays that its notes choose, each with
 *  its sound's name: what the offline copy fetches ahead. */
export function partsWantedBy(all: Recordings, sound: Pick<Sound, "notes" | "strokes" | "rolls">): { key: string; sha: string; bytes: number }[] {
  const out = new Map<string, { key: string; sha: string; bytes: number }>();
  for (const [key, clips] of needsOf(all, sound)) {
    const is = all.sounds[key], m = mapOf(is), parts = partsOf(is);
    for (const clip of clips.keys()) {
      const p = parts[m.part[m.index.get(clip)!]];
      if (p) out.set(p[0], { key, sha: p[0], bytes: p[1] });
    }
  }
  return [...out.values()];
}

// --------------------------------------------------------------- having them

/** Where a clip lies in what is decoded, and how much of it is there. */
export type Place = { buffer: AudioBuffer; at: number; length: number };

// Each part decoded is kept as one buffer of the clips wanted from it, each
// only as long as it is played (`needsOf`), the last used kept longest, under
// `MOST` bytes; the parts a piece being played wants are let go last.
// `at`: clip -> [where, how long, whether that is all of it]
type Held = { key: string; sha: string; buffer: AudioBuffer; at: Map<number, [number, number, boolean]>; bytes: number; used: number };
const held = new Map<string, Held>();
const coming = new Map<string, Promise<Held | null>>();
/** Bytes of decoded sound kept at most (float32, every channel), as far as
 *  what is being played lets it. */
let MOST = 300e6;
/** For tests: another limit. */
export function setMost(bytes: number): void { MOST = bytes; }
/** Parts fetched and decoded at once. */
const AT_ONCE = 3;
let tick = 0;
const wanted = new Map<string, Map<number, number>>();   // the piece's: part sha -> clip -> seconds
let recordings: Promise<Recordings> | null = null;

export const listed = (): Promise<Recordings> => (recordings ??= import("./sounds.json").then((m) => (m.default ?? m) as unknown as Recordings));
/** For tests: another list of recordings (null: the app's own). */
export function setListed(all: Recordings | null): void { recordings = all && Promise.resolve(all); }

/** Where a clip of a sound is in what is decoded, if it is. */
export function placeOf(all: Recordings, key: string, clip: Clip): Place | null {
  const is = all.sounds[key];
  if (!is) return null;
  const m = mapOf(is), k = m.index.get(clip);
  if (k === undefined) return null;
  const part = partsOf(is)[m.part[k]], h = part && held.get(part[0]), at = h?.at.get(k);
  if (!h || !at) return null;
  h.used = ++tick;
  return { buffer: h.buffer, at: at[0], length: at[1] };
}

/** Whether anything of a sound is decoded. */
export function anyHad(all: Recordings, key: string): boolean {
  const is = all.sounds[key];
  return !!is && partsOf(is).some((p) => held.has(p[0]));
}

/** Decoded bytes kept now, and in how many parts (for measuring). */
export function holding(): { bytes: number; parts: number; wanted: number } {
  let bytes = 0;
  for (const h of held.values()) bytes += h.bytes;
  return { bytes, parts: held.size, wanted: wanted.size };
}

/** When nothing is queued or being decoded (for measuring). */
export async function settled(): Promise<void> {
  while (queue.length || running || coming.size) await Promise.all([...coming.values()]);
}

/** For tests: let go of everything decoded. */
export function forgetHeld(): void { held.clear(); coming.clear(); wanted.clear(); queue.length = 0; running = 0; decoder = null; }

function keepUnder() {
  let total = 0;
  for (const h of held.values()) total += h.bytes;
  if (total <= MOST) return;
  for (const h of [...held.values()].sort((a, b) => a.used - b.used)) {
    if (total <= MOST) break;
    if (wanted.has(h.sha)) continue;
    held.delete(h.sha);
    total -= h.bytes;
  }
}

let decoder: { rate: number; c: BaseAudioContext } | null = null;
const decoding = (rate: number) => (decoder?.rate === rate ? decoder.c : (decoder = { rate, c: new OfflineAudioContext(1, 1, rate) }).c);

/** A part fetched (or read from this device), decoded at the context's rate
 *  (lossless: every sample as it was made, no lower rate to save memory, as
 *  0.8's `thin` had), and of it kept only what `want` asks for: clip ->
 *  seconds (Infinity: all of it). */
async function decoded(key: string, part: Part, want: Map<number, number>, rate: number): Promise<Held | null> {
  try {
    const bytes = await soundBytes(key, part[0], part[1]);
    if (!bytes) return null;
    const c = decoding(rate), whole = await c.decodeAudioData(bytes), end = whole.length / whole.sampleRate;
    const starts = part[2].map(([, s]) => s).concat(end);
    // each clip's room in the file: to the next one's start, less the silence after it
    const spans = part[2].map(([k, s], n) => [k, s, Math.min(want.get(k) ?? 0, Math.max(0, starts[n + 1] - s))] as [number, number, number]).filter((x) => x[2] > 0);
    const kept = spans.reduce((sum, [, , n]) => sum + n, 0);
    const at = new Map<number, [number, number, boolean]>();
    let buffer = whole;
    // most of it wanted: kept as it is, every clip whole
    if (kept > 0.8 * end) part[2].forEach(([k, s], n) => at.set(k, [s, Math.max(0, starts[n + 1] - s), true]));
    else {
      // only what is played, end to end, a little silence between
      const r = whole.sampleRate, pad = 64, lengths = spans.map(([, , n]) => Math.ceil(n * r));
      buffer = c.createBuffer(whole.numberOfChannels, Math.max(1, lengths.reduce((a, n) => a + n + pad, 0)), r);
      for (let ch = 0; ch < whole.numberOfChannels; ch++) {
        const from = whole.getChannelData(ch), to = buffer.getChannelData(ch);
        let o = 0;
        spans.forEach(([, s], n) => { const a = Math.round(s * r); to.set(from.subarray(a, Math.min(from.length, a + lengths[n])), o); o += lengths[n] + pad; });
      }
      let o = 0;
      spans.forEach(([k, s, n2], n) => { at.set(k, [o / r, lengths[n] / r, n2 >= starts[part[2].findIndex(([c]) => c === k) + 1] - s - 1e-6]); o += lengths[n] + pad; });
    }
    return { key, sha: part[0], buffer, at, bytes: buffer.length * buffer.numberOfChannels * 4, used: ++tick };
  } catch { return null; }
}

// What is to be fetched and decoded, first first: a part, the clips it is
// wanted for, and who waits for it.
type Job = { key: string; part: Part; want: Map<number, number>; rate: number; done: ((h: Held | null) => void)[] };
const queue: Job[] = [];
let running = 0;

function pump() {
  while (running < AT_ONCE && queue.length) {
    const job = queue.shift()!;
    running++;
    const sha = job.part[0];
    const going = decoded(job.key, job.part, job.want, job.rate).then((h) => {
      if (h) { held.set(sha, h); keepUnder(); }
      return h;
    }).finally(() => { coming.delete(sha); running--; pump(); });
    coming.set(sha, going);
    going.then((h) => job.done.forEach((d) => d(h)));
  }
}

/** Have some clips of a part decoded: at once if they are, else queued
 *  (`first`: before what is queued). */
function have(all: Recordings, key: string, part: Part, want: Map<number, number>, rate: number, first = false): Promise<unknown> | null {
  const h = held.get(part[0]);
  if (h && enough(h, want)) { h.used = ++tick; return null; }
  const merged = new Map(want);
  if (h) for (const [k, [, n, all]] of h.at) merged.set(k, Math.max(all ? Infinity : n, merged.get(k) ?? 0));
  const queued = queue.find((j) => j.part[0] === part[0]);
  if (queued) {
    for (const [k, n] of merged) queued.want.set(k, Math.max(n, queued.want.get(k) ?? 0));
    if (first) { queue.splice(queue.indexOf(queued), 1); queue.unshift(queued); }
    return new Promise((done) => queued.done.push(done));
  }
  const going = coming.get(part[0]);
  return new Promise((done) => {
    const job: Job = { key, part, want: merged, rate, done: [done] };
    // one being decoded already: this again after it, for what it lacks
    const add = () => { if (first) queue.unshift(job); else queue.push(job); pump(); };
    if (going) going.then(() => { const now = held.get(part[0]); if (now && enough(now, want)) done(now); else add(); });
    else add();
  });
}

// whether what is decoded of a part holds as much of each clip as is wanted
const enough = (h: Held, want: Map<number, number>) => [...want].every(([k, n]) => { const a = h.at.get(k); return !!a && (a[2] || a[1] >= n - 1e-6); });

// The owner, 2026-12-23: "I never want to hear the wrong sound, it should
// then show "Downloading..." with a progress bar instead."  So nothing plays
// in a recording's place while it is on its way: a piece starts once every
// part it plays is decoded, an instrument is played live once all its parts
// are on the device, and a key whose part is on the device but not decoded
// yet sounds a moment late, never with another recording.

/** How far getting something ready is: bytes of its parts' files had of all,
 *  and the sounds of it that could not be had. */
export type Having = { got: number; total: number; missing: string[] };

/** A batch of parts being had, as `Having` for whoever shows it. */
function tracker(parts: { key: string; part: Part }[], told?: (h: Having) => void) {
  const total = parts.reduce((a, p) => a + p.part[1], 0), done = new Set<string>(), missing = new Set<string>();
  const now = new Map<string, number>();
  let last = 0;
  const say = (force = false) => {
    if (!told || (!force && performance.now() - last < 100)) return;
    last = performance.now();
    let got = 0;
    for (const p of parts) got += done.has(p.part[0]) ? p.part[1] : Math.min(p.part[1], now.get(p.part[0]) ?? 0);
    told({ got, total, missing: [...missing] });
  };
  const stop = told ? onFetching((list) => { for (const f of list) now.set(f.sha, f.got); say(); }) : () => {};
  return {
    one: (sha: string, key: string, ok: boolean) => { done.add(sha); if (!ok) missing.add(key); say(); },
    end: (): Having => { stop(); const h = { got: total, total, missing: [...missing] }; told?.(h); return h; },
  };
}

/** Get what a piece needs before it is played: every part its notes play,
 *  decoded, each clip as long as it is played (`needsOf`), the first played
 *  first.  `adding`: more for the same piece (a part played otherwise), else
 *  what the piece before wanted may be let go.  `told`: how far it is.  The
 *  sounds that could not be had are in what is returned; the player plays
 *  nothing in their place (`Listen` does not start). */
export async function prepare(sound: Sound, rate: number, o: { from?: number; speed?: number; shaping?: (part: number) => Shaping | null; adding?: boolean; told?: (h: Having) => void } = {}): Promise<Recordings & { missing?: string[] }> {
  const all = await listed();
  if (!o.adding) {
    wanted.clear();
    // what was queued for the piece before is not wanted now
    for (const j of queue.splice(0)) j.done.forEach((d) => d(null));
  }
  const from = o.from ?? 0, jobs: { first: number; key: string; part: Part; want: Map<number, number> }[] = [];
  for (const [key, clips] of needsOf(all, sound, o.speed ?? 1, o.shaping)) {
    const is = all.sounds[key], m = mapOf(is), parts = partsOf(is), by = new Map<number, { want: Map<number, number>; first: number }>();
    for (const [clip, [seconds, first]] of clips) {
      const k = m.index.get(clip)!, n = m.part[k];
      if (n < 0) continue;
      const one = by.get(n) ?? { want: new Map(), first: Infinity };
      one.want.set(k, Math.max(seconds, one.want.get(k) ?? 0));
      // a part played only before where the piece starts comes last
      one.first = Math.min(one.first, first >= from - 1e-6 ? first - from : 1e6 + first);
      by.set(n, one);
    }
    for (const [n, { want, first }] of by) {
      const sha = parts[n][0], w = wanted.get(sha) ?? new Map<number, number>();
      for (const [k, s] of want) w.set(k, Math.max(s, w.get(k) ?? 0));
      wanted.set(sha, w);
      jobs.push({ first, key, part: parts[n], want });
    }
  }
  jobs.sort((a, b) => a.first - b.first);
  const t = tracker(jobs, o.told);
  await Promise.all(jobs.map((j) => {
    const w = have(all, j.key, j.part, j.want, rate);
    if (!w) { t.one(j.part[0], j.key, true); return null; }
    return w.then((h) => t.one(j.part[0], j.key, !!h && enough(h as Held, j.want)));
  }));
  return { ...all, missing: t.end().missing };
}

/** Get the recordings of some names, to play live: every part of them on this
 *  device first (`told`: how far; keys are not played until then), then the
 *  nearest to a middling key and touch decoded, `soon` bytes before it
 *  resolves and up to `ahead` bytes after; any other
 *  key is decoded when it is pressed (`whenPlaced`).  The sounds that could
 *  not be had are in what is returned. */
export async function prepareNames(names: string[], rate: number, told?: (h: Having) => void, ahead = 96e6, soon = 16e6): Promise<Recordings & { missing?: string[] }> {
  const all = await listed(), keys = [...new Set(names.map((n) => named(all, n)?.key).filter((k): k is string => !!k))];
  const parts = keys.flatMap((key) => partsOf(all.sounds[key]).map((part) => ({ key, part })));
  const t = tracker(parts, told), here = await keptShas();
  const left = parts.filter((p) => { if (!here.has(p.part[0]) && !held.has(p.part[0])) return true; t.one(p.part[0], p.key, true); return false; });
  // fetched three at a time, kept on the device; not decoded here
  await Promise.all(Array.from({ length: AT_ONCE }, async () => {
    for (let p = left.shift(); p; p = left.shift()) t.one(p.part[0], p.key, !!(await soundBytes(p.key, p.part[0], p.part[1])));
  }));
  const missing = t.end().missing;
  const jobs = parts.filter((p) => !missing.includes(p.key)).map(({ key, part }) => {
    const is = all.sounds[key], ch = is.channels ?? 1;
    const score = Math.min(...part[2].map(([k]) => { const c = is.clips[k]; return Math.abs(c[2] - 90) / 30 + (c[4] === null ? 0 : Math.abs(c[4] - 60) / 12); }));
    return { key, part, score, bytes: part[2].reduce((sum, [k]) => sum + is.clips[k][1] * rate * ch * 4, 0) };
  }).sort((a, b) => a.score - b.score);
  // the nearest decoded before it may be played (about `soon` bytes), more after
  let total = 0;
  const first: Promise<unknown>[] = [];
  for (const j of jobs) {
    total += j.bytes;
    if (total > Math.min(ahead, MOST * 0.7)) break;
    const w = have(all, j.key, j.part, new Map(j.part[2].map(([k]) => [k, Infinity])), rate);
    if (w && total <= soon) first.push(w);
  }
  await Promise.all(first);
  return { ...all, missing };
}

/** A clip of a part not decoded yet (a key pressed live): its part decoded
 *  first of all, whole; resolves when the clip can be played (false: it
 *  could not be). */
export async function whenPlaced(all: Recordings, key: string, clip: Clip, rate: number): Promise<boolean> {
  const is = all.sounds[key];
  if (!is) return false;
  const m = mapOf(is), k = m.index.get(clip);
  if (k === undefined || m.part[k] < 0) return false;
  const part = partsOf(is)[m.part[k]];
  // what the piece being played wants of it, where it does; live, all of it
  const piece = wanted.get(part[0]);
  await have(all, key, part, piece?.has(k) ? piece : new Map(part[2].map(([c]) => [c, Infinity])), rate, true);
  return !!placeOf(all, key, clip);
}
