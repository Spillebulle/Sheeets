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

/** The one way out of a context, which everything it sounds goes through:
 *  live keys, score playback and the metronome together (`NOTES.md`, "The
 *  way out, shared", 2026-12-22).  The overall volume (1 on a context that is
 *  not the app's own: a rendering), then one limiter and a rounded edge.  One
 *  for all, and last: two players each with a limiter of its own summed past
 *  full scale when played together (the owner plays along with playback), and
 *  score playback had the browser's compressor as it comes, which rode every
 *  note (1.4-5.8 dB of swing, -27 to -36 dB added) and still let a full
 *  orchestra over full scale. */
export function overall(c: BaseAudioContext): AudioNode {
  let g = overallNodes.get(c);
  if (!g) {
    g = c.createGain();
    g.gain.value = c === shared ? overallLevel : 1;
    const limit = c.createDynamicsCompressor(), edge = c.createWaveShaper();
    limit.threshold.value = LIMIT.threshold;
    limit.knee.value = LIMIT.knee;
    limit.ratio.value = LIMIT.ratio;
    limit.attack.value = LIMIT.attack;
    limit.release.value = LIMIT.release;
    edge.curve = rounded();
    edge.oversample = "2x";
    g.connect(limit).connect(edge).connect(c.destination);
    overallNodes.set(c, g);
  }
  return g;
}

/** The limiter: it acts only on what would go over (threshold -6 dB, ratio
 *  20, no knee, 3 ms attack).  Chromium adds its own make-up gain, 3.4 dB at
 *  these settings, so what it lets through peaks at about -2.3 dBFS.  Its
 *  release was 0.25 s; at 0.6 s it rides a loud chord less, and what it adds
 *  that no gain explains fell 3 to 8 dB (`NOTES.md`, "The way out, shared");
 *  1 s bought 1-2 dB more and ducked longer.  An attack of 1 ms added more, 10
 *  ms let more past.  `edge`: where the rounded edge starts bending (0.85
 *  measured the same as 0.7, with peaks 0.3 dB higher). */
export const LIMIT = { threshold: -6, knee: 0, ratio: 20, attack: 0.003, release: 0.6, edge: 0.7 };

/** What gets past the limiter at the start of a loud chord, before it has
 *  acted, rounded off under full scale instead of cut at it: straight up to
 *  `edge`, then bending towards 1 and never reaching it. */
export function rounded(n = 4097, knee = LIMIT.edge): Float32Array<ArrayBuffer> {
  const curve = new Float32Array(n);
  for (let k = 0; k < n; k++) {
    const x = (2 * k) / (n - 1) - 1, a = Math.abs(x);
    curve[k] = Math.sign(x) * (a <= knee ? a : knee + (1 - knee) * Math.tanh((a - knee) / (1 - knee)));
  }
  return curve;
}

export const overallVolume = (): number => overallLevel;
export function setOverallVolume(v: number) {
  overallLevel = Math.max(0, Math.min(1, v));
  try { localStorage.setItem(OVERALL_KEY, String(overallLevel)); } catch { /* private mode */ }
  const g = shared ? overallNodes.get(shared) : undefined;
  if (g && shared) g.gain.setTargetAtTime(overallLevel, shared.currentTime, 0.02);
}
