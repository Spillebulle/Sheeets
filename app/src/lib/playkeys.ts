// The keys of a keyboard drawn on the screen, and a computer's keys played as
// a keyboard.  Pure.

const BLACK = new Set([1, 3, 6, 8, 10]);
export const isBlack = (note: number): boolean => BLACK.has(((note % 12) + 12) % 12);

/** The keys from `low` to `high`, each with its place in white keys' widths:
 *  a white key at a whole number, a black one between two (its left edge). */
export function layout(low: number, high: number): { note: number; black: boolean; at: number }[] {
  // begin and end on a white key, so no black key hangs off the edge
  const from = isBlack(low) ? low - 1 : low, to = isBlack(high) ? high + 1 : high;
  const out: { note: number; black: boolean; at: number }[] = [];
  let white = 0;
  for (let n = from; n <= to; n++) {
    if (isBlack(n)) out.push({ note: n, black: true, at: white - 0.3 });
    else out.push({ note: n, black: false, at: white++ });
  }
  return out;
}

export const whitesIn = (low: number, high: number): number => layout(low, high).filter((k) => !k.black).length;

/** A computer keyboard as a piano, as GarageBand's musical typing: the home
 *  row the white keys from C, the row above the black ones; Z and X an octave
 *  down and up, C and V softer and harder.  By `KeyboardEvent.code`, so it is
 *  the same place on any layout. */
export const TYPING: Record<string, number> = {
  KeyA: 0, KeyW: 1, KeyS: 2, KeyE: 3, KeyD: 4, KeyF: 5, KeyT: 6, KeyG: 7, KeyY: 8, KeyH: 9, KeyU: 10, KeyJ: 11,
  KeyK: 12, KeyO: 13, KeyL: 14, KeyP: 15, Semicolon: 16, Quote: 17,
};
export const TYPING_DO: Record<string, "down" | "up" | "softer" | "harder"> = { KeyZ: "down", KeyX: "up", KeyC: "softer", KeyV: "harder" };

/** The note a typed key plays, at an octave (0: the home row's A is middle C). */
export function typed(code: string, octave: number): number | null {
  const step = TYPING[code];
  return step === undefined ? null : 60 + 12 * octave + step;
}

/** How hard a press on a key drawn on the screen is: harder the further down
 *  the key (where a finger lands on a real one for a full stroke), 30 to 127. */
export function velocityAt(fraction: number): number {
  return Math.round(30 + 97 * Math.max(0, Math.min(1, fraction)));
}

/** The range shown for an instrument: its recordings' reach, at least two
 *  octaves (a narrow one widened about its middle), within the 88 keys and MIDI. */
export function shown(low: number, high: number, octave = 0): [number, number] {
  let lo = low, hi = high;
  if (hi - lo < 24) { const mid = Math.round((lo + hi) / 2); lo = mid - 12; hi = mid + 12; }
  lo = Math.max(0, lo + 12 * octave); hi = Math.min(127, hi + 12 * octave);
  return [lo, hi];
}
