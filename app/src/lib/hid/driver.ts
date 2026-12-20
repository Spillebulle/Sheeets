// The M32's buttons, encoder, lights and screen, as roles: what the rest of
// the app sees. The bytes are `m32.ts`; the way to the device is a `HidLink`
// (WebHID, the desktop app, a fake), so nothing here knows the platform.
//
// Roles are the vocabulary of `controllers.ts` (instruments branch) plus what
// only a HID tier brings (the encoder, the transport). A button nothing is
// bound to is offered for learning, like an unnamed knob.
import type { HidLink } from "./link";
import {
  type Button, type M32Event, type Reading, changes, HOST_SCREEN, INPUT_REPORT, LIGHT_BRIGHT, LIGHT_DIM, LIGHT_OFF, LIGHT_REPORT,
  lightReport, MIDI_MODE, MODE_REPORT, read, screenOut,
} from "./m32";
import { page } from "./screen";

export type HidRole =
  | "play" | "stop" | "record" | "loop" | "metronome" | "tempo" | "undo" | "redo" | "quantize"
  | "instrumentNext" | "instrumentPrevious" | "octaveUp" | "octaveDown"
  | "navUp" | "navDown" | "navLeft" | "navRight" | "navPush" | "navTurn";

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
  { id: "browser", label: "Browser", in: "hid browser", role: null },
  { id: "plugin", label: "Plug-in", in: "hid plugin", role: null },
  { id: "track", label: "Track", in: "hid track", role: null },
];

/** An action: a role, pressed (`down`) or let go, or turned by `steps`. */
export type HidAction = { role: HidRole | null; input: string; down: boolean; steps?: number };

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
}>;

/** The level of each light: what a button does is lit dim, what is on bright,
 *  an unbound button dark. */
export function levelsFor(state: HidState, bound: Map<string, HidRole | null>, shift: boolean): Partial<Record<Button, number>> {
  const out: Partial<Record<Button, number>> = {};
  const on: Partial<Record<HidRole, boolean>> = {
    play: state.playing, record: state.recording, loop: state.loop, metronome: state.metronome,
    octaveUp: (state.octave ?? 0) > 0, octaveDown: (state.octave ?? 0) < 0,
  };
  const off: Partial<Record<HidRole, boolean>> = { undo: state.canUndo === false, redo: state.canRedo === false };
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
  private bound = new Map<string, HidRole | null>();
  private state: HidState = {};
  private shift = false;
  private lit: Uint8Array | null = null;
  private shown: Uint8Array[] | null = null;
  private wanted: { title: string; lines: string[] } | null = null;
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
    this.last = now;
    for (const e of events) {
      this.o.heard?.(e);
      if (e.kind === "press" || e.kind === "release") {
        if (e.button === "shift") { this.shift = e.kind === "press"; void this.light(); continue; }
        if (e.button.startsWith("touch")) continue;
        const input = inputFor(e.button, this.shift, this.bound);
        this.o.act({ role: this.bound.get(input) ?? null, input, down: e.kind === "press" });
      } else if (e.kind === "turn") {
        const input = this.shift && this.bound.has("hid shift+turn") ? "hid shift+turn" : "hid turn";
        this.o.act({ role: this.bound.get(input) ?? null, input, down: true, steps: e.steps });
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
   *  take, the latest text winning, and not at all when it is the same. */
  show(title: string, lines: string[] = []) {
    if (!this.o.screen) return;
    this.wanted = { title, lines };
    if (!this.drawing) void this.draw();
  }

  private async draw() {
    this.drawing = true;
    try {
      while (this.wanted && !this.closed) {
        const w = this.wanted; this.wanted = null;
        const out = screenOut(page(w.title, w.lines));
        if (this.shown && out.every((o, k) => same(this.shown![k], o.data))) continue;
        for (const o of out) await this.link.send(o.id, o.data);
        this.shown = out.map((o) => o.data);
        await new Promise((r) => setTimeout(r, 50));   // twenty frames a second at most
      }
    } finally { this.drawing = false; }
  }

  /** Lights off, the screen given back to the keyboard, the device closed. */
  async stop() {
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
