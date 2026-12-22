#!/usr/bin/env node
// What a press in Edit shows in its own frame, and what the engraver makes of it afterwards.
// On a local server with a piece of its own (never the owner's): each kind of edit pressed in turn,
// with the browser's processor slowed.  For each press: the script from the key to the bar drawn,
// the frame it is in, when the line and the page drawn again land, and how far the bar's notes move
// when they do (the instant drawing against the engraver's, in pixels of a page 1000 wide).
//   node tools/edit-instant.mjs <base-url> <token-file> [cpu=1] [rounds=6] [piece]
// The browser's own count of processor time (thread ticks, not the clock) is told too, as what the
// press's frame costs with TICKS=1: script, style, layout and the whole main thread.  It holds on a busy
// PC, but keep such a run short: with these DevTools settings on the tab died after 7 to 20 presses in
// Edge and Chrome, the build before this work too; without them it did not (2026-12-22).
// KINDS=<kind,kind,write> runs some of them only and FROM=<bar> starts further down.
// SHOTS=<dir> keeps a picture of the bar as pressed and as engraved for each press.
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, cpu = "1", rounds = "6", given] = process.argv.slice(2);
if (!/localhost|127\.0\.0\.1/.test(base)) throw new Error("a local server only");
const token = readFileSync(tokenFile, "utf8").trim();
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
let piece = given;
if (!piece) {
  const made = await call("POST", "/api/pieces/new", { title: "Instant walk", instruments: [{ name: "Vibraphone", clefs: ["treble"] }], bars: 160 });
  const ops = [], STEPS = "CDEFGAB", ways = [["quarter", 1, 4], ["eighth", 0.5, 8], ["half", 2, 2], ["quarter", 1, 3]];
  for (let m = 0; m < 160; m++) { const [type, size, n] = ways[m % 4]; for (let k = 0; k < n; k++) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k * size * 2}/2`, type, dots: 0, step: STEPS[(m * 3 + k * 2) % 7], octave: 4 + ((m + k) % 2) }); }
  await call("POST", `/api/versions/${made.version}/edits`, { ops });
  piece = made.piece;
}
const browser = await chromium.launch({ channel: process.env.CHANNEL ?? "msedge" });
const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, hasTouch: true });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
page.on("console", (m) => m.type() === "error" && console.log("console", m.text().slice(0, 300)));
await page.goto(`${base}/#/piece/${piece}/edit`);
await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure", { timeout: 60000 });
await page.waitForTimeout(12000);
const cdp = await context.newCDPSession(page);
await page.evaluate(() => {
  const t = window.__t = { at: 0, frames: [], events: [] };
  new PerformanceObserver((l) => { for (const e of l.getEntries()) t.events.push([e.name, e.startTime, e.duration, e.detail]); }).observe({ entryTypes: ["measure"] });
  new PerformanceObserver((l) => { for (const e of l.getEntries()) t.frames.push([e.startTime, e.duration, e.renderStart, e.styleAndLayoutStart]); }).observe({ type: "long-animation-frame" });
  const ink = () => document.querySelector(".spot.desk-row .ink:not(.off)");
  window.__press = (init) => new Promise((ok) => {
    const at = performance.now();
    t.at = at;
    document.body.dispatchEvent(new KeyboardEvent("keydown", { bubbles: true, cancelable: true, ...init }));
    requestAnimationFrame(() => { const raf = performance.now(); const c = new MessageChannel(); c.port1.onmessage = () => ok({ raf: raf - at, painted: performance.now() - at }); c.port2.postMessage(0); });
  });
  // Where the heads and rests of a bar are, in its own width: what the engraver changes is told in pixels of a page 1000 wide.
  window.__bar = (m) => {
    const all = ink().querySelectorAll(`[id="m-0-${m}"]`), g = all[all.length - 1]; if (!g) return null;
    const line = g.querySelector(".staff > path").getAttribute("d").match(/-?[\d.]+/g).map(Number), out = {};
    for (const n of g.querySelectorAll('[id^="n-"]')) { const u = n.querySelector(".notehead > *, :scope > use"), p = /translate\((-?[\d.]+)[, ]+(-?[\d.]+)/.exec(u?.getAttribute("transform") ?? ""); if (p) out[n.id] = [Number(p[1]) - line[0], Number(p[2]) - line[1]]; }
    return { notes: out, left: line[0], wide: line[2] - line[0] };
  };
});
if (process.env.TICKS) await cdp.send("Performance.enable", { timeDomain: "threadTicks" });
const spent = async () => !process.env.TICKS ? {} : Object.fromEntries((await cdp.send("Performance.getMetrics")).metrics.map((m) => [m.name, m.value * 1000]));
if (Number(cpu) > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: Number(cpu) });
const K = (key, code, more = {}) => ({ key, code, ...more });
const KINDS = { "pitch up": K("ArrowUp", "ArrowUp"), "length 8th": K("4", "Digit4"), "length quarter": K("5", "Digit5"), dot: K(".", "Period"), "rest": K("Delete", "Delete"), sharp: K("+", "Equal", { shiftKey: true }) };
const med = (l) => [...l].sort((a, b) => a - b)[Math.floor(l.length / 2)], most = (l) => Math.max(...l), rows = {};
const note = (kind, one) => { (rows[kind] ??= []).push(one); if (process.env.VERBOSE) console.log(kind, JSON.stringify(one)); };
const idle = async (from) => { for (let n = 0; n < 60; n++) { await page.waitForTimeout(100); if (await page.evaluate((a) => window.__t.events.some(([k, s]) => /page patched|page laid|page turned back/.test(k) && s >= a + 20), from) && n > 8) break; } await page.waitForTimeout(900); };
async function press(kind, init, measure) {
  const before = await page.evaluate(() => { window.__t.events.length = 0; window.__t.frames.length = 0; return performance.now(); });
  const c0 = await spent(), got = await page.evaluate((i) => window.__press(i), init), c1 = await spent(), cost = (k) => c1[k] - c0[k], ahead = await page.evaluate((m) => window.__bar(m), measure);
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${kind.replace(/ /g, "-")}-${measure}-a.png` });
  await idle(before);
  const after = await page.evaluate((m) => window.__bar(m), measure), t = await page.evaluate(() => window.__t);
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${kind.replace(/ /g, "-")}-${measure}-b.png` });
  const drawn = t.events.find(([k]) => k === "bar drawn ahead"), lands = t.events.filter(([k]) => /page patched/.test(k)).map((e) => Math.round(e[1] + e[2] - t.at));
  let x = 0, y = 0, same = !!ahead && !!after && Object.keys(ahead.notes).length === Object.keys(after.notes).length;
  if (ahead && after) for (const id in after.notes) { const a = ahead.notes[id], b = after.notes[id]; if (!a) { same = false; continue; } x = Math.max(x, Math.abs(a[0] - b[0]) / 21); y = Math.max(y, Math.abs(a[1] - b[1]) / 21); }
  const frame = t.frames.find((f) => f[0] + f[1] > t.at);
  note(kind, { script: cost("ScriptDuration"), style: cost("RecalcStyleDuration"), layout: cost("LayoutDuration"), task: cost("TaskDuration"), drawn: drawn ? drawn[2] : null, ready: drawn ? drawn[1] + drawn[2] - t.at : null, raf: got.raf, painted: got.painted, longest: Math.max(0, ...t.frames.map((f) => f[1])), lands, x, y, same });
  return frame;
}
const tapNote = async (measure, k, mode = "select") => {
  await page.evaluate((mode) => { const b = document.querySelector(`[data-mode="${mode}"]`); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); }, mode);
  const at = await page.evaluate(([m, k]) => { const ink = document.querySelector(".spot.desk-row .ink:not(.off)"); const g = [...ink.querySelectorAll(`[id="m-0-${m}"]`)].pop(); const n = [...g.querySelectorAll("g.note")][k]; n.scrollIntoView({ block: "center" }); const r = n.querySelector(".notehead").getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }, [measure, k]);
  await page.waitForTimeout(200); await page.mouse.click(...at); await page.waitForTimeout(400);
  if (!(await page.evaluate(() => document.querySelectorAll(".ink:not(.off) .sel").length))) console.log("nothing selected in bar", measure);
};
let bar = Number(process.env.FROM ?? 0);
const wanted = process.env.KINDS?.split(","), kinds = Object.entries(KINDS).filter(([k]) => !wanted || wanted.includes(k));
for (let r = 0; r < Number(rounds); r++) for (const [kind, init] of kinds) {
  bar = (bar + 1) % 20;
  await tapNote(bar, 1);
  await press(kind, init, bar);
  await press("undo", K("z", "KeyZ", { ctrlKey: true }), bar);
  await press("redo", K("y", "KeyY", { ctrlKey: true }), bar);
}
const writes = !wanted || wanted.includes("write");
// Notes typed fast, 80 ms apart, over a bar of rests or notes.
if (writes) { await tapNote(4, 0); await page.evaluate((i) => window.__press(i), K("n", "KeyN")); await page.waitForTimeout(500);
for (let r = 0; r < Number(rounds); r++) {
  const out = await page.evaluate(async () => { const out = []; window.__t.events.length = 0; for (const k of "GABCDEFG") { const p = window.__press({ key: k.toLowerCase(), code: `Key${k}` }); const g = await p; const d = window.__t.events.filter(([n]) => n === "bar drawn ahead").length; out.push([Math.round(g.painted), d]); await new Promise((f) => setTimeout(f, 80)); } return out; });
  console.log("typed 80 ms apart: painted ms / bars drawn ahead by then", JSON.stringify(out));
  await page.waitForTimeout(6000);
}
await page.waitForTimeout(1500);
for (let r = 0; r < Number(rounds); r++) await press("write", K("gab"[r % 3], `Key${"GAB"[r % 3]}`), 5 + r); }
console.table(Object.fromEntries(Object.entries(rows).map(([k, l]) => { const f = (key) => l.map((o) => o[key]).filter((v) => typeof v === "number"); const m = (key) => (f(key).length ? `${med(f(key)).toFixed(1)} (${most(f(key)).toFixed(1)})` : "-");
  return [k, { n: l.length, ahead: l.filter((o) => o.drawn !== null).length, "cpu script": m("script"), style: m("style"), layout: m("layout"), "cpu all": m("task"), "draw ms": m("drawn"), "key to drawn": m("ready"), "key to frame": m("raf"), painted: m("painted"), "longest frame": m("longest"), "lands": `${med(l.map((o) => o.lands[0] ?? 0))} / ${med(l.map((o) => o.lands.at(-1) ?? 0))} (${most(l.map((o) => o.lands.at(-1) ?? 0))})`, "x px": m("x"), "y px": m("y"), same: l.filter((o) => o.same).length }]; })));
await browser.close();
