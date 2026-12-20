// What the Instruments tab is set to, kept on this device: the instrument, the
// octave, the touch, the sound.  Pure: reading and writing go through a store.
import type { Curve } from "./instrument";

export type Playing = {
  instrument: string; octave: number; curve: Curve; fixed: number;
  volume: number; bright: number; reverb: number;
  /** Asked for MIDI before, so it is asked again on opening the tab without a press. */
  midi: boolean;
  /** A pad held a moment rolls (its recorded roll, else single strokes). */
  roll: boolean;
  /** The metronome's tempo, beats a minute. */
  bpm: number;
  /** How loud the metronome clicks, 0 to 1. */
  click: number;
};

export const BUILT_IN: Playing = { instrument: "piano", octave: 0, curve: "normal", fixed: 100, volume: 0.8, bright: 1, reverb: 0.16, midi: false, roll: true, bpm: 100, click: 0.5 };
const KEY = "sheeets.instruments";

export function loadPlaying(store: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): Playing {
  try {
    const kept = JSON.parse(store?.getItem(KEY) ?? "{}") as Partial<Playing>;
    const out = { ...BUILT_IN, ...kept };
    out.octave = Math.max(-4, Math.min(4, Math.round(out.octave)));
    if (!["soft", "normal", "hard", "fixed"].includes(out.curve)) out.curve = "normal";
    out.click = Math.max(0, Math.min(1, Number(out.click) || 0));
    out.bpm = Math.max(30, Math.min(300, Math.round(Number(out.bpm) || BUILT_IN.bpm)));
    return out;
  } catch { return { ...BUILT_IN }; }
}

export function savePlaying(p: Playing, store: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  store?.setItem(KEY, JSON.stringify(p));
}

/** The instrument a step away in a list, round the ends. */
export function stepped(keys: string[], now: string, by: number): string {
  if (!keys.length) return now;
  const at = keys.indexOf(now);
  return keys[(((at < 0 ? 0 : at) + by) % keys.length + keys.length) % keys.length];
}

/** The median of some figures, or null. */
export function median(list: readonly number[]): number | null {
  if (!list.length) return null;
  const s = [...list].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

/** A tempo from taps (milliseconds, oldest first): the median of the gaps
 *  between the last taps that came less than two seconds apart, or null
 *  where fewer than two did. */
export function tapped(taps: readonly number[]): number | null {
  const gaps: number[] = [];
  for (let k = taps.length - 1; k > 0 && gaps.length < 6; k--) {
    const gap = taps[k] - taps[k - 1];
    if (gap <= 0 || gap > 2000) break;
    gaps.push(gap);
  }
  const m = median(gaps);
  return m === null ? null : Math.max(30, Math.min(300, Math.round(60000 / m)));
}
