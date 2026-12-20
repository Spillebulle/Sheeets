// The Instruments tab looked at without a server: a built web folder served
// from memory, the API answered with an empty library, MIDI faked as one
// keyboard (a Komplete Kontrol M32) or none.  Both themes, five widths.
// Never opens a real MIDI port: navigator.requestMIDIAccess is replaced first.
// node tools/instruments-shots.mjs <web-dir> <out-dir>
// node tools/instruments-shots.mjs <web-dir> <out-dir> --open <web-dir-before> [rounds]
//   times the library's first paint after a fresh load at 6x CPU, before and after, interleaved.
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync, existsSync } from "node:fs";
import { extname, join } from "node:path";

const [web, out, ...rest] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json", ".ttf": "font/ttf", ".svg": "image/svg+xml",
  ".ogg": "audio/ogg", ".wasm": "application/wasm", ".png": "image/png", ".woff2": "font/woff2", ".webmanifest": "application/manifest+json" };

async function serve(context, dir) {
  await context.route("http://sheeets.test/**", async (r) => {
    const url = new URL(r.request().url());
    if (url.pathname.startsWith("/api/")) {
      // the account's libraries on the server (`sounds.py`): none at first, each sent taken
      const sounds = { "/api/sounds": { sets: [], bytes: 0, limit: 20e9, chunk: 8 * 2 ** 20, max_file: 2 ** 31 }, "/api/sounds/variants": { kept: null, revision: 0 } };
      const body = url.pathname === "/api/setup" ? { needed: false } : url.pathname.startsWith("/api/pieces") || url.pathname.startsWith("/api/setlists") ? []
        : r.request().method() === "GET" && sounds[url.pathname] ? sounds[url.pathname] : url.pathname.startsWith("/api/sounds/sets/") ? { updated: 1 }
        : url.pathname === "/api/sounds/variants" ? { revision: 1 } : {};
      return r.fulfill({ contentType: "application/json", body: JSON.stringify(body) });
    }
    let file = join(dir, decodeURIComponent(url.pathname));
    if (url.pathname === "/" || !existsSync(file)) file = join(dir, "index.html");
    return r.fulfill({ contentType: TYPES[extname(file)] ?? "application/octet-stream", body: readFileSync(file) });
  });
  await context.addInitScript(() => localStorage.setItem("sheeets.token", "seeded"));
  // no real MIDI port is ever opened by this tool
  await context.addInitScript(() => { navigator.requestMIDIAccess = async () => { throw Object.assign(new Error("off"), { name: "NotAllowedError" }); }; });
}

// One fake MIDI keyboard, as the owner's M32 shows itself on Windows.
const fakeMidi = () => {
  const input = { id: "in-0", name: "KOMPLETE KONTROL M32 MIDI", manufacturer: "Native Instruments", state: "connected", connection: "open", type: "input", onmidimessage: null, open: async () => {} };
  const output = { id: "out-0", name: "KOMPLETE KONTROL M32 MIDI", manufacturer: "Native Instruments", state: "connected", connection: "open", type: "output",
    send: (d) => { if (d[0] === 0xf0 && d[4] === 1) setTimeout(() => input.onmidimessage?.({ data: new Uint8Array([0xf0, 0x7e, 0x7f, 0x06, 0x02, 0x00, 0x21, 0x09, 0x60, 0x18, 0x20, 0x00, 5, 4, 0, 0, 0xf7]), timeStamp: performance.now() }), 20); } };
  window.__midiIn = input;
  navigator.requestMIDIAccess = async () => ({ inputs: new Map([["in-0", input]]), outputs: new Map([["out-0", output]]), onstatechange: null, sysexEnabled: true });
  localStorage.setItem("sheeets.instruments", JSON.stringify({ midi: true, instrument: "marimba" }));
};

// Phase I2: the Edit and MIDI out panes and bringing in a sample library.
// node tools/instruments-shots.mjs <web-dir> <out-dir> --i2 <folder of an SFZ set>
if (rest[0] === "--i2") {
  const set = rest[1];
  const seed = () => {
    const out = { id: "out-1", name: "loopMIDI Port", manufacturer: "Tobias Erichsen", state: "connected", connection: "open", type: "output", send: (d, at) => (window.__sent ??= []).push([d, at]) };
    const input = { id: "in-0", name: "KOMPLETE KONTROL M32 MIDI", manufacturer: "Native Instruments", state: "connected", connection: "open", type: "input", onmidimessage: null, open: async () => {} };
    window.__midiIn = input;
    navigator.requestMIDIAccess = async () => ({ inputs: new Map([["in-0", input]]), outputs: new Map([["out-1", out]]), onstatechange: null, sysexEnabled: true });
    // which recordings are set going, to know a brought-in one sounds
    const start = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (...a) { (window.__started ??= []).push([this.buffer?.duration ?? 0, this.buffer?.sampleRate ?? 0, this.playbackRate.value]); return start.apply(this, a); };
    if (localStorage.getItem("seeded-i2")) return;
    localStorage.setItem("seeded-i2", "1");
    localStorage.setItem("sheeets.instruments", JSON.stringify({ midi: true, instrument: "marimba" }));
    localStorage.setItem("sheeets.variants", JSON.stringify({ list: [{ id: "v1", name: "Marimba, warm and far", base: "marimba", volume: -3, pan: -0.2, tune: 0, a4: 442, transpose: 0, curve: "soft", fixed: 100,
      attack: 0.04, decay: 0.3, sustain: 1, release: null, bright: 0.7, muted: [], room: 0.35 }], live: { marimba: "v1" }, score: { marimba: "v:v1" } }));
    localStorage.setItem("sheeets.midiout", JSON.stringify({ port: "loopMIDI Port", live: true, score: true, alsoHere: false, offset: 20, programs: true, channel: 1 }));
  };
  for (const scheme of ["dark", "light"]) for (const [name, width, height, touch] of [["wide", 1440, 900, false], ["upright", 800, 1280, true], ["phone", 390, 844, true]]) {
    const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, hasTouch: touch, isMobile: touch });
    await serve(context, web);
    await context.addInitScript(seed);
    const page = await context.newPage();
    page.on("pageerror", (e) => console.log("pageerror", name, e.message));
    page.on("console", (m) => { if (m.type() === "error") console.log("console", name, m.text()); });
    await page.goto("http://sheeets.test/#/instruments");
    await page.waitForTimeout(2500);
    const shot = async (what) => {
      if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) console.log(`SIDEWAYS ${what} ${name} ${scheme}`);
      await page.screenshot({ path: `${out}/${what}-${name}-${scheme}.png`, fullPage: false });
    };
    // a pane scrolled into sight, and on down
    const pane = async (tab, what) => {
      await page.click(`[role="tab"]:has-text("${tab}")`);
      await page.waitForTimeout(600);
      await page.evaluate(() => document.querySelector("#instrument-tabs")?.scrollIntoView({ block: "start" }));
      await page.waitForTimeout(200);
      await shot(what);
      for (let k = 2; k <= 3; k++) {
        const moved = await page.evaluate(() => { let el = document.querySelector("#instrument-tabs-panel"); while (el && el.scrollHeight <= el.clientHeight + 2) el = el.parentElement;
          if (!el) return false; const was = el.scrollTop; el.scrollTop += el.clientHeight * 0.8; return el.scrollTop > was; });
        if (!moved) break;
        await page.waitForTimeout(200);
        await shot(`${what}${k}`);
      }
    };
    await pane("Edit", "edit");
    await page.click('[role="tab"]:has-text("MIDI")');
    await page.waitForTimeout(800);
    await page.evaluate(() => document.querySelector("[data-midi-out]")?.scrollIntoView({ block: "center" }));
    await shot("out");
    if (name === "wide") {
      await page.click("[data-pad], .keys [data-note], .key >> nth=20").catch(() => {});
      await page.waitForTimeout(300);
      console.log("sent", JSON.stringify(await page.evaluate(() => (window.__sent ?? []).slice(0, 6))));
    }
    if (name !== "wide") { await page.click(".change"); await page.waitForTimeout(300); }
    await page.click("[data-bring]");
    await page.waitForTimeout(600);
    await shot("bring");
    await page.setInputFiles('[data-bring-in] input[webkitdirectory]', set);
    await page.waitForSelector("[data-bring-found]", { timeout: 15000 });
    await shot("bring-found");
    if (name === "wide") {
      await page.click('[data-bring-found] .btn.primary');
      await page.waitForSelector("[data-kept-set]", { timeout: 30000 });
      await page.waitForTimeout(300);
      await shot("bring-kept");
      if (rest[2]) {
        // plain recordings, no instrument file: laid out by their names
        await page.setInputFiles('[data-bring-in] input[webkitdirectory]', rest[2]);
        await page.waitForSelector("[data-raw-rows]", { timeout: 15000 });
        await shot("bring-raw");
        await page.click('[data-bring-found] .btn.primary');
        await page.waitForFunction(() => document.querySelectorAll("[data-kept-set]").length >= 2, null, { timeout: 30000 });
      }
      await page.click('[data-bring-in] .close');
      await page.waitForTimeout(500);
      const key = await page.evaluate(() => [...document.querySelectorAll("[data-instrument]")].map((b) => b.getAttribute("data-instrument")).find((k) => k.startsWith("imp:")));
      console.log("brought", key);
      await page.click(`[data-instrument="${key}"]`);
      await page.waitForTimeout(2000);
      await page.evaluate(() => (window.__started = []));
      const midiOff = await page.evaluate(() => { const o = JSON.parse(localStorage.getItem("sheeets.midiout")); o.alsoHere = true; localStorage.setItem("sheeets.midiout", JSON.stringify(o)); });
      await page.reload(); await page.waitForTimeout(2500);
      await page.click(`[data-instrument="${key}"]`).catch(() => {});
      await page.waitForTimeout(1500);
      const box = await page.locator(".keys, [data-keys]").first().boundingBox().catch(() => null);
      if (box) { await page.mouse.move(box.x + box.width * 0.45, box.y + box.height * 0.85); await page.mouse.down(); await page.waitForTimeout(300); await page.mouse.up(); }
      await page.waitForTimeout(300);
      console.log("started", JSON.stringify(await page.evaluate(() => window.__started)));
      await shot("brought");
      await page.click('[role="tab"]:has-text("Edit")');
      await page.click("[data-variant-new]");
      await page.evaluate(() => document.querySelector("#instrument-tabs")?.scrollIntoView({ block: "start" }));
      await page.waitForTimeout(400);
      await shot("brought-edit");
    }
    await context.close();
  }
  await browser.close();
  process.exit(0);
}

const sizes = [["wide", 1440, 900, false], ["lying", 1280, 800, false], ["upright", 800, 1280, true], ["phone", 390, 844, true], ["small", 360, 740, true]];
if (rest[0] === "--open") {
  const before = rest[1], rounds = Number(rest[2] ?? 5), times = { before: [], after: [] };
  for (let k = 0; k < rounds; k++) for (const [name, dir] of [["before", before], ["after", web]]) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    await serve(context, dir);
    const page = await context.newPage();
    const cdp = await context.newCDPSession(page);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 6 });
    const t0 = Date.now();
    await page.goto("http://sheeets.test/#/library");
    await page.locator("h1").first().waitFor();
    times[name].push(Date.now() - t0);
    await context.close();
  }
  const med = (l) => [...l].sort((a, b) => a - b)[l.length >> 1];
  console.log(JSON.stringify({ ...times, medianBefore: med(times.before), medianAfter: med(times.after) }));
  await browser.close();
  process.exit(0);
}

for (const scheme of ["dark", "light"]) for (const [name, width, height, touch] of sizes) for (const withMidi of [false, true]) {
  if (withMidi && name !== "wide" && name !== "phone") continue;
  const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, hasTouch: touch, isMobile: touch });
  await serve(context, web);
  if (withMidi) await context.addInitScript(fakeMidi);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.goto("http://sheeets.test/#/instruments");
  await page.waitForTimeout(2500);
  const shot = (what) => page.screenshot({ path: `${out}/${what}-${name}-${scheme}.png` });
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) console.log(`SIDEWAYS ${name} ${scheme}`);
  if (!withMidi) {
    await shot("play");
    if (name === "phone" || name === "small") {
      const bar = await page.evaluate(() => [...document.querySelectorAll(".bottombar .item")].map((a) => [a.textContent.trim(), Math.round(a.getBoundingClientRect().width), a.scrollWidth > a.clientWidth + 1]));
      console.log(name, scheme, "bottom bar", JSON.stringify(bar));
      await page.click(".change");
      await page.waitForTimeout(300);
      await shot("list");
    }
    if (name === "wide") {
      await page.click('[data-instrument="kit:gm"]');
      await page.waitForTimeout(800);
      await shot("kit");
      await page.click('[role="tab"]:has-text("MIDI")');
      await page.waitForTimeout(300);
      await shot("nomidi");
    }
  } else {
    await page.click('[role="tab"]:has-text("MIDI")');
    await page.waitForTimeout(800);
    await page.evaluate(() => { const i = window.__midiIn; for (const d of [[0x90, 60, 100], [0xb0, 16, 64], [0xb0, 64, 127], [0xe0, 0, 80]]) i.onmidimessage?.({ data: new Uint8Array(d), timeStamp: performance.now() }); });
    await page.waitForTimeout(400);
    await shot("keyboard");
    await page.click('[role="tab"]:has-text("Monitor")');
    await page.waitForTimeout(400);
    await shot("monitor");
  }
  await context.close();
}
await browser.close();
