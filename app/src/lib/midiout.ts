// Sending what is played to another program over MIDI: Komplete Kontrol,
// Kontakt or a DAW then makes the sound.  What the Instruments tab plays goes
// out as it is played; score playback goes out ahead of time, stamped, as the
// browser lets a message wait for its moment.  Each part has a channel of its
// own; what is struck goes to channel 10 as the drums of General MIDI.
// No MIDI code of its own: the bytes go through `midi.ts`.
import GM from "./gmdrums.json";
import { standIn } from "./voices";

export type Send = (data: number[], at?: number) => void;

export const DRUM_CHANNEL = 10;

// ------------------------------------------------------------- settings

export type OutSettings = {
  /** The output port's name (ids change between visits; names do not). */
  port: string | null;
  /** The Instruments tab's playing sent there. */
  live: boolean;
  /** Score playback sent there. */
  score: boolean;
  /** Played here as well as sent. */
  alsoHere: boolean;
  /** Ms added to every stamp: what the other program takes to sound, or less
   *  where it is quicker than this device's own sound (-200 to 500). */
  offset: number;
  /** Each channel told which General MIDI instrument it is. */
  programs: boolean;
  /** The channel the Instruments tab plays on (pitched; struck: 10). */
  channel: number;
};

export const OUT_BUILT_IN: OutSettings = { port: null, live: false, score: false, alsoHere: false, offset: 0, programs: true, channel: 1 };
const KEY = "sheeets.midiout";
type Store = Pick<Storage, "getItem" | "setItem">;
const local = (): Store | null => (typeof localStorage === "undefined" ? null : localStorage);

export function loadOut(store: Store | null = local()): OutSettings {
  try {
    const got = { ...OUT_BUILT_IN, ...(JSON.parse(store?.getItem(KEY) ?? "{}") as Partial<OutSettings>) };
    got.offset = Math.max(-200, Math.min(500, Math.round(Number(got.offset) || 0)));
    got.channel = Math.max(1, Math.min(16, Math.round(Number(got.channel) || 1)));
    return got;
  } catch { return { ...OUT_BUILT_IN }; }
}

export function saveOut(s: OutSettings, store: Store | null = local()) {
  try { store?.setItem(KEY, JSON.stringify(s)); } catch { /* this visit only */ }
}

/** Whether score playback is to go out, read without parsing (asked before every play). */
export function scoreGoesOut(store: Store | null = local()): boolean {
  try { return /"score":true/.test(store?.getItem(KEY) ?? "") && /"port":"/.test(store?.getItem(KEY) ?? ""); } catch { return false; }
}

// ------------------------------------------------------------- messages

const byte = (v: number) => Math.max(0, Math.min(127, Math.round(v)));
export const noteOn = (ch: number, note: number, velocity: number): number[] => [0x90 | (ch - 1), byte(note), Math.max(1, byte(velocity))];
export const noteOff = (ch: number, note: number): number[] => [0x80 | (ch - 1), byte(note), 0];
export const control = (ch: number, cc: number, value: number): number[] => [0xb0 | (ch - 1), byte(cc), byte(value)];
export const program = (ch: number, n: number): number[] => [0xc0 | (ch - 1), byte(n)];
/** Pitch bend from -1 to 1. */
export function bendOf(ch: number, amount: number): number[] {
  const v = Math.max(0, Math.min(16383, Math.round(8192 + Math.max(-1, Math.min(1, amount)) * (amount < 0 ? 8192 : 8191))));
  return [0xe0 | (ch - 1), v & 0x7f, v >> 7];
}
/** Every note off and the pedal up, on one channel. */
export const silence = (ch: number): number[][] => [control(ch, 64, 0), control(ch, 123, 0), control(ch, 120, 0)];

// ------------------------------------------------------------- what is what

const DRUMS = GM as Record<string, string>;
// recording to its General MIDI note: the first note that plays it (kick: 36, not 35)
const NOTE_OF: Record<string, number> = {};
for (const [note, what] of Object.entries(DRUMS).sort(([a], [b]) => (a === "35" ? 1 : b === "35" ? -1 : Number(a) - Number(b)))) NOTE_OF[what] ??= Number(note);
// what a stand-in sound is in General MIDI
const MADE_AS: Record<string, number> = { kick: 36, bass: 36, snare: 38, cross: 37, floor: 41, tom: 45, midtom: 47, hightom: 50, hat: 42, pedal: 44,
  ride: 51, crash: 49, cymbal: 49, gong: 52, tambourine: 54, triangle: 81, wood: 76, cowbell: 56, shaker: 82, clap: 39 };

/** The General MIDI drum note of a struck sound: its own where the map has it,
 *  else that of what stands in for it, else the snare. */
export function gmDrumOf(what: string): number {
  return NOTE_OF[what] ?? MADE_AS[what] ?? MADE_AS[standIn(what)] ?? 38;
}

// General MIDI programs (0-based) by the start of a recording's name.
const PROGRAMS: [string, number][] = [["piano", 0], ["celesta", 8], ["glockenspiel", 9], ["crotales", 9], ["musicbox", 10], ["vibraphone", 11],
  ["marimba", 12], ["balafon", 12], ["xylophone", 13], ["chimes", 14], ["handchimes", 14], ["tunedgong", 14], ["organ", 19], ["harp", 46],
  ["timpani", 47], ["violins", 48], ["cellos", 42], ["contrabass", 43], ["voice", 52], ["trumpet", 56], ["trombone", 57], ["tuba", 58],
  ["horn", 60], ["saxophone", 65], ["oboe", 68], ["bassoon", 70], ["clarinet", 71], ["flute", 73], ["glasses", 92], ["kalimba", 108], ["steelpan", 114],
  // the 0.8.0 recordings
  ["harpsichord", 6], ["accordion", 21], ["guitar", 24], ["violas", 41], ["violinstrem", 44], ["violastrem", 44], ["cellostrem", 44], ["contrabasstrem", 44],
  ["violinspizz", 45], ["violaspizz", 45], ["cellospizz", 45], ["contrabasspizz", 45], ["trumpetmute", 59], ["saxophonebaritone", 67], ["piccolo", 72],
  // the keyboards of 2026-12-22
  ["pianobright", 1], ["pianohonkytonk", 3], ["pianorhodes", 4], ["pianopianet", 4]];

/** The General MIDI program of a pitched sound (piano where none is known). */
export function gmProgramOf(what: string): number {
  return PROGRAMS.filter(([k]) => what.startsWith(k)).sort((a, b) => b[0].length - a[0].length)[0]?.[1] ?? 0;
}

/** A channel for each part's pitched notes, in order, round 1 to 16 past the
 *  drums' 10. */
export function partChannels(count: number): number[] {
  const free = Array.from({ length: 16 }, (_, k) => k + 1).filter((c) => c !== DRUM_CHANNEL);
  return Array.from({ length: count }, (_, k) => free[k % free.length]);
}

// ------------------------------------------------------------- score playback

type Off = [at: number, ch: number, note: number];

/** A piece going out over MIDI: notes stamped ahead (in performance.now's ms),
 *  their ends kept here and sent as their time comes near, so a stop can end
 *  them all.  A note sounding again on its key first ends the one before. */
export class ScoreOut {
  private offs: Off[] = [];
  private used = new Set<number>();
  private programmed = new Map<number, number>();
  private channels: number[];
  /** How many messages were sent (for the screen). */
  sent = 0;

  constructor(private send: Send, parts: { sound: string }[], private opts: { programs: boolean }) {
    this.channels = partChannels(parts.length);
  }

  channelOf(part: number): number { return this.channels[part] ?? 1; }

  private out(data: number[], at?: number) { this.send(data, at); this.sent++; }

  /** A pitched note: `at` and `length` in ms. */
  note(at: number, length: number, pitch: number, level: number, part: number, what: string) {
    const ch = this.channelOf(part), key = byte(pitch), prog = gmProgramOf(what);
    if (this.opts.programs && this.programmed.get(ch) !== prog) { this.out(program(ch, prog), at); this.programmed.set(ch, prog); }
    const k = this.offs.findIndex((o) => o[1] === ch && o[2] === key);
    if (k >= 0) { this.out(noteOff(ch, key), at); this.offs.splice(k, 1); }
    this.out(noteOn(ch, key, level), at);
    this.used.add(ch);
    this.later([at + Math.max(20, length), ch, key]);
  }

  /** A struck sound: on the drums' channel, short. */
  stroke(at: number, what: string, level: number) {
    const key = gmDrumOf(what);
    this.out(noteOn(DRUM_CHANNEL, key, level), at);
    this.used.add(DRUM_CHANNEL);
    this.later([at + 60, DRUM_CHANNEL, key]);
  }

  private later(off: Off) {
    let k = this.offs.length;
    while (k > 0 && this.offs[k - 1][0] > off[0]) k--;
    this.offs.splice(k, 0, off);
  }

  /** Send the ends due before `until` (ms). */
  flush(until: number) {
    let k = 0;
    for (; k < this.offs.length && this.offs[k][0] < until; k++) this.out(noteOff(this.offs[k][1], this.offs[k][2]), this.offs[k][0]);
    if (k) this.offs.splice(0, k);
  }

  /** Everything ends now, and again a moment later for what was already
   *  stamped ahead and cannot be taken back. */
  stop(now: number) {
    for (const [, ch, note] of this.offs) this.out(noteOff(ch, note));
    this.offs = [];
    for (const ch of this.used) for (const m of silence(ch)) { this.out(m); this.out(m, now + 350); }
    this.programmed.clear();
  }
}
