#!/usr/bin/env node
// Pages turned at a set rate with real touches: is a page ever shown that is not there yet?
//
//   node app/tools/turn-rate.mjs <address> [--rate 4] [--rest 2000] [--turns n] [--back] [--forget none|pictures|pages]
//        [--port 9229] [--keys] [--jump] [--tag x] [--cpu n] [--verbose]
//
// <address>: piece/<id>, or play/<id> for a set list (made-up music only).  The app is loaded anew at its library, the piece opened from
// its first page, left alone <rest> ms from its first page's coming, and then turned <rate> times a second to the end, and with
// --back to the beginning again.  On the tablet the touches are Android's own (SHEEETS_TABLET, ADB: as tablet.mjs, which
// `start`s the app first), on port 9229 alone; on any other --port, DevTools' touches in the browser there (an Edge begun with
// --remote-debugging-port, slowed with --cpu n).
//
// After every frame is drawn it is asked, of every page with any part in sight (one sliding in is): is it a placeholder (its
// music not here), or a page with nothing drawn on it?  Printed: how many frames had one, and each time how long it lasted.
//
// --library <ms>: that long in the library first, where the app gets pages ready by itself (from 25 s after its start).
// --profile <out.cpuprofile>: what the main thread did while turning (name it with profile-names.mjs).
// --keys: with the pedal's keys (Page Down and Page Up) instead of taps.
//
// --forget pages: this address's pieces' pages are let go from the device first (no others), so every one comes from the
// server; pictures: only the pictures kept of them (of every piece on the device, unless --versions names whose).  --film <out.mp4>: on the tablet, the screen itself is
// recorded and every frame of it asked whether the page has music on it (ffmpeg): what is asked of the page cannot see a picture not
// painted yet.  Recording costs the tablet some: not for timing.  --jump: to the last page and back instead of turning.
import { execFileSync, spawn } from "node:child_process";
import { writeFileSync } from "node:fs";

const args = process.argv.slice(2);
const option = (name, or) => { const k = args.indexOf(name); return k < 0 ? or : args.splice(k, 2)[1]; };
const flag = (name) => { const k = args.indexOf(name); if (k >= 0) args.splice(k, 1); return k >= 0; };
const rate = +option("--rate", 4), rest = +option("--rest", 2000), most = +option("--turns", 0), port = +option("--port", 9229), forget = option("--forget", "none"),
  tag = option("--tag", ""), cpu = +option("--cpu", 0), library = +option("--library", 0), back = flag("--back"), jump = flag("--jump"), keys = flag("--keys"), film = option("--film", ""), profile = option("--profile", ""), verbose = flag("--verbose");
const [address] = args;
if (!/^(piece|play)\/[\w-]+$/.test(address ?? "")) throw new Error("node tools/turn-rate.mjs piece/<id> | play/<set list id> [--rate 4] ...");
// (the tablet only on its own port: with SHEEETS_TABLET set in the shell, a run against a browser once tapped the tablet)
const S = port === 9229 ? process.env.SHEEETS_TABLET : "", ADB = process.env.ADB, sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const target = (await (await fetch(`http://localhost:${port}/json/list`)).json()).find((t) => t.type === "page");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((ok) => (ws.onopen = ok));
let id = 0; const waiting = new Map();
ws.onmessage = (e) => { const m = JSON.parse(e.data), w = waiting.get(m.id); if (w) { waiting.delete(m.id); w(m); } };
ws.onclose = () => { console.error("the app's DevTools socket closed"); process.exit(2); };
const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, (m) => (m.error ? no(new Error(m.error.message)) : ok(m.result))); ws.send(JSON.stringify({ id, method, params })); });
const ev = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text); return r.result.value; };
const until = async (x, ms, what) => { const end = Date.now() + ms; while (!(await ev(x).catch(() => false))) { if (Date.now() > end) throw new Error(`waited ${ms} ms for ${what}`); await sleep(60); } };

const PAGE = `(() => {
  // What is in sight, once the frame is drawn: [placeholder or blank, which page, what].
  const see = () => { let bad = "", page = "", w = innerWidth, h = innerHeight;
    for (const s of document.querySelectorAll(".piece .spot[data-screen]")) { const r = s.getBoundingClientRect();
      if (r.right <= 1 || r.left >= w - 1 || r.bottom <= 1 || r.top >= h - 1 || !r.width) continue;
      const p = s.querySelector(".page, .paper"), mid = r.left < w / 2 && r.right > w / 2; if (mid || !page) page = s.dataset.leaf;
      if (!p) { if (!s.firstElementChild) bad = bad || "nothing"; continue; }
      if (p.classList.contains("waiting")) { if (p.dataset.music !== "whole") bad = p.querySelector("canvas, img") ? bad || "small" : "placeholder"; }
      else if (p.dataset.drawn === "0") { if (p.querySelector('canvas.ink[width="200"]')) bad = bad || "small"; else bad = "blank"; }
      if (p.querySelector('.drawn[data-whole="0"]')) o.unmarked = (o.unmarked ?? 0) + 1;
    } return [bad, page]; };
  const o = window.__rate = { frames: [], ups: [], long: [], on: true };
  const c = new MessageChannel();
  c.port1.onmessage = () => { if (o.on) o.frames.push([Math.round(performance.now()), ...see()]); };
  const tick = () => { if (!o.on) return; c.port2.postMessage(0); requestAnimationFrame(tick); };
  requestAnimationFrame(tick);
  addEventListener("${keys ? "keyup" : "pointerup"}", (e) => { if (o.on) o.ups.push(Math.round(e.timeStamp)); }, true);
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) o.long.push([Math.round(e.startTime), Math.round(e.duration)]); }).observe({ type: "long-animation-frame" }); } catch {}
  return true; })()`;

// The library first, then the pieces let go of where that is wanted, and the app loaded anew.
await ev(`location.hash = "#/"; true`); await sleep(1500);
const toFirst = async () => { if (address.startsWith("piece/")) await ev(`(() => { const k = "sheeets.view.${address.slice(6)}", was = JSON.parse(localStorage.getItem(k) ?? "null"); localStorage.setItem(k, JSON.stringify({ hidden: [], ...(was ?? {}), surface: "score", page: 1, bar: null })); return true; })()`); };
await toFirst();
const versions = (option("--versions", "") || "").split(",").filter(Boolean);
if (forget === "pictures" && versions.length) {
  // (only these versions': found by what the device calls their drawings)
  console.log("let go:", await ev(`(async () => { const open = (n) => new Promise((ok, no) => { const q = indexedDB.open(n); q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); }), of = (q) => new Promise((ok) => { q.onsuccess = () => ok(q.result); });
    const d = await open("sheeets-drawings"), p = await open("sheeets-pictures"), meta = d.transaction("meta", "readwrite").objectStore("meta"), ids = []; let n = 0;
    for (const k of await of(meta.getAllKeys())) if (${JSON.stringify(versions)}.some((v) => String(k).startsWith(v))) { const m = await of(meta.get(k)); if (m.id) ids.push(m.id); delete m.glance; await of(meta.put(m, k)); }
    const t = p.transaction(["glances", "pictures", "meta"], "readwrite"); for (const id of ids) { const g = await of(t.objectStore("glances").get(id)); for (const name of Object.values(g?.names ?? {})) { t.objectStore("pictures").delete(name); t.objectStore("meta").delete(name); n++; } t.objectStore("glances").delete(id); }
    await new Promise((ok) => { t.oncomplete = ok; }); d.close(); p.close(); return ids.length + " pages, " + n + " pictures"; })()`));
} else if (forget !== "none") {
  if (forget === "pages" && !versions.length) throw new Error("--forget pages wants --versions <version id,...>: only theirs are let go");
  console.log("let go:", await ev(`(async () => { const out = {}; for (const { name } of await indexedDB.databases()) { if (name !== "sheeets-pictures" && !(name === "sheeets-drawings" && ${forget === "pages"})) continue;
    const db = await new Promise((ok, no) => { const q = indexedDB.open(name); q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); });
    for (const store of db.objectStoreNames) { const s = db.transaction(store, "readwrite").objectStore(store), keys = await new Promise((ok) => { const q = s.getAllKeys(); q.onsuccess = () => ok(q.result); }); let n = 0;
      for (const k of keys) if (name === "sheeets-pictures" || ${JSON.stringify(versions)}.some((v) => String(k).startsWith(v))) { db.transaction(store, "readwrite").objectStore(store).delete(k); n++; } out[name + "/" + store] = n; } db.close(); }
    // (and what says their small pictures were made)
    { const db = await new Promise((ok, no) => { const q = indexedDB.open("sheeets-drawings"); q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); });
      if (db.objectStoreNames.contains("meta")) { const s = db.transaction("meta", "readwrite").objectStore("meta"); await new Promise((ok) => { const q = s.openCursor(); q.onsuccess = () => { const c = q.result; if (!c) return ok(); if (c.value.glance) { delete c.value.glance; c.update(c.value); } c.continue(); }; }); } db.close(); } return JSON.stringify(out); })()`));
}
await ev(`setTimeout(() => location.reload(), 50); true`); await sleep(2500);
await until(`!!document.querySelector("[data-piece], .library, main")`, 30000, "the library");
await sleep(library || (forget === "none" ? 2500 : 800));
await toFirst();          // (written again as the piece was left, by an app slow to do it)
if (cpu) await send("Emulation.setCPUThrottlingRate", { rate: cpu });
if (!S) await send("Page.bringToFront");
await ev(PAGE);
await ev(`window.__asked = performance.now(); location.hash = "#/${address}/${address.startsWith("play/") ? 0 : "play"}"; true`);
await until(`(() => { const f = __rate.frames.at(-1); return document.querySelector(".piece .spot.seen") && f && !f[1] && f[2] !== ""; })()`, 60000, "the first page");
const opened = await ev(`Math.round(performance.now() - __asked)`);
await sleep(rest);
const count = most || await ev(`(() => { const t = document.querySelector(".piece")?.textContent.match(/(\\d+) (?:of|\\/) (\\d+)/); return t ? +t[2] - 1 : 0; })()`) || 14;
const box = await ev(`JSON.stringify([innerWidth, innerHeight, devicePixelRatio])`).then(JSON.parse), dpr = box[2];
const gap = 1000 / rate, way = async (n, x) => {
  if (S) { const at = `${Math.round(x * box[0] * dpr)} ${Math.round(0.55 * box[1] * dpr)}`;
    execFileSync(ADB, ["-s", S, "shell", `n=0; while [ $n -lt ${n} ]; do input ${keys ? `keyevent ${x > 0.5 ? 93 : 92}` : `tap ${at}`} & sleep ${(gap / 1000).toFixed(3)}; n=$((n+1)); done; wait`], { encoding: "utf8", timeout: 170000 }); return; }
  const began = performance.now();
  for (let k = 0; k < n; k++) { const t = began + k * gap; await sleep(Math.max(0, t - performance.now()));
    if (keys) { const key = x > 0.5 ? { key: "PageDown", code: "PageDown", windowsVirtualKeyCode: 34 } : { key: "PageUp", code: "PageUp", windowsVirtualKeyCode: 33 };
      void send("Input.dispatchKeyEvent", { type: "keyDown", ...key }); void send("Input.dispatchKeyEvent", { type: "keyUp", ...key }); continue; }
    const p = { x: x * box[0], y: 0.55 * box[1] }; void send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [p] }).catch((e) => console.log(e.message)); await sleep(30); void send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); }
};
const FILM = "/sdcard/sheeets-turns.mp4", recording = S && film ? spawn(ADB, ["-s", S, "shell", "screenrecord", "--bit-rate", "16000000", FILM]) : null;
if (recording) await sleep(1500);
const from = await ev(`Math.round(performance.now())`);
if (profile) { await send("Profiler.enable"); await send("Profiler.setSamplingInterval", { interval: 200 }); await send("Profiler.start"); }
// --jump: the last page and the first again by the End and Home keys, twice, a second and a half apart.
if (jump) for (const [key, code, at] of [["End", 35, 123], ["Home", 36, 122], ["End", 35, 123], ["Home", 36, 122]]) {
  if (S) execFileSync(ADB, ["-s", S, "shell", `input keyevent ${at}`], { timeout: 20000 });
  else for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key, code: key, windowsVirtualKeyCode: code });
  await sleep(1500);
} else await way(count, 0.92);
if (back && !jump) { await sleep(gap); await way(count, 0.08); }
if (profile) writeFileSync(profile, JSON.stringify((await send("Profiler.stop")).profile));
await sleep(1500);
if (recording) {
  try { execFileSync(ADB, ["-s", S, "shell", "pkill", "-2", "screenrecord"]); } catch { /* it says no for processes that are not ours */ }
  await new Promise((ok) => (recording.exitCode === null ? recording.on("exit", ok) : ok())); await sleep(500);
  execFileSync(ADB, ["-s", S, "pull", FILM, film]); execFileSync(ADB, ["-s", S, "shell", "rm", FILM]);
}
const got = JSON.parse(await ev(`(() => { __rate.on = false; return JSON.stringify(__rate); })()`));
if (cpu) await send("Emulation.setCPUThrottlingRate", { rate: 1 });
const frames = got.frames.filter((f) => f[0] >= from), ups = got.ups.filter((t) => t >= from), runs = [];
frames.forEach((f, k) => { if (!f[1] || f[1] === "small") return; const last = runs.at(-1), end = frames[k + 1]?.[0] ?? f[0]; if (last && last.k === k - 1 && last.leaf === f[2]) { last.k = k; last.ms = end - last.at; last.frames++; } else runs.push({ k, at: f[0], ms: end - f[0], frames: 1, leaf: f[2], what: f[1] }); });
// How each page turned to began: its first frame whole, small, or without its music.
const firsts = {}; frames.forEach((f, k) => { if (k && frames[k - 1][2] !== f[2]) { const what = f[1] || "whole"; firsts[what] = (firsts[what] ?? 0) + 1; } });
const small = frames.filter((f) => f[1] === "small").length, seen = []; for (const f of frames) if (f[2] !== seen.at(-1)) seen.push(f[2]);
const gaps = ups.slice(1).map((t, k) => t - ups[k]).sort((a, b) => a - b), long = got.long.filter(([t]) => t >= from).map(([, d]) => d).sort((a, b) => a - b);
console.log(`${tag ? tag + ": " : ""}first page ${opened} ms, then ${rest} ms rest; ${ups.length} taps, one every ${gaps[gaps.length >> 1]} ms (${gaps[0]}-${gaps.at(-1)}); ${frames.length} frames in ${frames.at(-1)[0] - frames[0][0]} ms`);
console.log(`  not there yet: ${runs.reduce((n, r) => n + r.frames, 0)} frames, ${runs.length} times, ${runs.reduce((n, r) => n + r.ms, 0)} ms in all, longest ${Math.max(0, ...runs.map((r) => r.ms))} ms; ${small} frames with a small picture; ${got.unmarked ?? 0} with markings still being painted`);
console.log(`  first frame of each page: ${JSON.stringify(firsts)}`);
console.log(`  long frames (over 50 ms): ${long.length}, longest ${long.at(-1) ?? 0} ms; ended on leaf ${frames.at(-1)[2]}; pages in order ${seen.join(" ")}`);
if (verbose) for (const r of runs) console.log(`    leaf ${r.leaf}: ${r.what} for ${r.ms} ms, ${r.at - from} ms in`);
if (recording) {
  // The middle of the page, a quarter of the size: how much of it is neither its commonest shade nor near it.
  const w = 240, h = 360, raw = execFileSync("ffmpeg", ["-v", "quiet", "-i", film, "-vf", `crop=iw*0.8:ih*0.75:iw*0.1:ih*0.12,scale=${w}:${h},format=gray`, "-fps_mode", "passthrough", "-f", "rawvideo", "-"], { maxBuffer: 2 ** 31 });
  const ink = []; for (let at = 0; at + w * h <= raw.length; at += w * h) { const f = raw.subarray(at, at + w * h), n = new Array(256).fill(0); for (const v of f) n[v]++; const paper = n.indexOf(Math.max(...n)); let on = 0; n.forEach((k, v) => { if (Math.abs(v - paper) > 24) on += k; }); ink.push(on / (w * h)); }
  const usual = [...ink].sort((a, b) => a - b)[ink.length >> 1], empty = ink.filter((v) => v < usual * 0.25);
  console.log(`  the screen's own frames: ${ink.length}, music on ${(usual * 100).toFixed(1)} % of the page as a rule, least ${(Math.min(...ink) * 100).toFixed(1)} %; ${empty.length} with less than a quarter of it`);
}
ws.close(); process.exit(0);
