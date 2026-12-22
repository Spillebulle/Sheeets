#!/usr/bin/env node
// The library just after the app has started, on the PC with its processor slowed, builds held against each other
// round by round: when the first rows, a screenful and all of them are there, and what a flick straight after the
// first rows meets: how far it gets, and the frames in which a row in sight had nothing in it yet.
//
//   node tools/library-walk.mjs <http://localhost:port> <token-file> <name=web-dir> ... [--cpu 6] [--rounds 4] [--width 800] [--shots <dir>]
//
// A library of many pieces: tools/seed-doubts.mjs makes one.  PC figures, never the tablet's.
import { existsSync, readFileSync, statSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
const option = (name, or) => { const k = args.indexOf(name); return k < 0 ? or : args.splice(k, 2)[1]; };
const cpu = Number(option("--cpu", 6)), rounds = Number(option("--rounds", 4)), width = Number(option("--width", 800)), shots = option("--shots", "");
const [base, tokenFile, ...named] = args;
if (!named.length) throw new Error("node tools/library-walk.mjs <http://localhost:port> <token-file> <name=web-dir> ...");
const token = readFileSync(tokenFile, "utf8").trim();
const builds = named.map((n) => [n.slice(0, n.indexOf("=")), n.slice(n.indexOf("=") + 1)]);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".ttf": "font/ttf", ".svg": "image/svg+xml" };

const watch = () => {
  window.__r = { first: 0, screen: 0, all: 0, blank: 0, blankFrames: 0, frames: 0, far: 0, gap: 0 };
  window.__flick = false;
  let was = performance.now();
  const look = () => {
    const r = window.__r, now = performance.now(), places = document.querySelectorAll("[data-piece]"), made = document.querySelectorAll("[data-piece] > .row").length;
    if (made && !r.first) r.first = now;
    if (made) {
      const inSight = [...places].filter((e) => { const b = e.getBoundingClientRect(); return b.bottom > 0 && b.top < innerHeight; });
      const empty = inSight.filter((e) => !e.querySelector(":scope > .row")).length, last = places[places.length - 1].getBoundingClientRect();
      if (!r.screen && !empty && (last.bottom < innerHeight || inSight.at(-1).getBoundingClientRect().bottom >= innerHeight)) r.screen = now;
      r.all = made;
      if (window.__flick) {
        r.frames++; r.gap = Math.max(r.gap, now - was); r.blank = Math.max(r.blank, empty); if (empty) r.blankFrames++;
        r.far = Math.max(r.far, document.querySelector("main").scrollTop);
      }
    }
    was = now;
    requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
};
const pieces = (await (await fetch(`${base}/api/pieces`, { headers: { Authorization: `Bearer ${token}` } })).json()).length;
const browser = await chromium.launch({ channel: "msedge", headless: true });
const all = {};
for (let round = 0; round < rounds; round++) for (const [name, web] of builds) for (const flick of [false, true]) {
  const context = await browser.newContext({ viewport: { width, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, serviceWorkers: "block" });
  await context.route((url) => url.origin === new URL(base).origin && !url.pathname.startsWith("/api/") && !(url.pathname === "/desk/sheeets.zip"), (route) => {
    const path = join(web, decodeURIComponent(new URL(route.request().url()).pathname)), file = existsSync(path) && statSync(path).isFile() ? path : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  await context.addInitScript(([t, at, n]) => {
    window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 };
    localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", at); window.__pieces = n;
  }, [token, base, pieces]);
  await context.addInitScript(watch);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log(`${name}: page error:`, e.message));
  const cdp = await context.newCDPSession(page);
  await page.goto(`${base}/#/library`);                  // (the copy of the library made first, as on the device)
  await page.waitForSelector("[data-piece] > .row");
  await page.waitForTimeout(2500);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
  await page.reload({ waitUntil: "commit" });
  await page.waitForFunction(() => window.__r?.first);
  if (flick) {
    await page.evaluate(() => { window.__flick = true; });
    const touch = (type, y) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: y ? [{ x: width / 2, y }] : [] });
    for (let k = 0; k < 3; k++) { await touch("touchStart", 1100); for (let y = 1000; y >= 200; y -= 100) await touch("touchMove", y); await touch("touchEnd"); }
    if (shots) await page.screenshot({ path: join(shots, `flick-${name}-${round}.png`) });
    await page.waitForTimeout(1500);
  } else await page.waitForTimeout(4000);
  const got = await page.evaluate(() => window.__r);
  (((all[name] ??= {})[flick ? "flick" : "start"]) ??= []).push(got);
  await context.close();
}
await browser.close();
const mid = (list) => Math.round([...list].sort((a, b) => a - b)[Math.floor(list.length / 2)]);
for (const [name, by] of Object.entries(all)) {
  console.log(`${name.padEnd(8)} first row ${mid(by.start.map((r) => r.first))}  screenful ${mid(by.start.map((r) => r.screen))}  rows made after 4 s ${mid(by.start.map((r) => r.all))}   first row, each round: ${by.start.map((r) => Math.round(r.first))}`);
  console.log(`${"".padEnd(8)} flick: scrolled ${mid(by.flick.map((r) => r.far))} px, longest gap between frames ${mid(by.flick.map((r) => r.gap))}, most empty rows in sight ${mid(by.flick.map((r) => r.blank))}, frames with one ${mid(by.flick.map((r) => r.blankFrames))} of ${mid(by.flick.map((r) => r.frames))}`);
}
