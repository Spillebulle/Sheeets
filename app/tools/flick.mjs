#!/usr/bin/env node
// Flicking through the library on the owner's tablet, as fast as a finger can: is every row that passes there, with its text
// and its icons, and does the picture keep the screen's beat?  Read off the screen itself (a recording), not the page: a
// row can be in the document and not painted yet.  Beside it the page's own count, and the frames drawn from a trace.
//   ADB=<adb> SHEEETS_TABLET=<ip:port> node app/tools/flick.mjs <out dir> [--cold] [--flicks 6] [--label name] [--css "<style to try>"] [--js "<file run in the page first>"]
// --do one of: many (twelve flicks each way, each finger landing on the moving list), drag (one finger fast up and down
// without letting go), start (as soon as the first rows are there after a cold start), back (as the library is back from
// the piece given with --piece), sort, search (right after the press), slow (flicks a hand makes, 90 ms).
// Another list: --at "#/piece/<id>/check" --box "<the scrolling element>": then only how long a stretch stood empty at its left.
// A beta build started with tablet.mjs.  It only scrolls; nothing is opened.  Needs ffmpeg.
import { execFileSync, spawn } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
const args = process.argv.slice(2), flag = (n) => { const k = args.indexOf(n); return k >= 0 && !!args.splice(k, 1); }, option = (n, or) => { const k = args.indexOf(n); return k < 0 ? or : args.splice(k, 2)[1]; };
const cold = flag("--cold"), many = +option("--flicks", 6), label = option("--label", "flick"), css = option("--css", ""), js = option("--js", ""), doing = option("--do", ""), piece = option("--piece", ""), where = option("--at", ""), other = option("--box", ""), out = args[0];
if (!out) throw new Error("node app/tools/flick.mjs <out dir>");
mkdirSync(out, { recursive: true });
const PKG = "io.github.spillebulle.sheeets", at = ["-s", process.env.SHEEETS_TABLET], sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const adb = (...a) => execFileSync(process.env.ADB, [...at, ...a], { encoding: "utf8", timeout: 60000, stdio: ["ignore", "pipe", "ignore"] });
let was = -1, send, run, events = [], ended, early = null;
const film = "/sdcard/sheeets-flick.mp4", filming = () => spawn(process.env.ADB, [...at, "shell", "screenrecord", "--bit-rate", "24000000", film]);
async function connect() {
  let pid = ""; for (let k = 0; k < 40 && !pid; k++) { try { pid = adb("shell", "pidof", PKG).trim(); } catch { await sleep(100); } }
  const socket = "webview_devtools_remote_" + pid;
  adb("forward", "tcp:9229", "localabstract:" + socket);
  let target; for (let k = 0; k < 100 && !target; k++) { try { target = (await (await fetch("http://127.0.0.1:9229/json/list")).json()).find((t) => t.type === "page"); } catch { /* not up yet */ } if (!target) await sleep(50); }
  const ws = new WebSocket(target.webSocketDebuggerUrl); await new Promise((ok) => (ws.onopen = ok));
  let id = 0; const waiting = new Map();
  ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.method === "Tracing.dataCollected") events.push(...m.params.value); else if (m.method === "Tracing.tracingComplete") ended?.(); else { waiting.get(m.id)?.(m); waiting.delete(m.id); } };
  send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, (m) => (m.error ? no(new Error(m.error.message)) : ok(m.result))); ws.send(JSON.stringify({ id, method, params })); });
  run = async (x) => { const r = await send("Runtime.evaluate", { expression: x, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result.value; };
}
if (cold || doing === "start") {
  adb("shell", "am", "force-stop", PKG); await sleep(1500);
  if (doing === "start") { early = filming(); await sleep(1200); }
  adb("shell", "am", "start", "-n", `${PKG}/.MainActivity`); await sleep(300); await connect();
  for (let k = 0; k < 400 && !(await run(`!!document.querySelector("[data-piece] .row")`).catch(() => false)); k++) await sleep(25);
  if (doing !== "start") await sleep(1000);
} else { await connect(); await run(`location.hash = ${JSON.stringify(where || "#/")};1`); await sleep(where ? 9000 : 4000); }
await run(`(() => { document.getElementById("abx")?.remove(); const s = document.createElement("style"); s.id = "abx"; s.textContent = ${JSON.stringify(css)}; document.head.append(s); return 1; })()`);
if (js) { console.log("  " + js + ":", await run(readFileSync(js, "utf8"))); await sleep(2000); }
const box = other ? `document.querySelector(${JSON.stringify(other)})` : `document.querySelector("[data-piece]").closest("main")`;
if (!cold && doing !== "start") { await run(`${box}.scrollTop = 0;1`); await sleep(1500); }
const size = JSON.parse(await run(`JSON.stringify({ ratio: devicePixelRatio, top: ${box}.getBoundingClientRect().top + screen.height - innerHeight, bottom: ${box}.getBoundingClientRect().bottom + screen.height - innerHeight, height: ${box}.scrollHeight, rows: document.querySelectorAll("[data-piece]").length, made: document.querySelectorAll("[data-piece] > .row").length,
  ...(${!!other} ? (() => { const r = ${box}.getBoundingClientRect(); return { x: r.left + r.width / 2, icon: [r.right - 60, r.right - 20], title: r.left + 14 }; })() : {
  icon: (() => { const r = document.querySelector("[data-piece] .acts > :last-child").getBoundingClientRect(); return [r.left, r.right]; })(), title: document.querySelector("[data-piece] .title").getBoundingClientRect().left }) })`));
// The screen recorded, then the flicks in one shell: down `many` times, back up as many less one (the page's heading is no row).
const y0 = Math.min(1500, Math.round((size.bottom - 20) * size.ratio)), y1 = Math.max(420, Math.round((size.top + 20) * size.ratio)), x = Math.round((size.x ?? size.title + 40) * size.ratio);   // (over the titles, which are no buttons)
// (at the start there is no time to begin filming after the rows: it is begun before the app is)
const recording = early ?? filming(); if (!early) await sleep(1200);
// `input` short of time sends a finger down and up with no move between: that is a press, however far apart they are.  It
// opened two pieces of the owner's (2026-12-22), so no press on a row does anything while this runs.
await run(`(() => { window.__no = (e) => { if (e.target.closest?.("[data-piece]")) { e.preventDefault(); e.stopImmediatePropagation(); window.__pressed = (window.__pressed || 0) + 1; } }; window.__pressed = 0; addEventListener("click", window.__no, true); return 1; })()`);
const over = new Promise((ok) => (ended = ok));
const tracing = send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { includedCategories: ["devtools.timeline", "cc", "viz", "benchmark", "toplevel"] } });
if (doing !== "start") await tracing;
const flicks = (from, to, n, ms = 45) => Array(n).fill(`input swipe ${x} ${from} ${x} ${to} ${ms}`).join(";");
const click = (what) => run(`(() => { const e = ${what}; const r = e.getBoundingClientRect(); return [(r.left + r.width / 2) * devicePixelRatio, (r.top + r.height / 2 + screen.height - innerHeight) * devicePixelRatio].map(Math.round).join(" "); })()`);
const down = doing === "many" ? 12 : many, ms = doing === "slow" ? 90 : 45;
if (doing === "drag") {
  const X = x / size.ratio, a = y0 / size.ratio, b = y1 / size.ratio, touch = (type, y) => send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x: X, y }] });
  // (sent on their beat, no answer waited for: waited for, 190 moves took 15 s and the drag was a slow one)
  const sent = [], began = performance.now(); let at = 0;
  const then = async (type, y) => { at += 11; const early = at - (performance.now() - began); if (early > 1) await sleep(early); sent.push(touch(type, y)); };
  for (const [from, to] of [[a, b], [a, b], [a, b]]) { await then("touchStart", from); for (let k = 1; k <= 12; k++) await then("touchMove", from + (to - from) * k / 12); await then("touchEnd"); }
  await then("touchStart", (a + b) / 2);
  for (let k = 0; k < 500; k++) await then("touchMove", (a + b) / 2 + (a - b) / 2 * Math.sin(k / 9));
  await then("touchEnd"); await Promise.all(sent);
} else {
  let first = "";
  if (doing === "back") { await run(`location.hash = "#/piece/${piece}/play";1`); await sleep(5000); await run(`location.hash = "#/";1`); for (let k = 0; k < 100 && !(await run(`!!document.querySelector("[data-piece] .row")`)); k++) await sleep(20); await run(`${box}.scrollTop = 0;1`); }
  if (doing === "sort") { was = await run(`[...document.querySelectorAll(".find .seg button")].findIndex((b) => b.classList.contains("on"))`); const spot = await click(`document.querySelector(".find .seg button:not(.on)")`); first = `input tap ${spot};`; }
  if (doing === "search") await run(`(() => { const f = document.querySelector(".search input"); f.value = "e"; f.dispatchEvent(new Event("input", { bubbles: true })); })()`);
  adb("shell", first + flicks(y0, y1, down, ms));
}
await sleep(1200);
const left = await run(`document.querySelector("[data-piece]") ? "" : location.hash`);
if (left && !other) { try { adb("shell", "pkill", "-2", "screenrecord"); } catch { /* as below */ } await new Promise((ok) => (recording.exitCode === null ? recording.on("exit", ok) : ok())); adb("pull", film, `${out}/${label}.mp4`); adb("shell", "rm", film); console.log(`${label} (${doing}): THE LIBRARY WAS LEFT, a flick was taken for a press: ${left.replace(/piece\/[^/]+/, "piece/…")}`); await run(`location.hash = "#/";1`); if (was >= 0) { await sleep(3000); await run(`document.querySelectorAll(".find .seg button")[${was}].click();1`); await sleep(500); } process.exit(1); }
const far = await run(`${box}.scrollTop`);
if (doing !== "drag") adb("shell", flicks(y1, y0, Math.max(1, down - 2), ms)); await sleep(1500);
if (was >= 0) await run(`document.querySelectorAll(".find .seg button")[${was}].click();1`);   // (the order as it was)
if (doing === "search") await run(`(() => { const f = document.querySelector(".search input"); f.value = ""; f.dispatchEvent(new Event("input", { bubbles: true })); })()`);
const back = await run(`${box}.scrollTop`);
await send("Tracing.end"); await over;
await run(`document.getElementById("abx").remove();1`);
const pressed = await run(`(() => { removeEventListener("click", window.__no, true); return window.__pressed; })()`);
if (pressed) console.log(`  (${pressed} flicks came as presses, and were not let through)`);
try { adb("shell", "pkill", "-2", "screenrecord"); } catch { /* it says no for processes that are not ours */ }; await new Promise((ok) => (recording.exitCode === null ? recording.on("exit", ok) : ok())); await sleep(500);
adb("pull", film, `${out}/${label}.mp4`); adb("shell", "rm", film);
writeFileSync(`${out}/${label}.json`, JSON.stringify({ traceEvents: events }));

// Two narrow columns of every frame: the last icon of a row, and the first letters of its title.
const cut = (left, width) => {
  const y = Math.round(size.top * size.ratio) + 4, h = Math.round((size.bottom - size.top) * size.ratio) - 8;
  const raw = execFileSync("ffmpeg", ["-v", "quiet", "-i", `${out}/${label}.mp4`, "-vf", `crop=${width}:${h}:${Math.round(left)}:${y},format=gray`, "-fps_mode", "passthrough", "-f", "rawvideo", "-"], { maxBuffer: 2 ** 31 });
  const frames = [], sharp = []; for (let k = 0; k + width * h <= raw.length; k += width * h) {
    let edges = 0; for (let yy = 0; yy < h; yy++) for (let xx = 1; xx < width; xx++) { const d = Math.abs(raw[k + yy * width + xx] - raw[k + yy * width + xx - 1]); if (d > 60) edges += d; } sharp.push(edges);
    const ink = new Uint8Array(h); let ground = 0; const seen = new Uint32Array(256);
    for (let i = 0; i < width * h; i += 7) seen[raw[k + i]]++; for (let v = 0; v < 256; v++) if (seen[v] > seen[ground]) ground = v;
    for (let yy = 0; yy < h; yy++) { let n = 0; for (let xx = 0; xx < width; xx++) if (Math.abs(raw[k + yy * width + xx] - ground) > 38) n++; ink[yy] = n >= 2 && n < width * .9 ? 1 : 0; }   // (a line right across is a row's edge)
    frames.push(ink);
  }
  return { h, frames, sharp };
};
const middle = (size.icon[0] + size.icon[1]) / 2 * size.ratio;
const icons = cut(middle - 16, 32), titles = cut(size.title * size.ratio, 60);
/** The longest stretch with nothing in it, in px of the screen. */
const gap = (ink) => { let best = 0, now = 0; for (const v of ink) { now = v ? 0 : now + 1; if (now > best) best = now; } return best; };
const ordinary = (all) => { const g = all.slice(0, 1).concat(all.slice(-3)).map(gap).sort((a, b) => a - b); return g[0]; };
function missing(name, { frames }) {
  const calm = ordinary(frames.slice(-12)), gaps = frames.map(gap), pitch = 111;
  const moving = frames.map((f, k) => k > 0 && f.some((v, i) => v !== frames[k - 1][i]));
  // (from the first frame well under the heading)
  const begin = gaps.findIndex((g, k) => other || moving[k] && k > 2 && gaps.slice(k, k + 3).every((n) => n < 260)), rest = gaps.slice(Math.max(0, begin)), lost = rest.map((g) => Math.max(0, Math.round((g - calm - 40) / pitch)));
  console.log(`  ${name}: ${lost.filter((n) => n > 0).length} of ${lost.length} frames with a row or more without, ${Math.max(0, ...lost)} rows at worst (longest empty stretch ${Math.max(...rest)} px, at rest ${calm})`);
  return { gaps, lost };
}
console.log(`${label}${doing ? ` (${doing})` : ""}${cold ? " (1 s after a cold start)" : ""}: ${size.rows} rows, ${size.made} made before; to ${Math.round(far)} of ${size.height} px and back to ${Math.round(back)}`);
if (!other) missing("icons", icons);
missing("titles", titles);
// How long after the list has come to rest its rows are still their pictures: the last frame's sharpness reached.
const when = execFileSync("ffprobe", ["-v", "quiet", "-select_streams", "v", "-show_entries", "frame=pts_time", "-of", "csv=p=0", `${out}/${label}.mp4`], { encoding: "utf8" }).split(/\s+/).map((t) => 1000 * parseFloat(t)).filter((t) => t >= 0);
{ const { frames, sharp } = titles, last = frames.length - 1, same = (a, b) => { let n = 0; for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) n++; return n < a.length * .12; };
  let rest = last; while (rest > 0 && same(frames[rest - 1], frames[last])) rest--;
  let clear = last; while (clear > rest && sharp[clear - 1] > sharp[last] * .93) clear--;
  console.log(`  at rest ${Math.round(when[clear] - when[rest])} ms before its rows were as sharp as they get (at first ${(100 * sharp[rest] / sharp[last]).toFixed(0)} %)`); }
const names = new Map(events.filter((e) => e.name === "thread_name").map((e) => [`${e.pid}.${e.tid}`, e.args.name]));
const draws = events.filter((e) => e.name === "Display::DrawAndSwap" && e.ph !== "E").map((e) => e.ts / 1000).sort((a, b) => a - b);
const between = draws.slice(1).map((t, k) => t - draws[k]).filter((g) => g < 400), beat = [...between].sort((a, b) => a - b)[between.length >> 1];
// (a finger set down stops the flick: nothing moves until it goes on, so nothing is drawn, and that is no frame lost)
const set = events.filter((e) => e.name === "EventDispatch" && e.args?.data?.type === "touchstart").map((e) => e.ts / 1000);
// (and one is lost only where the list went on: after its last move nothing is drawn either)
const places = events.filter((e) => e.name === "ScrollTree::SetScrollOffset" && e.ph !== "E" && e.args.y !== undefined).map((e) => [e.ts / 1000, e.args.y]).sort((a, b) => a[0] - b[0]), placeAt = (t) => { let y = places[0]?.[1] ?? 0; for (const [when, to] of places) { if (when > t) break; y = to; } return y; };
const lost = draws.slice(1).map((t, k) => [draws[k], t]).filter(([a, b]) => b - a < 400 && b - a > 1.5 * beat && !set.some((t) => t > a - 1.5 * beat && t < b + beat / 2) && Math.abs(placeAt(b) - placeAt(a)) > 60).map(([a, b]) => b - a);
const main = events.filter((e) => e.ph === "X" && names.get(`${e.pid}.${e.tid}`) === "CrRendererMain" && /RunTask/.test(e.name)).map((e) => e.dur / 1000);
console.log(`  drawn: ${draws.length} frames, beat ${beat?.toFixed(1)} ms, ${between.reduce((n, g) => n + Math.max(0, Math.round(g / beat) - 1), 0)} dropped in all, longest wait ${Math.max(...between).toFixed(0)} ms; ${lost.reduce((n, g) => n + Math.round(g / beat) - 1, 0)} of them with the list moving${lost.length ? ` (longest ${Math.max(...lost).toFixed(0)} ms)` : ""}; page's thread: ${main.reduce((a, b) => a + b, 0).toFixed(0)} ms in all, longest task ${Math.max(...main).toFixed(0)} ms`);
process.exit(0);
