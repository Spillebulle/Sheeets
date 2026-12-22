// How much decoded sound a piece holds and how soon it can start, in Edge,
// with the app's own `samples.ts`, against the way before 2026-12-23 (each
// sound the piece names decoded whole).  The files come from the folder
// `tools/make_sounds.py` made them in (`SHEEETS_SOUND_FILES`; parts and whole
// files both), served as the server serves them.  Each case in a browser of
// its own, so the renderer's own memory (private bytes, after a collection)
// is the case's.
// node tools/sound-memory.mjs <piece.sound.json ...> [--live pianogrand,...]
import { chromium } from "playwright-core";
import { createServer } from "vite";
import { readFileSync } from "node:fs";
import { execSync } from "node:child_process";
import { basename } from "node:path";
import { serveSounds } from "./sound-files.mjs";

const args = process.argv.slice(2), at = args.indexOf("--live");
const pieces = (at < 0 ? args : args.slice(0, at)), lives = at < 0 ? [] : args[at + 1].split(",");
const server = await createServer({ root: process.cwd(), logLevel: "error", server: { port: 5198, strictPort: true } });
await server.listen();
const base = "http://localhost:5198", MB = (n) => Math.round(n / 1e6);

async function opened() {
  const browser = await chromium.launch({ channel: "msedge", args: ["--js-flags=--expose-gc", "--autoplay-policy=no-user-gesture-required"] });
  const context = await browser.newContext(), page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await serveSounds(context);
  await context.route(`${base}/sound-memory.html`, (r) => r.fulfill({ contentType: "text/html", body: '<!doctype html><script type="module" src="/tools/sound-memory.ts"></script>' }));
  await page.goto(`${base}/sound-memory.html`);
  await page.waitForFunction(() => document.title === "ready", null, { timeout: 120000 });
  const cdp = await browser.newBrowserCDPSession();
  // the renderer's private bytes, everything collected first
  const renderer = async () => {
    await page.evaluate(() => { globalThis.gc?.(); globalThis.gc?.(); });
    await new Promise((r) => setTimeout(r, 1500));
    const { processInfo } = await cdp.send("SystemInfo.getProcessInfo");
    const ids = processInfo.filter((p) => p.type === "renderer").map((p) => p.id);
    const got = ids.map((id) => { try { return Number(execSync(`powershell -NoProfile -Command "(Get-Process -Id ${id}).PrivateMemorySize64"`).toString().trim()); } catch { return 0; } });
    return MB(Math.max(...got));
  };
  return { browser, page, renderer };
}

for (const file of pieces) {
  const sound = JSON.parse(readFileSync(file, "utf8")), name = basename(file);
  {
    const { browser, page, renderer } = await opened();
    const empty = await renderer();
    const got = await page.evaluate((s) => window.whole(s), sound);
    console.log(`${name} whole sounds (before): ${got.sounds} sounds, ${MB(got.bytes)} MB decoded, ${got.all} ms; renderer ${empty} -> ${await renderer()} MB`);
    await browser.close();
  }
  {
    const { browser, page, renderer } = await opened();
    const empty = await renderer();
    const one = await page.evaluate((s) => window.piece(s), sound);
    const r1 = await renderer();
    // again, from the device's own copy (IndexedDB), nothing decoded
    const two = await page.evaluate((s) => window.piece(s), sound);
    const mid = await page.evaluate((s) => window.piece(s, s.seconds / 2), sound);
    console.log(`${name} parts (after): ${two.held.parts} parts, ${MB(two.held.bytes)} MB decoded; ready to start after ${one.first} ms fetched / ${two.first} ms kept on the device; from the middle ${mid.first} ms; renderer ${empty} -> ${r1} MB`);
    await browser.close();
  }
}
for (const name of lives) {
  const { browser, page, renderer } = await opened();
  const empty = await renderer();
  const got = await page.evaluate((n) => window.live(n), name);
  console.log(`${name} live: ${got.parts} parts, whole ${MB(got.whole)} MB; playable after ${got.ready} ms (${MB(got.atReady.bytes)} MB), ahead ${MB(got.ahead.bytes)} MB in ${got.aheadMs} ms,`
    + ` every key at every touch ${MB(got.played.bytes)} MB in ${got.played.parts} parts; a key not decoded waits ${got.wait ? `${got.wait.median} ms (worst ${got.wait.worst}, ${got.wait.n} keys)` : "-"}; renderer ${empty} -> ${await renderer()} MB`);
  await browser.close();
}
await server.close();
