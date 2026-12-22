#!/usr/bin/env node
// What a press in the library costs after its first frame, before and after a change, on the PC with its
// processor slowed: sorting the list, unfolding a row, opening Edit and opening Check of a piece kept here.
// Interleaved, one round of each build in turn, as `start-walk.mjs` (whose options and warnings hold).
//
//   node tools/press-walk.mjs <base-url> <token-file> <piece-id> <name=web-dir> ... [--cpu 6] [--rounds 3] [--trace <file> --only <what>]
//
// For each press: ms to the next frame, the longest frame and longest task in the 4 s after it, and all the
// time over 50 ms in tasks; for Edit and Check also ms until the page with its music is seen.
import { existsSync, readFileSync, statSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
const option = (name, or) => { const k = args.indexOf(name); return k < 0 ? or : args.splice(k, 2)[1]; };
const cpu = Number(option("--cpu", 6)), rounds = Number(option("--rounds", 3)), trace = option("--trace", ""), only = option("--only", "");
const [base, tokenFile, piece, ...named] = args;
if (!named.length) throw new Error("node tools/press-walk.mjs <base-url> <token-file> <piece-id> <name=web-dir> ...");
const token = readFileSync(tokenFile, "utf8").trim();
const builds = named.map((n) => [n.slice(0, n.indexOf("=")), n.slice(n.indexOf("=") + 1)]);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".ttf": "font/ttf", ".svg": "image/svg+xml" };
const row = `[data-piece="${piece}"]`;
const PRESSES = [
  ["sort by title", ".seg button:nth-child(1)"], ["sort newest first", ".seg button:nth-child(2)"], ["sort by composer", ".seg button:nth-child(3)"],
  ["unfold a row", "[data-piece] .fold"], ["fold it", "[data-piece] .fold"],
  ["open Edit", `${row} a[href$="/edit"]`, '.piece[data-piece-mode="edit"] .desk-row.seen .page svg g.measure'],
  ["open Check", `${row} a[href$="/check"]`, '.piece[data-piece-mode="check"] .spot.seen .page:not([data-drawn="0"])'],
].filter(([n]) => !only || n === only);

const browser = await chromium.launch({ channel: "msedge", headless: true });
const all = {};
for (let round = 0; round < rounds; round++) for (const [name, web] of builds) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, serviceWorkers: "block" });
  await context.route((url) => url.origin === new URL(base).origin && !url.pathname.startsWith("/api/") && !(url.pathname === "/desk/sheeets.zip"), (route) => {
    const path = join(web, decodeURIComponent(new URL(route.request().url()).pathname)), file = existsSync(path) && statSync(path).isFile() ? path : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  await context.addInitScript(([t, at]) => {
    window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 };
    localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", at);
    window.__long = []; window.__loaf = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__long.push([e.startTime, e.duration]); }).observe({ type: "longtask", buffered: true });
    new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__loaf.push([e.startTime, e.duration]); }).observe({ type: "long-animation-frame", buffered: true });
  }, [token, base]);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log(`${name}: page error:`, e.message));
  const cdp = await context.newCDPSession(page);
  // the piece opened once, so that the device has its pages
  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.waitForSelector(".piece .spot.seen .paper canvas", { timeout: 90000 });
  await page.waitForTimeout(8000);
  await page.goto(`${base}/#/library`);
  await page.reload();
  await page.waitForSelector("[data-piece]");
  await page.waitForTimeout(1500);
  for (const [what, selector, until] of PRESSES) {
    // (a row far down is made once it is near)
    if (selector.startsWith(row)) await page.evaluate((css) => document.querySelector(css)?.scrollIntoView({ block: "center" }), row);
    await page.waitForSelector(selector);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
    await page.waitForTimeout(700);
    const traced = trace && round === rounds - 1 && name === builds[0][0] && what === (only || PRESSES[0][0]);
    if (traced) await browser.startTracing(page, { path: trace, categories: ["devtools.timeline", "disabled-by-default-v8.cpu_profiler", "blink.user_timing", "toplevel", "v8", "disabled-by-default-devtools.timeline"] });
    await page.evaluate(([css, seen]) => {
      const el = [...document.querySelectorAll(css)].find((e) => e.getClientRects().length);
      el.scrollIntoView({ block: "nearest" });
      window.__p = { t: performance.now(), frame: 0, seen: 0 };
      const look = () => {
        if (!window.__p.frame) window.__p.frame = performance.now() - window.__p.t;
        if (seen && !window.__p.seen && document.querySelector(seen)) window.__p.seen = performance.now() - window.__p.t;
        if (!window.__p.seen && seen) requestAnimationFrame(look);
      };
      el.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, pointerType: "touch", isPrimary: true, pointerId: 5 }));
      el.dispatchEvent(new PointerEvent("pointerup", { bubbles: true, pointerType: "touch", isPrimary: true, pointerId: 5 }));
      el.click();
      requestAnimationFrame(look);
    }, [selector, until ?? ""]);
    await page.waitForTimeout(until ? 5000 : 2500);
    if (traced) await browser.stopTracing();
    const got = await page.evaluate((till) => {
      const { t, frame, seen } = window.__p, mine = (l) => l.filter(([s, d]) => s + d > t && s < t + till).map(([, d]) => d);
      const long = mine(window.__long), loaf = mine(window.__loaf);
      return { frame, seen, task: Math.max(0, ...long), over: long.reduce((n, d) => n + d - 50, 0), longest: Math.max(0, ...loaf) };
    }, until ? 5000 : 2500);
    ((all[what] ??= {})[name] ??= []).push(got);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
    if (until) { await page.goto(`${base}/#/library`); await page.waitForSelector("[data-piece]"); await page.waitForTimeout(1500); }
  }
  await context.close();
}
await browser.close();
const mid = (list) => Math.round([...list].sort((a, b) => a - b)[Math.floor(list.length / 2)]);
for (const [what, by] of Object.entries(all)) for (const [name, runs] of Object.entries(by))
  console.log(what.padEnd(20), name.padEnd(8), ["frame", "longest", "task", "over", "seen"].map((k) => `${k} ${mid(runs.map((r) => r[k]))}`.padEnd(14)).join(""), JSON.stringify(runs.map((r) => Math.round(r.longest))));
