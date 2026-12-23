// The page half of `sound-check.mjs`: an instrument played as the
// Instruments screen plays it (`Live`, the same voices, the same way out),
// into an OfflineAudioContext instead of the device, so that what comes out
// can be measured sample by sample.  Keys go down and up at the times asked,
// with the clock held still at each (`suspend`), and the looped sounds are
// carried on every 20 ms as the screen's timer does.
import { Live, wheelOf, type Wheel } from "../src/lib/instrument";
import { listed } from "../src/lib/samples";
import { setWays } from "../src/lib/soundfiles";
import { LIMIT } from "../src/lib/audio";

type Event = [at: number, kind: "down" | "up" | "pedal" | "mod", id: number, pitch: number, level: number];
type Asked = { what: string; events: Event[]; seconds: number; rate: number; plain?: boolean; wheel?: Wheel; room?: number; sums?: Record<string, string>; limit?: Partial<typeof LIMIT> };

async function play(asked: Asked): Promise<{ left: string; right: string; rate: number; took: number }> {
  const { what, events, seconds, rate } = asked;
  // the same room and the same small differences between strokes every time
  let seed = 12345;
  Math.random = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
  // `limit`: the way out's limiter set otherwise, to compare (`LIMIT` in env as JSON)
  if (asked.limit) Object.assign(LIMIT, asked.limit);
  // the files served under the sums the index names (`sound-files.mjs`): an older index's sums are a sha256's first letters
  if (asked.sums) {
    const sums = asked.sums;
    setWays({ digest: async (b) => { const d = [...new Uint8Array(await crypto.subtle.digest("SHA-256", b))].map((x) => x.toString(16).padStart(2, "0")).join(""); return sums[d] ?? d; } });
  }
  const c = new OfflineAudioContext(2, Math.round(seconds * rate), rate), live = new Live();
  // `plain`: every compressor left out, to see what it does
  if (asked.plain) {
    const o = c as unknown as Record<string, () => AudioNode>;
    o.createDynamicsCompressor = () => Object.assign(c.createGain(), { threshold: { value: 0 }, knee: { value: 0 }, ratio: { value: 1 }, attack: { value: 0 }, release: { value: 0 } });
    o.createWaveShaper = () => Object.assign(c.createGain(), { curve: null, oversample: "none" });
  }
  live.wake(c);
  // `room`: the room turned to this (0: none), to hear what it adds
  if (asked.room !== undefined && asked.room !== null) live.setReverb(asked.room);
  await live.load([what]);
  const real = window.setInterval;
  // the screen's timer, run on the context's clock below instead
  (window as unknown as { setInterval: () => number }).setInterval = () => 0;
  const at = new Map<number, (() => void)[]>();
  const put = (t: number, f: () => void) => { const k = Math.round(t * rate / 128) * 128 / rate; at.set(k, [...(at.get(k) ?? []), f]); };
  for (const [t, kind, id, pitch, level] of events)
    put(t, () => kind === "down" ? live.press(id, what, pitch, level) : kind === "up" ? live.release(id) : kind === "mod" ? (live.setWheel(asked.wheel ?? wheelOf(what, true)), live.modulate(level / 127))
      : live.sustain(!!level));
  for (let t = 0.02; t < seconds - 0.05; t += 0.02) put(t, () => (live as unknown as { extend: () => void }).extend());
  for (const [t, fs] of [...at].sort((a, b) => a[0] - b[0])) {
    c.suspend(t).then(() => { for (const f of fs) f(); c.resume(); });
  }
  const began = performance.now(), out = await c.startRendering(), took = performance.now() - began;
  window.setInterval = real;
  const b64 = (a: Float32Array) => { const u = new Uint8Array(a.buffer, a.byteOffset, a.byteLength); let s = ""; for (let k = 0; k < u.length; k += 0x8000) s += String.fromCharCode(...u.subarray(k, k + 0x8000)); return btoa(s); };
  return { left: b64(out.getChannelData(0)), right: b64(out.getChannelData(1)), rate, took };
}

(window as unknown as { play: typeof play }).play = play;
document.title = "ready";
