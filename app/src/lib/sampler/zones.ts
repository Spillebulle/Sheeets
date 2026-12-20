// An instrument brought in from a sample library (SFZ, SF2/SF3, Decent
// Sampler), as one shape whatever the format: zones, each a recording laid
// over some keys and some loudness, with how it is tuned, looped and shaped.
// The parsers (`sfz.ts`, `sf2.ts`, `dspreset.ts`) make it; `play.ts` sounds it.
// Pure types and small helpers only: nothing here touches audio or storage.

/** How a zone's sound starts, holds and ends, in seconds; sustain 0 to 1. */
export type Envelope = { attack: number; hold: number; decay: number; sustain: number; release: number };

export const NO_ENVELOPE: Envelope = { attack: 0, hold: 0, decay: 0, sustain: 1, release: 0.06 };

export type Zone = {
  /** The recording: a file's path within the set as the set names it
   *  ("samples/c4.flac", forward slashes, case kept), or `#<n>` for the n-th
   *  sample held inside a soundfont. */
  sample: string;
  /** The keys and velocities it answers, inclusive (0-127). */
  lokey: number; hikey: number; lovel: number; hivel: number;
  /** The key it sounds at as recorded; null: the same pitch on every key
   *  (a drum, `pitch_keytrack=0`). */
  key: number | null;
  /** Fine tuning in cents, and how loud, in dB (0 as recorded). */
  tune: number; volume: number;
  /** -1 (left) to 1 (right). */
  pan: number;
  /** Where in the recording to begin and end, in sample frames (end exclusive; null: the end). */
  offset: number; end: number | null;
  /** "none": played once to its end (or the key's release); "continuous": its
   *  loop goes on to the end of the release; "sustain": loops while the key is
   *  held, then plays on past the loop; "one_shot": plays whole, the key's
   *  release ignored. */
  loop: "none" | "continuous" | "sustain" | "one_shot";
  /** Loop points in sample frames (end inclusive, as SFZ says), when looped. */
  loopStart: number; loopEnd: number;
  /** Round robin: one of `length` takes, this one the `position`-th (1-based). */
  seq: [length: number, position: number] | null;
  /** Random choice: played when a random number from 0 to 1 falls in [lo, hi). */
  rand: [lo: number, hi: number] | null;
  /** Sounded when the key is let go, not when it is pressed. */
  release: boolean;
  env: Envelope;
  /** Choke groups: a zone of `group` stops sounding zones whose `group` is the
   *  other's `offBy`.  0: none. */
  group: number; offBy: number;
  /** The rate the recording was made at, where the format says (soundfonts);
   *  null: the file's own. */
  rate: number | null;
  /** Velocity crossfades (SFZ `xfin_lovel`... `xfout_hivel`): over `fadeIn` the
   *  zone comes up from silence, over `fadeOut` it goes down to it, so two
   *  layers blend.  Absent: none.  `lovel`/`hivel` already span the fades. */
  fadeIn?: [lo: number, hi: number];
  fadeOut?: [lo: number, hi: number];
  /** How much velocity sets loudness, 0 to 1 (SFZ `amp_veltrack` / 100).  Absent: fully (1). */
  velTrack?: number;
  /** A release zone is quieter the longer the key was held: decibels a second (SFZ `rt_decay`). */
  releaseDecay?: number;
};

/** How loud a zone is at a velocity from its crossfades, 0 to 1 (equal power,
 *  as SFZ's default `xf_velcurve=power`). */
export function crossfade(z: Pick<Zone, "fadeIn" | "fadeOut">, velocity: number): number {
  let gain = 1;
  if (z.fadeIn) { const [lo, hi] = z.fadeIn; gain *= velocity <= lo ? (hi > lo ? 0 : 1) : velocity >= hi ? 1 : Math.sqrt((velocity - lo) / (hi - lo)); }
  if (z.fadeOut) { const [lo, hi] = z.fadeOut; gain *= velocity >= hi ? (hi > lo ? 0 : 1) : velocity <= lo ? 1 : Math.sqrt((hi - velocity) / (hi - lo)); }
  return gain;
}

/** A sample held inside a soundfont: raw 16-bit PCM, or a compressed file (SF3, Ogg Vorbis). */
export type Embedded = { name: string; rate: number; pcm?: Int16Array; encoded?: Uint8Array };

/** One playable instrument of a set (an SFZ file, a soundfont preset, a .dspreset). */
export type ImportedInstrument = {
  name: string;
  /** Played by pitch (a keyboard), else struck (pads, General MIDI drum notes). */
  pitched: boolean;
  zones: Zone[];
  /** A soundfont preset's bank and program number (bank 128: drums). */
  program?: [bank: number, program: number];
};

export type Format = "sfz" | "sf2" | "sf3" | "dspreset" | "samples";

/** What a parser makes of a set. */
export type Parsed = {
  format: Format;
  instruments: ImportedInstrument[];
  /** Soundfont samples, by `#<n>`. */
  embedded?: Embedded[];
  /** What the set says of itself: a soundfont's copyright and comment fields. */
  says?: string;
  /** What could not be used, in words (an opcode not known, a file not found). */
  warnings: string[];
};

/** A zone with every field set to what a format means when it says nothing. */
export function zone(over: Partial<Zone> & { sample: string }): Zone {
  return {
    lokey: 0, hikey: 127, lovel: 1, hivel: 127, key: 60, tune: 0, volume: 0, pan: 0, offset: 0, end: null,
    loop: "none", loopStart: 0, loopEnd: 0, seq: null, rand: null, release: false, env: { ...NO_ENVELOPE }, group: 0, offBy: 0, rate: null,
    ...over,
  };
}

/** The zones a key and velocity sound, before round robin and random choice. */
export function answering(zones: readonly Zone[], key: number, velocity: number, release = false): Zone[] {
  return zones.filter((z) => z.release === release && key >= z.lokey && key <= z.hikey && velocity >= z.lovel && velocity <= z.hivel);
}

/** A MIDI note from a number or an SFZ note name ("c4" = 60, "c#4", "db4"; octave
 *  given by `octaveOffset` as SFZ's `octave_offset`).  null: not a note. */
export function noteOf(text: string | number, octaveOffset = 0): number | null {
  if (typeof text === "number") return Number.isFinite(text) ? Math.round(text) : null;
  const t = text.trim().toLowerCase();
  if (/^-?\d+$/.test(t)) return Number(t);
  const m = /^([a-g])([#b♯♭]?)(-?\d+)$/.exec(t);
  if (!m) return null;
  const base = { c: 0, d: 2, e: 4, f: 5, g: 7, a: 9, b: 11 }[m[1] as "c"]!;
  const shift = m[2] === "#" || m[2] === "♯" ? 1 : m[2] === "b" || m[2] === "♭" ? -1 : 0;
  return base + shift + 12 * (Number(m[3]) + 1 + octaveOffset);
}
