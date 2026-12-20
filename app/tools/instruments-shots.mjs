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
      const body = url.pathname === "/api/setup" ? { needed: false } : url.pathname.startsWith("/api/pieces") || url.pathname.startsWith("/api/setlists") ? [] : {};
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
      await page.click('[role="tab"]:has-text("MIDI keyboard")');
      await page.waitForTimeout(300);
      await shot("nomidi");
    }
  } else {
    await page.click('[role="tab"]:has-text("MIDI keyboard")');
    await page.waitForTimeout(800);
    await page.evaluate(() => { const i = window.__midiIn; for (const d of [[0x90, 60, 100], [0xb0, 16, 64], [0xb0, 64, 127], [0xe0, 0, 80]]) i.onmidimessage?.({ data: new Uint8Array(d), timeStamp: performance.now() }); });
    await page.waitForTimeout(400);
    await shot("keyboard");
    await page.click('[role="tab"]:has-text("MIDI monitor")');
    await page.waitForTimeout(400);
    await shot("monitor");
  }
  await context.close();
}
await browser.close();
