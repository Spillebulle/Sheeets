// The one M32 this app drives, for the whole app: Settings connects it, the
// instruments and the editor listen to it (`onAction`) and tell it what is on
// (`m32State`, `m32Show`). Nothing is opened until a person asks once; after
// that, in a browser that allowed it, the keyboard is opened by itself on
// load and when it is plugged in.
import { shell } from "../client.svelte";
import { M32Driver, type HidAction, type HidState } from "./driver";
import type { Screen } from "./screen";
import { hidWay, openM32, type Where } from "./index";
import type { M32Event } from "./m32";
import { webHidPlugged } from "./link";
import { M32 } from "./m32";

const android = typeof navigator !== "undefined" && /Android/.test(navigator.userAgent);
const KEY = "sheeets.m32.on", SCREEN_KEY = "sheeets.m32.screen";
const stored = (k: string) => { try { return localStorage.getItem(k) === "1"; } catch { return false; } };
const store = (k: string, on: boolean) => { try { localStorage.setItem(k, on ? "1" : "0"); } catch { /* private window */ } };

export const m32 = $state({
  way: hidWay(shell, android) as Where,
  connected: false,
  name: "",
  problem: "",
  screen: stored(SCREEN_KEY),
  /** The last few things it did, newest first, for Settings to show. */
  heard: [] as string[],
});

let driver: M32Driver | null = null;
let state: HidState = {};
let shown: Screen | null = null;
const listeners = new Set<(a: HidAction) => void>();

/** Hear every press, release and turn, with its role. */
export function onAction(f: (a: HidAction) => void): () => void { listeners.add(f); return () => listeners.delete(f); }

const word = (e: M32Event) => e.kind === "octave" ? `Lowest key ${e.lowest}` : e.kind === "turn" ? `Encoder ${e.steps > 0 ? "+" : ""}${e.steps}` : e.kind === "knob" ? `Knob ${e.knob} ${e.steps > 0 ? "+" : ""}${e.steps}` : `${e.button} ${e.kind === "press" ? "down" : "up"}`;

/** Open the keyboard. `ask`: may show the browser's chooser (from a press only). */
export async function connectM32(ask = false): Promise<boolean> {
  if (driver) return true;
  m32.problem = "";
  const link = await openM32(m32.way, ask);
  if (!link) { if (ask) m32.problem = "The keyboard was not found, or not allowed."; return false; }
  const d = new M32Driver(link, {
    screen: m32.screen,
    act: (a) => listeners.forEach((f) => f(a)),
    heard: (e) => { m32.heard = [word(e), ...m32.heard].slice(0, 8); },
  });
  link.gone(() => { if (driver === d) { driver = null; m32.connected = false; } });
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
  await d?.stop();
}

export async function setM32Screen(on: boolean) {
  m32.screen = on; store(SCREEN_KEY, on);
  if (driver) { await disconnectM32(); await connectM32(); }
}

export function m32State(s: HidState) { state = { ...state, ...s }; driver?.setState(s); }
/** What the keyboard's screen says (when it is used): see `screen.ts` `Screen`. */
export function m32Show(s: Screen) { shown = s; driver?.show(s); }

// On load, and on being plugged in: open it again where it was on before.
if (typeof window !== "undefined" && stored(KEY) && m32.way !== "none") {
  void connectM32();
  if (m32.way === "browser") webHidPlugged(M32, () => void connectM32());
}
