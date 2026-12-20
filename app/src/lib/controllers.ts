// What a keyboard's knobs, strips, pedals and buttons are for.  A profile says,
// for one family of controllers, how to know it (its port's name, its answer
// to an identity request) and what each control sends; the app binds what it
// does to a *role*, never to a device.  Anything a profile does not name is
// learnt: press "Learn", move the control.  What is learnt is kept on this
// device, per controller.
//
// Tiers.  The plain MIDI tier works wherever MIDI does (a browser, the
// desktop app, the tablet): keys, strips, pedals, and the knobs the keyboard
// itself sends as controllers.  The `hid` tier is the device spoken to
// directly over USB HID (`lib/hid`: WebHID in Chrome and Edge, hidapi in the
// desktop app): on the M32 its buttons, 4-D encoder, lights and screen, which
// send nothing over MIDI.  Its controls are `in: "hid <button>"` and take the
// same roles, learnt the same way.  `daw` (a second port a maker's own
// software provides; Komplete Kontrol's NIHIA, Launchkey's DAW mode, Mackie
// Control) is described and not built.
import type { Identity, Message } from "./midi";

export type Role =
  | "volume" | "brightness" | "reverb" | "velocity" | "octave" | "octaveUp" | "octaveDown"
  | "instrument" | "instrumentNext" | "instrumentPrevious" | "sustain" | "pitchBend" | "modulation" | "panic"
  // the transport, the recorder and the HID tier's buttons
  | "play" | "stop" | "record" | "metronome" | "undo" | "redo" | "loop" | "tempo" | "quantize"
  // the 4-D encoder: its four pushes, its press and its turn
  | "navUp" | "navDown" | "navLeft" | "navRight" | "navPush" | "navTurn"
  // writing in Edit: a knob turns through the note lengths
  | "length"
  // the metronome's tempo and loudness, on a knob
  | "bpm" | "click"
  // menus on the keyboard's screen, walked with the 4-D encoder
  | "menu" | "soundMenu";

/** The roles a person may give a control, in the order they are offered. */
export const ROLES: { role: Role; name: string; kind: "level" | "step" | "press" }[] = [
  { role: "volume", name: "Volume", kind: "level" },
  { role: "brightness", name: "Brightness", kind: "level" },
  { role: "reverb", name: "Room", kind: "level" },
  { role: "velocity", name: "Touch (how hard a key sounds)", kind: "level" },
  { role: "octave", name: "Octave", kind: "level" },
  { role: "bpm", name: "Metronome tempo", kind: "level" },
  { role: "click", name: "Metronome volume", kind: "level" },
  { role: "length", name: "Note length, when writing in Edit", kind: "level" },
  { role: "instrument", name: "Instrument (turn through the list)", kind: "step" },
  { role: "octaveDown", name: "Octave down", kind: "press" },
  { role: "octaveUp", name: "Octave up", kind: "press" },
  { role: "instrumentPrevious", name: "Previous instrument", kind: "press" },
  { role: "instrumentNext", name: "Next instrument", kind: "press" },
  { role: "sustain", name: "Sustain pedal", kind: "press" },
  { role: "panic", name: "All notes off", kind: "press" },
];

/** The roles a keyboard's own buttons (the HID tier) may be given, in the
 *  order they are offered, with what each does in Instruments and in Edit. */
export const HID_ROLES: { role: Role; name: string; does: string }[] = [
  { role: "play", name: "Play", does: "Instruments: the metronome on. Edit: play from the bar selected, or stop." },
  { role: "stop", name: "Stop", does: "Instruments: the metronome off. Edit: stops a take or the playing." },
  { role: "record", name: "Record", does: "Edit: opens Record and starts a take; again, stops it." },
  { role: "loop", name: "Loop", does: "Edit: keep what was just played (as Keep what I played)." },
  { role: "metronome", name: "Metronome", does: "Instruments: the metronome on or off. Edit: a take to a click, or following you." },
  { role: "tempo", name: "Tap tempo", does: "Instruments: tapped two or more times, the metronome's tempo." },
  { role: "undo", name: "Undo", does: "Edit: undo." },
  { role: "redo", name: "Redo", does: "Edit: redo." },
  { role: "quantize", name: "Quantize", does: "Edit: the shortest note a take is written in, round the four." },
  { role: "instrumentPrevious", name: "Previous instrument", does: "Instruments: the instrument before. Edit: the page before." },
  { role: "instrumentNext", name: "Next instrument", does: "Instruments: the next instrument. Edit: the next page." },
  { role: "octaveDown", name: "Octave down", does: "On the M32's own octave buttons the keyboard moves its keys itself; on another button, the app's octave." },
  { role: "octaveUp", name: "Octave up", does: "As Octave down, up." },
  { role: "navUp", name: "Encoder up", does: "Instruments: the mark in the list up one (press to choose). Edit: the bar before." },
  { role: "navDown", name: "Encoder down", does: "Instruments: the mark in the list down one. Edit: the next bar." },
  { role: "navLeft", name: "Encoder left", does: "Instruments, in a menu: back up a level (to the families). Edit: the note before." },
  { role: "navRight", name: "Encoder right", does: "Instruments, in a menu: into the marked family (its instruments). Edit: the next note." },
  { role: "navPush", name: "Encoder press", does: "Instruments: choose the marked instrument. Edit: Write or Select." },
  { role: "navTurn", name: "Encoder turn", does: "Instruments: the master volume (everything the app plays); in a menu, through it (press to choose). Edit: note by note." },
  { role: "menu", name: "Instrument menu", does: "Instruments: the families and their instruments on the keyboard's screen; the encoder walks it (turn or up/down through a level, right or press into one, left back), a press on an instrument chooses it." },
  { role: "soundMenu", name: "Sound menu", does: "Instruments: volume, brightness, room, touch and the metronome on the keyboard's screen; right or press on one, then turn to change it." },
  { role: "panic", name: "All notes off", does: "Stops every sound." },
];

/** How a control is told apart: "cc 7" (any channel), "cc 7/1" (channel 1 only), "bend", "pressure". */
export type Input = string;
/** Relative encoders send steps, each maker in its own way. */
export type Encoding = "abs7" | "signed7" | "twos7" | "binOffset";

export type Control = { id: string; label: string; in: Input; role: Role | null; encoding?: Encoding };

export type Profile = {
  id: string; name: string;
  match: { port: string[]; identity?: { manufacturer: number[]; family?: number; model?: number } };
  controls: Control[];
  /** What is not certain, said plainly (shown under the controller). */
  notes: string;
  /** Where the figures come from. */
  source: string;
  /** The second port (described, not used yet). */
  daw?: { port: string[]; hello?: string; note: string };
  /** The device's own USB interface; `controls`: where it is driven (`lib/hid`). */
  hid?: { vendor: number; product?: number; note: string };
};

/** The knobs' usual roles, first knob first: what sounds, never what a button
 *  does already. The owner's M32 (2026-12-20): "Why does knob 5 change octave
 *  when it detects separate buttons for that?", and the instrument on a knob
 *  went past a list of a hundred in one turn while Preset and the encoder
 *  choose it too. Octave and Instrument can still be learnt onto a knob. */
export const KNOB_ROLES: (Role | null)[] = ["volume", "brightness", "reverb", "velocity", "bpm", "click", "length", null];
const knobs = (ccs: (number | null)[], encoding: Encoding = "abs7"): Control[] =>
  ccs.map((cc, k) => ({ id: `knob${k + 1}`, label: `Knob ${k + 1}`, in: cc === null ? "" : `cc ${cc}`, role: KNOB_ROLES[k] ?? null, encoding }));
const common = (): Control[] => [
  { id: "bend", label: "Pitch bend", in: "bend", role: "pitchBend" },
  { id: "mod", label: "Modulation", in: "cc 1", role: "modulation" },
  { id: "sustain", label: "Sustain pedal", in: "cc 64", role: "sustain" },
];

export const PROFILES: Profile[] = [
  {
    id: "ni-kk-m32", name: "Komplete Kontrol M32",
    // its identity reply, read off the owner's keyboard (2026-12-20):
    // F0 7E 7F 06 02 00 21 09 60 18 20 00 05 04 00 00 F7, family bytes 60 18 as its USB product 0x1860
    match: { port: ["komplete kontrol m32", "kontrol m32"], identity: { manufacturer: [0x00, 0x21, 0x09], family: 0x60 | (0x18 << 7), model: 0x20 } },
    controls: [{ id: "bend", label: "Pitch strip", in: "bend", role: "pitchBend" }, { id: "mod", label: "Modulation strip", in: "cc 1", role: "modulation" },
      { id: "sustain", label: "Foot pedal", in: "cc 64", role: "sustain" }, ...knobs([14, 15, 16, 17, 18, 19, 20, 21])],
    notes: "Keys, the two touch strips, a pedal and the eight knobs (in MIDI mode, Shift and Plug-in on the keyboard) work as they are; a knob can be learnt to something else. Its buttons and the 4-D encoder send nothing over MIDI; they reach the app over USB instead (M32 buttons, below). While the app draws on its screen the knobs come over USB too, doing the same as here. The octave buttons move the keys' notes on the keyboard itself, and Shift with Octave down plays every key at full strength.",
    source: "M32 manual (2021), pages 31-34 and 59-67; reaKontrol for the DAW port. On the owner's keyboard (Windows, Edge, no Native Instruments software): the port is \"KOMPLETE KONTROL M32 MIDI\" by Native Instruments, it answers an identity request, and its keys send note on and off with a release velocity; knobs 1 to 8 send controllers 14 to 21 on channel 1 from 0 to 127 (touching one sends nothing), the modulation strip controller 1, the pitch strip pitch bend that springs back to the middle; no button, the octave buttons and the 4-D encoder included, sends anything over MIDI.",
    daw: { port: ["komplete kontrol m daw", "^komplete kontrol$", "komplete kontrol daw"], hello: "BF 01 04", note: "NIHIA's host port: transport 0x10-0x23, encoder 0x30-0x36, text by SysEx F0 00 21 09 00 00 44 43 01 00." },
    hid: { vendor: 0x17cc, product: 0x1860, note: "Buttons, encoder, lights and screen over USB HID (interface 2), read and lit by the app (Settings, Keyboard); the report format is not published and was measured on the owner's keyboard." },
  },
  {
    id: "ni-kk-a", name: "Komplete Kontrol A-series",
    match: { port: ["komplete kontrol a25", "komplete kontrol a49", "komplete kontrol a61", "kontrol a25", "kontrol a49", "kontrol a61"], identity: { manufacturer: [0x00, 0x21, 0x09] } },
    controls: [...common(), ...knobs([null, null, null, null, null, null, null, null])],
    notes: "As the M32: keys, strips and pedal as they are; the knobs in MIDI mode, learnt once.",
    source: "Komplete Kontrol A-series manual; not tried here.",
    daw: { port: ["komplete kontrol a daw", "^komplete kontrol$"], hello: "BF 01 04", note: "NIHIA, as the M32." },
    hid: { vendor: 0x17cc, note: "As the M32." },
  },
  {
    id: "ni-kk-s", name: "Komplete Kontrol S-series",
    match: { port: ["komplete kontrol s", "kontrol s49", "kontrol s61", "kontrol s88", "kontrol s25"], identity: { manufacturer: [0x00, 0x21, 0x09] } },
    controls: [...common(), ...knobs([null, null, null, null, null, null, null, null])],
    notes: "Keys, wheels and pedal as they are; knobs in MIDI mode, learnt once. The light guide needs Native Instruments' software.",
    source: "Kontrol S MK2 and MK3 manuals; not tried here.",
    daw: { port: ["komplete kontrol daw", "kontrol s.* daw"], hello: "BF 01 04", note: "NIHIA; MK3 speaks version 4." },
  },
  {
    id: "novation-launchkey", name: "Novation Launchkey",
    match: { port: ["launchkey"], identity: { manufacturer: [0x00, 0x20, 0x29] } },
    controls: [...common(), ...knobs([21, 22, 23, 24, 25, 26, 27, 28])],
    notes: "The eight knobs send controllers 21 to 28 while the keyboard is not in DAW mode.",
    source: "Launchkey MK3 and MK4 programmer's reference guides; not tried here.",
    daw: { port: ["launchkey.* daw", "launchkey.*midiin2"], hello: "9F 0C 7F", note: "DAW mode: pads, encoders, transport, lights and the MK4 screen, documented." },
  },
  {
    id: "akai-mpk-mini", name: "Akai MPK mini",
    match: { port: ["mpk mini", "mpkmini"], identity: { manufacturer: [0x47] } },
    controls: [...common(), ...knobs([70, 71, 72, 73, 74, 75, 76, 77])],
    notes: "Knobs 70 to 77 in its first program. The pads play drums on channel 10.",
    source: "Akai MPK mini mk3 defaults as reported by its users; not tried here.",
  },
  {
    id: "arturia-minilab3", name: "Arturia MiniLab 3",
    match: { port: ["minilab3", "minilab 3"], identity: { manufacturer: [0x00, 0x20, 0x6b] } },
    controls: [...common(), ...knobs([74, 71, 76, 77, 93, 18, 19, 16])],
    notes: "The knobs as the keyboard sends them out of the box; the faders can be learnt.",
    source: "Arturia MiniLab 3 manual; not tried here.",
  },
  {
    id: "arturia-keylab", name: "Arturia KeyLab",
    match: { port: ["keylab"], identity: { manufacturer: [0x00, 0x20, 0x6b] } },
    controls: [...common(), ...knobs([74, 71, 76, 77, 93, 18, 19, 16])],
    notes: "The knobs as KeyLab Essential mk3 sends them; others can be learnt.",
    source: "Arturia KeyLab Essential mk3 manual; not tried here.",
    daw: { port: ["keylab.*daw", "keylab.*mcu", "keylab.*midiin2"], note: "Mackie Control on its DAW port." },
  },
  {
    id: "m-audio", name: "M-Audio Oxygen or Keystation",
    match: { port: ["oxygen", "keystation"], identity: { manufacturer: [0x00, 0x01, 0x05] } },
    controls: [...common(), { id: "fader", label: "Volume fader", in: "cc 7", role: "volume" }],
    notes: "The volume fader as it comes; knobs can be learnt.",
    source: "M-Audio manuals; not tried here.",
  },
  {
    id: "roland-a", name: "Roland A-series",
    match: { port: ["a-49", "a-88", "a-500", "a-800", "a-300"], identity: { manufacturer: [0x41] } },
    controls: common(),
    notes: "Keys, bend and pedal as they are; knobs can be learnt.",
    source: "Roland A-series manuals; not tried here.",
  },
  {
    id: "nektar", name: "Nektar Impact or Panorama",
    match: { port: ["impact", "panorama"], identity: { manufacturer: [0x00, 0x01, 0x77] } },
    controls: common(),
    notes: "Keys, bend and pedal as they are; knobs can be learnt. Nektar's own DAW link is closed.",
    source: "Nektar manuals; not tried here.",
  },
];

/** Any keyboard: what General MIDI says controllers are for. */
export const GENERAL: Profile = {
  id: "general", name: "MIDI keyboard",
  match: { port: [] },
  controls: [...common(), { id: "cc7", label: "Volume (controller 7)", in: "cc 7", role: "volume" },
    { id: "cc74", label: "Brightness (controller 74)", in: "cc 74", role: "brightness" }, { id: "cc91", label: "Room (controller 91)", in: "cc 91", role: "reverb" },
    { id: "cc123", label: "All notes off (controller 123)", in: "cc 123", role: "panic" }],
  notes: "The controllers General MIDI names (volume, brightness, room, sustain) work; anything else can be learnt.",
  source: "General MIDI 1 and 2.",
};

const same = (a: number[], b: number[]) => a.length === b.length && a.every((x, k) => x === b[k]);

/** Which profile a port is: by its name first, then by its answer to an
 *  identity request (a maker alone, where its family is not known yet, picks
 *  that maker's only profile, or none). */
export function detect(name: string, identity?: Identity | null): Profile {
  const plain = name.toLowerCase();
  const byName = PROFILES.find((p) => p.match.port.some((m) => new RegExp(m).test(plain)));
  if (byName) return byName;
  if (identity) {
    const makers = PROFILES.filter((p) => p.match.identity && same(p.match.identity.manufacturer, identity.manufacturer));
    const exact = makers.find((p) => p.match.identity!.family === identity.family && p.match.identity!.model === identity.model);
    if (exact) return exact;
    if (makers.length === 1) return makers[0];
  }
  return GENERAL;
}

/** Whether a port is a maker's second (DAW) port, not the one the keys come in on. */
export function isDawPort(name: string): boolean {
  const plain = name.toLowerCase();
  return PROFILES.some((p) => p.daw?.port.some((m) => new RegExp(m).test(plain)));
}

/** The control a message comes from, as an `Input`. */
export function inputOf(m: Message): Input | null {
  if (m.kind === "cc") return `cc ${m.a}`;
  if (m.kind === "bend") return "bend";
  if (m.kind === "pressure") return "pressure";
  return null;
}

/** What is learnt for one controller: input ("cc 14", or "cc 14/2" for one channel) to role. */
export type Learnt = Record<Input, Role | null>;

const keyOf = (device: string) => `sheeets.midi.learnt.${device}`;
export function loadLearnt(device: string, store: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): Learnt {
  try { return JSON.parse(store?.getItem(keyOf(device)) ?? "{}") as Learnt; } catch { return {}; }
}
export function saveLearnt(device: string, learnt: Learnt, store: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  store?.setItem(keyOf(device), JSON.stringify(learnt));
}

/** What a control does on this controller: what was learnt, else the profile's. */
export function roleOf(m: Message, profile: Profile, learnt: Learnt): Role | null {
  const input = inputOf(m);
  if (!input) return null;
  const own = `${input}/${m.channel}`;
  if (own in learnt) return learnt[own];
  if (input in learnt) return learnt[input];
  return profile.controls.find((c) => c.in === input || c.in === own)?.role ?? null;
}

/** Every role's control on this controller, for the screen: learnt first. */
export function bindings(profile: Profile, learnt: Learnt): Map<Role, { input: Input; label: string; learnt: boolean }> {
  const out = new Map<Role, { input: Input; label: string; learnt: boolean }>();
  for (const [input, role] of Object.entries(learnt)) if (role) out.set(role, { input, label: labelOf(input), learnt: true });
  for (const c of profile.controls) if (c.role && c.in && !out.has(c.role) && !(c.in in learnt)) out.set(c.role, { input: c.in, label: c.label, learnt: false });
  return out;
}

export const labelOf = (input: Input): string => input === "bend" ? "Pitch bend" : input === "pressure" ? "Pressure"
  : input.startsWith("cc ") ? `Controller ${input.slice(3).replace("/", ", channel ")}` : input;

/** Learn: the control a message comes from now does `role`, and nothing else
 *  does it, the profile's own control for it included. */
export function learn(learnt: Learnt, m: Message, role: Role, profile?: Profile): Learnt {
  const input = inputOf(m);
  if (!input) return learnt;
  const out: Learnt = {};
  for (const [k, v] of Object.entries(learnt)) if (v !== role) out[k] = v;
  for (const c of profile?.controls ?? []) if (c.role === role && c.in && c.in !== input && !(c.in in out)) out[c.in] = null;
  out[input] = role;
  return out;
}

/** A relative encoder's step from its value (+1, -1, 0), or for an absolute
 *  one the change from what it sent last. */
export function stepOf(value: number, encoding: Encoding, last: number | null): number {
  switch (encoding) {
    case "signed7": return value === 0 || value === 64 ? 0 : value < 64 ? value : -(value - 64);
    case "twos7": return value === 0 ? 0 : value < 64 ? value : value - 128;
    case "binOffset": return value - 64;
    default: return last === null ? 0 : value - last;
  }
}

/** An absolute knob (0 to 127) turned through a list: one step for every
 *  `per` values it moves, the rest kept for the next message, and a turn back
 *  starting afresh, so a hand that wavers does not step. A knob sends a
 *  message for each value it passes (127 for a whole turn, measured on the
 *  M32), so `per` 6 is about twenty steps a turn. */
export function knobSteps(kept: number, moved: number, per = 6): { steps: number; kept: number } {
  const was = Math.sign(kept) && Math.sign(moved) && Math.sign(kept) !== Math.sign(moved) ? 0 : kept;
  const total = was + moved, steps = Math.trunc(total / per);
  return { steps: steps || 0, kept: total - steps * per };
}

/** The octave a level (0 to 127) stands for: -3 to +3. */
export const octaveOf = (value: number): number => Math.round((value / 127) * 6) - 3;

/** What is learnt for a keyboard's own buttons is kept as for a MIDI device, under this name
 *  (the buttons themselves: `hid/driver.ts` `M32_CONTROLS`; learning them: `hid/bindings.ts`). */
export const HID_DEVICE = "hid:m32";
