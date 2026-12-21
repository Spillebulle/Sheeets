#!/usr/bin/env node
// How soon each press shows something on the owner's tablet (a beta build, over adb: see tablet.mjs).
// The owner's rule (2026-12-21): a reaction on the next 90 Hz frame where possible, the second at the latest.
// Each control is touched as a finger does (down, held 60 ms, up).  In the page: when the touch arrived
// (the event's own time stamp), the first frame after it in which something had changed (the document,
// or how the touched control or a parent of it is styled), and the browser's own time to the next paint.
// "down" counts from the finger landing, "up" from it lifting: a reaction to either is a reaction, and the
// one from landing is what is felt.  What the screen itself adds after the frame is not in it.
// The touches come through DevTools, so the time from the glass to the browser is not in it either.
//
//   SHEEETS_TABLET=<ip:port> node app/tools/tablet-react.mjs <steps.json> [rounds=5] [out.json]
//
// steps.json: [{ "name", "go"?: "#/route", "wait"?: "<js until truthy>", "tap"?: "<css selector>", "nth"?: 0,
//   "key"?: "ArrowRight", "at"?: [0..1, 0..1], "after"?: ms, "settle"?: ms }].  Presses nothing but what it is told.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";

const ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe", PKG = "io.github.spillebulle.sheeets";
const PORT = Number(process.env.SHEEETS_TABLET_CDP ?? 9229), S = process.env.SHEEETS_TABLET;
const [file, rounds = "5", out] = process.argv.slice(2);
if (!S || !file) throw new Error("SHEEETS_TABLET=<ip:port> node tablet-react.mjs <steps.json> [rounds] [out.json]");
const steps = JSON.parse(readFileSync(file, "utf8"));
const adb = (...a) => execFileSync(ADB, ["-s", S, ...a], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const pid = adb("shell", "pidof", PKG).trim();
const sock = (adb("shell", "cat", "/proc/net/unix").match(/webview_devtools_remote_\d+/g) ?? []).find((x) => x.endsWith("_" + pid));
if (!pid || !sock) throw new Error("no DevTools socket: start a beta build first");
adb("forward", `tcp:${PORT}`, `localabstract:${sock}`);
const target = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
let id = 0; const waiting = new Map();
ws.onmessage = (e) => { const m = JSON.parse(e.data), w = waiting.get(m.id); if (w) { waiting.delete(m.id); m.error ? w.no(new Error(m.error.message)) : w.ok(m.result); } };
const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, { ok, no }); ws.send(JSON.stringify({ id, method, params })); });
const evaluate = async (expression) => {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
  return r.result.value;
};

// Runs in the page.
const watcher = `(() => {
  if (window.__react) return true;
  const R = window.__react = { on: false };
  const LOOK = ["backgroundColor", "color", "opacity", "transform", "boxShadow", "borderColor", "filter", "outlineColor"];
  const chain = (el) => { const all = []; for (let e = el, k = 0; e && e.nodeType === 1 && k < 5; e = e.parentElement, k++) all.push(e); return all; };
  const look = (els) => els.map((e) => { const s = getComputedStyle(e), b = getComputedStyle(e, "::before"), a = getComputedStyle(e, "::after"); return LOOK.map((k) => s[k]).join() + b.opacity + b.backgroundColor + a.opacity + a.backgroundColor; }).join("|");
  const mo = new MutationObserver((list) => {
    if (!R.on || R.changed) return;
    // the finger's own focus and hidden bookkeeping are not a reaction: something in sight is
    for (const m of list) { const e = m.target.nodeType === 1 ? m.target : m.target.parentElement; if (!e || !e.isConnected || e.closest("head")) continue;
      const b = e.getBoundingClientRect(); if (b.width && b.height && b.bottom > 0 && b.top < innerHeight && b.right > 0 && b.left < innerWidth) { R.changed = m.type + ":" + (m.attributeName ?? "") + ":" + e.tagName.toLowerCase() + "." + String(e.className?.baseVal ?? e.className).slice(0, 30); return; } }
  });
  mo.observe(document, { subtree: true, childList: true, characterData: true, attributes: true });
  new PerformanceObserver((l) => { for (const e of l.getEntries()) if (R.on) (R.paints ??= []).push([e.name, Math.round(e.startTime), e.duration, Math.round(e.processingStart - e.startTime), Math.round(e.processingEnd - e.processingStart)]); }).observe({ type: "event", durationThreshold: 16 });
  R.arm = (x, y, key) => {
    const el = key ? document.body : document.elementFromPoint(x, y);
    const els = chain(el), before = key ? "" : look(els);
    Object.assign(R, { on: true, changed: "", paints: [], down: 0, up: 0, seen: 0, frames: 0, longest: 0, by: "" });
    const first = (e) => { if (!R.down) R.down = e.timeStamp; }, last = (e) => { if (!R.up) R.up = e.timeStamp; };
    const D = key ? ["keydown"] : ["pointerdown"], U = key ? ["keyup"] : ["pointerup"];
    for (const n of D) addEventListener(n, first, { capture: true, once: true });
    for (const n of U) addEventListener(n, last, { capture: true, once: true });
    let prev = 0;
    const frame = (t) => {
      if (!R.on) return;
      if (R.down) {
        if (prev) R.longest = Math.max(R.longest, t - prev);
        prev = t;
        if (!R.seen) {
          R.frames++;
          const styled = !key && els[0]?.isConnected && look(els) !== before;
          // looked at after this frame's own work, so what a frame callback did is in it
          const ch = new MessageChannel(); ch.port1.onmessage = () => { if (!R.seen && (R.changed || styled)) { R.seen = performance.now(); R.by = R.changed || "style"; } }; ch.port2.postMessage(0);
        }
      }
      requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
    return el ? el.tagName.toLowerCase() + "." + String(el.className?.baseVal ?? el.className).slice(0, 30) : "nothing";
  };
  R.read = () => { R.on = false; const r = (v) => Math.round(v * 10) / 10;
    return { down: R.down ? r((R.seen || NaN) - R.down) : null, up: R.up ? r((R.seen || NaN) - R.up) : null, by: R.by, frames: R.frames, longest: r(R.longest),
      paint: R.paints.filter((p) => /pointerdown|pointerup|click|key/.test(p[0])) }; };
  return true;
})()`;

const results = {};
for (let round = 0; round < Number(rounds); round++) for (const step of steps) {
  try {
    if (step.go) await evaluate(`location.hash = ${JSON.stringify(step.go)}; true`);
    if (step.run) await evaluate(step.run);
    if (step.wait) { const until = Date.now() + 20000; while (!(await evaluate(step.wait))) { if (Date.now() > until) throw new Error("never ready"); await sleep(50); } }
    await sleep(step.settle ?? 1200);
    if (!step.tap && !step.key && !step.at) continue;
    await evaluate(watcher);
    let hit;
    if (step.key) {
      await evaluate("__react.arm(0,0,true)");
      await send("Input.dispatchKeyEvent", { type: "rawKeyDown", key: step.key, code: step.key, windowsVirtualKeyCode: step.code ?? 39 });
      await sleep(60); await send("Input.dispatchKeyEvent", { type: "keyUp", key: step.key, code: step.key, windowsVirtualKeyCode: step.code ?? 39 });
    } else {
      const where = await evaluate(step.at ? `({ x: innerWidth * ${step.at[0]}, y: innerHeight * ${step.at[1]} })` : `(() => {
        const e = [...document.querySelectorAll(${JSON.stringify(step.tap)})].filter((e) => { const b = e.getBoundingClientRect(); return b.width && b.top >= 0 && b.bottom <= innerHeight && !e.disabled; })[${step.nth ?? 0}];
        if (!e) return null; const b = e.getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; })()`);
      if (!where) throw new Error("not on the screen");
      hit = await evaluate(`__react.arm(${where.x}, ${where.y})`);
      await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [where] });
      await sleep(60); await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
    }
    await sleep(step.after ?? 900);
    const got = await evaluate("__react.read()");
    (results[step.name] ??= []).push({ ...got, hit });
  } catch (error) { (results[step.name] ??= []).push({ failed: String(error.message).slice(0, 90) }); }
}
const mid = (v) => { const s = [...v].sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : NaN; };
const pad = (v, n) => String(v).padStart(n);
console.log(`${"press".padEnd(34)}${pad("landing: median", 16)}${pad("worst", 8)}${pad("lifting", 9)}${pad("longest frame", 15)}  what`);
for (const [name, all] of Object.entries(results)) {
  const ok = all.filter((r) => !r.failed && Number.isFinite(r.down)), none = all.filter((r) => !r.failed && !Number.isFinite(r.down)).length, bad = all.filter((r) => r.failed);
  if (ok.length) console.log(`${name.padEnd(34)}${pad(Math.round(mid(ok.map((r) => r.down))), 16)}${pad(Math.round(Math.max(...ok.map((r) => r.down))), 8)}${pad(Math.round(mid(ok.map((r) => r.up ?? NaN))), 9)}${pad(Math.round(Math.max(...ok.map((r) => r.longest))), 15)}  ${ok[0].by}${none ? `  (${none} showed nothing)` : ""}`);
  else console.log(`${name.padEnd(34)}  ${none ? `nothing seen in ${none}` : ""} ${bad[0]?.failed ?? ""}`);
}
if (out) writeFileSync(out, JSON.stringify(results, null, 1));
ws.close(); process.exit(0);
