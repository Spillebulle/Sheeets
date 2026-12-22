#!/usr/bin/env node
// Entering Edit on the tablet after a cold start of the app: the page seen, and when the device's editor is up.
//
//   node app/tools/edit-ready.mjs <piece> [rounds] [play seconds before Edit]
//
// Each round: app force-stopped, started, the piece opened in Play, left alone, Edit entered. Prints ms from
// the entry to: the workers up, the version laid out in them, the line's engraver and the first press's copy ready
// (from what is asked of the workers and answered, so any beta will do), and what the page's process spent.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
const [piece, rounds = "3", rest = "6"] = process.argv.slice(2);
const ADB = process.env.ADB, S = process.env.SHEEETS_TABLET, PKG = "io.github.spillebulle.sheeets";
const sh = (t) => execFileSync(ADB, ["-s", S, "shell", t], { encoding: "utf8", timeout: 30_000 });
const tab = (...a) => execFileSync(process.execPath, [fileURLToPath(new URL("tablet.mjs", import.meta.url)), ...a], { encoding: "utf8", timeout: 90_000 }).trim();
const nap = (ms) => new Promise((r) => setTimeout(r, ms));
const spent = () => {
  const out = sh(`P=$(ps -A -o PID,RSS,NAME | grep sandboxed_process | sort -k2 -n | tail -1 | awk '{print $1}'); for t in /proc/$P/task/*; do echo "$(cat $t/schedstat) $(cat $t/comm)"; done`);
  const by = {};
  for (const l of out.trim().split("\n")) { const m = /^(\d+) \d+ \d+ (.*)$/.exec(l.trim()); if (m) by[m[2]] = (by[m[2]] ?? 0) + m[1] / 1e6; }
  return by;
};
for (let k = 0; k < Number(rounds); k++) {
  sh(`am force-stop ${PKG}`); await nap(1500);
  tab("start"); tab("go", `#/piece/${piece}/play`); await nap(Number(rest) * 1000);
  tab("eval", `(() => { const real = Worker.prototype.postMessage, seen = window.__desk = [];
    Worker.prototype.postMessage = function (m, ...rest) { if (m?.call) { const one = { call: m.call, id: m.id, by: this, asked: performance.now() }; seen.push(one);
      if (!this.__seen) { this.__seen = true; this.addEventListener("message", (e) => { const o = seen.find((x) => x.by === this && x.id === e.data.id); if (o) o.done = performance.now(); }); } }
      return real.call(this, m, ...rest); }; return true; })()`);
  const before = spent();
  const from = Number(tab("eval", `(() => { performance.mark("edit asked"); location.hash = "#/piece/${piece}/edit"; return performance.now(); })()`));
  let marks = {};
  for (let i = 0; i < 40; i++) {
    await nap(1000);
    marks = JSON.parse(tab("eval", `JSON.stringify(Object.fromEntries(["start", "put", "laid", "engraver", "warm"].map((c) => { const all = window.__desk.filter((o) => o.call === c); return [c, all.length && all.every((o) => o.done) ? Math.round(Math.max(...all.map((o) => o.done)) - ${from}) : null]; })))`));
    if (marks.laid !== null && ["engraver", "warm"].every((c) => marks[c] !== null || !JSON.parse(tab("eval", `window.__desk.some((o) => o.call === "${c}")`)))) break;
  }
  await nap(4000);
  const after = spent(), used = Object.entries(after).map(([n, ms]) => [n, Math.round(ms - (before[n] ?? 0))]).filter(([, ms]) => ms > 50).sort((a, b) => b[1] - a[1]);
  console.log(`round ${k + 1}: ${JSON.stringify(marks)}  processor: ${Math.round(used.reduce((n, [, ms]) => n + ms, 0))} ms (${used.slice(0, 4).map((u) => u.join(" ")).join(", ")})`);
}
tab("go", "#/");
