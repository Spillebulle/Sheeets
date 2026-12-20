// The Komplete Kontrol M32's own USB interface (interface 2, vendor-defined
// HID, usage page 0xFF01), spoken to without Native Instruments' software.
// Over MIDI its buttons and its 4-D encoder send nothing; here they do.
//
// What the reports are, and where each fact comes from:
// - the report descriptor, read off the owner's keyboard (2026-12-20):
//   input 0x01 = 40 one-bit buttons, 8 x 16-bit knobs (0..999), one 16-bit
//   value (0..4095), 2 x 4-bit (0..15), 6 x 16-bit, one byte; input 0x40 =
//   15 x 16-bit; output 0x80 = 21 bytes 0..127 (the lights); output 0xA0 =
//   2 bytes (the keyboard's mode); output 0xE0 = 4 x 16-bit + 256 bytes (the
//   screen, `screen.ts`); output 0xF4 and the feature reports are not used;
// - the A-series projects komplementary-kontrol and kontrol-rs
//   (github.com/hugovangalen/komplementary-kontrol, github.com/UncleAndy/kontrol-rs),
//   measured on an A25 and an A49: the button order, the light report, the
//   mode reports `a0 07 00` (MIDI mode) and `a0 03 04` (the host draws the
//   screen), the 4-D encoder's position nibble;
// - the owner's M32, captured 2026-12-20 (NOTES.md, "The M32 over USB"): it
//   sends report 0x01 (38 bytes with its id) on every change with nothing
//   sent to it first; every button pressed sat on the A-series bit; the
//   encoder counts 0..15 in its own byte; the last byte is the lowest key's
//   note (0x35, F3, and 12 lower per Octave down). In MIDI mode the knobs'
//   turns and the two strips are not in it (they are MIDI), their touch is.
import { type Frame, screenReports, SCREEN_REPORT } from "./screen";

export const M32 = { vendorId: 0x17cc, productId: 0x1860, usagePage: 0xff01 } as const;

export const INPUT_REPORT = 0x01;
export const LIGHT_REPORT = 0x80;
export const MODE_REPORT = 0xa0;
/** MIDI mode: the knobs put their controllers on the MIDI port. */
export const MIDI_MODE = Uint8Array.of(0x07, 0x00);
/** The host draws the screen (sent after MIDI mode, or the knobs fall silent: kontrol-rs). */
export const HOST_SCREEN = Uint8Array.of(0x03, 0x04);
/** Whether a set bit is a dark pixel (true on the A49, kontrol-rs; not yet seen on the M32). */
export const M32_SCREEN_INVERTED = true;

/** The buttons, by bit of the 40-bit field (bit 0 = the first byte's lowest).
 *  Seen on the owner's M32: shift, scale, arp, undo, quantize, ideas, loop,
 *  metro, tempo, play, record, stop, presetUp/Down, browser, plugin, track,
 *  octaveDown/Up, the four directions, push, touch1-8: every button it has.
 *  Bits 14 and 15 are the A49's page buttons, which the M32 does not have.
 *  The 4-D encoder's left and right are 22 and 23 on the M32, the other way
 *  round from the A-series order: pressed up, down, left, right in the
 *  owner's capture they came as 21, 24, 22, 23, and with the A-series names
 *  left took the menu into an instrument (the owner: "left should go to
 *  family, right should go to instrument"). */
export const BUTTONS: (string | null)[] = [
  "shift", "scale", "arp", "undo", "quantize", "ideas", "loop", "metro", "tempo", "play",
  "record", "stop", "presetUp", "presetDown", null, null, "browser", "plugin", "track", "octaveDown",
  "octaveUp", "up", "left", "right", "down", "touch1", "touch2", "touch3", "touch4", "touch5",
  "touch6", "touch7", "touch8", "push", null, null, null, null, null, null,
];
export type Button = string;

/** Byte offsets inside report 0x01 (after its id). */
export const AT = {
  buttons: 0,        // 5 bytes
  knobs: 5,          // 8 x 2 bytes, little-endian, 0..999 (they count only while the host draws the screen)
  dial: 23,          // the 4-D encoder's position, 0..15
  lowest: 36,        // the lowest key's note number (follows Octave -/+)
} as const;

export type Reading = { pressed: Set<Button>; knobs: number[]; dial: number; lowest: number };

export function read(data: Uint8Array): Reading | null {
  if (data.length < AT.lowest + 1) return null;
  const pressed = new Set<Button>();
  for (let bit = 0; bit < 40; bit++) {
    const name = BUTTONS[bit];
    if (name && data[AT.buttons + (bit >> 3)] & (1 << (bit & 7))) pressed.add(name);
  }
  const knobs: number[] = [];
  for (let k = 0; k < 8; k++) knobs.push(data[AT.knobs + 2 * k] | (data[AT.knobs + 2 * k + 1] << 8));
  return { pressed, knobs, dial: data[AT.dial] & 0x0f, lowest: data[AT.lowest] };
}

export type M32Event =
  | { kind: "press" | "release"; button: Button }
  | { kind: "turn"; steps: number }
  | { kind: "knob"; knob: number; steps: number }
  | { kind: "octave"; lowest: number };

/** One step of the encoder's 16; a jump of more than half the circle is the
 *  other way round. */
const wrapStep = (from: number, to: number, size: number) => {
  let d = (to - from) % size;
  if (d > size / 2) d -= size;
  if (d < -size / 2) d += size;
  return d;
};

/** What changed from one reading to the next, in the order it is to be acted on:
 *  presses, then turns, then releases (so Shift held for a turn counts). The
 *  knobs are `knobMoves`: a slow turn moves them less than a step a report. */
export function changes(before: Reading | null, now: Reading): M32Event[] {
  const out: M32Event[] = [];
  const was = before?.pressed ?? new Set<Button>();
  for (const b of now.pressed) if (!was.has(b)) out.push({ kind: "press", button: b });
  if (before) {
    const steps = wrapStep(before.dial, now.dial, 16);
    if (steps) out.push({ kind: "turn", steps });
    if (now.lowest !== before.lowest) out.push({ kind: "octave", lowest: now.lowest });
  }
  for (const b of was) if (!now.pressed.has(b)) out.push({ kind: "release", button: b });
  return out;
}

/** The knobs' steps since `anchor` (their counts when each last stepped; null
 *  the first time, which steps nothing): a step every `per` counts round the
 *  thousand, the rest kept for the next report, so a slow turn of a few
 *  counts a report still steps. While the host draws the screen the M32
 *  sends its knobs here and not as MIDI controllers. A jump of more than
 *  `jump` counts from one report to the next (the counts taking up where the
 *  keyboard keeps them, when the host takes the screen) is no turn: the knob
 *  is anchored there. */
export function knobMoves(anchor: number[] | null, now: number[], per = 8, last: number[] | null = anchor, jump = 200): { moves: M32Event[]; anchor: number[] } {
  if (!anchor) return { moves: [], anchor: [...now] };
  const moves: M32Event[] = [], next = [...anchor];
  now.forEach((v, k) => {
    if (last && Math.abs(wrapStep(last[k], v, 1000)) > jump) { next[k] = v; return; }
    const steps = Math.trunc(wrapStep(anchor[k], v, 1000) / per);
    if (!steps) return;
    moves.push({ kind: "knob", knob: k + 1, steps });
    next[k] = (((anchor[k] + steps * per) % 1000) + 1000) % 1000;
  });
  return { moves, anchor: next };
}

// ---- lights ----

/** The lights, by the same index as the first 21 buttons (komplementary-kontrol). */
export const LIGHTS: Button[] = BUTTONS.slice(0, 21) as Button[];
export const LIGHT_OFF = 0x00, LIGHT_DIM = 0x10, LIGHT_ON = 0x7c, LIGHT_BRIGHT = 0x7e;

/** The light report (without its id) for a set of buttons and their levels. */
export function lightReport(levels: Partial<Record<Button, number>>): Uint8Array {
  const r = new Uint8Array(LIGHTS.length);
  LIGHTS.forEach((b, k) => { r[k] = Math.max(0, Math.min(0x7f, levels[b] ?? 0)); });
  return r;
}

// ---- the screen ----

export const screenOut = (frame: Frame) => screenReports(frame, M32_SCREEN_INVERTED).map((data) => ({ id: SCREEN_REPORT, data }));
