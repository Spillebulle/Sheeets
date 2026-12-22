// The page half of `mix-check.mjs`: score playback (`Player`, the same voices,
// rows and way out as the piece screen) played into an OfflineAudioContext,
// so that what many parts at once put out can be measured sample by sample:
// its peak, what the limiter does to it, what it adds.  The player's own
// timer is replaced by the context's clock: every 40 ms it fills on, as the
// timer would.
import { Player, type Sound } from "../src/lib/player";
import { Live } from "../src/lib/instrument";
import { setWays } from "../src/lib/soundfiles";
import { LIMIT } from "../src/lib/audio";

type Asked = { sound: Sound; rate: number; plain?: boolean; sums?: Record<string, string>; limit?: Partial<typeof LIMIT>;
  /** Keys played live at once, as the owner plays along: [when, down/up, key id, pitch, level]. */
  keys?: { what: string; events: [number, "down" | "up", number, number, number][] } };

async function render(asked: Asked): Promise<{ left: string; right: string; rate: number; took: number }> {
  const { sound, rate } = asked;
  let seed = 12345;
  Math.random = () => ((seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648);
  // `limit`: the way out's limiter set otherwise, to compare (`LIMIT` in env as JSON)
  if (asked.limit) Object.assign(LIMIT, asked.limit);
  // the files served under the sums the index names (`sound-files.mjs`): an older index's sums are a sha256's first letters
  if (asked.sums) {
    const sums = asked.sums;
    setWays({ digest: async (b) => { const d = [...new Uint8Array(await crypto.subtle.digest("SHA-256", b))].map((x) => x.toString(16).padStart(2, "0")).join(""); return sums[d] ?? d; } });
  }
  const seconds = sound.seconds + 3, c = new OfflineAudioContext(2, Math.round(seconds * rate), rate);
  // `plain`: every compressor and waveshaper a plain gain of 1, to see what they do
  if (asked.plain) {
    const o = c as unknown as Record<string, () => AudioNode>;
    o.createDynamicsCompressor = () => Object.assign(c.createGain(), { threshold: { value: 0 }, knee: { value: 0 }, ratio: { value: 1 }, attack: { value: 0 }, release: { value: 0 } });
    o.createWaveShaper = () => Object.assign(c.createGain(), { curve: null, oversample: "none" });
  }
  const real = window.setInterval;
  (window as unknown as { setInterval: () => number }).setInterval = () => 0;
  const player = new Player({ bar: () => {} });
  player.wake(c);
  await player.prepare(sound);
  player.play(sound, 0);
  window.setInterval = real;
  const fill = () => (player as unknown as { fill: () => void }).fill();
  // one suspend a moment (a context takes no two at one frame): what is done then, in order
  const at = new Map<number, (() => void)[]>();
  const put = (t: number, f: () => void) => { const k = Math.round(t * rate / 128) * 128 / rate; at.set(k, [...(at.get(k) ?? []), f]); };
  if (asked.keys) {
    const live = new Live(), keys = asked.keys;
    live.wake(c);
    await live.load([keys.what]);
    for (const [t, kind, id, pitch, level] of keys.events) put(t, () => (kind === "down" ? live.press(id, keys.what, pitch, level) : live.release(id)));
  }
  for (let t = 0.04; t < seconds - 0.3; t += 0.04) put(t, fill);
  for (const [t, fs] of at) c.suspend(t).then(() => { for (const f of fs) f(); c.resume(); });
  const began = performance.now(), out = await c.startRendering(), took = performance.now() - began;
  const b64 = (a: Float32Array) => { const u = new Uint8Array(a.buffer, a.byteOffset, a.byteLength); let s = ""; for (let k = 0; k < u.length; k += 0x8000) s += String.fromCharCode(...u.subarray(k, k + 0x8000)); return btoa(s); };
  return { left: b64(out.getChannelData(0)), right: b64(out.getChannelData(1)), rate, took };
}

(window as unknown as { render: typeof render }).render = render;
document.title = "ready";
