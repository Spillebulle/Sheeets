// Sounding an instrument brought in from a sample library: the zones a key
// and its force answer (`zones.ts`), each its recording at the key's pitch,
// looped where the set says, with its envelope, round robin, random choice,
// release recordings and choke groups.  Plugged into the voices
// (`voices.ts` `Others`) for every name `imp:<set>/<n>`.
import type { Others, Pressed, Shaping } from "../voices";
import { answering, crossfade, type Embedded, type Envelope, type Zone } from "./zones";
import type { KeptInstrument } from "./store";

export const IMPORTED = "imp:";
export const importedKey = (set: string, n: number) => `${IMPORTED}${set}/${n}`;
export function importedOf(what: string): { set: string; n: number } | null {
  if (!what.startsWith(IMPORTED)) return null;
  const [set, n] = what.slice(IMPORTED.length).split("/");
  return set && n !== undefined && /^\d+$/.test(n) ? { set, n: Number(n) } : null;
}

/** The rate a recording's file was made at, from its header (WAV, FLAC, Ogg
 *  Vorbis; Opus is always 48 kHz), so that it can be decoded at that rate and
 *  its loop points, given in frames, still fall where the set says. */
export function rateOf(bytes: Uint8Array): number | null {
  const tag = (at: number, s: string) => [...s].every((ch, k) => bytes[at + k] === ch.charCodeAt(0));
  const u32 = (at: number) => bytes[at] | (bytes[at + 1] << 8) | (bytes[at + 2] << 16) | (bytes[at + 3] << 24 >>> 0);
  if (tag(0, "RIFF") && tag(8, "WAVE")) {
    for (let p = 12; p + 8 <= bytes.length;) {
      const size = u32(p + 4);
      if (tag(p, "fmt ")) return u32(p + 12) >>> 0;
      p += 8 + size + (size & 1);
    }
    return null;
  }
  if (tag(0, "fLaC")) return (bytes[18] << 12) | (bytes[19] << 4) | (bytes[20] >> 4);
  if (tag(0, "OggS")) {
    for (let p = 0; p + 16 < Math.min(bytes.length, 512); p++) {
      if (bytes[p] === 1 && tag(p + 1, "vorbis")) return u32(p + 12) >>> 0;
      if (tag(p, "OpusHead")) return 48000;
    }
  }
  return null;
}

/** A soundfont's 16-bit sample as an AudioBuffer at its own rate. */
export function pcmBuffer(c: BaseAudioContext, e: Embedded): AudioBuffer {
  const pcm = e.pcm!, out = c.createBuffer(1, Math.max(1, pcm.length), e.rate), data = out.getChannelData(0);
  for (let k = 0; k < pcm.length; k++) data[k] = pcm[k] / 32768;
  return out;
}

export type Ready = { inst: KeptInstrument; buffers: Map<string, AudioBuffer> };

/** The envelope a zone is played with: its own, where the owner's variant
 *  does not say otherwise. */
export function envelopeOf(z: Zone, s: Shaping | null): Envelope {
  if (!s) return z.env;
  return {
    attack: s.attack > 0 ? s.attack : z.env.attack, hold: z.env.hold,
    decay: s.sustain < 1 ? s.decay : z.env.decay, sustain: s.sustain < 1 ? s.sustain : z.env.sustain,
    release: s.release ?? z.env.release,
  };
}

/** The zones one key and force sound: of the round robin's takes the one
 *  `turn` says (`anyTake`: any of them, at random), of random ones the one the
 *  dice say; muted layers (a zone's top velocity) left out unless that leaves
 *  nothing. */
export function picked(zones: readonly Zone[], key: number, velocity: number, turn: (slot: string, takes: number) => number, dice: number,
  muted: readonly number[] = [], release = false): Zone[] {
  let here = answering(zones, key, velocity, release).filter((z) => crossfade(z, velocity) > 0.001);
  if (muted.length) { const left = here.filter((z) => !muted.includes(z.hivel)); if (left.length) here = left; }
  const turns = new Map<string, number>();
  return here.filter((z) => {
    if (z.rand && !(dice >= z.rand[0] && dice < z.rand[1])) return false;
    if (!z.seq) return true;
    const slot = `${z.lokey} ${z.hikey} ${z.lovel} ${z.hivel} ${z.seq[0]}`;
    if (!turns.has(slot)) turns.set(slot, turn(slot, z.seq[0]));
    return turns.get(slot)! % z.seq[0] === z.seq[1] - 1;
  });
}

/** A round robin's takes played as the built-in sounds are: any take each
 *  time, the same twice in a row too (the owner, 2026-12-22: "Fully random"),
 *  not in the library's order. */
export const anyTake = (random: () => number = Math.random) => (_slot: string, takes: number): number =>
  Math.min(Math.max(1, takes) - 1, Math.floor(random() * Math.max(1, takes)));

type Sounding = { zone: Zone; stop: (at: number) => void };

/** Every brought-in instrument that has been made ready, played. */
export class Sampler implements Others {
  private ready = new Map<string, Ready>();
  private sounding = new Map<string, Sounding[]>();     // per instrument, for choke groups

  constructor(private c: BaseAudioContext) {}

  has(what: string): boolean { return this.ready.has(what); }
  set(what: string, r: Ready) { this.ready.set(what, r); }
  drop(what: string) { this.ready.delete(what); }

  owns(what: string): boolean { return what.startsWith(IMPORTED); }

  stroke(what: string, at: number, level: number, out: AudioNode, shift: number, shaping: Shaping | null) {
    const p = this.press(what, at, null, level, out, shift, shaping);
    p.release(at + 0.05);
  }

  tone(what: string, at: number, length: number, pitch: number, level: number, out: AudioNode, shaping: Shaping | null) {
    this.press(what, at, pitch, level, out, 0, shaping).release(at + Math.max(0.03, length));
  }

  press(what: string, at: number, pitch: number | null, level: number, out: AudioNode, shift: number, shaping: Shaping | null): Pressed {
    const r = this.ready.get(what), nothing: Pressed = { release: () => {}, stop: () => {}, bend: () => {} };
    if (!r) return nothing;
    const key = pitch === null ? 60 + Math.round(shift) : Math.round(pitch), cents = pitch === null ? (shift - Math.round(shift)) * 100 : (pitch - key) * 100;
    const velocity = Math.max(1, Math.min(127, Math.round(level)));
    const turn = anyTake();
    const zones = picked(r.inst.zones, key, velocity, turn, Math.random(), shaping?.muted ?? []);
    const playing = zones.map((z) => this.start(what, r, z, key, cents, velocity, at, out, shaping)).filter((v): v is Voice => !!v);
    let bent = 0;
    return {
      release: (from) => {
        for (const v of playing) v.release(from);
        // what sounds when a key is let go (a damper, a breath)
        for (const z of picked(r.inst.zones, key, velocity, turn, Math.random(), shaping?.muted ?? [], true)) {
          const v = this.start(what, r, z, key, cents, velocity, from, out, shaping);
          v?.quieter((z.releaseDecay ?? 0) * Math.max(0, from - at));
          if (z.loop !== "one_shot") v?.release(from + Math.max(0.05, (r.buffers.get(z.sample)?.duration ?? 0.05) / Math.max(0.01, 2 ** ((key - (z.key ?? key)) / 12))));
        }
      },
      stop: (from) => playing.forEach((v) => v.stop(from)),
      bend: (by, from) => { bent = by; playing.forEach((v) => v.bend(bent, from)); },
    };
  }

  private start(what: string, r: Ready, z: Zone, key: number, cents: number, velocity: number, at: number, out: AudioNode, shaping: Shaping | null): Voice | null {
    const buffer = r.buffers.get(z.sample);
    if (!buffer) return null;
    // a zone of a choke group stops those its group cuts off
    const list = (this.sounding.get(what) ?? []).filter((s) => {
      if (z.group && s.zone.offBy === z.group) { s.stop(at); return false; }
      return true;
    });
    const v = new Voice(this.c, buffer, z, key, cents, velocity, at, out, envelopeOf(z, shaping));
    list.push({ zone: z, stop: (t) => v.stop(t) });
    this.sounding.set(what, list.length > 64 ? list.slice(-64) : list);
    return v;
  }
}

/** One zone sounding. */
class Voice {
  private source: AudioBufferSourceNode;
  private level: GainNode;
  private rate: number;
  private done = false;

  constructor(private c: BaseAudioContext, buffer: AudioBuffer, private z: Zone, key: number, cents: number, velocity: number, at: number, out: AudioNode, private env: Envelope) {
    const semis = z.key === null ? cents / 100 : key - z.key + cents / 100;
    this.rate = 2 ** ((semis + z.tune / 100) / 12);
    const s = (this.source = c.createBufferSource()), level = (this.level = c.createGain()), sr = buffer.sampleRate;
    s.buffer = buffer;
    s.playbackRate.value = this.rate;
    const looped = (z.loop === "continuous" || z.loop === "sustain") && z.loopEnd > z.loopStart;
    if (looped) { s.loop = true; s.loopStart = z.loopStart / sr; s.loopEnd = (z.loopEnd + 1) / sr; }
    // loud by the velocity as SFZ tracks it (40 dB over the range at its
    // default), and by where the velocity stands in the zone's crossfades
    const track = z.velTrack ?? 1, top = 10 ** (z.volume / 20) * (1 - track + track * (velocity / 127) ** 2) * crossfade(z, velocity);
    const g = level.gain;
    if (env.attack > 0.001) { g.setValueAtTime(0.0001, at); g.linearRampToValueAtTime(top, at + env.attack); } else g.setValueAtTime(top, at);
    if (env.sustain < 1) g.setTargetAtTime(top * Math.max(0.0001, env.sustain), at + env.attack + env.hold, Math.max(0.005, env.decay) / 3);
    let node: AudioNode = level;
    if (z.pan) { const pan = c.createStereoPanner(); pan.pan.value = Math.max(-1, Math.min(1, z.pan)); node = level.connect(pan); }
    s.connect(level);
    node.connect(out);
    const offset = z.offset / sr, end = z.end !== null ? z.end / sr : null;
    if (looped || end === null) s.start(at, offset); else s.start(at, offset, Math.max(0.001, end - offset));
    s.onended = () => { level.disconnect(); node.disconnect(); };
  }

  /** A release recording is quieter the longer the key was held (SFZ `rt_decay`, dB a second). */
  quieter(db: number) { if (db > 0) this.level.gain.value *= 10 ** (-db / 20); }

  release(from: number) {
    if (this.done) return;
    if (this.z.loop === "one_shot") return;
    if (this.z.loop === "sustain") this.source.loop = false;       // past the loop now, to the recording's end
    this.finish(from, this.env.release);
  }

  stop(from: number) { this.finish(from, 0.03); }

  bend(by: number, from: number) { this.source.playbackRate.setTargetAtTime(this.rate * 2 ** (by / 12), from, 0.01); }

  private finish(from: number, over: number) {
    if (this.done) return;
    this.done = true;
    const g = this.level.gain;
    g.cancelAndHoldAtTime?.(from);
    g.setTargetAtTime(0, from, Math.max(0.005, over) / 4);
    try { this.source.stop(from + Math.max(0.02, over) * 1.5); } catch { /* not begun */ }
  }
}
