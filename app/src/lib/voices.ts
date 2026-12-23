// The sounding of one note, stroke or roll: out of a recording where there is
// one (`samples.ts`), else out of the browser's own oscillators and noise.
// Shared by score playback (`player.ts`, which says when) and live playing
// (`instrument.ts`, which is told by a key).  Moved here unchanged from the
// player; `player.trace.test.ts` holds score playback to what it was.
import { choose, layers, named, placeOf, stretches, whenPlaced, type Clip, type Place, type Recorded, type Recordings } from "./samples";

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
export const STOPS: Record<string, string[]> = { hat: ["openhat", "halfhat"], pedal: ["openhat", "halfhat"], openhat: ["openhat", "halfhat"], halfhat: ["openhat", "halfhat"],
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
export type Timbre = { partials: [number, number][]; wave?: OscillatorType; attack: number; release: number; ring?: number; cut?: number; gain: number };
export const TIMBRES: Record<string, Timbre> = {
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
export type Drum = { tone?: [number, number, number, number]; noise?: [BiquadFilterType, number, number, number]; metal?: [number, number] };
export const DRUMS: Record<string, Drum> = {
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
  violinsolo: "string", violasolo: "string", cellosolo: "string", violinsolopizz: "pluck", violasolopizz: "pluck", cellosolopizz: "pluck",
  contrabasssolopizz: "pluck", contrabassfinger: "pluck", contrabasspluck: "pluck", contrabassmute: "pluck", ukulele: "pluck",
  recorder: "wind",
  handbells: "bell", udu: "midtom",
};

/** The sounds made here and not recorded. */
export const MADE = [...Object.keys(TIMBRES), ...Object.keys(DRUMS)];

/** What stands in for a recording that is not to be had (no network yet): its
 *  own line above, or that of the name it begins with, "crotales" for "crotalesbow". */
export function standIn(what: string): string {
  // a piece of a whole kit (`kits.json`: "drssnare", "nakedtom3") stands in as the General MIDI kit's piece
  what = what.replace(/^(?:drsbrush(?=.)|drs|unruly|naked)/, "").replace(/^swirl$/, "brush");
  const known = [...Object.keys(INSTEAD), ...Object.keys(DRUMS)].filter((k) => what.startsWith(k)).sort((a, b) => b.length - a.length)[0];
  return known ? INSTEAD[known] ?? known : what;
}

export const loudness = (level: number) => (level / 127) ** 1.7;

/** One sound going: `stop` cuts it short (a voice stolen, playback stopped),
 *  `release` lets it go the way the recording ends (a key let go). */
export type Voice = { what: string; part: number; note?: number; level: GainNode; until: number; stop: (over: number) => void; release: (from: number) => void; sources: AudioBufferSourceNode[]; speed: number };

/** A key's sound: let go (`release`), cut (`stop`), its pitch bent by some
 *  half tones, and, for a looped one, `extend` to be called every few tens of
 *  milliseconds so the next pass is set going in time. */
export type Pressed = { release: (from: number) => void; stop: (from: number) => void; bend: (by: number, from: number) => void; extend?: (now: number) => boolean };

/** A recording found for a name: which, how many half tones off, and its
 *  clips (as a part's shaping leaves them).  What of it is decoded is asked
 *  clip by clip (`samples.placeOf`). */
export type Found = { key: string; off: number; is: Recorded };

/** How a part's sounds are shaped where the owner changed its instrument
 *  (`variants.ts`): seconds to full loudness, then over `decay` down to
 *  `sustain` (0 to 1); seconds to die away when let go (null: as recorded);
 *  loudness layers (a recording's level) left out. */
export type Shaping = { attack: number; decay: number; sustain: number; release: number | null; muted: readonly number[] };

/** Instruments that are not the app's own recordings (brought in from a
 *  sample library, `sampler/`): asked first for every name they own. */
export interface Others {
  owns(what: string): boolean;
  stroke(what: string, at: number, level: number, out: AudioNode, shift: number, shaping: Shaping | null): void;
  tone(what: string, at: number, length: number, pitch: number, level: number, out: AudioNode, shaping: Shaping | null): void;
  press(what: string, at: number, pitch: number | null, level: number, out: AudioNode, shift: number, shaping: Shaping | null): Pressed;
}

/** A level's way over time, shaped: from nothing to `top` over the attack,
 *  then down to the sustain. */
export function envelope(gain: AudioParam, at: number, top: number, s: Shaping) {
  if (s.attack > 0) { gain.setValueAtTime(0.0001, at); gain.linearRampToValueAtTime(top, at + s.attack); }
  if (s.sustain < 1) gain.setTargetAtTime(top * Math.max(0.0001, s.sustain), at + s.attack, Math.max(0.005, s.decay) / 3);
}

export class Voices {
  list: Voice[] = [];
  /** Where the choice of a take comes from: 0 to 1, as `Math.random`.  Tests
   *  that need the same takes every time give their own. */
  random: () => number = () => Math.random();

  /** Brought-in instruments (`sampler/`), where there are any. */
  others: Others | null = null;
  /** Where there is one (live playing): cents every recording and tone is
   *  detuned by while it sounds, held or ringing, from one shared vibrato.
   *  Score playback has none and makes no connection for it. */
  detune: AudioNode | null = null;
  private kept = new Map<string, Recorded>();   // recordings as a part's shaping leaves them

  /** `out(part)`: where a part's sound goes; `recorded()`: the recordings had;
   *  `shaping(part)`: how a part's sounds are shaped, where they are. */
  constructor(private c: BaseAudioContext, private noise: AudioBuffer, private out: (part: number) => AudioNode, private recorded: () => Recordings | null,
    private shaping?: (part: number) => Shaping | null) {}

  /** The recording a name stands for, as a part plays it: with a shaping, its
   *  release and the layers left. */
  recording(what: string, part?: number): Found | null {
    const all = this.recorded(), found = all && named(all, what), is = found && all!.sounds[found.key];
    if (!found || !is) return null;
    const s = part === undefined ? null : this.shaping?.(part);
    return { ...found, is: s ? this.shaped(found.key, is, s) : is };
  }

  /** One of the takes chosen (`take`), and where it is decoded; null where
   *  it is not decoded.  Then nothing sounds in its place, neither another
   *  recording nor a stand-in (the owner, 2026-12-23: "I never want to hear
   *  the wrong sound"): a piece is not started before all of it is decoded
   *  (`samples.prepare`), and a key live waits for its part (`press`). */
  private ready(r: Found, of: Clip[]): [Clip, Place] | null {
    const all = this.recorded()!, clip = this.take(of), place = placeOf(all, r.key, clip);
    return place ? [clip, place] : null;
  }

  /** A key whose recording is on the device but not decoded yet: it sounds
   *  as soon as its part is (a few tens of milliseconds), as pressed then;
   *  let go or stopped before that, as it was. */
  private later(what: string, at: number, pitch: number | null, level: number, part: number, shift: number, rolled: boolean, r: Found, clip: Clip): Pressed {
    let now: Pressed | null = null, gone: "release" | "stop" | null = null, bent = 0;
    const c = this.c;
    void whenPlaced(this.recorded()!, r.key, clip, c.sampleRate).then((ok) => {
      if (!ok || gone === "stop") return;
      now = this.press(what, Math.max(at, c.currentTime), pitch, level, part, shift, rolled);
      if (bent) now.bend(bent, c.currentTime);
      if (gone === "release") now.release(c.currentTime);
    });
    return {
      release: (from) => (now ? now.release(from) : void (gone = "release")),
      stop: (from) => (now ? now.stop(from) : void (gone = "stop")),
      bend: (by, from) => (now ? now.bend(by, from) : void (bent = by)),
      extend: (t) => (now ? now.extend?.(t) ?? false : gone !== "stop"),
    };
  }

  private shaped(key: string, is: Recorded, s: Shaping): Recorded {
    const name = `${key} ${s.release} ${s.muted.join(",")}`;
    let out = this.kept.get(name);
    if (!out) {
      const levels = [...new Set(is.clips.map((c) => c[2]))], left = levels.filter((l) => !s.muted.includes(l));
      const keep = new Set(left.length ? left : levels);
      out = { ...is, release: s.release ?? is.release, clips: is.clips.filter((c) => keep.has(c[2])) };
      this.kept.set(name, out);
    }
    return out;
  }

  /** A struck note struck again while it rings: the old voice goes (in 60
   *  ms), as a bar or a string struck again stops ringing first, so that a
   *  note repeated over a pedal does not pile up its own recording's hiss and
   *  loudness (the owner, crotales and tubular bells, 0.8.0).  The new voice
   *  is marked with its note by `start`'s caller through `this.striking`. */
  again(what: string, part: number, pitch: number, at: number) {
    const note = Math.round(pitch);
    for (const v of this.list) if (v.part === part && v.what === what && v.note === note && v.until > at) v.stop(at);
    this.striking = note;
  }
  private striking: number | undefined;

  /** One of several takes of the same stroke, any of them each time, the
   *  same one twice in a row too (the owner, 2026-12-22: "Fully random").  A
   *  strict turn made a pattern of its own: two takes that differ at all were
   *  heard every other stroke. */
  take(of: Clip[]): Clip {
    return of.length < 2 ? of[0] : of[Math.min(of.length - 1, Math.floor(this.random() * of.length))];
  }

  /** Set one going.  `shape` says how loud over time, else it is as loud as
   *  `loud` and dies by itself or at `end`. */
  start(what: string, r: { key: string; is: Recorded }, [clip, p]: [Clip, Place], at: number, speed: number, loud: number, part: number,
    end: number | null, shape?: (level: GainNode, gain: number) => void, long?: number): Voice {
    const c = this.c, level = c.createGain(), gain = clip[5] * loud, over = end === null ? at + clip[1] / speed : end;
    level.gain.setValueAtTime(gain, at);
    shape?.(level, gain);
    const s = shape ? null : this.shaping?.(part);
    if (s) envelope(level.gain, at, gain, s);
    const sources: AudioBufferSourceNode[] = [];
    for (const [when, from, lasts] of long === undefined ? [[0, 0, clip[1]] as [number, number, number]] : stretches(clip[1], long * speed)) {
      const source = c.createBufferSource(), begin = at + when / speed;
      source.buffer = p.buffer;
      source.playbackRate.value = speed;
      if (long === undefined) source.connect(level);
      else {
        // one stretch fades into the next
        const edge = c.createGain(), fade = 0.22 / speed, stop = begin + lasts / speed;
        if (when) { edge.gain.setValueAtTime(0, begin); edge.gain.linearRampToValueAtTime(1, begin + fade); }
        if (stop < over) { edge.gain.setValueAtTime(1, Math.max(stop - fade, begin + (when ? fade : 0))); edge.gain.linearRampToValueAtTime(0, stop); }
        source.connect(edge).connect(level);
      }
      // never past what is decoded of it (`samples.needsOf`: as much as is played)
      source.start(begin, p.at + from, Math.min(lasts, Math.max(0, p.length - from)));
      this.detune?.connect(source.detune);
      sources.push(source);
    }
    let out: AudioNode = level;
    if (PLACE[r.key] && p.buffer.numberOfChannels === 1) {
      const pan = c.createStereoPanner();
      pan.pan.value = PLACE[r.key];
      out = level.connect(pan);
    }
    out.connect(this.out(part));
    const release = r.is.release;
    const stop = (from: number, quick = release) => {
      level.gain.cancelAndHoldAtTime?.(from);
      level.gain.setTargetAtTime(0, from, quick / 3);
      for (const s of sources) { try { s.stop(from + quick * 1.8); } catch { /* it has not begun */ } }
    };
    if (end !== null) stop(end);
    const shake = this.detune;
    sources[sources.length - 1].onended = () => { level.disconnect(); out.disconnect(); if (shake) for (const s of sources) shake.disconnect(s.detune); };
    this.list = this.list.filter((v) => v.until > c.currentTime);
    if (this.list.length >= MOST_VOICES) this.list.shift()!.stop(at);
    const note = this.striking;
    this.striking = undefined;
    const voice: Voice = { what, part, note, level, until: over + release * 1.8, stop: (from) => stop(from, 0.06), release: (from) => stop(from), sources, speed };
    this.list.push(voice);
    return voice;
  }

  stroke(what: string, at: number, level: number, part: number, shift: number): Voice | null {
    if (this.others?.owns(what)) { this.others.stroke(what, at, level, this.out(part), shift, this.shaping?.(part) ?? null); return null; }
    for (const v of this.list) if (v.part === part && STOPS[what]?.includes(v.what)) v.stop(at);
    const r = this.recording(what, part), of = r ? choose(r.is.clips, false, level, null) : [];
    // no two strokes are quite alike
    if (!r || !of.length) { this.drum(DRUMS[standIn(what)] ?? DRUMS.snare, at, loudness(level), this.out(part)); return null; }
    const other = of.length < 2 ? 2 ** ((Math.random() - 0.5) / 30) : 1, got = this.ready(r, of);
    if (!got) return null;
    return this.start(what, r, got, at, 2 ** ((shift + r.off) / 12) * other, loudness(level) * (0.96 + 0.08 * Math.random()), part, null);
  }

  tone(what: string, at: number, length: number, pitch: number, level: number, part: number): Voice | null {
    if (this.others?.owns(what)) { this.others.tone(what, at, length, pitch, level, this.out(part), this.shaping?.(part) ?? null); return null; }
    const r = this.recording(what, part), hit = r ? choose(r.is.clips, false, level, pitch) : [], held = r && !hit.length ? choose(r.is.clips, true, level, pitch) : [];
    if (!r || !(hit.length || held.length)) { this.note(TIMBRES[standIn(what)] ?? TIMBRES.piano, at, length, pitch, loudness(level), this.out(part)); return null; }
    const got = this.ready(r, hit.length ? hit : held);
    if (!got) return null;
    const clip = got[0], speed = 2 ** ((pitch + r.off - clip[4]!) / 12);
    if (!clip[3]) {
      const end = at + length + (r.is.ring ?? 0);
      this.again(what, part, pitch, at);
      return this.start(what, r, got, at, speed, loudness(level) * (0.97 + 0.06 * Math.random()), part, end < at + clip[1] / speed ? end : null);
    } else {
      return this.start(what, r, got, at, speed, loudness(level), part, at + Math.max(length, 0.06), undefined, length + r.is.release * 2);
    }
  }

  roll(what: string, at: number, length: number, pitch: number | null, levels: [number, number][], part: number, shift: number, hand: number) {
    const r = this.recording(what, part), can = r?.is.clips.filter((c) => c[3]) ?? [];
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
    const got = used.map((layer) => [layer, this.ready(r, choose(can, true, layer, pitch))] as const).filter((g): g is readonly [number, [Clip, Place]] => !!g[1]);
    for (const [layer, place] of got) {
      const clip = place[0], speed = 2 ** (((pitch === null ? shift : pitch - clip[4]!) + r.off) / 12);
      const share = (level: number) => { const { low, high, share } = layers(can, level); return layer === low && layer === high ? 1 : layer === low ? Math.sqrt(1 - share) : layer === high ? Math.sqrt(share) : 0; };
      this.start(what, r, place, at, speed, 1, part, at + length, (node, gain) => {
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

  // ------------------------------------------------------------- played live

  /** A key pressed, for as long as nobody knows: what sounds until `release`
   *  on what is returned.  `pitch` null: struck, at `shift` half tones.  A
   *  recording that dies by itself (a marimba, a drum) is let go `ring` after
   *  the key, as a written note ends; one that goes on (bowed, blown, rolled)
   *  is looped, each pass fading into the next, until the key is let go. */
  press(what: string, at: number, pitch: number | null, level: number, part: number, shift = 0, rolled = false): Pressed {
    if (this.others?.owns(what)) return this.others.press(what, at, pitch, level, this.out(part), shift, this.shaping?.(part) ?? null);
    const r = this.recording(what, part);
    if (pitch === null) {
      for (const v of this.list) if (v.part === part && STOPS[what]?.includes(v.what)) v.stop(at);
      // `rolled`: its recorded roll, where it has one, held as long as the key
      const hit = r && !(rolled && r.is.clips.some((c) => c[3])) ? choose(r.is.clips, false, level, null) : [], held = r && !hit.length ? choose(r.is.clips, true, level, null) : [];
      if (r && held.length) {
        const got = this.ready(r, held);
        return got ? this.loop(what, r, got, at, 2 ** ((shift + r.off) / 12), loudness(level), part) : this.later(what, at, pitch, level, part, shift, rolled, r, held[0]);
      }
      if (r && hit.length && !hit.some((c) => placeOf(this.recorded()!, r.key, c))) return this.later(what, at, pitch, level, part, shift, rolled, r, hit[0]);
      const v = this.stroke(what, at, level, part, shift);
      return { release: () => {}, stop: (from) => v?.stop(from), bend: () => {} };
    }
    const hit = r ? choose(r.is.clips, false, level, pitch) : [], held = r && !hit.length ? choose(r.is.clips, true, level, pitch) : [];
    if (r && (hit.length || held.length) && !(hit.length ? hit : held).some((c) => placeOf(this.recorded()!, r.key, c))) return this.later(what, at, pitch, level, part, shift, rolled, r, (hit.length ? hit : held)[0]);
    const got = r && (hit.length || held.length) ? this.ready(r, hit.length ? hit : held) : null;
    if (!r || !got) {
      const is = TIMBRES[standIn(what)] ?? TIMBRES.piano, n = this.note(is, at, null, pitch, loudness(level), this.out(part));
      const base = n.tones.map((t) => t.frequency.value);
      return { release: n.release, stop: n.stop, bend: (by, from) => n.tones.forEach((t, k) => t.frequency.setTargetAtTime(base[k] * 2 ** (by / 12), from, 0.01)) };
    }
    const clip = got[0];
    if (clip[3]) return this.loop(what, r, got, at, 2 ** ((pitch + r.off - clip[4]!) / 12), loudness(level), part);
    const speed = 2 ** ((pitch + r.off - clip[4]!) / 12);
    this.again(what, part, pitch, at);
    const v = this.start(what, r, got, at, speed, loudness(level) * (0.97 + 0.06 * Math.random()), part, null);
    v.until = Infinity;
    const ring = r.is.ring ?? 0;
    return {
      release: (from) => { v.until = from + ring + r.is.release * 1.8; v.release(from + ring); },
      stop: (from) => v.stop(from),
      bend: (by, from) => v.sources.forEach((s) => s.playbackRate.setTargetAtTime(speed * 2 ** (by / 12), from, 0.01)),
    };
  }

  /** A recording that goes on, looped: played whole, then again and again from
   *  a third of the way in (at most 1.2 s), each pass faded into the next over
   *  0.22 s of the recording, as `stretches` does for a written length.  The
   *  next pass is set going by `extend`, called often (`instrument.ts`). */
  private loop(what: string, r: Found, [clip, p]: [Clip, Place], at: number, speed: number, loud: number, part: number): Pressed {
    const c = this.c, level = c.createGain(), fade = 0.22, from = Math.min(0.35 * clip[1], 1.2);
    level.gain.setValueAtTime(clip[5] * loud, at);
    const s = this.shaping?.(part);
    if (s) envelope(level.gain, at, clip[5] * loud, s);
    let out: AudioNode = level;
    if (PLACE[r.key] && p.buffer.numberOfChannels === 1) {
      const pan = c.createStereoPanner();
      pan.pan.value = PLACE[r.key];
      out = level.connect(pan);
    }
    out.connect(this.out(part));
    const sources: AudioBufferSourceNode[] = [];
    let rate = speed, ends = at, done = false;
    const pass = (begin: number, offset: number) => {
      const source = c.createBufferSource(), edge = c.createGain(), lasts = Math.min(clip[1], p.length) - offset;
      source.buffer = p.buffer;
      source.playbackRate.value = rate;
      if (offset) { edge.gain.setValueAtTime(0, begin); edge.gain.linearRampToValueAtTime(1, begin + fade / rate); }
      const stop = begin + lasts / rate;
      edge.gain.setValueAtTime(1, stop - fade / rate);
      edge.gain.linearRampToValueAtTime(0, stop);
      source.connect(edge).connect(level);
      source.start(begin, p.at + offset, lasts);
      const shake = this.detune;
      shake?.connect(source.detune);
      if (done) source.stop(voice.until);
      source.onended = () => { edge.disconnect(); shake?.disconnect(source.detune); const k = sources.indexOf(source); if (k >= 0) sources.splice(k, 1); };
      sources.push(source);
      ends = stop;
    };
    const short = clip[1] < 4 * fade;
    pass(at, 0);
    const note = this.striking;
    this.striking = undefined;
    const voice: Voice = { what, part, note, level, until: Infinity, stop: (f) => finish(f, 0.06), release: (f) => finish(f), sources, speed };
    const finish = (f: number, quick = r.is.release) => {
      if (done) return;
      done = true;
      voice.until = f + quick * 1.8;
      level.gain.cancelAndHoldAtTime?.(f);
      level.gain.setTargetAtTime(0, f, quick / 3);
      for (const s of sources) { try { s.stop(f + quick * 1.8); } catch { /* not begun */ } }
      setTimeout(() => { level.disconnect(); out.disconnect(); }, (f + quick * 1.8 - c.currentTime) * 1000 + 300);
    };
    this.list = this.list.filter((v) => v.until > c.currentTime);
    if (this.list.length >= MOST_VOICES) this.list.shift()!.stop(at);
    this.list.push(voice);
    return {
      release: (f) => finish(f), stop: (f) => finish(f, 0.06),
      bend: (by, f) => { rate = speed * 2 ** (by / 12); sources.forEach((s) => s.playbackRate.setTargetAtTime(rate, f, 0.01)); },
      extend: (now) => {
        // the next pass begins as this one starts to fade, a little ahead of
        // time, also while a let-go key dies away
        if (short || (done && now > voice.until) || ends > voice.until) return false;
        if (ends - fade / rate - now < 0.15) pass(ends - fade / rate, from);
        return true;
      },
    };
  }

  // --------------------------------------------------- in place of recordings

  /** A note of oscillators; `length` null: it goes on until `release` is called
   *  on what is returned (live playing), which a score never asks. */
  note(is: Timbre, at: number, length: number | null, pitch: number, loud: number, out: AudioNode): { release: (from: number) => void; stop: (from: number) => void; tones: OscillatorNode[] } {
    const c = this.c, hz = 440 * 2 ** ((pitch - 69) / 12), level = c.createGain(), top = loud * is.gain;
    // what rings dies away sooner the higher it is
    const ring = is.ring ? is.ring * Math.min(1.6, (440 / hz) ** 0.4) : 0, end = at + Math.max(length ?? 0, is.attack + 0.01);
    level.gain.setValueAtTime(0.0001, at);
    level.gain.linearRampToValueAtTime(top, at + is.attack);
    if (ring) level.gain.setTargetAtTime(0, at + is.attack, ring / 3);
    const tones: OscillatorNode[] = [];
    const finish = (from: number, quick = is.release) => {
      level.gain.cancelAndHoldAtTime?.(from);
      level.gain.setTargetAtTime(0, from, quick / 3);
      const over = from + quick * 1.6;
      for (const t of tones) { try { t.stop(over); } catch { /* not begun */ } }
      setTimeout(() => level.disconnect(), (over - c.currentTime) * 1000 + 200);
    };
    if (length !== null) {
      level.gain.cancelAndHoldAtTime?.(end);
      level.gain.setTargetAtTime(0, end, is.release / 3);
    }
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
      if (this.detune) { const shake = this.detune; shake.connect(tone.detune); tone.onended = () => shake.disconnect(tone.detune); }
      tone.start(at);
      if (length !== null) tone.stop(over);
      tones.push(tone);
    }
    level.connect(out);
    if (length !== null) setTimeout(() => level.disconnect(), (over - c.currentTime) * 1000 + 200);
    return { release: (from) => finish(from), stop: (from) => finish(from, 0.06), tones };
  }

  drum(is: Drum, at: number, loud: number, out: AudioNode) {
    const c = this.c;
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

/** Two seconds of noise for the drums made here, and a little of a room. */
export function noiseOf(c: BaseAudioContext): AudioBuffer {
  const noise = c.createBuffer(1, c.sampleRate * 2, c.sampleRate);
  const data = noise.getChannelData(0);
  for (let k = 0; k < data.length; k++) data[k] = Math.random() * 2 - 1;
  return noise;
}

/** A room: a convolver fed by the gain returned, at `share`, into `into`. */
export function roomOf(c: BaseAudioContext, into: AudioNode, share: number): GainNode {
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
  const room = c.createGain();
  room.gain.value = share;
  room.connect(walls).connect(into);
  return room;
}
