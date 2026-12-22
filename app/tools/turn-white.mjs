#!/usr/bin/env node
// Does a page come up white when it is turned to?  On the owner's tablet (a beta build, over adb, see
// tablet.mjs): open a piece in Play, rest, then turn forward every <gap> ms with the pedal's key, and
// record in the page every animation frame whether a page in sight is still white (a waiting sheet, or a
// page with nothing drawn on it yet).  Prints, per turn, how long white was in sight after the press.
//
//   SHEEETS_TABLET=<ip:port> node app/tools/turn-white.mjs <piece id> [turns=8] [gap=1500] [rest=3000] [--cold]
//
// --cold forgets the pages kept on the device first (its IndexedDB "sheeets-drawings"), as for a piece
// never opened on this tablet (stop the app first, `adb shell am force-stop`: `tablet.mjs start` only brings
// a running app to the front, and a second forgetting in one run of the app never answers).  --here makes the pages' pictures on the main thread, the old way, and
// --aside in the worker (`flatpic.ts`); either reloads the app first.  Nothing is written to the server.
// Each turn also says the longest frame after it and the time frames over 50 ms took past 50 ms.
import { execFileSync } from "node:child_process";

const ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe";
const PKG = "io.github.spillebulle.sheeets";
const PORT = Number(process.env.SHEEETS_TABLET_CDP ?? 9229);
const S = process.env.SHEEETS_TABLET;
const args = process.argv.slice(2).filter((a) => !a.startsWith("--"));
const cold = process.argv.includes("--cold");
const pictures = process.argv.includes("--here") ? "here" : process.argv.includes("--aside") ? "aside" : "";
const [piece, turns = "8", gap = "1500", rest = "3000"] = args;
if (!S || !piece) throw new Error("SHEEETS_TABLET=<ip:port> node turn-white.mjs <piece> [turns] [gap] [rest] [--cold]");
const adb = (...a) => execFileSync(ADB, ["-s", S, ...a], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });

const pid = adb("shell", "pidof", PKG).trim();
const sock = (adb("shell", "cat", "/proc/net/unix").match(/webview_devtools_remote_\d+/g) ?? []).find((x) => x.endsWith("_" + pid));
if (!sock) throw new Error("no DevTools socket: start a beta build first");
adb("forward", `tcp:${PORT}`, `localabstract:${sock}`);
const target = (await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json()).find((t) => t.type === "page");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((ok) => (ws.onopen = ok));
// (a socket that closes answers nothing more: say so instead of waiting for ever)
ws.onclose = (e) => { console.error(`the tablet's DevTools socket closed (${e.code} ${e.reason})`); process.exit(2); };
let id = 0; const waiting = new Map();
ws.onmessage = (e) => { const m = JSON.parse(e.data); const w = waiting.get(m.id); if (w) { waiting.delete(m.id); w(m); } };
const evaluate = (expression) => new Promise((ok, no) => {
  waiting.set(++id, (m) => m.error || m.result.exceptionDetails ? no(new Error(JSON.stringify(m.error ?? m.result.exceptionDetails))) : ok(m.result.result.value));
  ws.send(JSON.stringify({ id, method: "Runtime.evaluate", params: { expression, awaitPromise: true, returnByValue: true } }));
});

if (pictures) {
  await evaluate(`(() => { if (${JSON.stringify(pictures)} === "here") localStorage.setItem("sheeets.pictures", "here"); else localStorage.removeItem("sheeets.pictures"); location.reload(); return true; })()`).catch(() => {});
  await new Promise((r) => setTimeout(r, 6000));
}
const script = `(async () => {
  const at = (what) => { window.__white = what; };
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const until = async (f, ms) => { const end = performance.now() + ms; while (!f()) { if (performance.now() > end) return false; await sleep(20); } return true; };
  if (${cold}) await new Promise((r) => { const q = indexedDB.deleteDatabase("sheeets-drawings"); q.onsuccess = q.onerror = q.onblocked = () => r(); setTimeout(r, 3000); });
  at("pages forgotten"); 
  location.hash = "#/settings"; await sleep(800);
  const white = () => [...document.querySelectorAll(".piece .spot.seen")].filter((s) =>
    s.querySelector(".paper.waiting") || s.querySelector(".page[data-drawn='0']") || s.querySelector(".paper .wait") ||
    [...s.querySelectorAll(".paper[data-leaf] > canvas")].some((c) => c.width === 300 && c.height === 150) ||
    (!s.querySelector(".page") && !s.querySelector("img, canvas, svg"))).length;
  const surface = () => document.querySelector(".piece .spot.seen .paper[data-leaf]") ? "original" : "reading";
  const where = () => document.querySelector(".viewer")?.dataset.where ?? "";
  at("settings shown"); 
  const asked = performance.now();
  location.hash = "#/piece/${piece}/play";
  const opened = await until(() => document.querySelector(".piece .spot.seen") && !white(), 60000);
  const firstPage = Math.round(performance.now() - asked);
  at("piece opened"); 
  // from the first page: a piece opens where it was left
  window.dispatchEvent(new KeyboardEvent("keydown", { key: "Home", bubbles: true }));
  await sleep(${Number(rest)});
  const long = [];
  new PerformanceObserver((l) => { for (const e of l.getEntries()) long.push([e.startTime, e.duration]); }).observe({ type: "long-animation-frame" });
  const log = []; let on = true;
  const loop = () => { if (!on) return; log.push([performance.now(), white(), where()]); requestAnimationFrame(loop); };
  requestAnimationFrame(loop);
  at("turning"); 
  const presses = [];
  for (let k = 0; k < ${Number(turns)}; k++) {
    presses.push(performance.now());
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    await sleep(${Number(gap)});
  }
  at("turned"); 
  on = false;
  const out = presses.map((t, k) => {
    const next = presses[k + 1] ?? Infinity;
    const frames = log.filter(([at]) => at >= t && at < next);
    const whiteFrames = frames.filter(([, w]) => w > 0);
    const lastWhite = whiteFrames.at(-1)?.[0];
    const mine = long.filter(([at]) => at >= t && at < next);
    return { turn: k + 1, where: frames.at(-1)?.[2] ?? "", frames: frames.length, whiteFrames: whiteFrames.length,
      longest: Math.round(Math.max(0, ...mine.map(([, d]) => d))), blocking: Math.round(mine.reduce((a, [, d]) => a + Math.max(0, d - 50), 0)),
      whiteUntil: lastWhite === undefined ? 0 : Math.round(lastWhite - t), stillWhite: (frames.at(-1)?.[1] ?? 0) > 0 };
  });
  return { opened, firstPage, out, surface: surface() };
})()`;
const r = await evaluate(script);
console.log(`${r.surface}: first page shown ${r.firstPage} ms after asking${r.opened ? "" : " (timed out)"}${cold ? " (pages forgotten first)" : ""}`);
for (const t of r.out) console.log(`turn ${t.turn} -> ${t.where}: white in sight ${t.whiteFrames} of ${t.frames} frames, last ${t.whiteUntil} ms after the press${t.stillWhite ? ", STILL WHITE" : ""}; longest frame ${t.longest} ms, blocking ${t.blocking} ms`);
ws.close();
process.exit(0);
