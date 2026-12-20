// The M32's buttons, encoder, lights and screen, as roles: what the rest of
// the app sees. The bytes are `m32.ts`; the way to the device is a `HidLink`
// (WebHID, the desktop app, a fake), so nothing here knows the platform.
//
// Roles are the vocabulary of `controllers.ts` (instruments branch) plus what
// only a HID tier brings (the encoder, the transport). A button nothing is
// bound to is offered for learning, like an unnamed knob.
import type { Role } from "../controllers";
import type { HidLink } from "./link";
import {
  type Button, type M32Event, type Reading, changes, HOST_SCREEN, INPUT_REPORT, LIGHT_BRIGHT, LIGHT_DIM, LIGHT_OFF, LIGHT_REPORT,
  knobMoves, lightReport, MIDI_MODE, MODE_REPORT, read, screenOut,
} from "./m32";
import { page, titleOver, type Screen } from "./screen";

/** The roles of `controllers.ts`, the HID tier's own (transport, encoder) among them. */
export type HidRole = Role;

/** A control as `controllers.ts` lists them: `in` is "hid <button>",
 *  "hid shift+<button>" or "hid turn". */
export type HidControl = { id: string; label: string; in: string; role: HidRole | null };

/** What each button does out of the box. Shift + Undo is Redo as printed. */
export const M32_CONTROLS: HidControl[] = [
  { id: "play", label: "Play", in: "hid play", role: "play" },
  { id: "stop", label: "Stop", in: "hid stop", role: "stop" },
  { id: "record", label: "Rec", in: "hid record", role: "record" },
  { id: "loop", label: "Loop", in: "hid loop", role: "loop" },
  { id: "metro", label: "Metro", in: "hid metro", role: "metronome" },
  { id: "tempo", label: "Tempo", in: "hid tempo", role: "tempo" },
  { id: "undo", label: "Undo", in: "hid undo", role: "undo" },
  { id: "redo", label: "Redo (Shift + Undo)", in: "hid shift+undo", role: "redo" },
  { id: "quantize", label: "Quantize", in: "hid quantize", role: "quantize" },
  { id: "presetUp", label: "Preset up", in: "hid presetUp", role: "instrumentNext" },
  { id: "presetDown", label: "Preset down", in: "hid presetDown", role: "instrumentPrevious" },
  { id: "octaveUp", label: "Octave +", in: "hid octaveUp", role: "octaveUp" },
  { id: "octaveDown", label: "Octave −", in: "hid octaveDown", role: "octaveDown" },
  { id: "up", label: "Encoder up", in: "hid up", role: "navUp" },
  { id: "down", label: "Encoder down", in: "hid down", role: "navDown" },
  { id: "left", label: "Encoder left", in: "hid left", role: "navLeft" },
  { id: "right", label: "Encoder right", in: "hid right", role: "navRight" },
  { id: "push", label: "Encoder push", in: "hid push", role: "navPush" },
  { id: "turn", label: "Encoder turn", in: "hid turn", role: "navTurn" },
  { id: "scale", label: "Scale", in: "hid scale", role: null },
  { id: "arp", label: "Arp", in: "hid arp", role: null },
  { id: "ideas", label: "Ideas", in: "hid ideas", role: null },
  { id: "browser", label: "Browser", in: "hid browser", role: "menu" },
  { id: "plugin", label: "Plug-in", in: "hid plugin", role: "soundMenu" },
  { id: "track", label: "Track", in: "hid track", role: null },
];

/** An action: a role, pressed (`down`) or let go, or turned by `steps`. A
 *  knob (1-8) turned while the host draws the screen is `knob` with its
 *  `steps` and no role (its role is the MIDI knob's, `controllers.ts`); a knob
 *  touched or let go is `knob` with `touch`. */
export type HidAction = { role: HidRole | null; input: string; down: boolean; steps?: number; knob?: number; touch?: boolean };

/** The input a press is, with Shift held or not: Shift's own layer is used
 *  only where something is bound to it, so an unbound Shift+X is plain X. */
export function inputFor(button: Button, shift: boolean, bound: Map<string, HidRole | null>): string {
  const shifted = `hid shift+${button}`;
  return shift && bound.has(shifted) ? shifted : `hid ${button}`;
}

/** What the app tells the keyboard, for its lights. */
export type HidState = Partial<{
  playing: boolean; recording: boolean; loop: boolean; metronome: boolean;
  canUndo: boolean; canRedo: boolean; octave: number;
  /** A screen that has the menus is open (Instruments), and which menu is open. */
  menus: boolean; menu: "instruments" | "sound" | null;
}>;

/** The level of each light: what a button does is lit dim, what is on bright,
 *  an unbound button dark. */
export function levelsFor(state: HidState, bound: Map<string, HidRole | null>, shift: boolean): Partial<Record<Button, number>> {
  const out: Partial<Record<Button, number>> = {};
  const on: Partial<Record<HidRole, boolean>> = {
    play: state.playing, record: state.recording, loop: state.loop, metronome: state.metronome,
    octaveUp: (state.octave ?? 0) > 0, octaveDown: (state.octave ?? 0) < 0,
    menu: state.menu === "instruments", soundMenu: state.menu === "sound",
  };
  // a button lights only where it does something: the menus are Instruments' own
  const off: Partial<Record<HidRole, boolean>> = { undo: state.canUndo === false, redo: state.canRedo === false, menu: !state.menus, soundMenu: !state.menus };
  const buttons = new Set([...bound.keys()].filter((i) => i !== "hid turn" && !i.includes("+")).map((i) => i.slice(4)));
  for (const button of buttons) {
    const role = bound.get(inputFor(button, shift, bound)) ?? null;
    out[button] = !role || off[role] ? LIGHT_OFF : on[role] ? LIGHT_BRIGHT : LIGHT_DIM;
  }
  if (shift) out.shift = LIGHT_BRIGHT;
  return out;
}

export type DriverOptions = {
  act: (a: HidAction) => void;
  /** Every raw event too (for learning and the capture page). */
  heard?: (e: M32Event) => void;
  controls?: HidControl[];
  /** Draw on the screen (the keyboard's own MIDI-mode screen otherwise). */
  screen?: boolean;
};

const same = (a: Uint8Array | null, b: Uint8Array) => !!a && a.length === b.length && a.every((x, k) => x === b[k]);

export class M32Driver {
  private last: Reading | null = null;
  private knobAt: number[] | null = null;
  private bound = new Map<string, HidRole | null>();
  private state: HidState = {};
  private shift = false;
  private lit: Uint8Array | null = null;
  private shown: Uint8Array[] | null = null;
  private wanted: Screen | null = null;
  private drawing = false;
  private unlisten: () => void;
  private closed = false;
  private started = false;

  constructor(private link: HidLink, private o: DriverOptions) {
    this.rebind(o.controls ?? M32_CONTROLS);
    this.unlisten = link.listen((r) => { if (r.id === INPUT_REPORT) this.input(r.data); });
    link.gone(() => { this.closed = true; this.unlisten(); });
  }

  /** Start: lights as they should be, and the screen taken if asked. MIDI
   *  mode goes first so the knobs keep sending their controllers. */
  async start() {
    if (this.o.screen) {
      await this.link.send(MODE_REPORT, MIDI_MODE);
      await this.link.send(MODE_REPORT, HOST_SCREEN);
    }
    this.started = true;
    await this.light();
  }

  rebind(controls: HidControl[]) {
    this.bound = new Map(controls.map((c) => [c.in, c.role]));
    void this.light();
  }

  private input(data: Uint8Array) {
    const now = read(data);
    if (!now) return;
    const events = changes(this.last, now);
    const k = knobMoves(this.knobAt, now.knobs, 8, this.last?.knobs ?? null);
    this.knobAt = k.anchor;
    this.last = now;
    for (const e of [...events, ...k.moves]) {
      this.o.heard?.(e);
      if (e.kind === "press" || e.kind === "release") {
        if (e.button === "shift") { this.shift = e.kind === "press"; void this.light(); continue; }
        const touched = /^touch(\d)$/.exec(e.button);
        if (touched) { this.o.act({ role: null, input: `hid ${e.button}`, down: e.kind === "press", knob: Number(touched[1]), touch: true }); continue; }
        const input = inputFor(e.button, this.shift, this.bound);
        this.o.act({ role: this.bound.get(input) ?? null, input, down: e.kind === "press" });
      } else if (e.kind === "turn") {
        const input = this.shift && this.bound.has("hid shift+turn") ? "hid shift+turn" : "hid turn";
        this.o.act({ role: this.bound.get(input) ?? null, input, down: true, steps: e.steps });
      } else if (e.kind === "knob") {
        this.o.act({ role: null, input: `hid knob${e.knob}`, down: true, steps: e.steps, knob: e.knob });
      }
    }
  }

  /** The app's state changed: lights follow. */
  setState(s: HidState) { this.state = { ...this.state, ...s }; void this.light(); }

  private async light() {
    if (this.closed || !this.started) return;
    const r = lightReport(levelsFor(this.state, this.bound, this.shift));
    if (same(this.lit, r)) return;
    this.lit = r;
    try { await this.link.send(LIGHT_REPORT, r); } catch { this.lit = null; }
  }

  /** Put text on the screen: drawn at most once per frame the screen can
   *  take, the latest text winning, and not at all when it is the same. A
   *  title too long for its line rests a moment, scrolls to its end a
   *  character at a time, rests, and starts again (the owner: "if the name of
   *  the instrument is too long, it should scroll after waiting for a sec or
   *  two"). */
  show(s: Screen) {
    if (!this.o.screen) return;
    const again = this.base && this.base.title === s.title && this.base.icon === s.icon;
    this.base = s;
    if (!again) { this.from = 0; this.scroll(); }
    this.want({ ...s, from: this.from });
  }

  private base: Screen | null = null;
  private from = 0;
  private scrolling: ReturnType<typeof setTimeout> | undefined;
  /** Rest before scrolling and at either end, and the time a character stays. */
  static REST = 1500;
  static STEP = 350;
  private scroll() {
    clearTimeout(this.scrolling);
    const s = this.base;
    if (!s || this.closed || !titleOver(s)) return;
    const next = () => {
      if (!this.base || this.closed) return;
      const over = titleOver(this.base);
      if (this.from >= over) {
        this.scrolling = setTimeout(() => { this.from = 0; this.want({ ...this.base!, from: 0 }); this.scrolling = setTimeout(next, M32Driver.REST); }, M32Driver.REST);
        return;
      }
      this.from += 1;
      this.want({ ...this.base, from: this.from });
      this.scrolling = setTimeout(next, this.from >= over ? 0 : M32Driver.STEP);
    };
    this.scrolling = setTimeout(next, M32Driver.REST);
  }

  private want(s: Screen) {
    this.wanted = s;
    if (!this.drawing) void this.draw();
  }

  private async draw() {
    this.drawing = true;
    try {
      while (this.wanted && !this.closed) {
        const w = this.wanted; this.wanted = null;
        const out = screenOut(page(w));
        // only the halves that changed: each is a write of about a quarter second on Windows
        const changed = out.filter((o, k) => !same(this.shown?.[k] ?? null, o.data));
        if (!changed.length) continue;
        for (const o of changed) await this.link.send(o.id, o.data);
        this.shown = out.map((o) => o.data);
        await new Promise((r) => setTimeout(r, 50));   // a breath between frames
      }
    } finally { this.drawing = false; }
  }

  /** Lights off, the screen given back to the keyboard, the device closed. */
  async stop() {
    clearTimeout(this.scrolling);
    if (!this.closed) {
      try {
        await this.link.send(LIGHT_REPORT, new Uint8Array(21));
        if (this.o.screen) await this.link.send(MODE_REPORT, MIDI_MODE);
      } catch { /* unplugged already */ }
    }
    this.unlisten();
    this.closed = true;
    await this.link.close();
  }
}
