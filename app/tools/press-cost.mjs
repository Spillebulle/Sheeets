#!/usr/bin/env node
// What each press costs before the frame that answers it, on the PC with its processor slowed: the whole app,
// screen by screen, pressed as a finger does (down, 80 ms, up).  The owner's rule (2026-12-21): "it should all be
// withing 1 frame", 22 ms on the tablet in battery saver.
//
//   node tools/press-cost.mjs <base-url> <token-file> <piece-id> <name=web-dir> ... [--cpu 6] [--rounds 3] [--only <text>] [--json <file>]
//
// Of each press, ms of the main thread's work only (waiting for the screen's own clock is not in it):
//   down  from the finger landing to the end of the frame drawn for it, and whether anything looked different in it
//   up    the same from the finger lifting (the click, and what it does)
//   then  the longest frame in the second after
// A press changes only what is on this device or a local server's invented piece: never run it on the owner's server.
import { existsSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";

const args = process.argv.slice(2);
const option = (name, or) => { const k = args.indexOf(name); return k < 0 ? or : args.splice(k, 2)[1]; };
const cpu = Number(option("--cpu", 6)), rounds = Number(option("--rounds", 3)), only = option("--only", ""), json = option("--json", "");
// (a trace of one press, for what its time went on: --trace <file> --at <what>)
const trace = option("--trace", ""), traceAt = option("--at", "");
const [base, tokenFile, piece, ...named] = args;
if (!named.length || !/localhost|127\.0\.0\.1/.test(base)) throw new Error("node tools/press-cost.mjs <http://localhost:port> <token-file> <piece-id> <name=web-dir> ...");
const token = readFileSync(tokenFile, "utf8").trim();
const builds = named.map((n) => [n.slice(0, n.indexOf("=")), n.slice(n.indexOf("=") + 1)]);
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".ttf": "font/ttf", ".svg": "image/svg+xml" };

// [screen, what, selector or [x, y] in fractions of the window or "key:<name>", ms to wait after]
const open = `[data-piece="${piece}"]`;
const SCREENS = [
  ["#/library", "[data-piece]", 2500, [
    ["search field", ".search input"], ["sort newest first", ".seg button:nth-child(2)"], ["sort by title", ".seg button:nth-child(1)"],
    ["unfold a row", "[data-piece] .fold"], ["fold a row", "[data-piece] .fold"], ["details of a piece", '[data-piece] [title^="Details"]'], ["close the details", "dialog[open] button"]]],
  ["#/settings", ".seg, [role=tab]", 1500, [
    ["settings tab", '[role=tab][aria-selected="false"]'], ["settings segment", ".seg button:not(.on):not(:disabled)"], ["settings toggle", "button.toggle"], ["settings slider", "input[type=range]"], ["settings select", "select"]]],
  ["#/setlists", "main", 1500, [["setlists field", "input:not([type=file])"]]],
  [`#/piece/${piece}/play`, ".piece .spot.seen .page:not([data-drawn='0']) canvas", 14000, [
    ["turn by touch", [0.9, 0.6], 1500], ["turn back by touch", [0.1, 0.6], 1500], ["turn by pedal", "key:ArrowRight", 1500], ["Play's bar in", [0.5, 0.5]],
    ["View panel", '[aria-label="View settings"]'], ["View panel closed", '[aria-label="View settings"]'], ["More", '[aria-label="More"]'], ["More closed beside it", [0.5, 0.6]], ["Play's bar in again", [0.5, 0.5]],
    ["tools for drawing", '[aria-label="Write on the page"]', 1500], ["pen", '[aria-label="Highlighter"]'], ["Done drawing", ".vbtn.solid", 1500], ["Play's bar in 3", [0.5, 0.5]],
    ["into Edit", '.modes button:nth-child(2), [title^="Edit"]', 3000], ["Edit tab", '[data-tab="marks"]'], ["Edit tab back", '[data-tab="notes"]'], ["select a note", "note", 1200], ["another note", "note2", 1200], ["Edit page on", '.pages [aria-label="Next page"]', 2500],
    ["into Check", '[title^="Check"]', 3000], ["a doubt's row", "[data-doubt]:nth-of-type(3)", 1500], ["another doubt's row", "[data-doubt]:nth-of-type(5)", 1500], ["Check page on", '.check-pages [aria-label="Next page"]', 1500], ["Check's More", '[aria-label="More"]'], ["Check's More again", '[aria-label="More"]'],
    ["into Play", '[title^="Play"]', 2500]]],
];

const inPage = () => {
  window.__loaf = [];
  new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__loaf.push([e.startTime, e.duration]); }).observe({ type: "long-animation-frame", buffered: true });
  const P = (window.__press = { on: false, got: {} });
  const LOOK = ["backgroundColor", "color", "opacity", "transform", "boxShadow", "borderColor", "translate"];
  let changed = false;
  new MutationObserver((list) => { if (P.on && list.some((m) => { const e = m.target.nodeType === 1 ? m.target : m.target.parentElement; return e && !e.closest?.("head"); })) changed = true; })
    .observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
  void LOOK;
  // (a turn or a mode shown by an animation made ahead changes nothing in the document in its frame)
  const play = Animation.prototype.play; Animation.prototype.play = function () { if (P.on) changed = true; return play.call(this); };
  const watch = (kind) => (e) => {
    if (!P.on || P.got[kind] || !e.isTrusted) return;
    const t0 = performance.now(), rec = (P.got[kind] = { wait: t0 - e.timeStamp, cost: 0, frame: 0, seen: false });
    changed = false;
    let ended = 0;
    rec.end = () => { const m = new MessageChannel(); m.port1.onmessage = () => { if (!rec.frame) ended = performance.now(); }; m.port2.postMessage(0); };
    // (after this event's own handlers and what they queued: Svelte's flush is a microtask of theirs)
    const mc = new MessageChannel(); mc.port1.onmessage = () => { ended ||= performance.now(); }; mc.port2.postMessage(0);
    requestAnimationFrame(() => {
      const r0 = performance.now(), did = Math.min(ended || r0, r0) - t0;
      const after = new MessageChannel(); after.port1.onmessage = () => { const r1 = performance.now(); rec.cost = did + r1 - r0; rec.frame = r1 - t0; rec.script = did; rec.seen = changed; }; 
      after.port2.postMessage(0);
    });
  };
  addEventListener("pointerdown", watch("down"), true);
  addEventListener("pointerup", watch("up"), true);
  // (the click comes in a task of its own, before the same frame: its work is the press's too)
  addEventListener("click", (e) => { if (!P.got.up || P.got.up.frame) { if (P.got.up) { P.got.first = P.got.up; delete P.got.up; } watch("up")(e); } else P.got.up.end(); }, true);
  addEventListener("keydown", watch("down"), true);
};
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
  }, [token, base]);
  await context.addInitScript(inPage);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log(`${name}: page error:`, e.message));
  const cdp = await context.newCDPSession(page);
  for (const [address, ready, settle, presses] of SCREENS) {
    if (only && !presses.some(([w]) => w.includes(only)) && !address.includes(only)) continue;
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
    await page.goto(`${base}/${address}`);
    await page.waitForSelector(ready, { timeout: 60000 });
    await page.waitForTimeout(settle);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
    await page.waitForTimeout(500);
    for (const [what, target, rest = 1000] of presses) {
      let at = null;
      const key = typeof target === "string" && target.startsWith("key:") ? target.slice(4) : "";
      if (Array.isArray(target)) at = [target[0] * 800, target[1] * 1280];
      else if (!key) at = await page.evaluate((css) => {
        const middle = (e) => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; };
        if (css.startsWith("note")) {
          const heads = [...document.querySelectorAll(".desk-row .page g.note")].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.top > 200 && r.bottom < 800; });
          const e = heads[css === "note" ? 3 : 9]?.querySelector("g.notehead") ?? heads[0];
          return e ? middle(e) : null;
        }
        let e = null;
        try { e = [...document.querySelectorAll(css)].find((x) => { const r = x.getBoundingClientRect(); const s = getComputedStyle(x); return r.width && r.height && s.visibility !== "hidden" && r.bottom > 0 && r.top < innerHeight * 3 && r.x >= 0 && r.right <= innerWidth + 1; }); } catch { /* not there */ }
        if (!e) return null;
        const r = e.getBoundingClientRect();
        if (r.top < 0 || r.bottom > innerHeight) e.scrollIntoView({ block: "center" });
        return middle(e);
      }, target);
      if (!at && !key) { if (round === 0) console.log(`${name}: nothing to press for "${what}"`); continue; }
      await page.waitForTimeout(150);
      const traced = trace && what === traceAt;
      if (traced) { await browser.startTracing(page, { path: trace, categories: ["devtools.timeline", "disabled-by-default-v8.cpu_profiler", "blink.user_timing", "toplevel", "v8", "disabled-by-default-devtools.timeline"] }); await page.waitForTimeout(1500); }
      const from = await page.evaluate(() => { window.__press.got = {}; window.__press.on = true; return performance.now(); });
      if (key) await page.keyboard.press(key);
      else {
        await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: at[0], y: at[1] }] });
        await page.waitForTimeout(80);
        await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
      }
      await page.waitForTimeout(rest);
      if (traced) { await browser.stopTracing(); console.log("traced", what); }
      const got = await page.evaluate((t) => { window.__press.on = false; return { ...JSON.parse(JSON.stringify(window.__press.got)), then: Math.max(0, ...window.__loaf.filter(([s]) => s >= t).map(([, d]) => d)) }; }, from);
      ((all[what] ??= {})[name] ??= []).push(got);
    }
  }
  await context.close();
}
await browser.close();
const mid = (list) => { const l = list.filter((v) => v !== undefined).sort((a, b) => a - b); return l.length ? Math.round(l[Math.floor(l.length / 2)]) : "-"; };
console.log("".padEnd(26), "build".padEnd(8), "down (script) seen   up (script) seen   then");
for (const [what, by] of Object.entries(all)) for (const [name, runs] of Object.entries(by)) {
  const col = (k) => `${mid(runs.map((r) => r[k]?.cost))} (${mid(runs.map((r) => r[k]?.script))}) ${runs.some((r) => r[k]) ? runs.every((r) => !r[k] || r[k].seen) ? "yes" : "NO" : ""}`.padEnd(18);
  console.log(what.padEnd(26), name.padEnd(8), col("down"), col("up"), mid(runs.map((r) => r.then)));
}
if (json) writeFileSync(json, JSON.stringify(all));
