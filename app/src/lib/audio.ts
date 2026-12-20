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
