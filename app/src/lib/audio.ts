// The app's one AudioContext.  Every player and the instruments share it: one
// output stream, one latency, one clock to put a key and a click on.  Made the
// first time sound is asked for, never at start.

let shared: AudioContext | null = null;

/** The one AudioContext, made on first use (inside a press: a browser starts
 *  sound for no one else).  "interactive": as little delay as the device allows. */
export function sharedContext(): AudioContext {
  if (!shared || shared.state === "closed") shared = new AudioContext({ latencyHint: "interactive" });
  return shared;
}

/** Whether there is one yet, without making it. */
export const hasContext = (): boolean => !!shared && shared.state !== "closed";

/** For tests that stub AudioContext anew. */
export function forgetContext() { shared = null; }

/** How long from a sound being set going to its being heard, in seconds, as
 *  the browser says: its own buffer and the device's. */
export function outputDelay(c: AudioContext): { base: number; output: number } {
  return { base: c.baseLatency ?? 0, output: c.outputLatency ?? 0 };
}
