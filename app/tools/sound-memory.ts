// The page half of `sound-memory.mjs`: how much decoded sound a piece or a
// live instrument holds, and how long before it can sound, measured in the
// browser with the app's own `samples.ts` (the parts a piece's notes choose,
// each clip as long as it is played) against the way before 2026-12-23 (every
// sound the piece names decoded whole, from its one file).
import { listed, prepare, prepareNames, holding, settled, forgetHeld, whenPlaced, placeOf, partsOf, type Recordings } from "../src/lib/samples";
import { forgetOpened } from "../src/lib/soundfiles";
import type { Sound } from "../src/lib/player";

const RATE = 48000;
const ms = (t: number) => Math.round(performance.now() - t);

/** A piece the way it is now: the parts its first seconds need, then the rest. */
async function piece(sound: Sound, from = 0) {
  forgetHeld();
  const t = performance.now();
  await prepare(sound, RATE, { from });
  const first = ms(t), atFirst = holding();
  await settled();
  return { first, atFirst, all: ms(t), held: holding() };
}

/** The way before: every sound the piece names, its whole file decoded. */
async function whole(sound: Sound) {
  forgetHeld();
  const all = await listed(), names = new Set([...sound.notes.map((n) => n[5]), ...sound.strokes.map((s) => s[1]), ...sound.rolls.map((r) => r[2])]);
  const keys = [...new Set([...names].map((n) => (all.sounds[n] ? n : all.like[n]?.[0])).filter((k): k is string => !!k))];
  const t = performance.now(), c = new OfflineAudioContext(1, 1, RATE);
  let bytes = 0;
  const kept: AudioBuffer[] = [];
  await Promise.all(keys.map(async (k) => {
    const got = await fetch(`/api/sounds/builtin/${all.sounds[k].sum}`), b = await c.decodeAudioData(await got.arrayBuffer());
    kept.push(b);
    bytes += b.length * b.numberOfChannels * 4;
  }));
  (window as unknown as { kept: AudioBuffer[] }).kept = kept;
  return { all: ms(t), bytes, sounds: keys.length };
}

/** An instrument chosen to play live: until it may be played (all its parts
 *  downloaded, the nearest decoded), what is decoded then and once what is
 *  read ahead is, how long a key whose part is not decoded waits for it (each
 *  such key in turn, median and worst), and after every key at every touch. */
async function live(name: string) {
  forgetHeld();
  const t = performance.now();
  const all: Recordings = await prepareNames([name], RATE);
  const ready = ms(t), atReady = holding();
  await settled();
  const ahead = holding(), aheadMs = ms(t), is = all.sounds[name], waits: number[] = [];
  for (const c of is.clips) {
    if (placeOf(all, name, c)) continue;
    const s = performance.now();
    await whenPlaced(all, name, c, RATE);
    waits.push(performance.now() - s);
  }
  waits.sort((a, b) => a - b);
  return { ready, atReady, aheadMs, ahead, played: holding(), whole: is.clips.reduce((a, c) => a + c[1], 0) * RATE * (is.channels ?? 1) * 4, parts: partsOf(is).length,
    wait: waits.length ? { n: waits.length, median: Math.round(waits[waits.length >> 1]), worst: Math.round(waits[waits.length - 1]) } : null };
}

const w = window as unknown as Record<string, unknown>;
w.piece = piece;
w.whole = whole;
w.live = live;
w.forget = () => { forgetHeld(); forgetOpened(); };
document.title = "ready";
