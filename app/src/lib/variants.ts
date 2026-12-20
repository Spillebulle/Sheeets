// An instrument as the owner has changed it: a variant laid over the untouched
// recordings, never a change to them.  Louder or softer, placed left or right,
// tuned (to another A too), moved by half tones, played harder or softer,
// slower to start or end, duller, some loudness layers left out, more room.
// Pure, but for reading and writing the list on this device.
import { cornerOf, curved, type Curve } from "./instrument";
import type { PartChange } from "./player";
import type { Shaping } from "./voices";

export type Variant = {
  id: string;
  name: string;
  /** The instrument it is made from: a recording's key ("marimbasoft"), the
   *  General MIDI kit, or one brought in (`imp:<set>/<n>`). */
  base: string;
  /** dB, -24 to +12. */
  volume: number;
  /** -1 (left) to 1 (right). */
  pan: number;
  /** Cents, -100 to 100. */
  tune: number;
  /** The A above middle C, in Hz (440 as recorded). */
  a4: number;
  /** Half tones, -24 to 24. */
  transpose: number;
  /** How a key's force is heard. */
  curve: Curve; fixed: number;
  /** Seconds to full loudness (0: as recorded); then over `decay` seconds down
   *  to `sustain` (0 to 1 of it; 1: no decay). */
  attack: number; decay: number; sustain: number;
  /** Seconds to die away once let go; null: as recorded. */
  release: number | null;
  /** 0 to 1; 1 as recorded. */
  bright: number;
  /** The loudness layers (a recording's level, 0 to 127) left out. */
  muted: number[];
  /** How much of the room, 0 to 1. */
  room: number;
};

/** What a variant is when nothing is changed: the instrument as recorded. */
export const AS_RECORDED: Omit<Variant, "id" | "name" | "base"> = {
  volume: 0, pan: 0, tune: 0, a4: 440, transpose: 0, curve: "normal", fixed: 100,
  attack: 0, decay: 0.3, sustain: 1, release: null, bright: 1, muted: [], room: 0.16,
};

/** The limits of each figure, for the sliders and for what is read back. */
export const LIMITS = {
  volume: [-24, 12], pan: [-1, 1], tune: [-100, 100], a4: [415, 466], transpose: [-24, 24], fixed: [1, 127],
  attack: [0, 2], decay: [0.02, 5], sustain: [0, 1], release: [0.02, 8], bright: [0, 1], room: [0, 1],
} as const;

const clamp = (v: unknown, [low, high]: readonly [number, number], otherwise: number): number =>
  typeof v === "number" && Number.isFinite(v) ? Math.max(low, Math.min(high, v)) : otherwise;

/** A variant as kept, whatever was read: every figure in its limits. */
export function tidy(v: Partial<Variant> & { id: string; base: string }): Variant {
  const d = AS_RECORDED;
  return {
    id: String(v.id), name: String(v.name ?? "").trim().slice(0, 80) || "Variant", base: String(v.base),
    volume: clamp(v.volume, LIMITS.volume, d.volume), pan: clamp(v.pan, LIMITS.pan, d.pan), tune: clamp(v.tune, LIMITS.tune, d.tune),
    a4: clamp(v.a4, LIMITS.a4, d.a4), transpose: Math.round(clamp(v.transpose, LIMITS.transpose, d.transpose)),
    curve: (["soft", "normal", "hard", "fixed"] as Curve[]).includes(v.curve as Curve) ? v.curve! : d.curve,
    fixed: Math.round(clamp(v.fixed, LIMITS.fixed, d.fixed)),
    attack: clamp(v.attack, LIMITS.attack, d.attack), decay: clamp(v.decay, LIMITS.decay, d.decay), sustain: clamp(v.sustain, LIMITS.sustain, d.sustain),
    release: v.release === null || v.release === undefined ? null : clamp(v.release, LIMITS.release, 0.5),
    bright: clamp(v.bright, LIMITS.bright, d.bright), room: clamp(v.room, LIMITS.room, d.room),
    muted: Array.isArray(v.muted) ? [...new Set(v.muted.filter((l) => typeof l === "number" && l >= 0 && l <= 127))].sort((a, b) => a - b) : [],
  };
}

/** Half tones a variant moves every pitch: transposed, tuned, and to its A. */
export const pitchOffset = (v: Pick<Variant, "transpose" | "tune" | "a4">): number => v.transpose + v.tune / 100 + 12 * Math.log2(v.a4 / 440);

/** How loud a note of a variant is (1 to 127), from how loud it was asked for. */
export const levelOf = (v: Pick<Variant, "curve" | "fixed">, level: number): number => curved(level, v.curve, v.fixed);

/** dB as a gain. */
export const gainOf = (db: number): number => 10 ** (db / 20);

/** Whether a variant changes how a note begins or ends (the voices' business). */
export const shapes = (v: Variant): boolean => v.attack > 0 || v.sustain < 1 || v.release !== null || v.muted.length > 0;

/** The layers of a recording left to play: never none, so muting every layer
 *  leaves the instrument as it was rather than silent. */
export function layersLeft(levels: readonly number[], muted: readonly number[]): Set<number> {
  const left = levels.filter((l) => !muted.includes(l));
  return new Set(left.length ? left : levels);
}

/** How a layer is called, by where it stands among the others. */
export function layerName(level: number, all: readonly number[]): string {
  const sorted = [...new Set(all)].sort((a, b) => a - b), k = sorted.indexOf(level), n = sorted.length;
  if (n === 1) return "The only layer";
  const words = n === 2 ? ["Soft", "Loud"] : n === 3 ? ["Soft", "Middle", "Loud"] : null;
  return words ? `${words[k]} (${level})` : `Layer ${k + 1} of ${n} (${level})`;
}

// ------------------------------------------------------------- kept here

/** Everything kept: the variants, which one the Instruments tab plays for
 *  each instrument, and which one score playback uses for a part's sound. */
export type Kept = {
  list: Variant[];
  /** Instrument key to variant id, in the Instruments tab. */
  live: Record<string, string>;
  /** A part's sound (as the piece names it: "marimba", "kit") to what it is
   *  played with: `v:<variant id>` or `i:<instrument key>`. */
  score: Record<string, string>;
};

const KEY = "sheeets.variants";
type Store = Pick<Storage, "getItem" | "setItem">;
const local = (): Store | null => (typeof localStorage === "undefined" ? null : localStorage);

export function loadKept(store: Store | null = local()): Kept {
  try {
    const got = JSON.parse(store?.getItem(KEY) ?? "{}") as Partial<Kept>;
    const list = (Array.isArray(got.list) ? got.list : []).filter((v) => v && typeof v.id === "string" && typeof v.base === "string").map(tidy);
    const ids = new Set(list.map((v) => v.id));
    const live = Object.fromEntries(Object.entries(got.live ?? {}).filter(([, id]) => ids.has(id)));
    const score = Object.fromEntries(Object.entries(got.score ?? {}).filter(([, to]) => typeof to === "string" && (!to.startsWith("v:") || ids.has(to.slice(2)))));
    return { list, live, score };
  } catch { return { list: [], live: {}, score: {} }; }
}

export function saveKept(k: Kept, store: Store | null = local()) {
  try { store?.setItem(KEY, JSON.stringify(k)); } catch { /* full: this visit only */ }
}

/** Whether score playback has anything chosen, read without parsing the rest
 *  (score playback asks before every play). */
export function anyForScore(store: Store | null = local()): boolean {
  try { return /"score":\{"/.test(store?.getItem(KEY) ?? ""); } catch { return false; }
}

/** A new variant of an instrument, as recorded, with a name not taken. */
export function fresh(base: string, baseName: string, taken: readonly Variant[], id = randomId()): Variant {
  const names = new Set(taken.map((v) => v.name));
  let name = `${baseName}, my own`, n = 2;
  while (names.has(name)) name = `${baseName}, my own ${n++}`;
  return { id, name, base, ...AS_RECORDED, muted: [] };
}

export const randomId = (): string => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `v${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`);

/** What a part's sound is played with in score playback, if anything. */
export function forScore(k: Kept, sound: string): { variant: Variant | null; base: string } | null {
  const to = k.score[sound];
  if (!to) return null;
  if (to.startsWith("v:")) { const v = k.list.find((x) => x.id === to.slice(2)); return v ? { variant: v, base: v.base } : null; }
  if (to.startsWith("i:")) return { variant: null, base: to.slice(2) };
  return null;
}

/** How a variant shapes a note's start and end, or null where it leaves them as recorded. */
export function shapingOf(v: Variant): Shaping | null {
  return shapes(v) ? { attack: v.attack, decay: v.decay, sustain: v.sustain, release: v.release, muted: v.muted } : null;
}

/** A part as score playback plays it with a variant, or with another
 *  instrument as it is (`variant` null); `base` the instrument its pitched
 *  notes go to, where they change instrument. */
export function changeOf(v: Variant | null, base: string | null): PartChange {
  if (!v) return { base, pitchBy: 0, level: (l) => l, gain: 1, pan: 0, corner: cornerOf(1), room: AS_RECORDED.room, shaping: null };
  return { base, pitchBy: pitchOffset(v), level: (l) => levelOf(v, l), gain: gainOf(v.volume), pan: v.pan, corner: cornerOf(v.bright), room: v.room, shaping: shapingOf(v) };
}
