import { overall } from "./audio";
// Recording from a MIDI keyboard in real time: the click and its count-in,
// the keys stamped on the audio clock, a tap-along to find how late keys come
// against the click as heard, and the last minutes of playing kept so that a
// take can be kept after it was played.  What is played is put on the grid by
// `take.ts`; nothing here knows the score.
//
// The clock.  A MIDI message is stamped on performance.now()'s clock; the
// click is set going on the AudioContext's.  `getOutputTimestamp()` says which
// moment of the context's clock is being heard at which moment of
// performance.now(), so a key struck with the click as it is heard maps onto
// that click's own time: the device's output delay is taken out by the
// mapping, not guessed.  What is left (the keyboard's own delay, the player's
// habit) is the calibration's `offset`.
import type { Message } from "./midi";
import type { GridBar, Played } from "./take";

export type RecordSettings = {
  /** To a click, or following the player with none (as Flexi-time). */
  mode: "click" | "follow";
  /** The shortest place, in quarters. */
  grid: number;
  triplets: boolean;
  voices: 1 | 2;
  /** Bars of click before the take. */
  countIn: number;
  /** How fast against the piece's tempo. */
  rate: number;
  /** How late keys come against the click as heard, in ms (the tap-along). */
  offset: number;
  calibrated: boolean;
};

export const RECORD: RecordSettings = { mode: "click", grid: 0.25, triplets: false, voices: 1, countIn: 1, rate: 1, offset: 0, calibrated: false };
const KEY = "sheeets.record";

export function loadRecord(store: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): RecordSettings {
  try {
    const kept = JSON.parse(store?.getItem(KEY) ?? "{}") as Partial<RecordSettings>;
    const out = { ...RECORD, ...kept };
    if (out.mode !== "follow") out.mode = "click";
    if (![1, 0.5, 0.25, 0.125].includes(out.grid)) out.grid = 0.25;
    if (out.voices !== 2) out.voices = 1;
    out.countIn = Math.max(0, Math.min(2, Math.round(out.countIn)));
    out.rate = Math.max(0.25, Math.min(2, Number(out.rate) || 1));
    out.offset = Math.max(-300, Math.min(300, Number(out.offset) || 0));
    out.triplets = !!out.triplets;
    return out;
  } catch { return { ...RECORD }; }
}
export function saveRecord(r: RecordSettings, store: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try { store?.setItem(KEY, JSON.stringify(r)); } catch { /* this visit only */ }
}

type Clock = Pick<AudioContext, "currentTime"> & { getOutputTimestamp?: () => AudioTimestamp; outputLatency?: number; baseLatency?: number };

/** A performance.now() stamp (ms) as the time of the audio clock being heard then (s). */
export function audioTimeOf(c: Clock, stamp: number, now = typeof performance === "undefined" ? stamp : performance.now()): number {
  const ts = c.getOutputTimestamp?.();
  if (ts && ts.performanceTime && ts.contextTime !== undefined) return ts.contextTime + (stamp - ts.performanceTime) / 1000;
  // without it: what is heard now was set going the device's delay ago
  return c.currentTime - (c.outputLatency ?? 0) - (c.baseLatency ?? 0) + (stamp - now) / 1000;
}

/** The middle of some figures. */
export const middle = (list: number[]): number => { const s = [...list].sort((a, b) => a - b); return s.length ? (s.length % 2 ? s[s.length >> 1] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2) : 0; };

/** How late keys came against the clicks they were tapped with, in ms: the
 *  middle of the misses, the first two taps left out (the player finding the
 *  beat), and each tap matched to its nearest click. */
export function calibrated(clicks: number[], taps: number[]): number | null {
  const misses = taps.map((t) => { const c = clicks.reduce((a, b) => (Math.abs(b - t) < Math.abs(a - t) ? b : a)); return { c, miss: t - c }; })
    .filter(({ c, miss }) => clicks.indexOf(c) >= 2 && Math.abs(miss) < 0.25).map(({ miss }) => miss * 1000);
  return misses.length >= 4 ? Math.round(middle(misses)) : null;
}

// ------------------------------------------------------------ the take

/** Keys held and let go, against a clock in seconds. */
export class Keys {
  played: Played[] = [];
  private down = new Map<number, Played>();
  on(key: number, at: number, velocity: number) {
    this.off(key, at);
    const p: Played = { key, on: at, off: null, velocity };
    this.down.set(key, p);
    this.played.push(p);
  }
  off(key: number, at: number) {
    const p = this.down.get(key);
    if (p) { p.off = Math.max(p.on, at); this.down.delete(key); }
  }
  /** Every key still held let go now. */
  close(at: number): Played[] { for (const key of [...this.down.keys()]) this.off(key, at); return this.played; }
}

/** The last minutes of playing, kept as it comes, on performance.now()'s clock
 *  in seconds. */
export class Kept {
  private keys = new Keys();
  constructor(private minutes = 5) {}
  heard(m: Message) {
    const at = m.time / 1000;
    if (m.kind === "on") this.keys.on(m.a, at, m.b);
    else if (m.kind === "off") this.keys.off(m.a, at);
    else return;
    const since = at - this.minutes * 60;
    if (this.keys.played.length > 64 && this.keys.played[0].on < since) this.keys.played = this.keys.played.filter((p) => p.on >= since || p.off === null);
  }
  /** The last stretch played with no gap of `gap` seconds in it, from its first note (0 s). */
  last(gap = 4, now?: number): Played[] {
    const all = this.keys.played;
    if (!all.length) return [];
    const ends: number[] = [];   // ends[i]: the latest any key before i was still down
    all.forEach((p, i) => ends.push(Math.max(i ? ends[i - 1] : -Infinity, p.off ?? p.on)));
    let from = all.length - 1;
    while (from > 0 && all[from].on - ends[from - 1] < gap) from--;
    const first = all[from].on, end = now ?? Math.max(...all.map((p) => p.off ?? p.on));
    return all.slice(from).map((p) => ({ ...p, on: p.on - first, off: (p.off ?? end) - first }));
  }
  get count(): number { return this.keys.played.length; }
  clear() { this.keys = new Keys(); }
}

// ------------------------------------------------------------ the click

/** The times of a take's clicks on its own clock (0: the first bar's start):
 *  the count-in bars before it, then every beat of every bar, `downbeat`
 *  marking a bar's first. */
export function clickTimes(grid: GridBar[], countIn: number): { at: number; downbeat: boolean }[] {
  const out: { at: number; downbeat: boolean }[] = [];
  const first = grid[0];
  if (!first) return out;
  const count = (g: GridBar) => Math.max(1, Math.round(g.quarters / g.beat));
  for (let b = countIn; b > 0; b--) {
    const n = count(first);
    for (let k = 0; k < n; k++) out.push({ at: -b * first.seconds + (k * first.seconds) / n, downbeat: k === 0 });
  }
  for (const g of grid) {
    const n = count(g);
    for (let k = 0; k < n; k++) out.push({ at: g.start + (k * g.seconds) / n, downbeat: k === 0 });
  }
  return out;
}

/** A short tick on the audio clock: higher on a bar's first beat. */
export function tick(c: AudioContext, at: number, downbeat: boolean, level = 0.5) {
  const o = c.createOscillator(), g = c.createGain();
  o.frequency.value = downbeat ? 1900 : 1300;
  g.gain.setValueAtTime(0, at);
  g.gain.linearRampToValueAtTime(level, at + 0.002);
  g.gain.exponentialRampToValueAtTime(0.001, at + 0.05);
  o.connect(g).connect(overall(c));
  o.start(at);
  o.stop(at + 0.06);
}

/** Clicks set going a little ahead as time passes, until stopped. */
export class Click {
  private timer: ReturnType<typeof setInterval> | undefined;
  private next = 0;
  constructor(private c: AudioContext, private times: { at: number; downbeat: boolean }[], private zero: number) {}
  start(onBeat?: (k: number) => void) {
    const fill = () => {
      const until = this.c.currentTime + 0.2;
      for (; this.next < this.times.length && this.zero + this.times[this.next].at < until; this.next++) {
        const t = this.times[this.next];
        if (this.zero + t.at >= this.c.currentTime - 0.01) tick(this.c, this.zero + t.at, t.downbeat);
        onBeat?.(this.next);
      }
    };
    fill();
    this.timer = setInterval(fill, 25);
  }
  stop() { clearInterval(this.timer); this.timer = undefined; }
}

/** A metronome that goes on until stopped, at a tempo that may change while
 *  it goes (the Instruments tab, and the M32's Metro and Tempo buttons). */
export class Metronome {
  private timer: ReturnType<typeof setInterval> | undefined;
  private next = 0;
  private beat = 0;
  /** How loud a click is, 0 to 1 (0.5 as the recorder's). */
  level = 0.5;
  constructor(private c: AudioContext, public bpm: number, public beats = 4) {}
  get going(): boolean { return this.timer !== undefined; }
  start() {
    if (this.timer !== undefined) return;
    this.next = this.c.currentTime + 0.1;
    this.beat = 0;
    const fill = () => {
      const until = this.c.currentTime + 0.2;
      for (; this.next < until; this.next += 60 / Math.max(20, Math.min(400, this.bpm)), this.beat++) tick(this.c, this.next, this.beat % this.beats === 0, this.level);
    };
    fill();
    this.timer = setInterval(fill, 25);
  }
  stop() { clearInterval(this.timer); this.timer = undefined; }
}
