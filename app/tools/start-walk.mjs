#!/usr/bin/env node
// What holds this thread while a piece opens just after the app has started, and while its pages are
// turned quickly: two builds held against each other, one round of each in turn, against one server.
// The page is told it is the app (its own copy of the library, its kept pages), and the piece's pages
// are on the device before it is measured, as on the tablet.  PC figures with this thread slowed down
// (`--cpu`), never the tablet's; the workers are not slowed, so what they take from it is not in it.
//
//   node tools/start-walk.mjs <base-url> <token-file> <piece-id> <name=web-dir> [name=web-dir ...]
//        [--cpu 6] [--rounds 4] [--worker-off] [--trace <file>] [--out <file.json>]
//
// --worker-off: the page pictures' worker as it was found on the tablet on 2026-12-21, given up on
// since an app was once stopped while it drew (only a build up to 0.8.1 still believes that).
// --trace: the last round of the first build as a Chrome trace with CPU samples.
import { chromium } from "playwright-core";
import { existsSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join } from "node:path";

const args = process.argv.slice(2);
const option = (name, fallback) => { const at = args.indexOf(name); return at < 0 ? fallback : args.splice(at, 2)[1]; };
const flag = (name) => { const at = args.indexOf(name); if (at >= 0) args.splice(at, 1); return at >= 0; };
const cpu = Number(option("--cpu", "6")), rounds = Number(option("--rounds", "4")), trace = option("--trace", ""), out = option("--out", "");
const workerOff = flag("--worker-off");
const [base, tokenFile, piece, ...named] = args;
if (!named.length) throw new Error("node tools/start-walk.mjs <base-url> <token-file> <piece-id> <name=web-dir> ...");
const token = readFileSync(tokenFile, "utf8").trim();
const builds = named.map((n) => [n.slice(0, n.indexOf("=")), n.slice(n.indexOf("=") + 1)]);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".ttf": "font/ttf", ".svg": "image/svg+xml" };
const TURNS = [4300, 5000, 5700, 6400], UNTIL = 8500;

const watch = () => {
  window.__long = []; window.__loaf = [];
  new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__long.push([e.startTime, e.duration]); }).observe({ type: "longtask", buffered: true });
  new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__loaf.push([e.startTime, e.duration, e.blockingDuration,
    e.scripts.map((s) => `${Math.round(s.duration)} ${s.invoker} ${s.sourceFunctionName}@${s.sourceURL.split("/").pop()}:${s.sourceCharPosition}`)]); })
    .observe({ type: "long-animation-frame", buffered: true });
};
const browser = await chromium.launch({ channel: "msedge", headless: true });
const all = Object.fromEntries(builds.map(([n]) => [n, []]));
for (let round = 0; round < rounds; round++) for (const [name, web] of builds) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, serviceWorkers: "block" });
  await context.route((url) => url.origin === new URL(base).origin && !url.pathname.startsWith("/api/") && !(url.pathname === "/desk/sheeets.zip"), (route) => {
    const path = join(web, decodeURIComponent(new URL(route.request().url()).pathname)), file = existsSync(path) && statSync(path).isFile() ? path : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  await context.addInitScript(([t, at, off]) => {
    window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 };
    localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", at);
    if (off) localStorage.setItem("sheeets.pictures.crashed", navigator.userAgent);
  }, [token, base, workerOff]);
  await context.addInitScript(watch);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log(`${name}: page error:`, e.message));
  if (process.env.VERBOSE) page.on("console", (m) => console.log(`${name}: ${m.type()}: ${m.text().slice(0, 200)}`));
  const cdp = await context.newCDPSession(page);
  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.waitForSelector(".piece .spot.seen .paper canvas", { timeout: 90000 });
  for (const key of [...Array(6).fill("ArrowRight"), ...Array(6).fill("ArrowLeft")]) { await page.keyboard.press(key); await page.waitForTimeout(500); }
  await page.waitForTimeout(6000);
  await page.goto(`${base}/#/library`);
  await page.reload();
  await page.waitForSelector("[data-piece]");
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
  await page.waitForTimeout(1500);
  const traced = trace && round === rounds - 1 && name === builds[0][0];
  if (traced) await browser.startTracing(page, { path: trace, categories: ["devtools.timeline", "disabled-by-default-v8.cpu_profiler", "blink.user_timing", "toplevel", "v8", "disabled-by-default-devtools.timeline"] });
  await page.evaluate((id) => {
    window.__t0 = performance.now(); window.__keys = [];
    window.__shown = 0;
    const look = () => { if (!window.__shown && document.querySelector(".piece .spot.seen .page:not([data-drawn='0']) canvas")) window.__shown = performance.now() - window.__t0; if (!window.__shown) requestAnimationFrame(look); };
    addEventListener("keydown", (e) => { const rec = [e.timeStamp, performance.now(), 0]; window.__keys.push(rec); requestAnimationFrame(() => { rec[2] = performance.now(); }); }, true);
    location.hash = `#/piece/${id}/play`; requestAnimationFrame(look);
  }, piece);
  const began = Date.now();
  for (const at of TURNS) { await page.waitForTimeout(Math.max(0, began + at - Date.now())); await page.keyboard.press("ArrowRight"); }
  await page.waitForTimeout(Math.max(0, began + UNTIL - Date.now()));
  if (traced) await browser.stopTracing();
  const got = await page.evaluate(() => { const t0 = window.__t0, r = (v) => Math.round(v);
    return { shown: r(window.__shown), long: window.__long.filter(([s]) => s >= t0).map(([s, d]) => [r(s - t0), r(d)]),
      loaf: window.__loaf.filter(([s]) => s >= t0).map(([s, d, b, sc]) => [r(s - t0), r(d), r(b), sc]), keys: window.__keys.map(([s, h, f]) => [r(s - t0), r(h - s), r(f - s)]),
      marks: performance.getEntriesByType("measure").filter((m) => m.startTime >= t0).map((m) => [r(m.startTime - t0), r(m.duration), m.name]) }; });
  got.workers = page.workers().map((w) => w.url().split("/").pop());
  all[name].push(got);
  await context.close();
}
await browser.close();
const mid = (v) => { const s = [...v].sort((a, b) => a - b); return s[Math.floor(s.length / 2)]; };
for (const [name, runs] of Object.entries(all)) {
  const of = (f) => runs.map(f), before = (r, from, to) => r.long.filter(([s]) => s >= from && s < to);
  const say = (what, f) => console.log(`  ${what.padEnd(58)} ${String(mid(of(f))).padStart(6)}   (${of(f).join(", ")})`);
  console.log(`${name}, ${runs.length} rounds at x${cpu}${workerOff ? ", the pictures' worker given up on" : ""}`);
  say("first page shown, ms", (r) => r.shown);
  say("opening (to 4.3 s): longest task", (r) => Math.max(0, ...before(r, 0, 4300).map(([, d]) => d)));
  say("opening: past 50 ms in all", (r) => before(r, 0, 4300).reduce((n, [, d]) => n + d - 50, 0));
  say("turns (4.3 to 8.5 s): longest task", (r) => Math.max(0, ...before(r, 4300, 8500).map(([, d]) => d)));
  say("turns: past 50 ms in all", (r) => before(r, 4300, 8500).reduce((n, [, d]) => n + d - 50, 0));
  say("turns: longest frame", (r) => Math.max(0, ...r.loaf.filter(([s]) => s >= 4300).map(([, d]) => d)));
  say("press to its next frame, worst of four", (r) => Math.max(...r.keys.map((k) => k[2])));
  console.log(`  workers: ${runs[0].workers.join(" ")}`);
}
if (out) writeFileSync(out, JSON.stringify(all, null, 1));
