// Playing an instrument live: a key goes down, it sounds; it comes up, it
// stops.  The same voices as score playback (`voices.ts`) on the app's one
// AudioContext (`audio.ts`), through a way out of its own: a level, a
// brightness, a room.  A module, not a component: a held note and a connected
// keyboard outlive a screen.  Nothing here runs until the first key or tap.
import { sharedContext } from "./audio";
import { prepareNames, type Recordings } from "./samples";
import { noiseOf, roomOf, Voices, type Pressed } from "./voices";

export type Curve = "soft" | "normal" | "hard" | "fixed";

/** How hard a key was struck (1 to 127) as the instrument is to hear it. */
export function curved(velocity: number, curve: Curve, fixed = 100): number {
  const v = Math.max(1, Math.min(127, velocity));
  if (curve === "fixed") return Math.max(1, Math.min(127, fixed));
  const power = curve === "soft" ? 0.6 : curve === "hard" ? 1.6 : 1;
  return Math.max(1, Math.round(127 * (v / 127) ** power));
}

/** A brightness from 0 to 1 as the low-pass filter's corner, 300 Hz to 20 kHz. */
export const cornerOf = (bright: number): number => Math.round(300 * 2 ** (Math.max(0, Math.min(1, bright)) * Math.log2(20000 / 300)));

type Down = { pressed: Pressed; pitch: number | null };

export class Live {
  /** 0 to 1. */
  volume = 0.8;
  bright = 1;
  reverb = 0.16;
  /** Half tones the bend reaches either way. */
  bendRange = 2;
  private c: AudioContext | null = null;
  private voices!: Voices;
  private row!: GainNode;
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
   *  one else (a MIDI message is not a press). */
  wake(): AudioContext {
    if (!this.c) {
      const c = (this.c = sharedContext()), squeeze = c.createDynamicsCompressor(), master = c.createGain();
      master.gain.value = 1.8;
      master.connect(squeeze).connect(c.destination);
      this.filter = c.createBiquadFilter();
      this.filter.type = "lowpass";
      this.filter.frequency.value = cornerOf(this.bright);
      this.filter.connect(master);
      this.room = roomOf(c, master, this.reverb);
      this.row = c.createGain();
      this.row.gain.value = this.volume;
      this.row.connect(this.filter);
      this.row.connect(this.room);
      this.voices = new Voices(c, noiseOf(c), () => this.row, () => this.recorded);
    }
    if (this.c.state === "suspended") this.c.resume();
    return this.c;
  }

  /** Whether sound may start: made, and not held back by the browser. */
  get awake(): boolean { return !!this.c && this.c.state === "running"; }

  /** Have the recordings of what will be played. */
  async load(names: string[]): Promise<void> {
    const c = this.wake();
    this.recorded = await prepareNames(names, c.sampleRate);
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
    const at = this.when(stamp), was = this.down.get(id);
    if (was) this.let(was, at);
    this.kept.delete(id);
    const pressed = this.voices.press(what, at, pitch, level, 0);
    if (this.bent && pitch !== null) pressed.bend(this.bent, at);
    this.down.set(id, { pressed, pitch });
    if (pressed.extend && !this.timer) this.timer = setInterval(() => this.extend(), 30);
  }

  release(id: number, stamp?: number) {
    if (!this.c) return;
    if (this.pedal && this.down.has(id)) { this.kept.add(id); return; }
    const one = this.down.get(id);
    if (!one) return;
    this.let(one, this.when(stamp));
    this.down.delete(id);
  }

  /** The sustain pedal: what is let go while it is down sounds on until it comes up. */
  sustain(on: boolean) {
    this.pedal = on;
    if (on || !this.c) return;
    const at = this.c.currentTime;
    for (const id of this.kept) { const one = this.down.get(id); if (one) this.let(one, at); this.down.delete(id); }
    this.kept.clear();
  }

  /** Pitch bend, -1 to 1 of `bendRange`. */
  bend(amount: number) {
    this.bent = Math.max(-1, Math.min(1, amount)) * this.bendRange;
    if (!this.c) return;
    const at = this.c.currentTime;
    for (const one of this.down.values()) if (one.pitch !== null) one.pressed.bend(this.bent, at);
  }

  /** Everything stops at once, the pedal too. */
  panic() {
    this.pedal = false;
    this.kept.clear();
    if (this.c) {
      const at = this.c.currentTime;
      for (const one of this.down.values()) one.pressed.stop(at);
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
  setReverb(v: number) { this.reverb = clamp(v); if (this.c) this.room.gain.setTargetAtTime(this.reverb, this.c.currentTime, 0.05); }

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
    if (!any && !this.fading.length) { clearInterval(this.timer); this.timer = undefined; }
  }
}

const clamp = (v: number) => Math.max(0, Math.min(1, v));

/** The one live instrument of the app. */
export const live = new Live();
