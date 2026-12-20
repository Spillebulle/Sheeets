// Playing a piece back.  The server says what sounds and when
// (`src/sheeets/sounding.py`); here it is made into sound, out of recordings
// of real instruments (`samples.ts`).  Where there is none, or it could not be
// had, the browser's own oscillators and noise do for it.
import { prepare, type Recordings } from "./samples";
import { sharedContext } from "./audio";
import { noiseOf, roomOf, struck, Voices, type Others, type Shaping } from "./voices";
import type { ScoreOut } from "./midiout";

/** A part played otherwise than the piece says (`variants.ts`): its pitched
 *  notes on another instrument, moved by some half tones, heard louder or
 *  softer, placed, duller, with more or less room, shaped. */
export type PartChange = {
  base: string | null; pitchBy: number; level: (level: number) => number;
  gain: number; pan: number; corner: number; room: number; shaping: Shaping | null;
};

export type Sound = {
  seconds: number;
  bars: [measure: number, start: number, end: number, beats: number][];      // in the order they are played
  parts: { name: string; sound: string }[];
  /** How fast it goes from a second on: how many a minute of what is counted,
   *  and in what ("quarter", "quarter."), as the page says it. */
  tempos: [start: number, count: number, unit: string][];
  notes: [start: number, length: number, pitch: number, level: number, part: number, what: string][];
  strokes: [start: number, what: string, level: number, part: number, shift: number][];
  /** What goes on: `levels` are [seconds after the start, how loud], `hand`
   *  how far into a stroke's time this note of a rolled chord is struck. */
  rolls: [start: number, length: number, what: string, pitch: number | null, levels: [number, number][], part: number, shift: number, hand: number][];
};

/** The first time a bar is played; a bar that never is: the next one that is. */
export function startOf(sound: Sound, measure: number): number {
  let best: Sound["bars"][number] | null = null;
  for (const bar of sound.bars) {
    if (bar[0] === measure) return bar[1];
    if (bar[0] > measure && (!best || bar[0] < best[0])) best = bar;
  }
  return best ? best[1] : 0;
}

/** Which of the bars played is sounding at a time (its place in the list). */
export function barAt(sound: Sound, time: number): number {
  let low = 0, high = sound.bars.length - 1;
  while (low < high) {
    const middle = (low + high + 1) >> 1;
    if (sound.bars[middle][1] <= time + 1e-6) low = middle; else high = middle - 1;
  }
  return low;
}

/** The tempo written where a second of the piece is. */
export function tempoAt(sound: Sound, time: number): Sound["tempos"][number] {
  let now: Sound["tempos"][number] = [0, 100, "quarter"];
  for (const one of sound.tempos ?? []) if (one[0] <= time + 1e-6 || one === sound.tempos[0]) now = one;
  return now;
}

/** How slow and how fast a tempo may be set, in beats a minute: a metronome's
 *  range.  It was a quarter to twice the tempo written, so a piece that opens
 *  at 54 could not be played faster than 108 there (the owner, 2026-12-07). */
export const TEMPO_RANGE = [10, 400] as const;

/** How fast against what is written, kept to `TEMPO_RANGE` at the tempo
 *  written where it is set (`written`, beats a minute). */
export function rateWithin(rate: number, written: number | null): number {
  const [low, high] = written && written > 0 ? [TEMPO_RANGE[0] / written, TEMPO_RANGE[1] / written] : [0.25, 4];
  return Math.min(high, Math.max(low, rate));
}

/** The clicks of a metronome: [when, whether it is a bar's first]. */
export function clicks(sound: Sound): [number, boolean][] {
  return sound.bars.flatMap(([, start, end, beats]) => Array.from({ length: beats }, (_, k) => [start + ((end - start) * k) / beats, k === 0] as [number, boolean]));
}

/** The first of a list in order that is not before a time. */
export function firstFrom(list: readonly (readonly [number, ...unknown[]])[], time: number): number {
  let low = 0, high = list.length;
  while (low < high) { const middle = (low + high) >> 1; if (list[middle][0] < time - 1e-6) low = middle + 1; else high = middle; }
  return low;
}

export { levelAt, MADE, standIn, struck } from "./voices";

export class Player {
  /** How fast, against what is written. */
  rate = 1;
  click = false;
  playing = false;
  private context: AudioContext | null = null;
  private master!: GainNode;
  private rows: GainNode[] = [];
  private sound: Sound | null = null;
  private beats: [number, boolean][] = [];
  private at = { piece: 0, clock: 0 };          // a moment of the piece, and when it sounds
  private began = 0;
  private done = 0;                             // how far into the piece sounds have been set going
  private next = { note: 0, stroke: 0, roll: 0, click: 0 };
  private timer: ReturnType<typeof setInterval> | undefined;
  private muted = new Set<number>();
  private recorded: Recordings | null = null;
  private room!: GainNode;
  private voices!: Voices;
  private changed = new Map<number, PartChange>();
  private others: Others | null = null;
  /** Sent to another program over MIDI instead of sounding here (`midiout.ts`);
   *  `offset` ms added to every stamp. */
  out: { to: ScoreOut; offset: number; here?: boolean } | null = null;

  constructor(private told: { bar: (measure: number | null) => void }) {}

  /** Has to be called by the press itself: a browser gives sound to no one else.
   *  One sound for the whole app (`audio.ts`); each player its own way out. */
  wake() {
    if (!this.context) {
      this.context = sharedContext();
      const c = this.context, squeeze = c.createDynamicsCompressor();
      this.master = c.createGain();
      this.master.connect(squeeze).connect(c.destination);
      const noise = noiseOf(c);
      // A little of a room round it all.
      this.room = roomOf(c, this.master, 0.16);
      this.voices = new Voices(c, noise, (part) => this.rows[part], () => this.recorded, (part) => this.changed.get(part)?.shaping ?? null);
      this.voices.others = this.others;
    }
    this.context.resume();
  }

  /** Parts played otherwise, by their place in the piece; none: as written. */
  change(parts: Map<number, PartChange>) { this.changed = parts; }

  /** Instruments brought in from sample libraries, for parts changed to one. */
  useOthers(others: Others | null) { this.others = others; if (this.voices) this.voices.others = others; }

  /** Have the recordings a piece needs, before it is played. */
  async prepare(sound: Sound) {
    if (this.context) this.recorded = await prepare(sound, this.context.sampleRate);
  }

  play(sound: Sound, from: number) {
    this.hush();                                // gone on elsewhere is not stopped: nobody is told so
    if (!this.context || !sound.bars.length) return;
    const c = this.context;
    this.sound = sound;
    this.beats = clicks(sound);
    this.master.gain.cancelScheduledValues(c.currentTime);
    this.master.gain.setValueAtTime(1.8, c.currentTime);
    this.rows = sound.parts.map((_, k) => {
      const row = c.createGain(), change = this.changed.get(k);
      row.gain.value = this.muted.has(k) ? 0 : Math.min(1, 1.5 / Math.sqrt(sound.parts.length)) * (change?.gain ?? 1);
      if (change) { this.through(row, change); return row; }
      row.connect(this.master);
      row.connect(this.room);
      return row;
    });
    this.at = { piece: from, clock: c.currentTime + 0.12 };
    this.done = this.began = from;
    this.next = { note: firstFrom(sound.notes, from), stroke: firstFrom(sound.strokes, from), roll: firstFrom(sound.rolls, from), click: firstFrom(this.beats, from) };
    this.playing = true;
    let shown = -1;
    const step = () => {
      const now = this.position();
      if (now >= sound.seconds + 0.4) { this.stop(); return; }
      this.fill();
      const bar = barAt(sound, now);
      if (bar !== shown) { shown = bar; this.told.bar(sound.bars[bar][0]); }
    };
    this.timer = setInterval(step, 40);
    step();
  }

  stop() {
    if (this.hush()) this.told.bar(null);
  }

  /** A changed part's way out: placed, duller, its own share of the room. */
  private through(row: GainNode, change: PartChange) {
    const c = this.context!, pan = c.createStereoPanner(), dull = c.createBiquadFilter(), room = c.createGain();
    pan.pan.value = change.pan;
    dull.type = "lowpass";
    dull.frequency.value = change.corner;
    room.gain.value = change.room / 0.16;      // the shared room is fed at 0.16
    row.connect(pan).connect(dull);
    dull.connect(this.master);
    dull.connect(room).connect(this.room);
  }

  private hush(): boolean {
    clearInterval(this.timer);
    if (!this.playing) return false;
    this.playing = false;
    const c = this.context!, rows = this.rows;
    this.out?.to.stop(performance.now());
    for (const v of this.voices.list) v.stop(c.currentTime + 0.25);
    this.voices.list = [];
    for (const row of rows) { row.gain.setTargetAtTime(0, c.currentTime, 0.03); }
    setTimeout(() => rows.forEach((row) => row.disconnect()), 300);
    return true;
  }

  /** Which second of the piece is sounding now.  In the moment before the first
   *  sound it is already where it begins, not in the bar before. */
  position(): number {
    return Math.max(this.began, this.at.piece + (this.context!.currentTime - this.at.clock) * this.rate);
  }

  /** Slower or faster from what has not been set going yet. */
  setRate(rate: number) {
    if (this.playing) {
      const clock = this.at.clock + (this.done - this.at.piece) / this.rate;
      this.at = { piece: this.done, clock };
    }
    this.rate = rate;
  }

  mute(part: number, on: boolean) {
    if (on) this.muted.add(part); else this.muted.delete(part);
    if (this.playing) this.rows[part]?.gain.setTargetAtTime(on ? 0 : Math.min(1, 1.5 / Math.sqrt(this.rows.length)) * (this.changed.get(part)?.gain ?? 1), this.context!.currentTime, 0.02);
  }

  /** Done with: the app's one sound goes on for others. */
  close() {
    this.stop();
    if (this.context) { const master = this.master; setTimeout(() => master.disconnect(), 400); }
    this.context = null;
  }

  private fill() {
    const sound = this.sound!, c = this.context!;
    const until = this.at.piece + (c.currentTime + 0.25 - this.at.clock) * this.rate;
    if (until <= this.done) return;
    const when = (t: number) => Math.max(this.at.clock + (t - this.at.piece) / this.rate, c.currentTime);
    if (this.out || this.changed.size) { this.fillOtherwise(until, when); return; }
    for (; this.next.note < sound.notes.length && sound.notes[this.next.note][0] < until; this.next.note++) {
      const [t, length, pitch, level, part, what] = sound.notes[this.next.note];
      this.voices.tone(what, when(t), length / this.rate, pitch, level, part);
    }
    for (; this.next.stroke < sound.strokes.length && sound.strokes[this.next.stroke][0] < until; this.next.stroke++) {
      const [t, what, level, part, shift] = sound.strokes[this.next.stroke];
      this.voices.stroke(what, when(t), level, part, shift);
    }
    for (; this.next.roll < sound.rolls.length && sound.rolls[this.next.roll][0] < until; this.next.roll++) {
      const [t, length, what, pitch, levels, part, shift, hand] = sound.rolls[this.next.roll];
      this.voices.roll(what, when(t), length / this.rate, pitch, levels.map(([at, l]) => [at / this.rate, l]), part, shift, hand);
    }
    for (; this.next.click < this.beats.length && this.beats[this.next.click][0] < until; this.next.click++) {
      const [t, first] = this.beats[this.next.click];
      if (this.click) this.voices.drum({ tone: [first ? 1900 : 1300, first ? 1900 : 1300, 0.03, 0.9] }, when(t), 0.5, this.master);
    }
    this.done = until;
  }

  /** The same, where parts are changed or the piece goes out over MIDI.  Kept
   *  apart so that a piece played as written runs the very code it always did. */
  private fillOtherwise(until: number, when: (t: number) => number) {
    const sound = this.sound!, c = this.context!, out = this.out;
    // a moment of the sound's clock as performance.now's, where MIDI is stamped: as heard here, plus the offset
    const heard = out ? performance.now() - c.currentTime * 1000 + ((c.baseLatency ?? 0) + (c.outputLatency ?? 0)) * 1000 + out.offset : 0;
    const ms = (t: number) => Math.max(performance.now(), heard + t * 1000);
    const live = (part: number) => !this.muted.has(part);
    for (; this.next.note < sound.notes.length && sound.notes[this.next.note][0] < until; this.next.note++) {
      let [t, length, pitch, level, part, what] = sound.notes[this.next.note];
      const x = this.changed.get(part);
      if (x) { pitch += x.pitchBy; level = x.level(level); what = x.base ?? what; }
      if (!out || out.here) this.voices.tone(what, when(t), length / this.rate, pitch, level, part);
      if (out && live(part)) out.to.note(ms(when(t)), (length / this.rate) * 1000, pitch, level, part, what);
    }
    for (; this.next.stroke < sound.strokes.length && sound.strokes[this.next.stroke][0] < until; this.next.stroke++) {
      let [t, what, level, part, shift] = sound.strokes[this.next.stroke];
      const x = this.changed.get(part);
      if (x) { shift += x.pitchBy; level = x.level(level); }
      if (!out || out.here) this.voices.stroke(what, when(t), level, part, shift);
      if (out && live(part)) out.to.stroke(ms(when(t)), what, level);
    }
    for (; this.next.roll < sound.rolls.length && sound.rolls[this.next.roll][0] < until; this.next.roll++) {
      let [t, length, what, pitch, levels, part, shift, hand] = sound.rolls[this.next.roll];
      const x = this.changed.get(part);
      if (x) { if (pitch !== null) { pitch += x.pitchBy; what = x.base ?? what; } else shift += x.pitchBy; levels = levels.map(([a, l]) => [a, x.level(l)]); }
      if (!out || out.here) this.voices.roll(what, when(t), length / this.rate, pitch, levels.map(([at, l]) => [at / this.rate, l]), part, shift, hand);
      if (!out || !live(part)) continue;
      // a roll as single strokes, as other programs have no roll of their own
      const each = length / Math.max(1, Math.round(length * 13));
      for (const [after, l] of struck(length, levels, hand)) {
        const at = ms(when(t + after));
        if (pitch === null) out.to.stroke(at, what, l); else out.to.note(at, (each / this.rate) * 1000 * 0.9, pitch, l, part, what);
      }
    }
    for (; this.next.click < this.beats.length && this.beats[this.next.click][0] < until; this.next.click++) {
      const [t, first] = this.beats[this.next.click];
      if (this.click) this.voices.drum({ tone: [first ? 1900 : 1300, first ? 1900 : 1300, 0.03, 0.9] }, when(t), 0.5, this.master);
    }
    out?.to.flush(ms(when(until)));
    this.done = until;
  }
}
