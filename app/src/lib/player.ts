// Playing a piece back.  The server says what sounds and when
// (`src/sheeets/sounding.py`); here it is made into sound, with nothing but
// the browser's own oscillators and noise: no samples to fetch, so it starts
// at once and works with what the page already has.

export type Sound = {
  seconds: number;
  bars: [measure: number, start: number, end: number, beats: number][];      // in the order they are played
  parts: { name: string; sound: string }[];
  notes: [start: number, length: number, pitch: number, level: number, part: number][];
  strokes: [start: number, drum: string, level: number, part: number][];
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

// ------------------------------------------------------------------ timbres

// What a note is made of: its partials (how many times the pitch, how loud),
// and how it begins and ends in seconds.  `ring`: it dies away by itself.
type Timbre = { partials: [number, number][]; wave?: OscillatorType; attack: number; release: number; ring?: number; cut?: number; gain: number };
const TIMBRES: Record<string, Timbre> = {
  bell: { partials: [[1, 1], [2.76, 0.35], [5.4, 0.12]], attack: 0.002, release: 0.6, ring: 1.6, gain: 0.34 },
  vibes: { partials: [[1, 1], [4, 0.22], [10, 0.04]], attack: 0.003, release: 0.5, ring: 2.4, gain: 0.4 },
  chimes: { partials: [[1, 0.7], [2, 0.6], [3.01, 0.4], [4.2, 0.22], [5.4, 0.12]], attack: 0.003, release: 1.6, ring: 3.5, gain: 0.3 },
  mallet: { partials: [[1, 1], [3, 0.25], [4, 0.2], [9.2, 0.05]], attack: 0.002, release: 0.08, ring: 0.45, gain: 0.55 },
  timpani: { partials: [[1, 1], [1.5, 0.5], [1.99, 0.3], [2.44, 0.15]], attack: 0.003, release: 0.35, ring: 1.1, gain: 0.8 },
  piano: { partials: [[1, 1], [2, 0.45], [3, 0.22], [4, 0.12], [5, 0.06]], attack: 0.004, release: 0.16, ring: 1.7, gain: 0.42 },
  pluck: { partials: [[1, 1], [2, 0.5], [3, 0.3], [4, 0.18]], attack: 0.002, release: 0.15, ring: 1.1, gain: 0.42 },
  organ: { partials: [[1, 1], [2, 0.5], [4, 0.25]], attack: 0.02, release: 0.06, gain: 0.2 },
  wind: { partials: [[1, 1], [2, 0.25], [3, 0.12]], attack: 0.035, release: 0.08, gain: 0.3 },
  brass: { partials: [[1, 1]], wave: "sawtooth", attack: 0.03, release: 0.08, cut: 5, gain: 0.2 },
  string: { partials: [[1, 1]], wave: "sawtooth", attack: 0.06, release: 0.12, cut: 4, gain: 0.17 },
  voice: { partials: [[1, 1], [2, 0.35], [3, 0.2]], wave: "triangle", attack: 0.05, release: 0.12, gain: 0.3 },
};

// A drum: a tone that falls (from, to, how long) and noise through a filter.
type Drum = { tone?: [number, number, number, number]; noise?: [BiquadFilterType, number, number, number]; metal?: [number, number] };
const DRUMS: Record<string, Drum> = {
  kick: { tone: [130, 45, 0.28, 1], noise: ["lowpass", 900, 0.02, 0.3] },
  bass: { tone: [85, 42, 0.75, 1.1], noise: ["lowpass", 400, 0.05, 0.3] },
  snare: { tone: [230, 160, 0.09, 0.5], noise: ["highpass", 1400, 0.16, 0.6] },
  cross: { tone: [900, 700, 0.035, 0.5], noise: ["bandpass", 2400, 0.03, 0.7] },
  floor: { tone: [120, 75, 0.42, 0.9] }, tom: { tone: [150, 95, 0.36, 0.9] }, midtom: { tone: [185, 120, 0.3, 0.9] }, hightom: { tone: [230, 150, 0.26, 0.9] },
  hat: { noise: ["highpass", 7500, 0.06, 0.45] }, pedal: { noise: ["highpass", 6000, 0.045, 0.35] },
  ride: { noise: ["highpass", 6500, 0.5, 0.18], metal: [0.5, 0.06] }, crash: { noise: ["highpass", 4200, 1.3, 0.45], metal: [1, 0.04] },
  cymbal: { noise: ["highpass", 3600, 1.5, 0.45], metal: [1.2, 0.04] }, gong: { tone: [92, 78, 2.6, 0.5], noise: ["bandpass", 700, 2.4, 0.4], metal: [2, 0.03] },
  tambourine: { noise: ["highpass", 6800, 0.13, 0.45], metal: [0.12, 0.05] }, triangle: { metal: [1.4, 0.16] },
  wood: { tone: [1150, 1050, 0.05, 0.7] }, cowbell: { tone: [820, 800, 0.16, 0.4], metal: [0.1, 0.04] },
  shaker: { noise: ["bandpass", 6000, 0.07, 0.5] }, clap: { noise: ["bandpass", 1600, 0.11, 0.9] },
};

const loudness = (level: number) => (level / 127) ** 1.7;

export class Player {
  /** How fast, against what is written. */
  rate = 1;
  click = false;
  playing = false;
  private context: AudioContext | null = null;
  private master!: GainNode;
  private rows: GainNode[] = [];
  private noise!: AudioBuffer;
  private sound: Sound | null = null;
  private beats: [number, boolean][] = [];
  private at = { piece: 0, clock: 0 };          // a moment of the piece, and when it sounds
  private done = 0;                             // how far into the piece sounds have been set going
  private next = { note: 0, stroke: 0, click: 0 };
  private timer: ReturnType<typeof setInterval> | undefined;
  private muted = new Set<number>();

  constructor(private told: { bar: (measure: number | null) => void }) {}

  /** Has to be called by the press itself: a browser gives sound to no one else. */
  wake() {
    if (!this.context) {
      this.context = new AudioContext();
      const c = this.context, squeeze = c.createDynamicsCompressor();
      this.master = c.createGain();
      this.master.connect(squeeze).connect(c.destination);
      this.noise = c.createBuffer(1, c.sampleRate * 2, c.sampleRate);
      const data = this.noise.getChannelData(0);
      for (let k = 0; k < data.length; k++) data[k] = Math.random() * 2 - 1;
    }
    this.context.resume();
  }

  play(sound: Sound, from: number) {
    this.stop();
    if (!this.context || !sound.bars.length) return;
    const c = this.context;
    this.sound = sound;
    this.beats = clicks(sound);
    this.master.gain.cancelScheduledValues(c.currentTime);
    this.master.gain.setValueAtTime(1.8, c.currentTime);
    this.rows = sound.parts.map((_, k) => {
      const row = c.createGain();
      row.gain.value = this.muted.has(k) ? 0 : Math.min(1, 1.5 / Math.sqrt(sound.parts.length));
      row.connect(this.master);
      return row;
    });
    this.at = { piece: from, clock: c.currentTime + 0.12 };
    this.done = from;
    this.next = { note: firstFrom(sound.notes, from), stroke: firstFrom(sound.strokes, from), click: firstFrom(this.beats, from) };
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
    clearInterval(this.timer);
    if (!this.playing) return;
    this.playing = false;
    const c = this.context!, rows = this.rows;
    for (const row of rows) { row.gain.setTargetAtTime(0, c.currentTime, 0.03); }
    setTimeout(() => rows.forEach((row) => row.disconnect()), 300);
    this.told.bar(null);
  }

  /** Which second of the piece is sounding now. */
  position(): number {
    return this.at.piece + (this.context!.currentTime - this.at.clock) * this.rate;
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
    if (this.playing) this.rows[part]?.gain.setTargetAtTime(on ? 0 : Math.min(1, 1.5 / Math.sqrt(this.rows.length)), this.context!.currentTime, 0.02);
  }

  close() { this.stop(); this.context?.close(); this.context = null; }

  private fill() {
    const sound = this.sound!, c = this.context!;
    const until = this.at.piece + (c.currentTime + 0.25 - this.at.clock) * this.rate;
    if (until <= this.done) return;
    const when = (t: number) => Math.max(this.at.clock + (t - this.at.piece) / this.rate, c.currentTime);
    for (; this.next.note < sound.notes.length && sound.notes[this.next.note][0] < until; this.next.note++) {
      const [t, length, pitch, level, part] = sound.notes[this.next.note];
      this.note(TIMBRES[sound.parts[part].sound] ?? TIMBRES.piano, when(t), length / this.rate, pitch, loudness(level), this.rows[part]);
    }
    for (; this.next.stroke < sound.strokes.length && sound.strokes[this.next.stroke][0] < until; this.next.stroke++) {
      const [t, drum, level, part] = sound.strokes[this.next.stroke];
      this.drum(DRUMS[drum] ?? DRUMS.snare, when(t), loudness(level), this.rows[part]);
    }
    for (; this.next.click < this.beats.length && this.beats[this.next.click][0] < until; this.next.click++) {
      const [t, first] = this.beats[this.next.click];
      if (this.click) this.drum({ tone: [first ? 1900 : 1300, first ? 1900 : 1300, 0.03, 0.9] }, when(t), 0.5, this.master);
    }
    this.done = until;
  }

  private note(is: Timbre, at: number, length: number, pitch: number, loud: number, out: AudioNode) {
    const c = this.context!, hz = 440 * 2 ** ((pitch - 69) / 12), level = c.createGain(), top = loud * is.gain;
    // what rings dies away sooner the higher it is
    const ring = is.ring ? is.ring * Math.min(1.6, (440 / hz) ** 0.4) : 0, end = at + Math.max(length, is.attack + 0.01);
    level.gain.setValueAtTime(0.0001, at);
    level.gain.linearRampToValueAtTime(top, at + is.attack);
    if (ring) level.gain.setTargetAtTime(0, at + is.attack, ring / 3);
    level.gain.cancelAndHoldAtTime?.(end);
    level.gain.setTargetAtTime(0, end, is.release / 3);
    const over = end + is.release * 1.6;
    let into: AudioNode = level;
    if (is.cut) {
      const soft = c.createBiquadFilter();
      soft.type = "lowpass";
      soft.frequency.value = Math.min(hz * is.cut * (0.5 + loud), 12000);
      soft.connect(level);
      into = soft;
    }
    for (const [times, share] of is.partials) {
      if (hz * times > 15000) continue;
      const tone = c.createOscillator(), part = c.createGain();
      tone.type = is.wave ?? "sine";
      tone.frequency.value = hz * times;
      part.gain.value = share;
      tone.connect(part).connect(into);
      tone.start(at);
      tone.stop(over);
    }
    level.connect(out);
    setTimeout(() => level.disconnect(), (over - c.currentTime) * 1000 + 200);
  }

  private drum(is: Drum, at: number, loud: number, out: AudioNode) {
    const c = this.context!;
    const fade = (length: number, top: number): GainNode => {
      const level = c.createGain();
      level.gain.setValueAtTime(Math.max(top * loud, 0.0001), at);
      level.gain.exponentialRampToValueAtTime(0.0001, at + length);
      level.connect(out);
      setTimeout(() => level.disconnect(), (at + length - c.currentTime) * 1000 + 200);
      return level;
    };
    if (is.tone) {
      const [from, to, length, top] = is.tone, tone = c.createOscillator();
      tone.frequency.setValueAtTime(from, at);
      tone.frequency.exponentialRampToValueAtTime(to, at + length * 0.6);
      tone.connect(fade(length, top));
      tone.start(at);
      tone.stop(at + length);
    }
    if (is.noise) {
      const [type, hz, length, top] = is.noise, rush = c.createBufferSource(), filter = c.createBiquadFilter();
      rush.buffer = this.noise;
      filter.type = type;
      filter.frequency.value = hz;
      rush.connect(filter).connect(fade(length, top));
      rush.start(at, Math.random() * 0.4, length);
    }
    if (is.metal) {
      const level = fade(is.metal[0], is.metal[1]);
      for (const hz of [3720, 5170, 6890, 8230]) {
        const tone = c.createOscillator();
        tone.type = "triangle";
        tone.frequency.value = hz;
        tone.connect(level);
        tone.start(at);
        tone.stop(at + is.metal[0]);
      }
    }
  }
}
