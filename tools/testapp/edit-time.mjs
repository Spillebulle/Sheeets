#!/usr/bin/env node
// How long each kind of edit takes on the owner's tablet (a beta build, over adb: see tablet.mjs).
// Opens a piece in Edit, picks a note with a tap, and presses each edit's key a few times: pitch,
// length, accidental, dot, tie, delete, writing notes, undo and redo, and a burst of notes typed
// fast.  For each press: when the page first shows it (a faded note, the caret, anything on the
// page), when the frame that is in has been painted, how many of the presses had their real result in
// that frame (the bar drawn ahead, or the page itself: not a faded note), when the page drawn again
// lands, and the longest frame between the press and then (the browser's long-animation-frame records).  Every change made is
// undone at the end.  Use the measuring run's own pieces, never the owner's music.
//
// The keys and taps are Android's own (`adb shell input`), as a finger's or a keyboard's are: the
// tablet runs its processor faster for a moment after one, and a key made up in the page got none of
// that, 11 ms where a real one was 6 (2026-12-22).  SYNTHETIC=1 makes them up in the page, as before.
//
//   SHEEETS_TABLET=<ip:port> node app/tools/edit-time.mjs <piece id> [presses=4]
import { execFileSync } from "node:child_process";

const ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe";
const PKG = process.env.SHEEETS_PKG ?? "io.github.spillebulle.sheeets";
const PORT = Number(process.env.SHEEETS_TABLET_CDP ?? 9229);
const S = process.env.SHEEETS_TABLET;
const [piece, presses = "4"] = process.argv.slice(2);
const DRAWN = "/^(page patched|page laid|page turned back)/";     // the page drawn again, by the app's own marks
if (!S || !piece) throw new Error("SHEEETS_TABLET=<ip:port> node edit-time.mjs <piece> [presses]");
const adb = (...a) => execFileSync(ADB, ["-s", S, ...a], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });

const pid = adb("shell", "pidof", PKG).trim();
const sock = (adb("shell", "cat", "/proc/net/unix").match(/webview_devtools_remote_\d+/g) ?? []).find((x) => x.endsWith("_" + pid));
if (!sock) throw new Error("no DevTools socket: start a beta build first");
adb("forward", `tcp:${PORT}`, `localabstract:${sock}`);
const target = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((ok) => (ws.onopen = ok));
let id = 0; const waiting = new Map();
ws.onmessage = (e) => { const m = JSON.parse(e.data); const w = waiting.get(m.id); if (w) { waiting.delete(m.id); w(m); } };
const send = (method, params = {}) => new Promise((ok, no) => {
  waiting.set(++id, (m) => (m.error ? no(new Error(m.error.message)) : ok(m.result)));
  ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) => {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
  return r.result.value;
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (expr, ms = 20000) => { const end = Date.now() + ms; while (!(await evaluate(expr))) { if (Date.now() > end) throw new Error(`timed out: ${expr}`); await sleep(100); } };

// The page's own clock and records, set up once in the app.
await evaluate(`location.hash = "#/settings"; true`);
await sleep(800);
await evaluate(`location.hash = "#/piece/${piece}/edit"; true`);
await until(`!!document.querySelector(".spot.desk-row .ink:not(.off) g.measure")`, 60000);
await sleep(9000);                                     // the device's desk starts in a few seconds
await evaluate(`(() => {
  const t = window.__edit = { press: 0, first: 0, frame: 0, swap: 0, frames: [], calls: [] };
  // Every call to the device's desk (its two workers, "edit" and "draw": the same calls go to
  // both), with when its answer came.
  const post = Worker.prototype.postMessage, named = new WeakMap(); let workers = 0;
  Worker.prototype.postMessage = function (message, ...rest) {
    if (!named.has(this)) {
      named.set(this, "w" + workers++);
      this.addEventListener("message", (e) => { const c = t.calls.find((c) => c.w === this && c.id === e.data?.id && !c.end); if (c) c.end = performance.now(); });
    }
    if (message && typeof message === "object" && "call" in message) t.calls.push({ w: this, lane: named.get(this), id: message.id, call: message.call, at: performance.now() });
    return post.call(this, message, ...rest);
  };
  // (a tap chooses when it is let go)
  for (const kind of ["keydown", "pointerup"]) addEventListener(kind, (e) => { if (e.ctrlKey && e.key === "Control") return; const idle = !t.press || t.frame; t.press = performance.now(); t.first = t.frame = t.swap = 0; if (idle) requestAnimationFrame(frame); }, true);
  // The frame that is in is painted: told by a message sent in each frame, asked for before the app
  // asks for its own (what the app does after its frame would be counted otherwise, 25 ms of an undo).
  const frame = () => { const c = new MessageChannel(); c.port1.onmessage = () => { if (t.first && !t.frame) t.frame = performance.now(); }; c.port2.postMessage(0); if (!t.frame) requestAnimationFrame(frame); };
  new PerformanceObserver((l) => { for (const e of l.getEntries()) t.frames.push([e.startTime, e.duration]); }).observe({ type: "long-animation-frame" });
  const root = document.querySelector(".spot.desk-row .page");
  new MutationObserver((list) => {
    if (!t.press) return;
    const now = performance.now();
    if (list.some((m) => m.attributeName === "data-drawn" || (m.type === "childList" && m.target instanceof Element && m.target.classList.contains("ink")))) t.swap ||= now;
    t.first ||= now;
  }).observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["class", "style", "transform", "x1", "x2", "y1", "data-drawn"] });
  return true;
})()`);

const idle = () => until(`document.querySelector(".editor")?.dataset.busy === "false"`, 30000).then(() => sleep(400));
const CODES = { ArrowUp: 19, ArrowDown: 20, Escape: 111, Delete: 112, ".": 56, "+": 81, "=": 70, "-": 69 };
const code = (k) => CODES[k] ?? (/\d/.test(k) ? 7 + Number(k) : 29 + k.charCodeAt(0) - 97);
const real = !process.env.SYNTHETIC;
const key = async (k, mods = {}) => real ? void adb("shell", mods.ctrl ? `input keycombination 113 ${code(k)}` : `input keyevent ${code(k)}`) : evaluate(`document.body.dispatchEvent(new KeyboardEvent("keydown", { key: ${JSON.stringify(k)}, ctrlKey: ${!!mods.ctrl}, shiftKey: ${!!mods.shift}, bubbles: true })); true`);
async function tap(selector, nth = 0) {
  const box = await evaluate(`(() => { const el = document.querySelectorAll(${JSON.stringify(selector)})[${nth}]; if (!el) return null; const r = el.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`);
  if (!box) throw new Error(`nothing to tap: ${selector}`);
  if (real) { const by = await evaluate("devicePixelRatio"); adb("shell", `input tap ${Math.round(box.x * by)} ${Math.round(box.y * by)}`); return; }
  for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x: box.x, y: box.y, button: "left", clickCount: 1 });
}

const rows = [];
async function timed(what, press, { waitDrawn = true } = {}) {
  await evaluate(`window.__edit.frames.length = 0; window.__edit.calls.length = 0; performance.clearMeasures(); performance.clearMarks(); true`);
  await press();
  const end = Date.now() + 8000;
  while (Date.now() < end) {
    const done = await evaluate(`(() => { const t = window.__edit; return ${waitDrawn} ? !!t.swap : !!t.frame; })()`);
    if (done) break;
    await sleep(50);
  }
  await idle();
  const t = await evaluate(`(() => { const t = window.__edit; const upto = (t.swap || t.frame || performance.now()) + 100;
    const long = t.frames.filter(([s]) => s >= t.press - 5 && s <= upto).map(([, d]) => d);
    const marks = performance.getEntriesByType("measure").map((m) => [m.name, m.startTime + m.duration]).filter(([, end]) => end >= t.press);
    const ahead = marks.find(([name]) => name === "bar drawn ahead" || name === "page shown from its copy"), drawn = marks.find(([name]) => ${DRAWN}.test(name));
    const real = Math.min(ahead?.[1] ?? Infinity, drawn?.[1] ?? Infinity);
    if (drawn) t.swap = drawn[1];
    return { real: t.frame && real <= t.frame ? 1 : 0, ahead: ahead ? ahead[1] - t.press : null, first: t.first ? t.first - t.press : null, frame: t.frame ? t.frame - t.press : null, swap: t.swap ? t.swap - t.press : null,
      longest: long.length ? Math.max(...long) : 0,
      calls: t.calls.map((c) => c.lane + ":" + c.call + " " + (c.end ? Math.round(c.end - c.at) : "?") + " (+" + Math.round(c.at - t.press) + ")").join(", "),
      by: performance.getEntriesByType("measure").filter((m) => /^(desk|page|picture)/.test(m.name)).map((m) => m.name + " " + Math.round(m.duration)).join(", "),
      why: performance.getEntriesByType("mark").filter((m) => /^page (not settled|settled)/.test(m.name) && m.startTime >= t.press - 2000).map((m) => m.name).join(", "),
      last: marks.filter(([name]) => ${DRAWN}.test(name)).map(([, end]) => end - t.press).at(-1) ?? null,
      exact: performance.getEntriesByType("mark").filter((m) => /^page exact/.test(m.name) && m.startTime >= t.press).map((m) => [m.name.slice(11), m.startTime - t.press])[0] ?? null }; })()`);
  rows.push({ what, ...t });
}

const n = Number(presses);
await key("Escape"); await idle();
// Select, not write: a tap picks a note
await evaluate(`(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); return true; })()`);
await idle();
for (let k = 0; k < n; k++) { await timed("pick a note", () => tap(".spot.desk-row .ink:not(.off) g.note .notehead", 12 + k), { waitDrawn: false }); }
for (let k = 0; k < n; k++) await timed("pitch up", () => key("ArrowUp"));
for (let k = 0; k < n; k++) await timed("pitch down", () => key("ArrowDown"));
for (let k = 0; k < n; k++) await timed("length", () => key(k % 2 ? "5" : "4"));
// (an accidental is for a note with a pitch: one further down, on an instrument that has them; on a drum it is refused and said)
if (await evaluate(`document.querySelectorAll(".spot.desk-row .ink:not(.off) g.note .notehead").length > 100`)) await tap(".spot.desk-row .ink:not(.off) g.note .notehead", 100);
await idle();
for (let k = 0; k < n; k++) await timed("accidental", () => key(k % 2 ? "=" : "+"));
await tap(".spot.desk-row .ink:not(.off) g.note .notehead", 12 + n - 1); await idle();
for (let k = 0; k < 3; k++) await timed("dot", () => key("."));
for (let k = 0; k < 2; k++) await timed("tie", () => key("t"));
for (let k = 0; k < n; k++) { await timed("delete", () => key("Delete")); await timed("undo", () => key("z", { ctrl: true })); }
for (let k = 0; k < n; k++) { await timed("redo", () => key("y", { ctrl: true })); await timed("undo", () => key("z", { ctrl: true })); }
// Writing: N, then letters at the caret
await key("n"); await idle();
for (let k = 0; k < n; k++) await timed("write a note", () => key("cdefgab"[k % 7]));
// The first write after an undo: the bar written into is made wider and the lines after it break
// again, so its page is not the one shown with only a bar changed (`patch.ts`, patched by systems).
// As `write-walk.mjs`: a note picked further down each round, N, two notes, both undone; the
// first of the next round is a write into a fresh bar on the page as it was.
for (let k = 0; k < n; k++) {
  await key("Escape"); await idle();
  await evaluate(`(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); return true; })()`);
  await idle();
  await tap(".spot.desk-row .ink:not(.off) g.note .notehead", 20 + 25 * k); await idle();
  await key("n"); await idle();
  await timed("write after undos", () => key("g"));
  await timed("second write", () => key("g"));
  await timed("undo", () => key("z", { ctrl: true }));
  await timed("undo", () => key("z", { ctrl: true }));
}

// Typed as fast as a person types: a key every 80 ms.  For each, when its own bar was drawn (the
// app's own mark, made in the press) and when the frame that is in was done.
await evaluate(`(() => { performance.clearMeasures(); const b = window.__burst = []; addEventListener("keydown", (e) => {
  if (!/^[cdefg]$/.test(e.key)) return; const one = { at: performance.now(), frame: 0 }; b.push(one);
  requestAnimationFrame(() => { const c = new MessageChannel(); c.port1.onmessage = () => { one.frame = performance.now(); }; c.port2.postMessage(0); });
}, true); return true; })()`);
if (real) adb("shell", `input keyevent --delay 80 ${[..."cdefg"].map(code).join(" ")}`);
else for (const k of "cdefg") { await key(k); await sleep(80); }
await sleep(1500); await idle();
const burst = await evaluate(`(() => { const drawn = performance.getEntriesByName("bar drawn ahead").map((m) => m.startTime + m.duration);
  return window.__burst.map((one, k) => { const own = drawn[k]; return own ? Math.round(own - one.at) + (own <= one.frame ? " (its own frame, " + Math.round(one.frame - one.at) + ")" : "") : null; }); })()`);

// Everything put back: undo until there is nothing left to undo.
await key("Escape"); await idle();
for (let k = 0; k < 200; k++) {
  const can = await evaluate(`!document.querySelector('.editor button[aria-label="Undo"]')?.disabled`);
  if (!can) break;
  await key("z", { ctrl: true }); await idle();
}
const left = await evaluate(`!document.querySelector('.editor button[aria-label="Undo"]')?.disabled`);

const show = (v) => (v === null || v === undefined ? "    -" : String(Math.round(v)).padStart(5));
const median = (list) => { const s = list.filter((v) => v !== null).sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };
console.log(`piece ${piece}; ms after the press, median (worst): first shown | painted | page drawn again | longest frame | real result in the first frame`);
for (const what of [...new Set(rows.map((r) => r.what))]) {
  const mine = rows.filter((r) => r.what === what);
  const col = (k) => `${show(median(mine.map((r) => r[k])))} (${show(Math.max(...mine.map((r) => r[k] ?? 0)))})`;
  console.log(`${what.padEnd(13)} ${col("first")} | ${col("frame")} | ${col("swap")} | ${col("longest")} | ${mine.filter((r) => r.real).length} of ${mine.length}`);
}
if (process.env.VERBOSE) for (const r of rows) console.log(`  ${r.what.padEnd(13)} painted ${show(r.frame)}  ahead ${show(r.ahead)}  drawn ${show(r.swap)}  longest ${show(r.longest)}  ${r.exact ? `exact page ${r.exact[0]} ${Math.round(r.exact[1])}  ` : ""}${r.by}\n                desk calls: ${r.calls}${r.why ? `\n                ${r.why}` : ""}`);
// The page as the engraver makes it of the whole file: told by the line pressed ("settled") or drawn.
const exact = rows.filter((r) => r.exact), lasts = rows.filter((r) => r.last !== null && !/undo|redo|pick/.test(r.what)).map((r) => r.last);
if (lasts.length) console.log(`the last change to the page: ${lasts.length} edits, ${show(median(lasts))} ms (${show(Math.max(...lasts))})`);
if (exact.length) for (const how of ["settled", "drawn"]) { const l = exact.filter((r) => r.exact[0] === how).map((r) => r.exact[1]).sort((a, b) => a - b); if (l.length) console.log(`exact page ${how}: ${l.length} presses, ${show(median(l))} ms (${show(l.at(-1))})`); }
console.log(`five notes typed 80 ms apart, each drawn after, ms (and the frame it is in done): ${burst.map((v) => v ?? "-").join(", ")}`);
console.log(left ? "WARNING: changes are left to undo" : "every change undone");
ws.close();
process.exit(0);
