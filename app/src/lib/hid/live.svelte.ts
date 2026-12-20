// The one M32 this app drives, for the whole app: the instruments and the
// editor listen to it (`onAction`) and tell it what is on (`m32State`,
// `m32Show`). It connects by itself wherever nothing has to be asked: in the
// desktop app always (its own HID commands need no chooser), in Chrome and
// Edge once the page was allowed the keyboard (one chooser, from Settings or
// Instruments). Settings' Disconnect turns that off until Connect. The owner
// tried 0.8.0 without pressing Connect and saw no light and no screen: so
// connected and the screen used are what a keyboard gets without being asked.
//
// What each button does is the M32 profile's (`controllers.ts`, `M32_CONTROLS`)
// with what was learnt laid over it (Instruments, MIDI: "Learn", then press the
// button), kept on this device like a MIDI keyboard's learnt knobs.
import { shell } from "../client.svelte";
import { HID_DEVICE, loadLearnt, PROFILES, roleOf, saveLearnt, type Learnt, type Profile, type Role } from "../controllers";
import type { Message } from "../midi";
import { hidControls, hidLabel, learnHid } from "./bindings";
import { M32Driver, M32_CONTROLS, type HidAction, type HidControl, type HidState } from "./driver";
import type { Screen } from "./screen";
import { hidWay, openM32, type Where } from "./index";
import type { M32Event } from "./m32";
import { webHidPlugged } from "./link";
import { M32 } from "./m32";

const android = typeof navigator !== "undefined" && /Android/.test(navigator.userAgent);
const KEY = "sheeets.m32.on", SCREEN_KEY = "sheeets.m32.screen";
const kept = (k: string): string | null => { try { return localStorage.getItem(k); } catch { return null; } };
/** On unless turned off ("0"): never set is on. */
const stored = (k: string) => kept(k) !== "0";
const store = (k: string, on: boolean) => { try { localStorage.setItem(k, on ? "1" : "0"); } catch { /* private window */ } };

/** The lowest key's note with the octave buttons not pressed (F3). */
export const LOWEST = 0x35;

export const m32 = $state({
  way: hidWay(shell, android) as Where,
  connected: false,
  name: "",
  problem: "",
  screen: stored(SCREEN_KEY),
  /** The last few things it did, newest first, for Settings to show. */
  heard: [] as string[],
  /** A role waiting for a button to be pressed (Instruments, MIDI: "Learn"). */
  learning: null as Role | null,
  /** What is learnt for its buttons. */
  learnt: loadLearnt(HID_DEVICE) as Learnt,
  /** Octaves the keyboard has moved its own keys (its Octave buttons), from its lowest key. */
  octave: 0,
  /** Its knobs have come over USB (they do while the app draws its screen):
   *  their MIDI controllers, if any come too, are not acted on twice. */
  knobsOverHid: false,
});

/** The M32's MIDI port, as Web MIDI names it: its knobs' learnt roles are kept under this name. */
export const M32_MIDI = "KOMPLETE KONTROL M32 MIDI";
const M32_PROFILE = PROFILES.find((p) => p.id === "ni-kk-m32")!;

/** A knob turned or touched over USB as the MIDI controller it sends in MIDI
 *  mode (knob 1 = controller 14 on channel 1), at `value`, and what it does on
 *  `device` (the profile's role, or what was learnt for that controller). */
export function m32Knob(knob: number, value = 0, device = M32_MIDI, port = ""): { m: Message; role: Role | null; profile: Profile; device: string } {
  const c = M32_PROFILE.controls.find((x) => x.id === `knob${knob}`);
  const cc = c?.in.startsWith("cc ") ? Number(c.in.slice(3)) : 13 + knob;
  const m: Message = { kind: "cc", channel: 1, a: cc, b: value, data: [0xb0, cc, Math.max(0, Math.min(127, Math.round(value)))], port, time: performance.now() };
  return { m, role: roleOf(m, M32_PROFILE, loadLearnt(device)), profile: M32_PROFILE, device };
}

/** Whether a MIDI controller is one of the M32's knobs that has come over USB already (so is not acted on). */
export const m32KnobTwice = (profile: Profile, m: Message): boolean =>
  m32.knobsOverHid && profile.id === M32_PROFILE.id && m.kind === "cc" && M32_PROFILE.controls.some((c) => c.id.startsWith("knob") && c.in === `cc ${m.a}`);

/** The buttons as they are now: the profile's, with what was learnt. */
export const m32Controls = (): HidControl[] => hidControls(M32_CONTROLS, m32.learnt);

let driver: M32Driver | null = null;
let state: HidState = {};
let shown: Screen | null = null;
const listeners = new Set<(a: HidAction) => void>();

/** Hear every press, release and turn, with its role. */
export function onAction(f: (a: HidAction) => void): () => void { listeners.add(f); return () => listeners.delete(f); }

const word = (e: M32Event) => e.kind === "octave" ? `Lowest key ${e.lowest}` : e.kind === "turn" ? `Encoder ${e.steps > 0 ? "+" : ""}${e.steps}` : e.kind === "knob" ? `Knob ${e.knob} ${e.steps > 0 ? "+" : ""}${e.steps}` : `${e.button} ${e.kind === "press" ? "down" : "up"}`;

/** A press while a role is being learnt: the button gets it, and does nothing else this time. */
function acted(a: HidAction) {
  if (a.knob && !a.touch) m32.knobsOverHid = true;
  if (m32.learning) {
    if (a.knob) return;                          // a button is learnt here; a knob in the MIDI list
    if (!a.down || a.input === "hid shift") return;
    if ((a.input === "hid turn") !== (m32.learning === "navTurn")) return;   // a turn is learnt only as a turn
    learnM32Input(a.input, m32.learning);
    return;
  }
  listeners.forEach((f) => f(a));
}

/** Give a button a role (and take it from whatever had it). */
export function learnM32Input(input: string, role: Role) {
  m32.learnt = learnHid(m32.learnt, input, role, M32_CONTROLS);
  saveLearnt(HID_DEVICE, m32.learnt);
  m32.learning = null;
  driver?.rebind(m32Controls());
}
/** The next button pressed does `role` (null: stop waiting). */
export function learnM32(role: Role | null) { m32.learning = role; }
/** A button does nothing now, its profile's role included. */
export function forgetM32(input: string) {
  m32.learnt = { ...m32.learnt, [input]: null };
  saveLearnt(HID_DEVICE, m32.learnt);
  driver?.rebind(m32Controls());
}
/** Every learnt button back to what the profile says. */
export function resetM32() {
  m32.learnt = {};
  saveLearnt(HID_DEVICE, {});
  driver?.rebind(m32Controls());
}
export { hidLabel };

let opening: Promise<boolean> | null = null;
/** Open the keyboard. `ask`: may show the browser's chooser (from a press only). */
export function connectM32(ask = false): Promise<boolean> {
  if (driver) return Promise.resolve(true);
  if (opening && !ask) return opening;
  const p = open(ask).finally(() => { if (opening === p) opening = null; });
  return (opening = p);
}

async function open(ask: boolean): Promise<boolean> {
  if (driver) return true;
  m32.problem = "";
  const link = await openM32(m32.way, ask);
  if (!link) { if (ask) m32.problem = "The keyboard was not found, or not allowed."; else watchForIt(); return false; }
  const d = new M32Driver(link, {
    screen: m32.screen,
    controls: m32Controls(),
    act: acted,
    heard: (e) => {
      m32.heard = [word(e), ...m32.heard].slice(0, 8);
      if (e.kind === "octave") { m32.octave = Math.round((e.lowest - LOWEST) / 12); m32State({ octave: m32.octave }); }
    },
  });
  link.gone(() => { if (driver === d) { driver = null; m32.connected = false; watchForIt(); } });
  driver = d;
  await d.start();
  d.setState(state);
  if (shown) d.show(shown);
  Object.assign(m32, { connected: true, name: link.name });
  store(KEY, true);
  return true;
}

export async function disconnectM32() {
  const d = driver; driver = null;
  store(KEY, false);
  m32.connected = false;
  m32.learning = null;
  await d?.stop();
}

export async function setM32Screen(on: boolean) {
  m32.screen = on; store(SCREEN_KEY, on);
  if (driver) { await disconnectM32(); await connectM32(); }
}

export function m32State(s: HidState) { state = { ...state, ...s }; driver?.setState(s); }
/** What the keyboard's screen says (when it is used): see `screen.ts` `Screen`. */
export function m32Show(s: Screen) { shown = s; driver?.show(s); }

/** Whether a page should listen: the keyboard may connect by itself here (`m32Auto`). */
export const m32Wanted = (): boolean => m32Auto(m32.way, kept(KEY));

/** Whether to open the keyboard without being asked: in the desktop app unless
 *  Disconnect was pressed; in a browser once it was allowed and not turned off. */
export function m32Auto(way: Where, on: string | null): boolean {
  if (way === "none" || on === "0") return false;
  return way === "desktop" || on === "1" || way === "browser";
}

// Plugged in later: a browser says so; the desktop app looks every few seconds
// while it is wanted and not there.
let looking: ReturnType<typeof setInterval> | undefined;
function watchForIt() {
  if (m32.way !== "desktop" || looking || !m32Auto(m32.way, kept(KEY))) return;
  looking = setInterval(() => {
    if (driver || !m32Auto(m32.way, kept(KEY))) { clearInterval(looking); looking = undefined; return; }
    void connectM32();
  }, 4000);
}

if (typeof window !== "undefined" && m32Auto(m32.way, kept(KEY))) {
  void connectM32();
  if (m32.way === "browser") webHidPlugged(M32, () => { if (m32Auto(m32.way, kept(KEY))) void connectM32(); });
}
