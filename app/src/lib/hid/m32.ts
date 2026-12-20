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
// - the owner's M32, captured (NOTES.md, "The M32 over USB"): which bit is
//   which button on this model, where the encoder's nibble is.
import { type Frame, screenReports, SCREEN_REPORT } from "./screen";

export const M32 = { vendorId: 0x17cc, productId: 0x1860, usagePage: 0xff01 } as const;

export const INPUT_REPORT = 0x01;
export const LIGHT_REPORT = 0x80;
export const MODE_REPORT = 0xa0;
/** MIDI mode: the knobs put their controllers on the MIDI port. */
export const MIDI_MODE = Uint8Array.of(0x07, 0x00);
/** The host draws the screen (sent after MIDI mode, or the knobs fall silent: kontrol-rs). */
export const HOST_SCREEN = Uint8Array.of(0x03, 0x04);
/** Whether a set bit is a dark pixel (true on the A49; see NOTES.md for the M32). */
export const M32_SCREEN_INVERTED = true;

/** The buttons, by bit of the 40-bit field (bit 0 = the first byte's lowest).
 *  Names as printed on the keyboard; `null` where nothing answered. */
export const BUTTONS: (string | null)[] = [
  "shift", "scale", "arp", "undo", "quantize", "ideas", "loop", "metro", "tempo", "play",
  "record", "stop", "presetUp", "presetDown", "pageLeft", "pageRight", "browser", "plugin", "track", "octaveDown",
  "octaveUp", "up", "right", "left", "down", "touch1", "touch2", "touch3", "touch4", "touch5",
  "touch6", "touch7", "touch8", "push", null, null, null, null, null, null,
];
export type Button = string;

/** Byte offsets inside report 0x01 (after its id). */
export const AT = {
  buttons: 0,        // 5 bytes
  knobs: 5,          // 8 x 2 bytes, little-endian, 0..999 (they count only while the host draws the screen)
  dial: 23,          // low nibble: the 4-D encoder's position, 0..15
} as const;

export type Reading = { pressed: Set<Button>; knobs: number[]; dial: number };

export function read(data: Uint8Array): Reading | null {
  if (data.length < AT.dial + 1) return null;
  const pressed = new Set<Button>();
  for (let bit = 0; bit < 40; bit++) {
    const name = BUTTONS[bit];
    if (name && data[AT.buttons + (bit >> 3)] & (1 << (bit & 7))) pressed.add(name);
  }
  const knobs: number[] = [];
  for (let k = 0; k < 8; k++) knobs.push(data[AT.knobs + 2 * k] | (data[AT.knobs + 2 * k + 1] << 8));
  return { pressed, knobs, dial: data[AT.dial] & 0x0f };
}

export type M32Event =
  | { kind: "press" | "release"; button: Button }
  | { kind: "turn"; steps: number }
  | { kind: "knob"; knob: number; steps: number };

/** One step of the encoder's 16; a jump of more than half the circle is the
 *  other way round. */
const wrapStep = (from: number, to: number, size: number) => {
  let d = (to - from) % size;
  if (d > size / 2) d -= size;
  if (d < -size / 2) d += size;
  return d;
};

/** What changed from one reading to the next, in the order it is to be acted on:
 *  presses, then turns, then releases (so Shift held for a turn counts). */
export function changes(before: Reading | null, now: Reading, knobStep = 8): M32Event[] {
  const out: M32Event[] = [];
  const was = before?.pressed ?? new Set<Button>();
  for (const b of now.pressed) if (!was.has(b)) out.push({ kind: "press", button: b });
  if (before) {
    const steps = wrapStep(before.dial, now.dial, 16);
    if (steps) out.push({ kind: "turn", steps });
    now.knobs.forEach((v, k) => {
      const d = wrapStep(before.knobs[k], v, 1000);
      const steps = Math.trunc(d / knobStep);
      if (steps) out.push({ kind: "knob", knob: k + 1, steps });
    });
  }
  for (const b of was) if (!now.pressed.has(b)) out.push({ kind: "release", button: b });
  return out;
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
