#!/usr/bin/env node
// The owner's tablet over wireless adb: install a build, open a page in the app, run code in its
// WebView, trace it, and take a screenshot, without the owner pressing anything.
//
//   node app/tools/tablet.mjs connect                 find the tablet (scans for adb's port if needed)
//   node app/tools/tablet.mjs install <apk>           install over the app, keeping its data
//   node app/tools/tablet.mjs start                   open the app (and wait for its WebView)
//   node app/tools/tablet.mjs go '#/settings'         set the app's address (hash route)
//   node app/tools/tablet.mjs eval '<js>'             run an expression in the app, print the result
//   node app/tools/tablet.mjs wait '<js>' [s]         poll an expression until truthy (default 600 s)
//   node app/tools/tablet.mjs trace <s> <out.json>    a Chrome trace of the next <s> seconds
//   node app/tools/tablet.mjs shot <out.png>          a screenshot of the screen
//   node app/tools/tablet.mjs profile <js> <out>      a CPU profile of the expression (tools/profile-names.mjs)
//
// The tablet: SHEEETS_TABLET=<ip> (and optionally :port). The app must be a beta built by
// beta.sh, which turns on WebView debugging; a release build has no DevTools socket.
// Pairing (once per PC): Developer options > Wireless debugging > Pair device with pairing code,
// then `adb pair <ip>:<port> <code>`. The connect port changes whenever wireless debugging is
// turned off and on; `connect` finds it again with nmap, since mDNS does not reach this PC.
// From Git Bash, export MSYS_NO_PATHCONV=1 first: it rewrites '#/settings' and '/sdcard/...' as Windows paths.
// Never touches any other adb device (an emulator may be running): every call names the serial.
import { execFileSync } from "node:child_process";
import { writeFileSync, existsSync } from "node:fs";

const ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe";
const NMAP = process.env.NMAP ?? "C:/Program Files (x86)/Nmap/nmap.exe";
const PKG = "io.github.spillebulle.sheeets";
const PORT = Number(process.env.SHEEETS_TABLET_CDP ?? 9229);
const TABLET = process.env.SHEEETS_TABLET;

const adb = (...args) => execFileSync(ADB, args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });

function serial() {
  if (!TABLET) throw new Error("set SHEEETS_TABLET to the tablet's address (ip or ip:port)");
  const ip = TABLET.split(":")[0];
  const online = adb("devices").split("\n").map((l) => l.trim().split(/\s+/))
    .filter(([s, state]) => s?.startsWith(ip + ":") && state === "device").map(([s]) => s);
  if (online.length) return online[0];
  if (TABLET.includes(":") && /connected to/.test(adb("connect", TABLET))) return TABLET;
  if (!existsSync(NMAP)) throw new Error("tablet not connected and nmap is missing to find its port");
  const scan = execFileSync(NMAP, ["-p", "30000-49999", "-T4", "--open", "-n", ip], { encoding: "utf8" });
  for (const [, port] of scan.matchAll(/^(\d+)\/tcp\s+open/gm)) {
    const out = adb("connect", `${ip}:${port}`);
    if (/connected to/.test(out)) return `${ip}:${port}`;
    try { adb("disconnect", `${ip}:${port}`); } catch {}
  }
  throw new Error("no adb port answered: is Wireless debugging on, and is this PC paired?");
}

const sh = (s, ...args) => adb("-s", s, "shell", ...args);

function forward(s) {
  const pid = sh(s, "pidof", PKG).trim();
  if (!pid) throw new Error("the app is not running: `start` it first");
  const sockets = sh(s, "cat", "/proc/net/unix").match(/webview_devtools_remote_\d+/g) ?? [];
  const mine = sockets.find((x) => x.endsWith("_" + pid));
  if (!mine) throw new Error("the app has no DevTools socket: install a beta built by beta.sh");
  adb("-s", s, "forward", `tcp:${PORT}`, `localabstract:${mine}`);
}

async function page(s) {
  forward(s);
  const list = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json();
  const target = list.find((t) => t.type === "page");
  if (!target) throw new Error("no page in the WebView yet");
  return cdp(target.webSocketDebuggerUrl);
}

function cdp(url) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(url);
    let id = 0;
    const waiting = new Map();
    const listeners = new Set();
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.id && waiting.has(m.id)) {
        const { ok, no } = waiting.get(m.id);
        waiting.delete(m.id);
        m.error ? no(new Error(m.error.message)) : ok(m.result);
      } else for (const l of listeners) l(m);
    };
    ws.onerror = () => reject(new Error("could not open the WebView's DevTools"));
    ws.onopen = () => resolve({
      send: (method, params = {}) => new Promise((ok, no) => {
        waiting.set(++id, { ok, no });
        ws.send(JSON.stringify({ id, method, params }));
      }),
      on: (f) => listeners.add(f),
      close: () => ws.close(),
    });
  });
}

async function evaluate(c, expression) {
  const r = await c.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
  return r.result.value;
}

const [cmd, ...rest] = process.argv.slice(2);
const s = serial();
const t0 = Date.now();
const done = (what) => console.error(`${what} (${((Date.now() - t0) / 1000).toFixed(1)} s)`);

if (cmd === "connect") {
  console.log(s, sh(s, "getprop", "ro.product.model").trim());
} else if (cmd === "install") {
  console.log(adb("-s", s, "install", "-r", rest[0]).trim());
  done("installed");
} else if (cmd === "start") {
  sh(s, "am", "start", "-n", `${PKG}/.MainActivity`);
  for (let i = 0; i < 60; i++) {
    try { const c = await page(s); c.close(); break; } catch { await new Promise((r) => setTimeout(r, 500)); }
  }
  done("started");
} else if (cmd === "go") {
  const c = await page(s);
  await evaluate(c, `location.hash = ${JSON.stringify(rest[0].replace(/^#?/, "#"))}; true`);
  c.close();
} else if (cmd === "eval") {
  const c = await page(s);
  const v = await evaluate(c, rest[0]);
  console.log(typeof v === "string" ? v : JSON.stringify(v, null, 2));
  c.close();
} else if (cmd === "wait") {
  const c = await page(s);
  const until = Date.now() + Number(rest[1] ?? 600) * 1000;
  let v;
  while (!(v = await evaluate(c, rest[0])) && Date.now() < until) await new Promise((r) => setTimeout(r, 1000));
  console.log(typeof v === "string" ? v : JSON.stringify(v));
  c.close();
  done(v ? "ready" : "timed out");
  if (!v) process.exit(1);
} else if (cmd === "trace") {
  const c = await page(s);
  const events = [];
  c.on((m) => { if (m.method === "Tracing.dataCollected") events.push(...m.params.value); });
  const finished = new Promise((r) => c.on((m) => { if (m.method === "Tracing.tracingComplete") r(); }));
  await c.send("Tracing.start", {
    transferMode: "ReportEvents",
    traceConfig: {
      includedCategories: ["devtools.timeline", "disabled-by-default-devtools.timeline",
        "disabled-by-default-devtools.timeline.frame", "blink.user_timing", "v8.execute",
        "disabled-by-default-devtools.timeline.stack", "loading", "latencyInfo", "cc", "gpu", "viz",
        // SHEEETS_TRACE_CATS adds more, e.g. disabled-by-default-devtools.timeline.invalidationTracking
        // to see which element and which change made a style recalc (heavy: leave it off for timing).
        ...(process.env.SHEEETS_TRACE_CATS ?? "").split(",").filter(Boolean)],
    },
  });
  console.error(`tracing for ${rest[0]} s`);
  await new Promise((r) => setTimeout(r, Number(rest[0]) * 1000));
  await c.send("Tracing.end");
  await finished;
  writeFileSync(rest[1], JSON.stringify({ traceEvents: events }));
  c.close();
  done(`${events.length} events to ${rest[1]}`);
} else if (cmd === "profile") {
  // A CPU profile (100 µs samples) of one expression run in the app, e.g. a press and two frames:
  // name it with tools/profile-names.mjs <out.cpuprofile> <maps dir>.
  const c = await page(s);
  await c.send("Profiler.enable");
  await c.send("Profiler.setSamplingInterval", { interval: 100 });
  await c.send("Profiler.start");
  const v = await evaluate(c, rest[0]);
  const { profile } = await c.send("Profiler.stop");
  writeFileSync(rest[1], JSON.stringify(profile));
  console.log(typeof v === "string" ? v : JSON.stringify(v));
  c.close();
  done(`profile to ${rest[1]}`);
} else if (cmd === "shot") {
  const png = execFileSync(ADB, ["-s", s, "exec-out", "screencap", "-p"], { maxBuffer: 64 << 20 });
  writeFileSync(rest[0], png);
  done(`screenshot ${rest[0]}`);
} else {
  console.error("commands: connect, install, start, go, eval, wait, trace, profile, shot");
  process.exit(2);
}
process.exit(0);
