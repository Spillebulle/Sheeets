// How long from a key to its sound, in a real browser with the real sound
// device: a key on the screen pressed with the mouse, and a MIDI key (a fake
// port, so no real one is opened), each timed from the event's own stamp to
// the source being set going, plus what the sound itself adds (the context's
// buffer and the device, as the browser says). Beside it, a plain Web Audio
// page in the same browser, as the floor. The app is served from a built web
// folder with the API answered from memory (as instruments-shots.mjs).
// node tools/key-latency.mjs <web-dir> [presses] [--headless]
import { chromium } from "playwright-core";
import { serveSounds } from "./sound-files.mjs";
import { readFileSync, existsSync } from "node:fs";
import { extname, join } from "node:path";

const [web, n = "12", ...flags] = process.argv.slice(2);
const presses = Number(n);
// BROWSER_CDP=http://127.0.0.1:<port>: a browser started by hand (Vivaldi will not start under Playwright)
const browser = process.env.BROWSER_CDP ? await chromium.connectOverCDP(process.env.BROWSER_CDP)
  : await chromium.launch({ channel: "msedge", headless: flags.includes("--headless"), args: ["--autoplay-policy=no-user-gesture-required", "--use-fake-ui-for-media-stream"] });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json", ".ttf": "font/ttf", ".svg": "image/svg+xml",
  ".ogg": "audio/ogg", ".wasm": "application/wasm", ".png": "image/png", ".woff2": "font/woff2", ".webmanifest": "application/manifest+json" };

const median = (a) => { const s = [...a].sort((x, y) => x - y); return s.length ? (s.length % 2 ? s[s.length >> 1] : (s[s.length / 2 - 1] + s[s.length / 2]) / 2) : NaN; };
const round = (v) => Math.round(v * 10) / 10;

// Every source set going: when (performance.now), for when (context time), the context's time then.
const spy = () => {
  window.__starts = [];
  for (const C of [AudioBufferSourceNode, OscillatorNode]) {
    const start = C.prototype.start;
    C.prototype.start = function (when = 0, ...rest) {
      const c = this.context, ts = c.getOutputTimestamp?.() ?? {};
      window.__ctx = c;
      window.__starts.push({ now: performance.now(), when, current: c.currentTime, base: c.baseLatency, output: c.outputLatency, ts: { ctx: ts.contextTime, perf: ts.performanceTime } });
      return start.call(this, when, ...rest);
    };
  }
  window.__events = [];
  addEventListener("pointerdown", (e) => window.__events.push(e.timeStamp), true);
};

async function floor() {
  console.error("plain page");
  const page = await (process.env.BROWSER_CDP ? (await browser.newContext()).newPage() : browser.newPage());
  await page.route("http://localhost:59997/**", (r) => r.fulfill({ contentType: "text/html", body: "<!doctype html><title>plain</title><div id=k style='width:300px;height:200px;background:#ccc'></div>" }));
  await page.addInitScript(spy);
  await page.goto("http://localhost:59997/");
  const devices = await page.evaluate(async () => {
    try { await Promise.race([navigator.mediaDevices.getUserMedia({ audio: true }).then((s) => s.getTracks().forEach((t) => t.stop())), new Promise((r) => setTimeout(r, 2000))]); } catch { /* labels may stay empty */ }
    return (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "audiooutput").map((d) => `${d.deviceId === "default" ? "* " : ""}${d.label}`);
  });
  await page.evaluate(() => {
    const c = new AudioContext({ latencyHint: "interactive" });
    window.__c = c;
    document.getElementById("k").addEventListener("pointerdown", () => { const o = c.createOscillator(), g = c.createGain(); g.gain.value = 0.05; o.connect(g).connect(c.destination); o.start(); o.stop(c.currentTime + 0.08); });
  });
  await page.waitForTimeout(800);
  for (let k = 0; k < presses; k++) { await page.mouse.move(100, 100); await page.mouse.down(); await page.mouse.up(); await page.waitForTimeout(250); }
  const r = await page.evaluate(() => ({ starts: window.__starts, events: window.__events, rate: window.__c.sampleRate }));
  await page.close();
  return { devices, ...summary(r) };
}

function summary({ starts, events, rate }) {
  const handled = [], ahead = [], out = [];
  for (let k = 0; k < Math.min(starts.length, events.length); k++) {
    const s = starts[k];
    handled.push(s.now - events[k]);
    ahead.push(((s.when || s.current) - s.current) * 1000);
    out.push(((s.base ?? 0) + (s.output ?? 0)) * 1000);
  }
  return { presses: handled.length, rate, eventToStart: round(median(handled)), scheduledAhead: round(median(ahead)), baseAndOutput: round(median(out)),
    base: round((starts.at(-1)?.base ?? 0) * 1000), output: round((starts.at(-1)?.output ?? 0) * 1000) };
}

async function app() {
  console.error("app");
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await serveSounds(context);         // run from app/: its src/lib/sounds.json
  await context.route("http://sheeets.test/**", async (r) => {
    if (r.request().url().includes("/api/sounds/builtin/")) return r.fallback();
    const url = new URL(r.request().url());
    if (url.pathname.startsWith("/api/")) {
      const sounds = { "/api/sounds": { sets: [], bytes: 0, limit: 20e9, chunk: 8 * 2 ** 20, max_file: 2 ** 31 }, "/api/sounds/variants": { kept: null, revision: 0 } };
      const body = url.pathname === "/api/setup" ? { needed: false } : url.pathname.startsWith("/api/pieces") || url.pathname.startsWith("/api/setlists") ? []
        : r.request().method() === "GET" && sounds[url.pathname] ? sounds[url.pathname] : {};
      return r.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
    }
    let file = join(web, decodeURIComponent(url.pathname));
    if (url.pathname === "/" || !existsSync(file)) file = join(web, "index.html");
    return r.fulfill({ contentType: TYPES[extname(file)] ?? "application/octet-stream", body: readFileSync(file) });
  });
  await context.addInitScript(() => localStorage.setItem("sheeets.token", "seeded"));
  await context.addInitScript(() => {
    const input = { id: "in-0", name: "KOMPLETE KONTROL M32 MIDI", manufacturer: "Native Instruments", state: "connected", connection: "open", type: "input", onmidimessage: null, open: async () => {} };
    window.__midiIn = input;
    navigator.requestMIDIAccess = async () => ({ inputs: new Map([["in-0", input]]), outputs: new Map(), onstatechange: null, sysexEnabled: true });
    localStorage.setItem("sheeets.instruments", JSON.stringify({ midi: true, instrument: "piano" }));
  });
  await context.addInitScript(spy);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.goto("http://sheeets.test/#/instruments");
  await page.locator("[data-keys] [data-note]").first().waitFor({ timeout: 30000 });
  await page.mouse.click(700, 120);
  await page.waitForTimeout(4000);   // the recordings fetched
  await page.evaluate(() => { window.__starts = []; window.__events = []; });
  const key = page.locator('[data-keys] [data-note="60"]');
  await key.scrollIntoViewIfNeeded();
  const box = await key.boundingBox();
  for (let k = 0; k < presses; k++) { await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.8); await page.mouse.down(); await page.waitForTimeout(120); await page.mouse.up(); await page.waitForTimeout(300); }
  const screen = await page.evaluate(() => ({ starts: window.__starts, events: window.__events, rate: 0 }));
  // MIDI keys: the stamp is when the message "came in"
  await page.evaluate(() => { window.__starts = []; window.__events = []; });
  for (let k = 0; k < presses; k++) {
    await page.evaluate((note) => { const t = performance.now(); window.__events.push(t); window.__midiIn.onmidimessage({ data: new Uint8Array([0x90, note, 90]), timeStamp: t }); }, 60 + (k % 5));
    await page.waitForTimeout(120);
    await page.evaluate((note) => window.__midiIn.onmidimessage({ data: new Uint8Array([0x80, note, 0]), timeStamp: performance.now() }), 60 + (k % 5));
    await page.waitForTimeout(300);
  }
  const keys = await page.evaluate(() => ({ starts: window.__starts, events: window.__events, rate: 0 }));
  // chords of eight, ten times, then what the browser says of the sound's own playing (dropouts)
  const stats = () => page.evaluate(() => { const p = window.__ctx?.playoutStats; return p ? { fallbackMs: p.fallbackDuration, fallbackEvents: p.fallbackFramesEvents, totalMs: p.totalDuration, avgLatencyMs: p.averageLatency, maxLatencyMs: p.maximumLatency } : null; });
  const before = await stats();
  for (let k = 0; k < 10; k++) {
    await page.evaluate(() => { for (const n of [48, 52, 55, 60, 64, 67, 72, 76]) window.__midiIn.onmidimessage({ data: new Uint8Array([0x90, n, 110]), timeStamp: performance.now() }); });
    await page.waitForTimeout(400);
    await page.evaluate(() => { for (const n of [48, 52, 55, 60, 64, 67, 72, 76]) window.__midiIn.onmidimessage({ data: new Uint8Array([0x80, n, 0]), timeStamp: performance.now() }); });
    await page.waitForTimeout(200);
  }
  console.log("playout before chords", JSON.stringify(before), "after", JSON.stringify(await stats()));
  const shown = await page.locator("[data-latency]").textContent();
  await context.close();
  return { screen: summary(screen), midi: summary(keys), shown };
}

console.log("plain page", JSON.stringify(await floor()));
console.log("app", JSON.stringify(await app()));
await browser.close();
