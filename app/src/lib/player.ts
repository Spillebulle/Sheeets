// Playing a piece back.  The server says what sounds and when
// (`src/sheeets/sounding.py`); here it is made into sound, out of recordings
// of real instruments (`samples.ts`).  Where there is none, or it could not be
// had, the browser's own oscillators and noise do for it.
import { beside, choose, have, layers, named, prepare, stretches, type Clip, type Recorded, type Recordings } from "./samples";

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

/** How loud a roll is some seconds into it. */
export function levelAt(levels: [number, number][], at: number): number {
  let k = 0;
  while (k + 1 < levels.length && levels[k + 1][0] <= at) k++;
  const [t, low] = levels[k], next = levels[k + 1];
  return next ? low + ((next[1] - low) * Math.max(0, at - t)) / Math.max(0.001, next[0] - t) : low;
}

/** A roll as single strokes, thirteen a second, for what has no recording of
 *  one: [seconds after its start, how loud]. */
export function struck(length: number, levels: [number, number][], hand: number): [number, number][] {
  const times = Math.max(1, Math.round(length * 13)), each = length / times;
  return Array.from({ length: times }, (_, k) => [(k + hand) * each, Math.max(6, levelAt(levels, k * each) - (k ? 5 : 0))]);
}

// What is heard through what: these stop sounding when the other is struck.
const STOPS: Record<string, string[]> = { hat: ["openhat", "halfhat"], pedal: ["openhat", "halfhat"], openhat: ["openhat", "halfhat"], halfhat: ["openhat", "halfhat"],
  hatsplash: ["openhat", "halfhat"], triangleshut: ["triangle", "trianglehigh"], congashut: ["congahigh", "congalow"], bongoshut: ["bongohigh", "bongolow"],
  cymbalshut: ["suspended", "cymbalstick", "crash", "splash", "china", "sizzle", "softcrash", "brushcrash", "cymbalbell", "cymbalbow"], clashshut: ["clash"],
  bassshut: ["bass"], frameshut: ["framedrum", "framesmall"], vibraphoneshut: ["vibraphone", "vibraphonehard", "vibraphonebow"] };
// Where a thing stands, from left (-1) to right.
const PLACE: Record<string, number> = { hat: -0.35, pedal: -0.35, halfhat: -0.3, kithigh: -0.15, ride: 0.2, kitlow: 0.15, timpani: 0.1, bass: -0.1, triangle: 0.25, wood: 0.2,
  woodlow: 0.1, cowbell: 0.15, tambourine: 0.2, glockenspiel: -0.3, xylophone: -0.2, marimba: -0.15, chimes: 0.3, harp: -0.35, bongohigh: -0.15, bongolow: 0.1,
  temple1: 0.25, temple2: 0.15, temple3: 0.05, temple4: -0.05, temple5: -0.15, block1: 0.25, block2: 0.15, block3: 0.05, block4: -0.05, block5: -0.15,
  crotales: 0.15, crotalesbow: 0.15, splash: -0.1, china: 0.3, stack: -0.2, castanets: 0.2, eggshaker: 0.25, whip: 0.2, ratchet: 0.2, sleigh: 0.2,
  congahigh: -0.1, congalow: 0.15, horn: -0.15, trumpet: 0.1, trombone: 0.2, tuba: 0.3, violins: -0.3, cellos: 0.25, contrabass: 0.35, claves: 0.2, shaker: 0.25 };
const MOST_VOICES = 72;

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

// Which of these does for a recording that is not there.
const INSTEAD: Record<string, string> = {
  glockenspiel: "bell", crotales: "bell", vibraphone: "vibes", chimes: "chimes", marimba: "mallet", xylophone: "mallet", timpani: "timpani", piano: "piano", harp: "pluck",
  organ: "organ", voice: "voice", flute: "wind", oboe: "wind", clarinet: "wind", bassoon: "wind", saxophone: "wind", trumpet: "brass", horn: "brass", trombone: "brass",
  tuba: "brass", violins: "string", cellos: "string", contrabass: "string",
  snareoff: "tom", kitsnare: "snare", kitcross: "cross", kitrim: "snare", rim: "snare", sticks: "cross", field: "snare", tenor: "floor", kitfloor: "floor", kittom: "tom",
  kitmidtom: "midtom", kithightom: "hightom", halfhat: "hat", openhat: "ride", ridebell: "ride", splash: "crash", china: "crash", suspended: "cymbal", cymbalstick: "cymbal",
  clash: "crash", tamtam: "gong", fingercymbal: "triangle", triangleshut: "triangle", saucer: "triangle", agogohigh: "cowbell", agogolow: "cowbell", anvil: "cowbell", brake: "cowbell",
  belltree: "triangle", marktree: "triangle", sleigh: "tambourine", woodlow: "wood", temple: "wood", logdrum: "wood", claves: "wood", castanets: "wood", whip: "clap",
  ratchet: "shaker", guiro: "shaker", vibraslap: "shaker", cabasa: "shaker", maracas: "shaker", bongohigh: "hightom", bongolow: "midtom", congahigh: "midtom",
  tabor: "tom", fieldhigh: "snare", marching: "snare", brush: "shaker", soft: "tom", framedrum: "floor", framesmall: "tom", bigdrum: "bass", bassshut: "bass",
  darbuka: "midtom", djembe: "midtom", bongoshut: "cross", cuica: "tom", ocean: "shaker", stack: "crash", sizzle: "cymbal", softcrash: "crash", hatsplash: "crash",
  windgong: "gong", tunedgong: "gong", thunder: "gong", slit: "wood", block: "wood", stone: "wood", eggshaker: "shaker", rainstick: "shaker", windmachine: "shaker",
  windchimes: "triangle", slidewhistle: "triangle", fingersnap: "cross", stomp: "kick", thigh: "clap", soloclap: "clap", handchimes: "bell", balafon: "mallet", steelpan: "bell",
  kalimba: "pluck", glasses: "wind", kitlow: "floor", kithigh: "hightom", flexatone: "triangle", whistle: "triangle", siren: "triangle", frameshut: "cross", piccolosnare: "snare", turtle: "wood", congalow: "tom", congashut: "cross", timbalehigh: "hightom", timbalelow: "midtom", cajon: "kick",
  celesta: "bell", harpsichord: "pluck", violas: "string", violinspizz: "pluck", violaspizz: "pluck", cellospizz: "pluck", contrabasspizz: "pluck", piccolo: "wind",
  kitbuzz: "snare", bassrub: "gong", guitar: "pluck", accordion: "organ", tubularglockenspiel: "bell",
};

/** The sounds made here and not recorded. */
export const MADE = [...Object.keys(TIMBRES), ...Object.keys(DRUMS)];

/** What stands in for a recording that is not to be had (no network yet): its
 *  own line above, or that of the name it begins with, "crotales" for "crotalesbow". */
export function standIn(what: string): string {
  const known = [...Object.keys(INSTEAD), ...Object.keys(DRUMS)].filter((k) => what.startsWith(k)).sort((a, b) => b.length - a.length)[0];
  return known ? INSTEAD[known] ?? known : what;
}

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
  private began = 0;
  private done = 0;                             // how far into the piece sounds have been set going
  private next = { note: 0, stroke: 0, roll: 0, click: 0 };
  private timer: ReturnType<typeof setInterval> | undefined;
  private muted = new Set<number>();
  private recorded: Recordings | null = null;
  private room!: GainNode;
  private voices: { what: string; part: number; level: GainNode; until: number; stop: (over: number) => void }[] = [];
  private turn = new Map<string, number>();     // which of several recordings was last heard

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
      // A little of a room round it all.
      const walls = c.createConvolver(), size = Math.round(c.sampleRate * 1.4), echo = c.createBuffer(2, size, c.sampleRate);
      for (let side = 0; side < 2; side++) {
        const wave = echo.getChannelData(side);
        let dull = 0;
        for (let k = Math.round(c.sampleRate * 0.012); k < size; k++) {
          dull += 0.45 * ((Math.random() * 2 - 1) - dull);
          wave[k] = dull * Math.exp((-5.5 * k) / size);
        }
      }
      walls.buffer = echo;
      this.room = c.createGain();
      this.room.gain.value = 0.16;
      this.room.connect(walls).connect(this.master);
    }
    this.context.resume();
  }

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
      const row = c.createGain();
      row.gain.value = this.muted.has(k) ? 0 : Math.min(1, 1.5 / Math.sqrt(sound.parts.length));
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

  private hush(): boolean {
    clearInterval(this.timer);
    if (!this.playing) return false;
    this.playing = false;
    const c = this.context!, rows = this.rows;
    for (const v of this.voices) v.stop(c.currentTime + 0.25);
    this.voices = [];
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
    if (this.playing) this.rows[part]?.gain.setTargetAtTime(on ? 0 : Math.min(1, 1.5 / Math.sqrt(this.rows.length)), this.context!.currentTime, 0.02);
  }

  close() { this.stop(); this.context?.close(); this.context = null; }

  private fill() {
    const sound = this.sound!, c = this.context!;
    const until = this.at.piece + (c.currentTime + 0.25 - this.at.clock) * this.rate;
    if (until <= this.done) return;
    const when = (t: number) => Math.max(this.at.clock + (t - this.at.piece) / this.rate, c.currentTime);
    for (; this.next.note < sound.notes.length && sound.notes[this.next.note][0] < until; this.next.note++) {
      const [t, length, pitch, level, part, what] = sound.notes[this.next.note];
      this.tone(what, when(t), length / this.rate, pitch, level, part);
    }
    for (; this.next.stroke < sound.strokes.length && sound.strokes[this.next.stroke][0] < until; this.next.stroke++) {
      const [t, what, level, part, shift] = sound.strokes[this.next.stroke];
      this.stroke(what, when(t), level, part, shift);
    }
    for (; this.next.roll < sound.rolls.length && sound.rolls[this.next.roll][0] < until; this.next.roll++) {
      const [t, length, what, pitch, levels, part, shift, hand] = sound.rolls[this.next.roll];
      this.roll(what, when(t), length / this.rate, pitch, levels.map(([at, l]) => [at / this.rate, l]), part, shift, hand);
    }
    for (; this.next.click < this.beats.length && this.beats[this.next.click][0] < until; this.next.click++) {
      const [t, first] = this.beats[this.next.click];
      if (this.click) this.drum({ tone: [first ? 1900 : 1300, first ? 1900 : 1300, 0.03, 0.9] }, when(t), 0.5, this.master);
    }
    this.done = until;
  }

  // ------------------------------------------------------------ recordings

  private recording(what: string): { key: string; off: number; is: Recorded; buffer: AudioBuffer } | null {
    const found = this.recorded && named(this.recorded, what), buffer = found && have(found.key);
    return found && buffer ? { ...found, is: this.recorded!.sounds[found.key], buffer } : null;
  }

  /** One of several recordings of the same stroke, never the same twice. */
  private next1(key: string, of: Clip[]): Clip {
    const k = ((this.turn.get(key) ?? -1) + 1) % of.length;
    this.turn.set(key, k);
    return of[k];
  }

  /** Set one going.  `shape` says how loud over time, else it is as loud as
   *  `loud` and dies by itself or at `end`. */
  private start(what: string, r: { key: string; is: Recorded; buffer: AudioBuffer }, clip: Clip, at: number, speed: number, loud: number, part: number,
    end: number | null, shape?: (level: GainNode, gain: number) => void, long?: number): void {
    const c = this.context!, level = c.createGain(), gain = clip[5] * loud, over = end === null ? at + clip[1] / speed : end;
    level.gain.setValueAtTime(gain, at);
    shape?.(level, gain);
    const sources: AudioBufferSourceNode[] = [];
    for (const [when, from, lasts] of long === undefined ? [[0, 0, clip[1]] as [number, number, number]] : stretches(clip[1], long * speed)) {
      const source = c.createBufferSource(), begin = at + when / speed;
      source.buffer = r.buffer;
      source.playbackRate.value = speed;
      if (long === undefined) source.connect(level);
      else {
        // one stretch fades into the next
        const edge = c.createGain(), fade = 0.22 / speed, stop = begin + lasts / speed;
        if (when) { edge.gain.setValueAtTime(0, begin); edge.gain.linearRampToValueAtTime(1, begin + fade); }
        if (stop < over) { edge.gain.setValueAtTime(1, Math.max(stop - fade, begin + (when ? fade : 0))); edge.gain.linearRampToValueAtTime(0, stop); }
        source.connect(edge).connect(level);
      }
      source.start(begin, clip[0] + from, lasts);
      sources.push(source);
    }
    let out: AudioNode = level;
    if (PLACE[r.key] && r.buffer.numberOfChannels === 1) {
      const pan = c.createStereoPanner();
      pan.pan.value = PLACE[r.key];
      out = level.connect(pan);
    }
    out.connect(this.rows[part]);
    const release = r.is.release;
    const stop = (from: number, quick = release) => {
      level.gain.cancelAndHoldAtTime?.(from);
      level.gain.setTargetAtTime(0, from, quick / 3);
      for (const s of sources) { try { s.stop(from + quick * 1.8); } catch { /* it has not begun */ } }
    };
    if (end !== null) stop(end);
    sources[sources.length - 1].onended = () => { level.disconnect(); out.disconnect(); };
    this.voices = this.voices.filter((v) => v.until > c.currentTime);
    if (this.voices.length >= MOST_VOICES) this.voices.shift()!.stop(at);
    this.voices.push({ what, part, level, until: over + release * 1.8, stop: (from) => stop(from, 0.06) });
  }

  private stroke(what: string, at: number, level: number, part: number, shift: number) {
    for (const v of this.voices) if (v.part === part && STOPS[what]?.includes(v.what)) v.stop(at);
    const r = this.recording(what), of = r ? choose(r.is.clips, false, level, null) : [];
    if (!r || !of.length) { this.drum(DRUMS[standIn(what)] ?? DRUMS.snare, at, loudness(level), this.rows[part]); return; }
    // no two strokes are quite alike
    const other = of.length < 2 ? 2 ** ((Math.random() - 0.5) / 30) : 1;
    this.start(what, r, this.next1(`${r.key} ${of[0][2]}`, of), at, 2 ** ((shift + r.off) / 12) * other, loudness(level) * (0.96 + 0.08 * Math.random()), part, null);
  }

  private tone(what: string, at: number, length: number, pitch: number, level: number, part: number) {
    const r = this.recording(what), hit = r ? choose(r.is.clips, false, level, pitch) : [], held = r && !hit.length ? choose(r.is.clips, true, level, pitch) : [];
    if (!r || !(hit.length || held.length)) { this.note(TIMBRES[standIn(what)] ?? TIMBRES.piano, at, length, pitch, loudness(level), this.rows[part]); return; }
    const key = `${r.key} ${hit[0]?.[2] ?? held[0][2]} ${Math.round(pitch)}`;
    if (hit.length) {
      const also = hit.length < 2 ? beside(r.is.clips, hit[0], pitch) : null;
      const clip = this.next1(key, also ? [hit[0], also] : hit), speed = 2 ** ((pitch + r.off - clip[4]!) / 12), end = at + length + (r.is.ring ?? 0);
      this.start(what, r, clip, at, speed, loudness(level) * (0.97 + 0.06 * Math.random()), part, end < at + clip[1] / speed ? end : null);
    } else {
      const clip = this.next1(key, held), speed = 2 ** ((pitch + r.off - clip[4]!) / 12);
      this.start(what, r, clip, at, speed, loudness(level), part, at + Math.max(length, 0.06), undefined, length + r.is.release * 2);
    }
  }

  private roll(what: string, at: number, length: number, pitch: number | null, levels: [number, number][], part: number, shift: number, hand: number) {
    const r = this.recording(what), can = r?.is.clips.filter((c) => c[3]) ?? [];
    if (!r || !can.length) {
      for (const [after, level] of struck(length, levels, hand)) {
        if (pitch === null) this.stroke(what, at + after, level, part, shift);
        else this.tone(what, at + after, length / Math.max(1, Math.round(length * 13)), pitch, level, part);
      }
      return;
    }
    // Of the recorded rolls, the soft one and the loud one at once, the one
    // turned down as the other comes up.
    const all = levels.map(([, l]) => l), ends = [...new Set([Math.min(...all), Math.max(...all)].flatMap((l) => { const { low, high } = layers(can, l); return [low, high]; }))].sort((a, b) => a - b);
    const used = [...new Set(can.map((c) => c[2]))].filter((l) => l >= ends[0] && l <= ends[ends.length - 1]).sort((a, b) => a - b);
    for (const layer of used) {
      const clip = this.next1(`${r.key} roll ${layer}`, choose(can, true, layer, pitch)), speed = 2 ** (((pitch === null ? shift : pitch - clip[4]!) + r.off) / 12);
      const share = (level: number) => { const { low, high, share } = layers(can, level); return layer === low && layer === high ? 1 : layer === low ? Math.sqrt(1 - share) : layer === high ? Math.sqrt(share) : 0; };
      this.start(what, r, clip, at, speed, 1, part, at + length, (node, gain) => {
        node.gain.setValueAtTime(gain * loudness(levels[0][1]) * share(levels[0][1]), at);
        for (let k = 1; k < levels.length; k++) {
          // in small steps, as neither how loud nor how much of it is a straight line
          for (let n = 1; n <= 4; n++) {
            const when = levels[k - 1][0] + ((levels[k][0] - levels[k - 1][0]) * n) / 4, level = levelAt(levels, when);
            node.gain.linearRampToValueAtTime(gain * loudness(level) * share(level), at + when);
          }
        }
      }, length + r.is.release * 2);
    }
  }

  // --------------------------------------------------- in place of recordings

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
