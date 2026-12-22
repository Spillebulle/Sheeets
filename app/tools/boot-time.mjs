#!/usr/bin/env node
// How long the app takes from a cold start to the library on the owner's tablet, measured from outside:
// the app is stopped, started with `am start -W`, and the WebView is asked every 40 ms (through its
// DevTools, so the app needs a beta build) how many library rows it shows. Afterwards the page's own
// timeline is read: navigation, first paint, and when each request of the boot was made and answered.
//
//   SHEEETS_TABLET=<ip:port> node app/tools/boot-time.mjs [rounds=5] [out.json]
//
// Times are milliseconds from the WebView's navigation start (performance.now), and `launch` is
// Android's own TotalTime for the activity. Nothing in the app is changed or pressed.
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";

const ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe";
const PKG = "io.github.spillebulle.sheeets";
const PORT = Number(process.env.SHEEETS_TABLET_CDP ?? 9229);
const S = process.env.SHEEETS_TABLET;
if (!S) throw new Error("set SHEEETS_TABLET=<ip:port>");
const adb = (...a) => execFileSync(ADB, ["-s", S, ...a], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function forward() {
  const pid = adb("shell", "pidof", PKG).trim();
  if (!pid) return false;
  const mine = (adb("shell", "cat", "/proc/net/unix").match(/webview_devtools_remote_\d+/g) ?? []).find((x) => x.endsWith("_" + pid));
  if (!mine) return false;
  adb("forward", `tcp:${PORT}`, `localabstract:${mine}`);
  return true;
}

async function connect() {
  const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  const t = list.find((x) => x.type === "page");
  if (!t) throw new Error("no page");
  const ws = new WebSocket(t.webSocketDebuggerUrl);
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = () => no(new Error("ws")); });
  let id = 0; const waiting = new Map();
  ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { const w = waiting.get(m.id); waiting.delete(m.id); m.error ? w.no(new Error(m.error.message)) : w.ok(m.result); } };
  const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, { ok, no }); ws.send(JSON.stringify({ id, method, params })); });
  const evaluate = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text);
    return r.result.value;
  };
  return { evaluate, close: () => ws.close() };
}

const PROBE = `(() => ({ t: performance.now(), rows: document.querySelectorAll("[data-piece] > .row").length,
  app: !!document.querySelector("#app > *"), hash: location.hash }))()`;

const TIMELINE = `(() => {
  const nav = performance.getEntriesByType("navigation")[0];
  const paint = Object.fromEntries(performance.getEntriesByType("paint").map((p) => [p.name, Math.round(p.startTime)]));
  const res = performance.getEntriesByType("resource").filter((r) => r.startTime < 15000).map((r) => ({
    url: r.name.replace(location.origin, "").replace(/^https?:\\/\\/[^/]+/, ""), start: Math.round(r.startTime),
    end: Math.round(r.responseEnd), size: r.transferSize, kind: r.initiatorType }));
  const marks = performance.getEntriesByType("mark").map((m) => [m.name, Math.round(m.startTime)]);
  return { nav: nav && { dcl: Math.round(nav.domContentLoadedEventEnd), load: Math.round(nav.loadEventEnd), type: nav.type }, paint, res, marks };
})()`;

async function round() {
  adb("shell", "am", "force-stop", PKG);
  await sleep(1500);
  const out = adb("shell", "am", "start", "-W", "-n", `${PKG}/.MainActivity`);
  const launch = Number(out.match(/TotalTime:\s*(\d+)/)?.[1] ?? NaN);
  let c;
  for (let i = 0; i < 200 && !c; i++) { try { if (forward()) c = await connect(); } catch {} if (!c) await sleep(50); }
  if (!c) throw new Error("no DevTools: is a beta installed?");
  const seen = [];
  let first = null, all = null, steady = 0, last = -1;
  const until = Date.now() + 20000;
  while (Date.now() < until) {
    const p = await c.evaluate(PROBE);
    seen.push(p);
    if (p.app && first === null && p.rows > 0) first = p;
    if (first) { if (p.rows === last) steady++; else steady = 0; last = p.rows; if (steady >= 15) { all = seen.find((q) => q.rows === p.rows); break; } }
    await sleep(40);
  }
  await sleep(500);
  const timeline = await c.evaluate(TIMELINE);
  c.close();
  const appShown = seen.find((p) => p.app)?.t ?? null;
  return { launch, connectedAt: Math.round(seen[0]?.t), appShown: appShown && Math.round(appShown),
    firstRows: first && Math.round(first.t), firstCount: first?.rows, allRows: all && Math.round(all.t), allCount: all?.rows, timeline };
}

const rounds = Number(process.argv[2] ?? 5);
const results = [];
for (let i = 0; i < rounds; i++) {
  const r = await round();
  results.push(r);
  console.log(`round ${i + 1}: launch ${r.launch} ms; connected ${r.connectedAt}; app ${r.appShown}; first rows ${r.firstRows} (${r.firstCount}); all ${r.allRows} (${r.allCount}); fcp ${r.timeline.paint["first-contentful-paint"]}`);
}
const med = (k) => { const v = results.map((r) => r[k]).filter((x) => typeof x === "number").sort((a, b) => a - b); return v[Math.floor(v.length / 2)]; };
console.log(`median: launch ${med("launch")}, app ${med("appShown")}, first rows ${med("firstRows")}, all rows ${med("allRows")}`);
const r0 = results.at(-1);
for (const x of r0.timeline.res) if (/\/api\/|\.js|\.css|\.ttf|\.wasm|\.zip/.test(x.url)) console.log(`  ${String(x.start).padStart(6)} -> ${String(x.end).padStart(6)}  ${x.url.slice(0, 80)}`);
if (process.argv[3]) writeFileSync(process.argv[3], JSON.stringify(results, null, 2));
process.exit(0);
