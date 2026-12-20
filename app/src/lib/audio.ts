// The app's one AudioContext.  Every player and the instruments share it: one
// output stream, one latency, one clock to put a key and a click on.  Made the
// first time sound is asked for, never at start.

let shared: AudioContext | null = null;

/** The one AudioContext, made on first use (inside a press: a browser starts
 *  sound for no one else).  "interactive": as little delay as the device allows.
 *  At 48 kHz whatever the device runs at: the recordings are 48 kHz, and a
 *  device at 96 kHz otherwise doubles what every voice, filter and the room
 *  cost the audio thread (and the decoded recordings' memory) for nothing
 *  heard; the browser converts once on the way out, and the delay it reports
 *  is the same (10 + 32 ms on a 96 kHz USB converter either way). */
export function sharedContext(): AudioContext {
  if (!shared || shared.state === "closed") {
    try { shared = new AudioContext({ latencyHint: "interactive", sampleRate: RATE }); }
    catch { shared = new AudioContext({ latencyHint: "interactive" }); }
  }
  return shared;
}
export const RATE = 48000;

/** Whether there is one yet, without making it. */
export const hasContext = (): boolean => !!shared && shared.state !== "closed";

/** For tests that stub AudioContext anew. */
export function forgetContext() { shared = null; }

/** How long from a sound being set going to its being heard, in seconds, as
 *  the browser says: its own buffer and the device's. */
export function outputDelay(c: AudioContext): { base: number; output: number } {
  return { base: c.baseLatency ?? 0, output: c.outputLatency ?? 0 };
}

/** The volume of everything the app sounds (instruments, playback, the
 *  metronome), 0..1: the M32's encoder turn (the owner: "the 4D one would
 *  change metronome, instruments, everything"). Kept on this device. */
const OVERALL_KEY = "sheeets.overall";
let overallLevel = (() => { try { const v = Number(localStorage.getItem(OVERALL_KEY)); return localStorage.getItem(OVERALL_KEY) !== null && Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 1; } catch { return 1; } })();
const overallNodes = new WeakMap<BaseAudioContext, GainNode>();

/** Where a sound goes instead of `c.destination`: through the overall volume
 *  on the shared context, straight out on any other (a rendering). */
export function overall(c: BaseAudioContext): AudioNode {
  if (c !== shared) return c.destination;
  let g = overallNodes.get(c);
  if (!g) { g = c.createGain(); g.gain.value = overallLevel; g.connect(c.destination); overallNodes.set(c, g); }
  return g;
}
export const overallVolume = (): number => overallLevel;
export function setOverallVolume(v: number) {
  overallLevel = Math.max(0, Math.min(1, v));
  try { localStorage.setItem(OVERALL_KEY, String(overallLevel)); } catch { /* private mode */ }
  const g = shared ? overallNodes.get(shared) : undefined;
  if (g && shared) g.gain.setTargetAtTime(overallLevel, shared.currentTime, 0.02);
}
