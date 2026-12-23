// Score playback of many parts at once, rendered in Edge into an
// OfflineAudioContext (`mix-check.ts`) as the piece screen plays it, written
// as 32-bit float WAV files to be measured by `tools/sound_check.py against`:
// `<piece>.wav` through the way out as it is, `<piece>-plain.wav` with every
// compressor and waveshaper a plain gain, to see what they do.  The sounds
// come from `SHEEETS_SOUND_FILES` (`sound-files.mjs`).
// node tools/mix-check.mjs <out-dir> [rate=48000] [pieces: tutti,quartet,solo,drums]
import { chromium } from "playwright-core";
import { createServer } from "vite";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { serveSounds } from "./sound-files.mjs";

const [out, rateArg, only] = process.argv.slice(2);
const rate = Number(rateArg ?? 48000);
mkdirSync(out, { recursive: true });

const bars = (n, beat = 0.5) => Array.from({ length: n }, (_, k) => [k + 1, k * 4 * beat, (k + 1) * 4 * beat, 4]);
const piece = (seconds, parts, notes = [], strokes = [], rolls = []) => ({ seconds, tempos: [[0, 120, "quarter"]], bars: bars(Math.ceil(seconds / 2)),
  parts: parts.map((p) => ({ name: p, sound: p })), notes: notes.sort((a, b) => a[0] - b[0]), strokes: strokes.sort((a, b) => a[0] - b[0]), rolls: rolls.sort((a, b) => a[0] - b[0]) });

// C major, then eight loud chords a beat apart, every part at once
const TUTTI = ["piano", "violins", "violas", "cellos", "contrabass", "flute", "oboe", "clarinet", "bassoon", "horn", "trumpet", "trombone", "tuba", "marimba", "timpani", "crash", "bigdrum", "snare"];
const VOICING = { piano: [36, 48, 55, 60, 64, 67, 72, 76], violins: [72, 76, 79], violas: [60, 64, 67], cellos: [48, 55], contrabass: [36], flute: [84, 88], oboe: [76, 79],
  clarinet: [67, 72], bassoon: [43, 48], horn: [60, 64, 67, 72], trumpet: [72, 76], trombone: [48, 55, 60], tuba: [36], marimba: [60, 64, 67, 72] };
function tutti(level) {
  const notes = [], strokes = [], rolls = [];
  TUTTI.forEach((what, part) => {
    for (const p of VOICING[what] ?? []) {
      notes.push([0, 3.5, p, level, part, what]);
      for (let k = 0; k < 8; k++) notes.push([4 + k * 0.5, 0.4, p, Math.min(127, level + 5), part, what]);
    }
  });
  const at = (w) => TUTTI.indexOf(w);
  rolls.push([0, 3.5, "timpani", 36, [[0, level - 40], [3.5, 127]], at("timpani"), 0, 0], [0, 3.5, "snare", null, [[0, level - 50], [3.5, 127]], at("snare"), 0, 0]);
  for (let k = 0; k < 8; k++) strokes.push([4 + k * 0.5, "bigdrum", 127, at("bigdrum"), 0], [4 + k * 0.5, "crash", 120, at("crash"), 0], [4 + k * 0.5, "timpani", 120, at("timpani"), 0]);
  return piece(8.5, TUTTI, notes, strokes, rolls);
}
// four parts at mf, moving: what playback mostly is
function quartet() {
  const parts = ["piano", "violins", "cellos", "flute"], notes = [];
  const line = [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60, 59];
  line.forEach((p, k) => {
    notes.push([k * 0.5, 0.45, p + 12, 72, 3, "flute"], [k * 0.5, 0.5, p + 7, 70, 1, "violins"]);
    if (k % 2 === 0) notes.push([k * 0.5, 1, p - 24, 70, 2, "cellos"], [k * 0.5, 0.9, p - 12, 66, 0, "piano"], [k * 0.5, 0.9, p - 8, 66, 0, "piano"], [k * 0.5, 0.9, p - 5, 66, 0, "piano"]);
  });
  return piece(8.5, parts, notes);
}
// one piano at mf, a tune over chords
function solo() {
  const notes = [];
  [72, 74, 76, 77, 79, 77, 76, 74, 72, 71, 72, 74, 76, 74, 72, 72].forEach((p, k) => notes.push([k * 0.5, 0.45, p, 72, 0, "piano"]));
  for (let k = 0; k < 4; k++) for (const p of [48, 55, 60, 64]) notes.push([k * 2, 1.9, p + (k % 2 ? 5 : 0), 60, 0, "piano"]);
  return piece(8.5, ["piano"], notes);
}
// a drum kit and mallets at f
function drums() {
  const parts = ["kick", "snare", "hat", "tomhigh", "crash", "timpani", "marimba", "glockenspiel"], notes = [], strokes = [];
  for (let k = 0; k < 32; k++) {
    const t = k * 0.25;
    strokes.push([t, "hat", 95, 2, 0]);
    if (k % 4 === 0) strokes.push([t, "kick", 115, 0, 0]);
    if (k % 4 === 2) strokes.push([t, "snare", 115, 1, 0]);
    if (k % 8 === 7) strokes.push([t, "tomhigh", 110, 3, 0]);
    if (k % 16 === 0) strokes.push([t, "crash", 120, 4, 0], [t, "timpani", 115, 5, 0]);
    notes.push([t, 0.24, [72, 76, 79, 84][k % 4], 105, 6, "marimba"], [t, 0.24, [84, 88, 91, 96][k % 4], 100, 7, "glockenspiel"]);
  }
  return piece(8.5, parts, notes, strokes);
}
// the owner playing along: the tutti, and a ten-note piano chord on the keys at once
const CHORD10 = [36, 43, 48, 52, 55, 60, 64, 67, 72, 76];
const ALONG = { what: "piano", events: [...CHORD10.map((p, k) => [0.1, "down", k, p, 127]), ...CHORD10.map((p, k) => [2.6, "up", k, p, 0]),
  ...CHORD10.map((p, k) => [4.0, "down", k, p, 127]), ...CHORD10.map((p, k) => [6.0, "up", k, p, 0])] };
const pieces = { tutti: () => tutti(118), quartet, solo, drums, along: () => tutti(118) };

const server = await createServer({ root: process.cwd(), logLevel: "error", server: { port: 5198, strictPort: true } });
await server.listen();
const base = "http://localhost:5198";
const browser = await chromium.launch({ channel: "msedge" });
const page = await (await browser.newContext()).newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
page.on("console", (m) => { if (m.type() === "error") console.log("console", m.text()); });
const sums = await serveSounds(page);
await page.route(`${base}/mix-check.html`, (r) => r.fulfill({ contentType: "text/html", body: '<!doctype html><script type="module" src="/tools/mix-check.ts"></script>' }));
await page.goto(`${base}/mix-check.html`);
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

for (const name of (only ?? "tutti,quartet,solo,drums").split(",")) {
  for (const plain of [false, true]) {
    const got = await page.evaluate((asked) => window.render(asked), { sound: pieces[name](), keys: name === "along" ? ALONG : undefined, rate, plain, sums, limit: process.env.LIMIT ? JSON.parse(process.env.LIMIT) : undefined });
    writeFileSync(join(out, `${name}${plain ? "-plain" : ""}.wav`), wav(floats(got.left), floats(got.right), got.rate));
    console.log(name, plain ? "plain" : "as it is", `made in ${(got.took / 1000).toFixed(2)} s`);
  }
}
await browser.close();
await server.close();
