#!/usr/bin/env node
// Whether edits can be trusted: a long run of random presses on one made-up piece, with undo, redo
// and saves in between, through the app itself.  After each save, and at the end, what the server
// holds is compared with what the app shows, note by note: the head's shape and height on its staff,
// its sign, dots, flag and stem, and the ties of its bar.  At the very end everything is undone, and
// the saved file has to be the one the run began with, to the letter.
// Presses come 40 to 700 ms apart, so many land while the page is still being engraved.
//
//   node app/tools/edit-check.mjs <DevTools port> <piece id> [presses=200] [seed=1]
//   FINGERS=1: most presses by touch, on the tools and on the staff, 20 to 270 ms long, some sliding off
//   RELOAD=1: instead of undoing, load the app anew and compare where every note stands
//
// The tablet's port: `adb forward` as tablet.mjs makes it (9229).  Never on the owner's own music.
import { writeFileSync } from "node:fs";
const [port, piece, presses = "200", seed = "1"] = process.argv.slice(2);
if (!port || !piece) throw new Error("node edit-check.mjs <DevTools port> <piece> [presses] [seed]");
const target = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((ok) => (ws.onopen = ok));
let id = 0; const waiting = new Map(), errors = [];
ws.onmessage = (e) => {
  const m = JSON.parse(e.data), w = waiting.get(m.id); if (w) { waiting.delete(m.id); w(m); }
  if (m.method === "Runtime.exceptionThrown") errors.push(m.params.exceptionDetails.exception?.description?.split("\n")[0] ?? m.params.exceptionDetails.text);
};
const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, (m) => (m.error ? no(new Error(m.error.message)) : ok(m.result))); ws.send(JSON.stringify({ id, method, params })); });
const evaluate = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text); return r.result.value; };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (expr, ms = 60000) => { const end = Date.now() + ms; while (!(await evaluate(expr))) { if (Date.now() > end) throw new Error(`timed out: ${expr}`); await sleep(100); } };
const last = [];
let state = Number(seed); const rnd = () => { state = (state * 1103515245 + 12345) % 2147483648; return state / 2147483648; }, pick = (list) => list[Math.floor(rnd() * list.length)];
await send("Runtime.enable");

/** Learn how the app asks its server (its own headers stay in the page), and open the piece. */
const setUp = async () => {
  await evaluate(`(() => { if (window.__own) return; const real = window.fetch; window.__own = null; window.fetch = function (url, init) { const u = String(url?.url ?? url), h = new Headers(init?.headers ?? url?.headers); const at = u.indexOf("/api/"); if (at >= 0 && h.get("Authorization")) window.__own = { base: u.slice(0, at), auth: h.get("Authorization") }; return real.apply(this, arguments); };
    window.__get = async (path) => { const r = await real(window.__own.base + path, { headers: { Authorization: window.__own.auth }, cache: "no-store" }); if (!r.ok) throw new Error(path + " " + r.status); return r; }; })(); true`);
  await evaluate(`location.hash = "#/settings"; true`); await sleep(1500);
  await evaluate(`location.hash = "#/piece/${piece}/edit"; true`);
  await until(`!!document.querySelector(".spot.desk-row .ink:not(.off) g.measure") && !!window.__own`, 90000);
  await sleep(9000);
  await evaluate(`(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); return true; })()`);
};
// What is drawn of each bar: a note as its head, height, sign, dots, flag and stem.
const READ = `(root) => { const nums = (t) => (t?.match(/-?[\\d.]+/g) ?? []).map(Number), at = (el) => /translate\\((-?[\\d.]+)[,\\s]+(-?[\\d.]+)\\)/.exec(el?.getAttribute("data-at") ?? el?.getAttribute("transform") ?? "") ?? [], code = (el) => (el?.getAttribute("data-glyph") ?? (el?.getAttribute("xlink:href") ?? el?.getAttributeNS("http://www.w3.org/1999/xlink", "href") ?? "").replace("#", "")).slice(0, 4);
  const child = (el, c) => [...(el?.children ?? [])].find((o) => o.classList.contains(c)), out = {};
  for (const m of root.querySelectorAll("g.measure")) { const tops = [...m.children].filter((s) => s.classList.contains("staff")).map((s) => [s, nums(s.querySelector("path")?.getAttribute("d"))[1]]), notes = {};
    for (const n of m.querySelectorAll('[id^="n-"]')) { const top = tops.find(([s]) => s.contains(n))?.[1] ?? 0, h = child(n, "notehead")?.firstElementChild ?? n.querySelector("use, [data-glyph]"), holder = n.parentElement.classList.contains("chord") ? n.parentElement : n, stem = child(holder, "stem"), l = nums(stem?.querySelector("path")?.getAttribute("d")), a = child(n, "accid")?.querySelector("use, [data-glyph]"), f = stem?.querySelector(".flag use, .flag [data-glyph]");
      const key = n.id; (notes[key] ??= []).push([code(h), Math.round(+at(h)[2] - top), a ? code(a) : "", f ? code(f) : "", l.length && l[1] !== l[3] ? (l[3] < l[1] ? "up" : "down") : "", child(holder, "dots")?.children.length ?? 0].join(" ")); }
    out[m.id] = { notes, ties: [...m.children].filter((t) => t.classList.contains("tie")).length }; }
  return out; }`;
const SHOWN = `document.querySelector(".spot.desk-row .ink:not(.off)")`;
const version = () => evaluate(`__get("/api/pieces/${piece}").then((r) => r.json()).then((p) => p.current_version_id ?? p.versions.at(-1).id)`);
const file = (v) => evaluate(`__get("/api/versions/${v}/files/score.musicxml").then((r) => r.text())`);
const settled = async () => { await until(`document.querySelector("[data-save-state]")?.dataset.saveState === "Saved" && document.querySelector(".editor")?.dataset.busy === "false"`, 600000); await sleep(2500); await until(`document.querySelector("[data-save-state]")?.dataset.saveState === "Saved" && document.querySelector(".editor")?.dataset.busy === "false"`, 600000); };
let most = 0;          // (a window too small to show music let every press go nowhere, and the run "passed": 2026-12-22)
/** Bars the app shows otherwise than the server draws them. */
async function compare(what) {
  await settled();
  const v = await version();
  const said = await evaluate(`(async () => { const read = ${READ}, mine = read(${SHOWN}), theirs = {}, index = await (await __get("/api/versions/${v}/view/page")).json(), many = index.pages?.length ?? index.pages ?? 1;
    for (let k = 1; k <= many; k++) { const text = await (await __get("/api/versions/${v}/view/page/" + k + ".svg")).text(); Object.assign(theirs, read(new DOMParser().parseFromString(text, "image/svg+xml"))); if (Object.keys(mine).every((m) => theirs[m])) break; }
    const began = window.__began ??= mine, changed = Object.keys(mine).filter((m) => JSON.stringify(mine[m]) !== JSON.stringify(began[m])).length; const out = []; let notes = 0; for (const m in mine) { notes += Object.keys(mine[m].notes).length; if (!theirs[m]) { out.push(m + " is not in the server's drawing"); continue; } if (JSON.stringify(mine[m]) !== JSON.stringify(theirs[m])) { const n = [...new Set([...Object.keys(mine[m].notes), ...Object.keys(theirs[m].notes)])].filter((i) => String(mine[m].notes[i]) !== String(theirs[m].notes[i])).map((i) => i + ": shown " + mine[m].notes[i] + ", held " + theirs[m].notes[i]); out.push(m + " ties " + mine[m].ties + "/" + theirs[m].ties + " " + n.slice(0, 3).join("; ")); } }
    return { bars: Object.keys(mine).length, notes, out, changed }; })()`);
  console.log(`${what}: ${said.bars} bars, ${said.notes} notes shown, ${said.changed} bars changed since the start, ${said.out.length} otherwise than the server's`); for (const o of said.out.slice(0, 6)) console.log("   ", o);
  if (said.out.length) console.log("    pages on the stand:", await evaluate(`JSON.stringify([...document.querySelectorAll(".spot.desk-row .ink")].map((e) => [e.className, getComputedStyle(e).opacity, e.querySelectorAll("g.measure").length]))`), "last presses:", last.slice(-20).join(" "));
  most = Math.max(most, said.changed);
  return said.out.length;
}
const CODE = { ArrowUp: 38, ArrowDown: 40, Delete: 46, Escape: 27 };
const key = async (k, ctrl = false) => { const base = { key: k, code: k.length === 1 && /[a-z]/.test(k) ? `Key${k.toUpperCase()}` : k, windowsVirtualKeyCode: CODE[k] ?? k.toUpperCase().charCodeAt(0), modifiers: ctrl ? 2 : 0 }; await send("Input.dispatchKeyEvent", { type: "keyDown", ...base, ...(!ctrl && k.length === 1 ? { text: k } : {}) }); await send("Input.dispatchKeyEvent", { type: "keyUp", ...base }); };
async function tapNote() {
  const at = await evaluate(`(() => { const all = [...${SHOWN}.querySelectorAll(".notehead")].map((n) => [n.getBoundingClientRect(), n.closest("[id^='n-']")?.id]).filter(([r]) => r.top > 90 && r.bottom < innerHeight - 90 && r.left > 20 && r.right < innerWidth - 20); const r = all[Math.floor(${rnd()} * all.length)]; return r ? [r[0].x + r[0].width / 2, r[0].y + r[0].height / 2, r[1]] : null; })()`);
  if (at) last.push(`tap ${at[2]}`);
  if (at) for (const type of ["mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x: at[0], y: at[1], button: "left", clickCount: 1 });
}
const TOOLS = { ArrowUp: "up", ArrowDown: "down", 3: "16th", 4: "eighth", 5: "quarter", 6: "half", ".": "dot", t: "tie", "+": "sharp", "-": "flat", "=": "natural", x: "head-x" };
/** A finger on something for a while: laid ready as it lands, shown as it lifts, dropped if it slides off. */
async function finger(at, slides = false) {
  await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: at[0], y: at[1] }] });
  await sleep(20 + rnd() * 250);
  if (slides) { for (let k = 1; k < 5; k++) await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [{ x: at[0], y: at[1] - 30 * k }] }); }
  await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
}
/** The press made by touch: false where there is nothing to touch for it. */
async function byFinger(what, ctrl, writing) {
  if (process.env.FINGERS !== "1" || rnd() < 0.3) return false;
  if (writing && /^[a-g]$/.test(what)) {
    const at = await evaluate(`(() => { const all = [...${SHOWN}.querySelectorAll("g.measure g.staff")].map((s) => s.getBoundingClientRect()).filter((r) => r.top > 150 && r.bottom < innerHeight - 260 && r.left > 0 && r.right < innerWidth), r = all[Math.floor(${rnd()} * all.length)]; return r ? [r.left + r.width * (.15 + .75 * ${rnd()}), r.top + r.height * ${rnd()}] : null; })()`);
    if (at) await finger(at);
    return !!at;
  }
  const css = ctrl ? (what === "z" ? '.editor button[aria-label="Undo"]' : '.editor button[aria-label="Redo"]') : TOOLS[what] ? `[data-tool="${TOOLS[what]}"]` : null;
  const at = css && await evaluate(`(() => { const b = document.querySelector(${JSON.stringify(css)}); if (!b || b.disabled) return null; b.scrollIntoView({ block: "nearest", inline: "nearest" }); const r = b.getBoundingClientRect(); return r.width ? [r.left + r.width / 2, r.top + r.height / 2] : null; })()`);
  if (!at) return false;
  await finger(at, rnd() < 0.08);
  fingers += 1;
  return true;
}
let fingers = 0;
const canUndo = () => evaluate(`!document.querySelector('.editor button[aria-label="Undo"]')?.disabled`);

await setUp();
await settled();
await evaluate("delete window.__began");
const start = await version(), before = await file(start);
let wrong = await compare("at the start"), done = 0, writing = false; const kinds = {};
const KEYS = ["ArrowUp", "ArrowUp", "ArrowDown", "ArrowDown", "3", "4", "5", "6", ".", "t", "t", "Delete", "+", "-", "=", ...(process.env.FINGERS === "1" ? ["x"] : [])];
while (done < +presses) {
  for (let k = 0; k < 14 && done < +presses; k++, done++) {
    if (rnd() < 0.3 && !writing) { await tapNote(); await sleep(120); }
    const r = rnd(); let what, ctrl = false;
    if (r < 0.14) { what = "z"; ctrl = true; } else if (r < 0.22) { what = "y"; ctrl = true; } else if (r < 0.27) { what = "n"; writing = !writing; } else what = writing && r < 0.75 ? pick([..."cdefgab"]) : pick(KEYS);
    kinds[ctrl ? `ctrl ${what}` : what] = (kinds[ctrl ? `ctrl ${what}` : what] ?? 0) + 1;
    last.push(ctrl ? `^${what}` : what); if (!(await byFinger(what, ctrl, writing))) await key(what, ctrl); await sleep(40 + rnd() * rnd() * 660);
  }
  if (writing) { await key("n"); writing = false; await sleep(200); }
  wrong += await compare(`${done} presses, saved`);
  // Undone past the save, and the piece left and entered again: the versions the device's editor holds are then
  // not the one it is on (with code that holds one it went on from the wrong one, 2026-12-22).
  if (rnd() < 0.5) {
    // (all of it before the piece is left: its steps can not be undone once it is entered again)
    const leave = rnd() < 0.7;
    for (let k = 0; k < (leave ? 600 : 12) && (await canUndo()); k++) { await key("z", true); await sleep(150); }
    wrong += await compare("undone past the save");
    if (leave) { if ((await file(await version())) !== before) { wrong += 1; console.log("    the file is not the one it began with"); }
      await evaluate(`location.hash = "#/settings"; true`); await sleep(1500); await evaluate(`location.hash = "#/piece/${piece}/edit"; true`); await sleep(5000);
      await evaluate(`(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); return true; })()`); }
  }
}
console.log("pressed", JSON.stringify(kinds), `${fingers} by finger, ${await evaluate(`performance.getEntriesByName("press shown as laid").length`)} shown as laid`);
// Loaded anew, from what is saved: the same page as is on the screen.
const places = `JSON.stringify([...${SHOWN}.querySelectorAll('g.measure [id^="n-"]')].map((n) => { const h = n.querySelector(".notehead > *, use, [data-glyph]"); return n.id + " " + (h?.getAttribute("data-at") ?? h?.getAttribute("transform")); }).sort())`;
const now = JSON.parse(await evaluate(places));
if (process.env.RELOAD) {                              // (the undo steps are gone with it: only on a piece to be thrown away)
  await evaluate("location.reload(); true"); await sleep(4000); await setUp(); await settled();
  const fresh = new Set(JSON.parse(await evaluate(places))), off = now.filter((n) => !fresh.has(n));
  console.log(`loaded anew: ${now.length} notes were shown, ${fresh.size} are, ${off.length} at another place ${off.slice(0, 4).join("; ")}`);
  if (!most) { wrong += 1; console.log("no press changed a bar: nothing was checked (is any music in view?)"); }
  console.log(wrong || off.length || errors.length ? "FAILED" : "passed", errors.join(" | ")); ws.close(); process.exit(wrong || off.length ? 1 : 0);
}
for (let k = 0; k < 600 && (await canUndo()); k++) { await key("z", true); await sleep(rnd() < 0.1 ? 600 : 60); }
wrong += await compare("everything undone");
const end = await version(), after = await file(end), same = after === before;
if (!same && process.env.OUT) { writeFileSync(`${process.env.OUT}-before.xml`, before); writeFileSync(`${process.env.OUT}-after.xml`, after); }
console.log(`the file after everything is undone: ${same ? "the same, to the letter" : `NOT the same (${before.length} and ${after.length} letters)`} (${start === end ? "no version left behind" : "in another version"}); ${now.length} notes were on the page before`);
console.log(errors.length ? `errors in the page: ${[...new Set(errors)].join(" | ")}` : "no error in the page");
if (!most) { wrong += 1; console.log("no press changed a bar: nothing was checked (is any music in view?)"); }
console.log(wrong || !same || errors.length ? "FAILED" : "passed");
ws.close(); process.exit(wrong || !same ? 1 : 0);
