#!/usr/bin/env node
// How long after a press the page is what the engraver makes of the whole file, and what that took:
// presses at random on one page of a made-up piece, on a local server, in Edge on this PC.
// For each: when the exact page was on the page (told by its line, "settled", or drawn, "drawn"),
// how long the two workers and the server were busy for it, and the main thread's share (patching and
// measuring), and whether the last page put together was the one drawn whole (`EditSession.checkSoon`).
//
// BURST=8 GAP=180: that many presses that many ms apart, timed from the last one; the work is all of theirs.
//
//   node app/tools/redraw-time.mjs <http://127.0.0.1:port> <token file> <piece> [presses=40] [cpu=1] [seed=1] [page's bar, from 0]
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, piece, presses = "40", cpu = "1", seed = "1", bar = "0"] = process.argv.slice(2);
if (!/localhost|127\.0\.0\.1/.test(base ?? "")) throw new Error("a local server only");
const token = readFileSync(tokenFile, "utf8").trim(), BURST = Number(process.env.BURST ?? 1), GAP = Number(process.env.GAP ?? 180);
const browser = await chromium.launch({ channel: process.env.CHANNEL ?? "msedge" });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, hasTouch: true });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
page.on("console", (m) => (m.type() === "error" || /drawn|put/.test(m.text())) && console.log("console", m.text().slice(0, 300)));
await page.addInitScript(() => {
  const t = window.__r = { events: [], calls: [], asked: 0 };
  new PerformanceObserver((l) => { for (const e of l.getEntries()) t.events.push([e.name, e.startTime, e.duration]); }).observe({ entryTypes: ["measure", "mark"] });
  const post = Worker.prototype.postMessage;
  Worker.prototype.postMessage = function (m, ...rest) {
    if (m?.call) {
      if (!this.__n) { this.__n = ++t.asked; this.__q = []; this.addEventListener("message", (e) => { const c = this.__q.find((x) => x.id === e.data.id); if (c) { c.end = performance.now(); } }); }
      const c = { id: m.id, call: m.call, on: this.__n, at: performance.now(), end: 0 }; this.__q.push(c); t.calls.push(c);
    }
    return post.call(this, m, ...rest);
  };
  const real = window.fetch;
  window.fetch = function (url, init) { const u = String(url?.url ?? url); const got = real.apply(this, arguments); if (u.includes("/edit/preview")) { const c = { call: "server", on: 0, at: performance.now(), end: 0 }; t.calls.push(c); got.finally(() => { c.end = performance.now(); }); } return got; };
});
await page.goto(`${base}/#/piece/${piece}/edit`);
await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure", { timeout: 60000 });
await page.waitForTimeout(Number(process.env.WARM ?? 15000));
const cdp = await context.newCDPSession(page);
if (Number(cpu) > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: Number(cpu) });
let state = Number(seed); const rnd = () => { state = (state * 1103515245 + 12345) % 2147483648; return state / 2147483648; }, pick = (l) => l[Math.floor(rnd() * l.length)];
await page.evaluate(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); });
const KEYS = ["ArrowUp", "ArrowDown", "ArrowUp", "ArrowDown", "3", "4", "5", "6", ".", "Delete", "+", "-", "="];
const rows = [];
for (let n = 0; n < Number(presses); n++) {
  if (n % 3 === 0) {
    const at = await page.evaluate((r) => { const all = [...document.querySelectorAll(".spot.desk-row .ink:not(.off) .notehead")].map((x) => x.getBoundingClientRect()).filter((b) => b.top > 100 && b.bottom < innerHeight - 100 && b.left > 20 && b.right < innerWidth - 20); const b = all[Math.floor(r * all.length)]; return b && [b.x + b.width / 2, b.y + b.height / 2]; }, rnd());
    if (at) { await page.mouse.click(at[0], at[1]); await page.waitForTimeout(150); }
  }
  const key = pick(KEYS);
  let from = await page.evaluate(() => { performance.clearMarks(); window.__r.events = []; window.__r.calls = []; return performance.now(); });
  await page.keyboard.press(key);
  for (let k = 1; k < BURST; k++) { await page.waitForTimeout(GAP); from = await page.evaluate(() => performance.now()); await page.keyboard.press(pick(KEYS)); }
  // The page is exact once it was taken: "page exact" (told or drawn), and then nothing is on its way.
  let got = null;
  for (let k = 0; k < 400 && !got; k++) {
    await page.waitForTimeout(50);
    got = await page.evaluate((a) => { const t = window.__r, e = t.events.filter(([name, s]) => name.startsWith("page exact") && s >= a).at(-1); return e && performance.now() - e[1] > 700 ? { exact: e[1] - a, how: e[0], why: t.events.filter(([name]) => name.startsWith("page not settled")).map(([name]) => name.slice(18)).join(", "), calls: t.calls, main: t.events.filter(([name, s]) => /^page (patched|measured)/.test(name) && s >= a).reduce((n, x) => n + x[2], 0) } : null; }, from);
    if (!got && k > 40 && !(await page.evaluate(() => window.__r.calls.length))) break;        // (a key that did nothing)
  }
  if (!got) continue;
  const busy = (on) => { let end = 0, sum = 0; for (const c of got.calls.filter((c) => c.on === on && !["ready_for", "warm"].includes(c.call))) { const e = c.end || c.at; sum += Math.max(0, e - Math.max(c.at, end)); end = Math.max(end, e); } return Math.round(sum); };
  rows.push({ key, how: got.how.slice(11), why: got.why, exact: Math.round(got.exact), edit: busy(1), draw: busy(2), server: busy(0), asks: got.calls.filter((c) => !c.on).length, main: Math.round(got.main) });
  if (process.env.VERBOSE) console.log(JSON.stringify(rows.at(-1)), got.calls.map((c) => `${c.on}:${c.call} ${Math.round(c.at - from)}-${Math.round(c.end - from)}`).join(" "));
}
const mid = (l) => [...l].sort((a, b) => a - b)[Math.floor(l.length / 2)] ?? 0, far = (l) => [...l].sort((a, b) => a - b)[Math.floor(l.length * 0.9)] ?? 0;
for (const how of ["settled", "drawn", ""]) {
  const l = rows.filter((r) => !how || r.how === how);
  if (l.length) console.log(`${how || "all"}: ${l.length} presses; exact page ${mid(l.map((r) => r.exact))} ms (9 of 10 within ${far(l.map((r) => r.exact))}); busy: answering ${mid(l.map((r) => r.edit))}, drawing ${mid(l.map((r) => r.draw))}, server ${mid(l.map((r) => r.server))}, this thread's patch and measure ${mid(l.map((r) => r.main))}`);
}
await page.waitForTimeout(6000);
console.log("held against a page drawn whole:", JSON.stringify(await page.evaluate(() => ["page settled right", "page settled wrong"].map((n) => performance.getEntriesByName(n).length))), "(right, wrong)");
// everything undone
for (let k = 0; k < 400; k++) { if (await page.evaluate(() => document.querySelector('.editor button[aria-label="Undo"]')?.disabled ?? true)) break; await page.keyboard.press("Control+z"); await page.waitForTimeout(120); }
await page.waitForTimeout(3000);
await browser.close();
