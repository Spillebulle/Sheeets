#!/usr/bin/env node
// What the app costs the tablet while nobody presses anything: processor time by thread, and memory.
//
//   node app/tools/idle-cost.mjs [seconds] [label]      processor ms over that time, by process and thread
//   node app/tools/idle-cost.mjs --memory [label]       what each process holds, by kind
//
// Put the app in the state first (tablet.mjs go, taps) and leave it. Read from /proc over adb, so nothing is
// attached to the page: DevTools being connected costs some itself. SHEEETS_TABLET and ADB as for tablet.mjs.
import { execFileSync } from "node:child_process";

const ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe", S = process.env.SHEEETS_TABLET;
if (!S) throw new Error("set SHEEETS_TABLET to the tablet's ip:port");
const sh = (text) => execFileSync(ADB, ["-s", S, "shell", text], { encoding: "utf8", timeout: 60_000, maxBuffer: 1 << 26 });
const PKG = "io.github.spillebulle.sheeets";

/** The app, the page's own process (the newest sandboxed one with most memory), and the system's drawing. */
function processes() {
  const rows = sh("ps -A -o PID,PPID,RSS,NAME").trim().split("\n").slice(1).map((l) => l.trim().split(/\s+/));
  const app = rows.find((r) => r[3] === PKG);
  if (!app) throw new Error("the app is not running");
  const page = rows.filter((r) => /sandboxed_process/.test(r[3])).sort((a, b) => b[2] - a[2])[0];
  const flinger = rows.find((r) => /\/surfaceflinger$/.test(r[3]) || r[3] === "surfaceflinger");
  return { app: app[0], page: page?.[0], screen: flinger?.[0] };
}

const args = process.argv.slice(2);
const who = processes();
if (args[0] === "--memory") {
  for (const [name, pid] of Object.entries({ app: who.app, page: who.page })) {
    const text = sh(`dumpsys meminfo ${pid}`);
    const mb = (re) => Math.round(Number(re.exec(text)?.[1] ?? 0) / 1024);
    const row = (kind) => mb(new RegExp(`^\\s*${kind}\\s+(\\d+)`, "m"));
    console.log([args[1] ?? "", name, `total ${mb(/TOTAL PSS:\s+(\d+)/)} MB (swapped out ${mb(/TOTAL SWAP PSS:\s+(\d+)/)})`,
      `native ${row("Native Heap")}`, `unknown ${row("Unknown")}`, `other mmap ${row("Other mmap")}`, `gfx ${row("Gfx dev")}`, `GL ${row("GL mtrack")}`, `ashmem ${row("Ashmem")}`].join("  "));
  }
  process.exit(0);
}

function read() {
  const out = {};
  // (`schedstat` is nanoseconds; `stat` counts whole ticks of 4 ms and misses short work: 8 turns read as 60 ms)
  const text = sh(`cat /proc/uptime; for p in ${Object.values(who).filter(Boolean).join(" ")}; do for t in /proc/$p/task/*; do echo "$p \${t##*/} $(cat $t/schedstat 2>/dev/null) $(cat $t/comm 2>/dev/null)"; done; done`);
  const [up, ...lines] = text.split("\n");
  for (const l of lines) {
    const m = /^(\d+) (\d+) (\d+) \d+ \d+ (.*)$/.exec(l.trim());
    if (m) out[`${m[1]} ${m[2]}`] = { pid: m[1], name: m[4], ms: Number(m[3]) / 1e6 };
  }
  return { at: Number(up.split(" ")[0]), out };
}
const seconds = Number(args[0] ?? 30), label = args[1] ?? "";
const a = read();
await new Promise((r) => setTimeout(r, seconds * 1000));
const b = read(), took = b.at - a.at;
for (const [name, pid] of Object.entries(who)) {
  if (!pid) continue;
  const by = new Map();
  let all = 0;
  for (const [key, one] of Object.entries(b.out)) {
    if (one.pid !== pid) continue;
    const ms = one.ms - (a.out[key]?.ms ?? 0);
    if (ms < 0.5) continue;
    all += ms; by.set(one.name, (by.get(one.name) ?? 0) + ms);
  }
  const top = [...by].sort((x, y) => y[1] - x[1]).slice(0, 9).map(([n, ms]) => `${n} ${Math.round(ms)}`).join(", ");
  console.log(`${label}  ${name}: ${Math.round(all / took * 60)} ms a minute (${(all / took / 10).toFixed(1)} %)  [${took.toFixed(0)} s: ${top}]`);
}
