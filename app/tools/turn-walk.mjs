#!/usr/bin/env node
// Turning pages in Play, on the PC with its processor slowed, builds held against each other round by round:
// what this thread does from the lift (or the pedal) to the end of the frame that shows the page, part by part, what
// it does in the 150 ms after, and whether the page shown is the one asked for.
//
//   node tools/turn-walk.mjs <http://localhost:port> <token-file> <piece-id> <name=web-dir> ... [--cpu 6] [--rounds 2] [--gap 1500] [--motion none|slide|fade]
//
// PC figures, never the tablet's (there: tools/tablet-press-trace.mjs and tools/tablet-anatomy.py).
import { existsSync, readFileSync, statSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
const option = (name, or) => { const k = args.indexOf(name); return k < 0 ? or : args.splice(k, 2)[1]; };
const cpu = Number(option("--cpu", 6)), rounds = Number(option("--rounds", 2)), gap = Number(option("--gap", 1500)), motion = option("--motion", "none");
const [base, tokenFile, piece, ...named] = args;
if (!named.length) throw new Error("node tools/turn-walk.mjs <http://localhost:port> <token-file> <piece-id> <name=web-dir> ...");
const token = readFileSync(tokenFile, "utf8").trim();
const builds = named.map((n) => [n.slice(0, n.indexOf("=")), n.slice(n.indexOf("=") + 1)]);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".ttf": "font/ttf", ".svg": "image/svg+xml" };
const PRESSES = [["tap", 0.9], ["tap", 0.1], ["tap", 0.9], ["ArrowRight"], ["ArrowRight"], ["ArrowLeft"], ["tap", 0.9], ["tap", 0.1], ["ArrowRight"], ["ArrowLeft"]];
const PARTS = ["UpdateLayoutTree", "Layout", "PrePaint", "Paint", "Layerize", "Commit"];

const browser = await chromium.launch({ channel: "msedge", headless: true });
const all = {};
for (let round = 0; round < rounds; round++) for (const [name, web] of builds) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, serviceWorkers: "block" });
  await context.route((url) => url.origin === new URL(base).origin && !url.pathname.startsWith("/api/") && !(url.pathname === "/desk/sheeets.zip"), (route) => {
    const path = join(web, decodeURIComponent(new URL(route.request().url()).pathname)), file = existsSync(path) && statSync(path).isFile() ? path : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  await context.route(/\/api\/viewer-settings$/, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const r = await route.fetch(), all = await r.json();
    return route.fulfill({ response: r, json: { ...all, common: { ...all.common, animation: motion } } });
  });
  await context.addInitScript(([t, at]) => {
    window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 };
    localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", at);
  }, [token, base]);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log(`${name}: page error:`, e.message));
  const cdp = await context.newCDPSession(page);
  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0']) canvas", { timeout: 60000 });
  await page.waitForTimeout(25000);                      // (the editor's start and the pages made ahead are not a turn's)
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
  await page.waitForTimeout(1000);
  let want = 1;
  for (const [what, x] of PRESSES) {
    want += what === "ArrowRight" || x > 0.5 ? 1 : -1;
    await browser.startTracing(page, { categories: ["devtools.timeline", "toplevel", "cc", "disabled-by-default-devtools.timeline"] });
    await page.waitForTimeout(150);
    if (x === undefined) await page.keyboard.press(what);
    else {
      await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: x * 800, y: 700 }] });
      await page.waitForTimeout(80);
      await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    }
    // What is in the middle of the screen once it is still.
    await page.waitForTimeout(450);
    const events = JSON.parse((await browser.stopTracing()).toString()).traceEvents;
    const kind = x === undefined ? "keydown" : "pointerup", press = events.find((e) => e.name === "EventDispatch" && e.args?.data?.type === kind && e.dur);
    const shown = await page.evaluate(() => Number(document.elementsFromPoint(400, 640).map((e) => e.closest?.(".spot[data-leaf]")).find((e) => e && e.dataset.leaf !== "desk")?.dataset.leaf) + 1);
    if (shown !== want) console.log(`${name}: ${what} ${x ?? ""}: page ${shown} shown, not ${want}`);
    const mine = events.filter((e) => e.ph === "X" && e.pid === press.pid && e.tid === press.tid);
    const commit = mine.filter((e) => e.name === "Commit" && e.ts > press.ts).sort((a, b) => a.ts - b.ts)[0], till = commit.ts + commit.dur;
    const got = { handler: press.dur / 1000 };
    for (const part of PARTS) got[part] = mine.filter((e) => e.name === part && e.ts >= press.ts && e.ts < till).reduce((n, e) => n + e.dur / 1000, 0);
    got.all = got.handler + PARTS.reduce((n, p) => n + got[p], 0);
    got.after = Math.max(0, ...mine.filter((e) => /RunTask$/.test(e.name) && e.ts >= till && e.ts < press.ts + 400000).map((e) => e.dur / 1000));
    ((all[name] ??= {})[x === undefined ? "pedal" : "tap"] ??= []).push(got);
    await page.waitForTimeout(gap);
  }
  await context.close();
}
await browser.close();
const mid = (list) => { const l = [...list].sort((a, b) => a - b); return l[Math.floor(l.length / 2)].toFixed(1); };
for (const [name, by] of Object.entries(all)) for (const [kind, runs] of Object.entries(by))
  console.log(`${name.padEnd(8)}${kind.padEnd(6)} to the frame's end ${mid(runs.map((r) => r.all))} ms:  ${["handler", ...PARTS].map((k) => `${k} ${mid(runs.map((r) => r[k]))}`).join("  ")}   longest task after ${mid(runs.map((r) => r.after))}`);
