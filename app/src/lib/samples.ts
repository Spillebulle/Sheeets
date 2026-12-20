// The recordings a piece is played with (`public/sounds/`, made by
// `tools/make_sounds.py`): which of them a note is, and having them ready.
// One file holds all the recordings of one instrument, end to end.
import type { Sound } from "./player";

/** Where it lies in the file, for how hard a stroke it is (0 to 127), whether
 *  it goes on (a roll, a blown note), its pitch, and how much to turn it up. */
export type Clip = [at: number, length: number, level: number, held: 0 | 1, pitch: number | null, gain: number];
export type Recorded = { sum: string; release: number; ring?: number; thin?: number; clips: Clip[] };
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

/** Two of them where one recording would be heard again and again: that of the
 *  next pitch, for every other stroke, where it is no more than `NEAR` half
 *  tones from the note.  Further off, a bar recorded a fourth away was heard as
 *  another instrument on every other stroke (the owner, glockenspiel, 0.8.0). */
export const NEAR = 2;
export function beside(clips: Clip[], one: Clip, pitch: number): Clip | null {
  let best: Clip | null = null;
  for (const c of clips) {
    if (c[3] !== one[3] || c[2] !== one[2] || Math.abs(c[4]! - one[4]!) < 0.5 || Math.abs(c[4]! - pitch) > NEAR) continue;
    if (!best || Math.abs(c[4]! - pitch) < Math.abs(best[4]! - pitch)) best = c;
  }
  return best;
}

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

// --------------------------------------------------------------- having them

// Kept decoded for as long as the app is open, the last used longest.
const ready = new Map<string, AudioBuffer>();
const coming = new Map<string, Promise<AudioBuffer | null>>();
const MOST = 180e6;             // bytes of decoded sound
let recordings: Promise<Recordings> | null = null;

export const listed = (): Promise<Recordings> => (recordings ??= import("./sounds.json").then((m) => (m.default ?? m) as unknown as Recordings));
export const have = (key: string): AudioBuffer | undefined => ready.get(key);

const bytes = (b: AudioBuffer) => b.length * b.numberOfChannels * 4;
function keep(key: string, buffer: AudioBuffer, wanted: Set<string>) {
  ready.set(key, buffer);
  let total = [...ready.values()].reduce((sum, b) => sum + bytes(b), 0);
  for (const [old, b] of ready) {
    if (total <= MOST) break;
    if (wanted.has(old)) continue;
    ready.delete(old);
    total -= bytes(b);
  }
}

async function fetched(key: string, is: Recorded, rate: number, wanted: Set<string>): Promise<AudioBuffer | null> {
  try {
    const got = await fetch(`./sounds/${key}.ogg?${is.sum}`);
    if (!got.ok) return null;
    // Decoded at the rate it is kept at: what has nothing high takes half the room.
    const buffer = await new OfflineAudioContext(1, 1, is.thin ?? rate).decodeAudioData(await got.arrayBuffer());
    keep(key, buffer, wanted);
    return buffer;
  } catch { return null; }
}

/** Get what a piece needs.  What cannot be had is left out; the player has
 *  something in its place. */
export async function prepare(sound: Sound, rate: number): Promise<Recordings> {
  const all = await listed();
  await having(all, wantedBy(all, sound), rate);
  return all;
}

/** Get the recordings of some names (an instrument to play live). */
export async function prepareNames(names: string[], rate: number): Promise<Recordings> {
  const all = await listed();
  await having(all, [...new Set(names.map((n) => named(all, n)?.key).filter((k): k is string => !!k))], rate);
  return all;
}

async function having(all: Recordings, keys: string[], rate: number) {
  const wanted = new Set(keys);
  await Promise.all(keys.map((key) => {
    const there = ready.get(key);
    if (there) { ready.delete(key); ready.set(key, there); return; }
    if (!coming.has(key)) coming.set(key, fetched(key, all.sounds[key], rate, wanted).finally(() => coming.delete(key)));
    return coming.get(key);
  }));
}
