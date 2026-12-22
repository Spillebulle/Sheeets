// Plays the live instruments into an OfflineAudioContext in Edge, as the
// Instruments screen plays them, and writes what comes out as 32-bit float
// WAV files, one per instrument and way of playing, to be measured
// (`tools/sound_check.py` beside the checkout's `tools/`).  No server, no
// device: Vite serves the code, the recordings come from the folder
// `tools/make_sounds.py` made them in (`SHEEETS_SOUND_FILES`; `sound-files.mjs`).
// node tools/sound-check.mjs <out-dir> [rate=96000] [instruments,comma,separated] [ways: chord8,chord10,pedal,single,touch,ring,scale]
import { chromium } from "playwright-core";
import { createServer } from "vite";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { serveSounds } from "./sound-files.mjs";

const [out, rateArg, only, waysArg] = process.argv.slice(2);
const rate = Number(rateArg ?? 96000), plain = process.env.PLAIN === "1", wheel = process.env.WHEEL, room = process.env.ROOM === undefined ? undefined : Number(process.env.ROOM);
mkdirSync(out, { recursive: true });

// C major spread over three octaves and more, as two hands and the pedal would hold it
const CHORD8 = [48, 52, 55, 60, 64, 67, 72, 76], CHORD10 = [36, 43, 48, 52, 55, 60, 64, 67, 72, 76];
const ways = {
  chord8: { seconds: 4, events: [...CHORD8.map((p, k) => [0.1, "down", k, p, 110]), ...CHORD8.map((p, k) => [2.6, "up", k, p, 0])] },
  chord10: { seconds: 4, events: [...CHORD10.map((p, k) => [0.1, "down", k, p, 127]), ...CHORD10.map((p, k) => [2.6, "up", k, p, 0])] },
  // ten-note chords again and again under the pedal: past the most voices there may be
  pedal: { seconds: 5, events: [[0.05, "pedal", 0, 0, 1], ...Array.from({ length: 24 }, (_, n) => CHORD10.flatMap((p, k) => [[0.1 + n * 0.12, "down", k, p + (n % 3) * 2, 115], [0.15 + n * 0.12, "up", k, p + (n % 3) * 2, 0]])).flat(),
    [3.2, "pedal", 0, 0, 0]] },
  // one key at a time, soft, middling and loud, low, middle and high: how loud a single note comes out
  single: { seconds: 14, events: [33, 60, 84].flatMap((p, j) => [40, 80, 115].flatMap((l, k) => { const t = 0.1 + (j * 3 + k) * 1.5; return [[t, "down", 1, p, l], [t + 1, "up", 1, p, 0]]; })) },
  // the key's touch: velocities 30, 64, 100 and 127 under the soft, normal and hard curves (`instrument.curved`),
  // a single C4 and then a six-note chord, 1.5 s apart
  touch: { seconds: 36.2, events: ["soft", "normal", "hard"].flatMap((curve, i) => [30, 64, 100, 127].flatMap((v, j) => {
    const power = curve === "soft" ? 0.6 : curve === "hard" ? 1.6 : 1, l = Math.max(1, Math.round(127 * (v / 127) ** power)), t = 0.1 + (i * 4 + j) * 3;
    return [[t, "down", 1, 60, l], [t + 1, "up", 1, 60, 0], ...[48, 55, 60, 64, 67, 72].flatMap((p, k) => [[t + 1.5, "down", 10 + k, p, l], [t + 2.5, "up", 10 + k, p, 0]])];
  })) },
  // three keys struck together again and again, five a second, each let go 0.1 s after (the owner's "123, 123, 123"):
  // whether its hiss piles up. `BASE` (sounding pitch of the lowest of the three, default 84)
  repeat: { seconds: 5, events: Array.from({ length: Number(process.env.TIMES ?? 8) }, (_, n) => [0, 2, 4].flatMap((d, k) => [[0.1 + n * 0.2, "down", k, Number(process.env.BASE ?? 84) + d, 100], [0.2 + n * 0.2, "up", k, Number(process.env.BASE ?? 84) + d, 0]])).flat() },
  // one key (`BASE`) at levels 20, 40, 64, 90, 110, 127, 1.5 s apart: does touch change only how loud
  levels: { seconds: 9.5, events: [20, 40, 64, 90, 110, 127].flatMap((l, k) => [[0.1 + 1.5 * k, "down", 1, Number(process.env.BASE ?? 84), l], [0.6 + 1.5 * k, "up", 1, Number(process.env.BASE ?? 84), 0]]) },
  // up the keyboard a key at a time, loud, each held 0.8 s
  run: { seconds: 0, events: [] },
  // a struck bar held, let go and left to ring, the modulation wheel a third of the way up
  ring: { seconds: 4, events: [[0.05, "mod", 0, 0, 40], [0.1, "down", 1, 84, 100], [1.0, "up", 1, 84, 0]] },
  // the keyboard from bottom to top, one key at a time, as loud: the jumps in loudness from one to the next
  scale: { seconds: 0, events: [] },
  audit: { seconds: 0, events: [] },
};

const instruments = (only ?? "piano,organ,violins,marimba").split(",");
const server = await createServer({ root: process.cwd(), logLevel: "error", server: { port: 5199, strictPort: true } });
await server.listen();
const base = "http://localhost:5199";
const browser = await chromium.launch({ channel: "msedge" });
const page = await (await browser.newContext()).newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
const sums = await serveSounds(page);
page.on("console", (m) => { if (m.type() === "error") console.log("console", m.text()); });
await page.route(`${base}/sound-check.html`, (r) => r.fulfill({ contentType: "text/html", body: '<!doctype html><script type="module" src="/tools/sound-check.ts"></script>' }));
await page.goto(`${base}/sound-check.html`);
await page.waitForFunction(() => document.title === "ready", null, { timeout: 60000 });

const wav = (left, right, rate) => {
  const n = left.length, data = Buffer.alloc(n * 8);
  for (let k = 0; k < n; k++) { data.writeFloatLE(left[k], 8 * k); data.writeFloatLE(right[k], 8 * k + 4); }
  const head = Buffer.alloc(44);
  head.write("RIFF", 0); head.writeUInt32LE(36 + data.length, 4); head.write("WAVE", 8); head.write("fmt ", 12);
  head.writeUInt32LE(16, 16); head.writeUInt16LE(3, 20); head.writeUInt16LE(2, 22); head.writeUInt32LE(rate, 24);
  head.writeUInt32LE(rate * 8, 28); head.writeUInt16LE(8, 32); head.writeUInt16LE(32, 34); head.write("data", 36); head.writeUInt32LE(data.length, 40);
  return Buffer.concat([head, data]);
};
const floats = (b64) => { const b = Buffer.from(b64, "base64"); return new Float32Array(b.buffer, b.byteOffset, b.length / 4); };

const chosen = (waysArg ?? "chord8,chord10,pedal").split(",");
for (const what of instruments) for (const [name, way] of Object.entries(ways).filter(([n]) => chosen.includes(n))) {
  let { seconds, events } = way;
  if (name === "run") {
    events = []; let t = 0.1;
    for (let p = 36; p <= 96; p += 1) { events.push([t, "down", p, p, 110], [t + 0.8, "up", p, p, 0]); t += 1; }
    seconds = t + 0.5;
  }
  if (name === "scale") {
    // every key from 21 to 108 at levels 40, 80 and 115, 0.4 s apart, each let go 0.3 s after
    events = [];
    let t = 0.1;
    for (const level of [40, 80, 115]) for (let p = 21; p <= 108; p++) { events.push([t, "down", p, p, level], [t + 0.3, "up", p, p, 0]); t += 0.4; }
    seconds = t + 1;
  }
  if (name === "audit") {
    // every key from a semitone under the lowest recording to one over the highest, struck at 90 and again 0.6 s
    // later, and each recording's own key at 30, 70 and 120: what `tools/sound_audit.py` compares, key to key
    // and hit to hit.  The plan goes beside the sound as JSON.
    const is = JSON.parse(readFileSync(join(process.cwd(), "src/lib/sounds.json"), "utf8")).sounds[what];
    const pitches = (is?.clips ?? []).filter((c) => !c[3] && c[4] !== null).map((c) => Math.round(c[4]));
    if (!pitches.length) { console.log(what, "audit: no struck pitched recordings, left out"); continue; }
    events = []; const hits = []; let t = 0.1;
    // each key alone (4 s after anything before: a marimba rings on 9 s after its key is let go), then again 0.6 s later
    const strike = (p, level, kind, next) => { events.push([t, "down", 1, p, level], [t + 0.3, "up", 1, p, 0]); hits.push({ at: t, pitch: p, level, kind }); t += next; };
    for (let p = Math.min(...pitches) - 1; p <= Math.max(...pitches) + 1; p++) { strike(p, 90, "key", 0.6); strike(p, 90, "again", 4); }
    for (const p of [...new Set(pitches)]) for (const level of [30, 70, 120]) strike(p, level, "touch", 4);
    seconds = t + 0.5;
    writeFileSync(join(out, `${what}-audit.json`), JSON.stringify({ what, clips: pitches, hits }));
  }
  const got = await page.evaluate((asked) => window.play(asked), { what, events, seconds, rate, plain, wheel, room, sums, limit: process.env.LIMIT ? JSON.parse(process.env.LIMIT) : undefined });
  writeFileSync(join(out, `${what}-${name}${plain ? "-plain" : ""}.wav`), wav(floats(got.left), floats(got.right), got.rate));
  console.log(what, name, `${seconds.toFixed(1)} s of sound made in ${(got.took / 1000).toFixed(2)} s`);
}
await browser.close();
await server.close();
