#!/usr/bin/env node
// Where a CPU profile's time went, by source function: self time and total time.
//
//   node app/tools/profile-names.mjs <profile.cpuprofile> <maps dir> [--top N] [--from MS] [--to MS]
//
// The profile is from `tablet.mjs profile` (or DevTools); the maps are the build's hidden source maps
// (`app/maps/` for a build made here, `E:/sheeets-android/src/app/maps/` for the beta that build.sh
// made, until the next beta).  --from/--to keep only samples in that window, in ms from the start.
// A minified frame with no map is shown as file:line:column.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "package.json"));
const { SourceMapConsumer } = require("source-map-js");

const args = process.argv.slice(2);
const flag = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? Number(args.splice(i, 2)[1]) : d; };
const top = flag("top", 30), from = flag("from", -Infinity), to = flag("to", Infinity), window = flag("window", 40);
// --marker NAME: keep only the samples in the --window ms (default 40) after each call of a function
// named NAME, which the script being profiled calls just before each press (it spins a few ms so the
// sampler sees it), e.g. `function __press(){const t=performance.now();while(performance.now()-t<3);}`.
// The profile's clock is not performance.now()'s, so this is how a press is found in it.
const mi = args.indexOf("--marker"), marker = mi >= 0 ? args.splice(mi, 2)[1] : null;
const [file, maps] = args;
if (!file || !maps) { console.error("profile-names.mjs <profile> <maps dir>"); process.exit(2); }

const prof = JSON.parse(fs.readFileSync(file, "utf8"));
const consumers = new Map();
function consumer(url) {
  const base = path.basename(new URL(url, "http://x/").pathname);
  if (!consumers.has(base)) {
    const p = path.join(maps, base + ".map");
    consumers.set(base, fs.existsSync(p) ? new SourceMapConsumer(JSON.parse(fs.readFileSync(p, "utf8"))) : null);
  }
  return consumers.get(base);
}
function nameOf(cf) {
  if (!cf.url) return cf.functionName || `(${cf.functionName || "native"})`;
  const c = consumer(cf.url);
  if (c) {
    const o = c.originalPositionFor({ line: cf.lineNumber + 1, column: cf.columnNumber });
    if (o.source) {
      const src = o.source.replace(/^.*?\/src\//, "src/").replace(/^.*node_modules\//, "nm/");
      return `${o.name || cf.functionName || "(anon)"}  ${src}:${o.line}`;
    }
  }
  return `${cf.functionName || "(anon)"}  ${path.basename(cf.url)}:${cf.lineNumber + 1}:${cf.columnNumber}`;
}

const byId = new Map(prof.nodes.map((n) => [n.id, n]));
const parent = new Map();
for (const n of prof.nodes) for (const ch of n.children ?? []) parent.set(ch, n.id);
const self = new Map(), total = new Map(), files = new Map();
// Where each marker call ends, in ms from the start.
const presses = [];
if (marker) {
  let tm = prof.startTime, last = -Infinity;
  for (let i = 0; i < prof.samples.length; i++) {
    tm += prof.timeDeltas[i];
    let hit = false;
    for (let id = prof.samples[i]; id !== undefined && !hit; id = parent.get(id)) hit = byId.get(id).callFrame.functionName === marker;
    if (!hit) continue;
    const ms = (tm - prof.startTime) / 1000;
    if (ms - last > 100) presses.push(ms); else presses[presses.length - 1] = ms;
    last = ms;
  }
  console.log(`${presses.length} presses of ${marker} found; ${window} ms after each kept`);
}
const inWindow = (ms) => !marker || presses.some((p) => ms > p && ms <= p + window);
let t = prof.startTime, kept = 0;
for (let i = 0; i < prof.samples.length; i++) {
  t += prof.timeDeltas[i];
  const ms = (t - prof.startTime) / 1000;
  if (ms < from || ms > to || !inWindow(ms)) continue;
  const dt = (prof.timeDeltas[i + 1] ?? prof.timeDeltas[i]) / 1000;
  kept += dt;
  let id = prof.samples[i];
  const leaf = nameOf(byId.get(id).callFrame);
  self.set(leaf, (self.get(leaf) ?? 0) + dt);
  const file = leaf.split("  ")[1]?.split(":")[0] ?? leaf;
  files.set(file, (files.get(file) ?? 0) + dt);
  const seen = new Set();
  while (id !== undefined) {
    const nm = nameOf(byId.get(id).callFrame);
    if (!seen.has(nm)) { total.set(nm, (total.get(nm) ?? 0) + dt); seen.add(nm); }
    id = parent.get(id);
  }
}
const show = (title, m) => {
  console.log(`\n${title}`);
  for (const [k, v] of [...m].sort((a, b) => b[1] - a[1]).slice(0, top)) console.log(`${v.toFixed(1).padStart(8)} ms  ${k}`);
};
// --callers NAME: the stacks that lead to a function whose name starts with NAME, by self time under it.
const ci = process.argv.indexOf("--callers");
if (ci >= 0) {
  const want = process.argv[ci + 1], stacks = new Map();
  let tt = prof.startTime;
  for (let i = 0; i < prof.samples.length; i++) {
    tt += prof.timeDeltas[i];
    const dt = (prof.timeDeltas[i + 1] ?? prof.timeDeltas[i]) / 1000;
    const chain = [];
    for (let id = prof.samples[i]; id !== undefined; id = parent.get(id)) chain.push(nameOf(byId.get(id).callFrame));
    const at = chain.findIndex((n) => n.startsWith(want));
    if (at < 0) continue;
    // A function calling itself (a chain of deriveds marking each other) is one entry, with its depth.
    const run = chain.slice(at).filter((n, k, a) => k === 0 || n !== a[k - 1]);
    const depth = chain.slice(at).filter((n) => n.startsWith(want)).length;
    const key = `(x${depth}) ` + run.filter((n) => !/^\(|internal\/client/.test(n) || n.startsWith(want)).slice(0, 6).join("  <-  ");
    stacks.set(key, (stacks.get(key) ?? 0) + dt);
  }
  console.log(`\ncallers of ${want}`);
  for (const [k, v] of [...stacks].sort((a, b) => b[1] - a[1]).slice(0, 12)) console.log(`${v.toFixed(1).padStart(8)} ms  ${k}`);
  process.exit(0);
}
console.log(`${kept.toFixed(0)} ms of samples`);
show("self time by function", self);
show("self time by file", files);
show("total time (with callees) by function", total);
