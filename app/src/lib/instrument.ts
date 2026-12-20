// Playing an instrument live: a key goes down, it sounds; it comes up, it
// stops.  The same voices as score playback (`voices.ts`) on the app's one
// AudioContext (`audio.ts`), through a way out of its own: a level, a
// brightness, a room.  A module, not a component: a held note and a connected
// keyboard outlive a screen.  Nothing here runs until the first key or tap.
import { sharedContext, overall } from "./audio";
import { prepareNames, type Recordings } from "./samples";
import { noiseOf, roomOf, standIn, TIMBRES, Voices, type Pressed, type Shaping } from "./voices";
import { Sampler, IMPORTED } from "./sampler/play";
import { makeReady } from "./sampler/bring";

/** What the instrument played is changed by (`variants.ts` makes it). */
export type Change = { pitchBy: number; level: (l: number) => number; gain: number; pan: number; corner: number; room: number; shaping: Shaping | null };

/** How the modulation wheel is heard: a pitch's vibrato (what is bowed, blown
 *  or sung), a vibraphone's motor, a tremolo on what is struck or plucked and
 *  rings (a glockenspiel, a piano: their pitch does not waver), or nothing on
 *  a drum.  Each from one shared wave, so a note let go to ring goes on as it
 *  was while it was held. */
export type Wheel = "vibrato" | "motor" | "tremolo" | "none";
export const wheelOf = (key: string, pitched: boolean): Wheel =>
  !pitched ? "none" : key.startsWith("vibraphone") ? "motor" : TIMBRES[standIn(key)]?.ring ? "tremolo" : "vibrato";
/** What the wheel does, as a screen says it ("" for nothing). */
export const wheelName = (wheel: Wheel): string => ({ vibrato: "Vibrato", motor: "Motor", tremolo: "Tremolo", none: "" })[wheel];

export type Curve = "soft" | "normal" | "hard" | "fixed";

/** Instruments a key's touch changes nothing on: a pipe organ's, a
 *  harpsichord's and an accordion's keys open or pluck the same however hard
 *  they are pressed (the owner, 0.8.0).  Played live at one level, `TOUCHLESS_LEVEL`. */
export const touchless = (key: string): boolean => /^(organ|harpsichord|accordion)/.test(key);
export const TOUCHLESS_LEVEL = 100;

/** How hard a key was struck (1 to 127) as the instrument is to hear it. */
export function curved(velocity: number, curve: Curve, fixed = 100): number {
  const v = Math.max(1, Math.min(127, velocity));
  if (curve === "fixed") return Math.max(1, Math.min(127, fixed));
  const power = curve === "soft" ? 0.6 : curve === "hard" ? 1.6 : 1;
  return Math.max(1, Math.round(127 * (v / 127) ** power));
}

/** A brightness from 0 to 1 as the low-pass filter's corner, 300 Hz to 20 kHz. */
export const cornerOf = (bright: number): number => Math.round(300 * 2 ** (Math.max(0, Math.min(1, bright)) * Math.log2(20000 / 300)));

/** Where everything played live goes: turned up, and held under full scale by
 *  a limiter that only acts on what would go over (`NOTES.md`, "Live sound:
 *  crackling, dullness and loudness").  The browser's compressor as it comes
 *  (threshold -24 dB, ratio 12, knee 30) worked on every note: it moved the
 *  loudness by 5 to 10 dB within a chord, put a twentieth to a thirtieth of
 *  the sound out as distortion, and still let chords over full scale. */
export function wayOut(c: BaseAudioContext): GainNode {
  const master = c.createGain(), limit = c.createDynamicsCompressor(), edge = c.createWaveShaper();
  master.gain.value = LIMIT.master;
  limit.threshold.value = LIMIT.threshold;
  limit.knee.value = LIMIT.knee;
  limit.ratio.value = LIMIT.ratio;
  limit.attack.value = LIMIT.attack;
  limit.release.value = LIMIT.release;
  edge.curve = rounded();
  edge.oversample = "2x";
  master.connect(limit).connect(edge).connect(overall(c));
  return master;
}
export const LIMIT = { master: 1.2, threshold: -6, knee: 0, ratio: 20, attack: 0.003, release: 0.25 };

/** What gets past the limiter at the start of a loud chord, before it has
 *  acted, rounded off under full scale instead of cut at it: straight up to
 *  0.7, then bending towards 1 and never reaching it. */
export function rounded(n = 4097): Float32Array<ArrayBuffer> {
  const curve = new Float32Array(n), knee = 0.7;
  for (let k = 0; k < n; k++) {
    const x = (2 * k) / (n - 1) - 1, a = Math.abs(x);
    curve[k] = Math.sign(x) * (a <= knee ? a : knee + (1 - knee) * Math.tanh((a - knee) / (1 - knee)));
  }
  return curve;
}

/** `imported`: from a brought-in library, whose sources the shared vibrato
 *  does not reach: it is bent by the timer instead, while the key is down. */
type Down = { pressed: Pressed; pitch: number | null; strokes?: ReturnType<typeof setInterval>; imported?: boolean };

export class Live {
  /** 0 to 1. */
  volume = 0.8;
  bright = 1;
  reverb = 0.16;
  /** Half tones the bend reaches either way. */
  bendRange = 2;
  private c: AudioContext | null = null;
  private offline = false;
  private voices!: Voices;
  private sampler!: Sampler;
  private row!: GainNode;
  private own!: GainNode;                     // the variant's level, place and brightness, before the row
  private ownPan!: StereoPannerNode;
  private ownDull!: BiquadFilterNode;
  private change: Change | null = null;
  private wheel: Wheel = "none";
  private mod = 0;
  private motor: { osc: OscillatorNode; depth: GainNode } | null = null;      // loudness up and down: motor, tremolo
  private shake!: { osc: OscillatorNode; depth: GainNode };                    // pitch: vibrato, in cents
  private filter!: BiquadFilterNode;
  private room!: GainNode;
  private recorded: Recordings | null = null;
  private down = new Map<number, Down>();
  private fading: Pressed[] = [];             // looped, let go, dying away
  private kept = new Set<number>();            // let go while the pedal is down
  private pedal = false;
  private bent = 0;
  private timer: ReturnType<typeof setInterval> | undefined;
  /** Times from a key's message to its sound being set going, in ms (the last few). */
  readonly handling: number[] = [];

  get context(): AudioContext | null { return this.c; }
  get sustaining(): boolean { return this.pedal; }
  get sounding(): number { return this.down.size; }

  /** Has to be called by a press the first time: a browser starts sound for no
   *  one else (a MIDI message is not a press).  `into`: another context to
   *  play into (an offline one, for measuring what comes out). */
  wake(into?: BaseAudioContext): AudioContext {
    if (!this.c) {
      this.offline = !!into;
      const c = (this.c = (into ?? sharedContext()) as AudioContext), master = wayOut(c);
      this.filter = c.createBiquadFilter();
      this.filter.type = "lowpass";
      this.filter.frequency.value = cornerOf(this.bright);
      this.filter.connect(master);
      this.room = roomOf(c, master, this.reverb);
      this.row = c.createGain();
      this.row.gain.value = this.volume;
      this.row.connect(this.filter);
      this.row.connect(this.room);
      this.own = c.createGain();
      this.ownPan = c.createStereoPanner();
      this.ownDull = c.createBiquadFilter();
      this.ownDull.type = "lowpass";
      this.ownDull.frequency.value = cornerOf(1);
      this.own.connect(this.ownPan).connect(this.ownDull).connect(this.row);
      this.voices = new Voices(c, noiseOf(c), () => this.own, () => this.recorded, () => this.change?.shaping ?? null);
      this.sampler = new Sampler(c);
      this.voices.others = this.sampler;
      // one wave into the detune of every recording and tone that sounds
      // (`Voices.detune`), there from the start so that the wheel reaches
      // notes already sounding
      const osc = c.createOscillator(), depth = c.createGain();
      osc.frequency.value = 5.5;
      depth.gain.value = 0;
      osc.connect(depth);
      osc.start();
      this.voices.detune = depth;
      this.shake = { osc, depth };
      this.applyChange();
    }
    if (this.c.state === "suspended" && !this.offline) this.c.resume();
    return this.c;
  }

  /** Whether sound may start: made, and not held back by the browser. */
  get awake(): boolean { return !!this.c && this.c.state === "running"; }

  /** Have the recordings of what will be played; one brought in from a
   *  sample library is decoded from this device's copy (`said`: how far). */
  async load(names: string[], said?: (done: number, of: number) => void): Promise<number> {
    const c = this.wake();
    const own = names.filter((n) => !n.startsWith(IMPORTED)), other = names.filter((n) => n.startsWith(IMPORTED));
    let lost = 0;
    for (const n of other) lost += await makeReady(this.sampler, c, n, said);
    if (own.length || !this.recorded) this.recorded = await prepareNames(own, c.sampleRate);
    return lost;
  }

  /** The instrument as changed by a variant, or as recorded (null). */
  setChange(change: Change | null) { this.change = change; this.applyChange(); }

  private applyChange() {
    if (!this.c) return;
    const x = this.change, at = this.c.currentTime;
    this.own.gain.setTargetAtTime(x?.gain ?? 1, at, 0.02);
    this.ownPan.pan.setTargetAtTime(x?.pan ?? 0, at, 0.02);
    this.ownDull.frequency.setTargetAtTime(x?.corner ?? cornerOf(1), at, 0.02);
    this.room.gain.setTargetAtTime(this.reverb * ((x?.room ?? 0.16) / 0.16), at, 0.05);
  }

  /** How the modulation wheel is heard from now on, and how far it is (0 to 1). */
  setWheel(wheel: Wheel) { this.wheel = wheel; this.modulate(this.mod); }
  modulate(amount: number) {
    this.mod = Math.max(0, Math.min(1, amount));
    if (!this.c) return;
    const motor = this.wheel === "motor" || this.wheel === "tremolo" ? this.mod : 0, vibrato = this.wheel === "vibrato" ? this.mod : 0;
    if (motor && !this.motor) {
      // the vibraphone's fans: its loudness rising and falling, faster as the wheel goes up
      const osc = this.c.createOscillator(), depth = this.c.createGain();
      depth.gain.value = 0;
      osc.connect(depth).connect(this.own.gain);
      osc.start();
      this.motor = { osc, depth };
    }
    if (this.motor) {
      const at = this.c.currentTime;
      const tremolo = this.wheel === "tremolo";
      this.motor.osc.frequency.setTargetAtTime(tremolo ? 4.5 + 2 * motor : 2 + 6 * motor, at, 0.05);
      this.motor.depth.gain.setTargetAtTime((tremolo ? 0.3 : 0.45) * motor * (this.change?.gain ?? 1), at, 0.05);
    }
    // up to a third of a half tone either way
    this.shake.depth.gain.setTargetAtTime(33 * vibrato, this.c.currentTime, 0.05);
    if (vibrato && !this.timer && [...this.down.values()].some((d) => d.imported)) this.timer = setInterval(() => this.extend(), 30);
  }

  /** When a message stamped `stamp` (performance.now's clock) is to sound: now,
   *  as it came in, never before. */
  when(stamp?: number): number {
    const c = this.c!;
    if (stamp === undefined) return c.currentTime;
    const ms = performance.now() - stamp;
    this.handling.push(ms);
    if (this.handling.length > 16) this.handling.shift();
    return c.currentTime;
  }

  /** A key down: `id` names it for the `release` (a MIDI note, a finger). */
  press(id: number, what: string, pitch: number | null, level: number, stamp?: number) {
    if (!this.c) return;
    const at = this.when(stamp), was = this.down.get(id), x = this.change;
    if (was) this.let(was, at);
    this.kept.delete(id);
    if (touchless(what)) level = TOUCHLESS_LEVEL;
    else if (x) level = x.level(level);
    if (x && pitch !== null) pitch += x.pitchBy;
    const pressed = this.voices.press(what, at, pitch, level, 0, pitch === null ? x?.pitchBy ?? 0 : 0);
    if (this.bent && pitch !== null) pressed.bend(this.bent, at);
    const imported = !!this.voices.others?.owns(what);
    this.down.set(id, { pressed, pitch, imported });
    if ((pressed.extend || (imported && this.wheel === "vibrato" && this.mod > 0)) && !this.timer) this.timer = setInterval(() => this.extend(), 30);
  }

  /** A key held on a struck sound becomes a roll: its recorded roll where
   *  there is one, else single strokes, thirteen a second, until let go. */
  roll(id: number, what: string, level: number) {
    if (!this.c) return;
    const one = this.down.get(id);
    if (!one || one.pitch !== null || one.strokes) return;
    const x = this.change, at = this.c.currentTime, shift = x?.pitchBy ?? 0, loud = x ? x.level(level) : level;
    const r = this.voices.recording(what);
    if (r?.is.clips.some((c) => c[3])) {
      one.pressed.stop(at + 0.05);
      const pressed = this.voices.press(what, at + 0.02, null, loud, 0, shift, true);
      this.down.set(id, { pressed, pitch: null });
      if (pressed.extend && !this.timer) this.timer = setInterval(() => this.extend(), 30);
      return;
    }
    let hand = 0;
    one.strokes = setInterval(() => {
      if (!this.c) return;
      this.voices.press(what, this.c.currentTime, null, Math.max(6, loud - 8 + (hand++ % 2) * 4), 0, shift);
    }, 1000 / 13);
  }

  release(id: number, stamp?: number) {
    if (!this.c) return;
    if (this.pedal && this.down.has(id)) { this.kept.add(id); return; }
    const one = this.down.get(id);
    if (!one) return;
    clearInterval(one.strokes);
    this.let(one, this.when(stamp));
    this.down.delete(id);
  }

  /** The sustain pedal: what is let go while it is down sounds on until it comes up. */
  sustain(on: boolean) {
    this.pedal = on;
    if (on || !this.c) return;
    const at = this.c.currentTime;
    for (const id of this.kept) { const one = this.down.get(id); if (one) { clearInterval(one.strokes); this.let(one, at); } this.down.delete(id); }
    this.kept.clear();
  }

  /** Pitch bend, -1 to 1 of `bendRange`. */
  bend(amount: number) {
    this.bent = Math.max(-1, Math.min(1, amount)) * this.bendRange;
    if (!this.c) return;
    const at = this.c.currentTime;
    for (const one of this.down.values()) if (one.pitch !== null) one.pressed.bend(this.bent + (one.imported ? this.wobble(at) : 0), at);
  }

  /** The vibrato's bend now for a brought-in sound, in half tones: up to a third of one either way, 5.5 a second. */
  private wobble(at: number): number {
    return this.wheel === "vibrato" && this.mod > 0 ? 0.33 * this.mod * Math.sin(2 * Math.PI * 5.5 * at) : 0;
  }

  /** Everything stops at once, the pedal too. */
  panic() {
    this.pedal = false;
    this.kept.clear();
    if (this.c) {
      const at = this.c.currentTime;
      for (const one of this.down.values()) { clearInterval(one.strokes); one.pressed.stop(at); }
      for (const v of this.voices.list) v.stop(at);
      this.voices.list = [];
    }
    this.down.clear();
    this.fading = [];
    clearInterval(this.timer);
    this.timer = undefined;
  }

  setVolume(v: number) { this.volume = clamp(v); if (this.c) this.row.gain.setTargetAtTime(this.volume, this.c.currentTime, 0.02); }
  setBright(v: number) { this.bright = clamp(v); if (this.c) this.filter.frequency.setTargetAtTime(cornerOf(this.bright), this.c.currentTime, 0.02); }
  setReverb(v: number) { this.reverb = clamp(v); if (this.c) this.room.gain.setTargetAtTime(this.reverb * ((this.change?.room ?? 0.16) / 0.16), this.c.currentTime, 0.05); }

  /** What the browser says it adds after a sound is set going, in ms. */
  latency(): { base: number; output: number } | null {
    if (!this.c) return null;
    return { base: (this.c.baseLatency ?? 0) * 1000, output: (this.c.outputLatency ?? 0) * 1000 };
  }

  private let(one: Down, at: number) {
    one.pressed.release(at);
    if (one.pressed.extend) this.fading.push(one.pressed);
  }

  private extend() {
    const now = this.c!.currentTime;
    let any = false;
    for (const one of this.down.values()) if (one.pressed.extend) { one.pressed.extend(now); any = true; }
    this.fading = this.fading.filter((p) => p.extend!(now));
    const shake = this.wheel === "vibrato" && this.mod > 0 && [...this.down.values()].some((d) => d.imported);
    if (shake) { const by = this.bent + this.wobble(now); for (const one of this.down.values()) if (one.pitch !== null && one.imported) one.pressed.bend(by, now); }
    if (!any && !this.fading.length && !shake) { clearInterval(this.timer); this.timer = undefined; }
  }
}

const clamp = (v: number) => Math.max(0, Math.min(1, v));

/** The one live instrument of the app. */
export const live = new Live();
