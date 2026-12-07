// Where a measuring run's script time went, by source file, line and name.
//
//   node tools/loaf-names.mjs <run.json | run id> [--server URL --token T] [--action mode]
//
// The measuring run (`src/lib/measure.svelte.ts`, `trace.ts`) names the
// script a long animation frame spent its time in by the minified build's
// file and character position.  Each build keeps its source maps in
// `app/maps/` (vite.config.ts `mapsAside`) and its files in
// `src/sheeets/server/web/assets/`; this reads both and prints, per action,
// the script time by the source function it falls in.  A run made with a
// build that is no longer here cannot be named: build the same commit again.
//
// A run is read from a file (the server's `GET /api/measurements/<id>` saved)
// or from the server with a device or feedback token.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const MAPS = path.join(here, "..", "maps"), ASSETS = path.join(here, "..", "..", "src", "sheeets", "server", "web", "assets");
const args = process.argv.slice(2);
const flag = (name) => { const i = args.indexOf(`--${name}`); return i >= 0 ? args.splice(i, 2)[1] : undefined; };
const server = flag("server") ?? "http://localhost:8795", token = flag("token") ?? process.env.SHEEETS_TOKEN, only = flag("action");
const which = args[0];
if (!which) { console.error("Give a run: a saved JSON file or a run id."); process.exit(2); }

const run = fs.existsSync(which) ? JSON.parse(fs.readFileSync(which, "utf8"))
  : await (await fetch(`${server}/api/measurements/${which}`, { headers: { Authorization: `Bearer ${token}` } })).json();
const samples = run.detail?.samples ?? run.samples ?? [];

const B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
/** A source map's mappings as rows of [column, source, line, column, name?] per generated line. */
function decode(mappings) {
  const rows = [];
  let src = 0, line = 0, col = 0, name = 0;
  for (const text of mappings.split(";")) {
    const row = [];
    let gen = 0;
    for (const seg of text.split(",")) {
      if (!seg) continue;
      const v = [];
      let value = 0, shift = 0;
      for (const ch of seg) {
        const d = B64.indexOf(ch);
        value += (d & 31) << shift;
        if (d & 32) shift += 5;
        else { v.push(value & 1 ? -(value >> 1) : value >> 1); value = 0; shift = 0; }
      }
      gen += v[0];
      if (v.length >= 4) { src += v[1]; line += v[2]; col += v[3]; if (v.length >= 5) name += v[4]; row.push([gen, src, line, col, v.length >= 5 ? name : -1]); }
    }
    rows.push(row);
  }
  return rows;
}

const loaded = new Map();
function mapFor(file) {
  if (loaded.has(file)) return loaded.get(file);
  let found = null;
  const map = path.join(MAPS, `${file}.map`), code = path.join(ASSETS, file);
  if (fs.existsSync(map) && fs.existsSync(code)) {
    const m = JSON.parse(fs.readFileSync(map, "utf8"));
    const text = fs.readFileSync(code, "utf8");
    const starts = [0];
    for (let i = 0; i < text.length; i++) if (text.charCodeAt(i) === 10) starts.push(i + 1);
    found = { m, rows: decode(m.mappings), starts, text };
  }
  loaded.set(file, found);
  return found;
}

/** The source place of a character position in a built file. */
function named(url, pos) {
  const file = url.replace(/^.*\//, "").replace(/\?.*$/, "");
  const f = mapFor(file);
  if (!f || pos < 0) return null;
  let lo = 0, hi = f.starts.length - 1;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (f.starts[mid] <= pos) lo = mid; else hi = mid - 1; }
  const col = pos - f.starts[lo], row = f.rows[lo] ?? [];
  let best = null;
  for (const seg of row) { if (seg[0] <= col) best = seg; else break; }
  if (!best) return null;
  const source = (f.m.sources[best[1]] ?? "?").replace(/^(\.\.\/)+/, "").replace(/^.*node_modules\//, "node_modules/");
  // The name at the function itself: the minified text there is `function x(` or `x=(...)=>`.
  const near = f.text.slice(pos, pos + 60).match(/^(?:async\s+)?(?:function\s*\*?\s*)?([\w$]+)?/);
  const name = best[4] >= 0 ? f.m.names[best[4]] : near?.[1] ?? "";
  return `${source}:${best[2] + 1}${name ? ` ${name}` : ""}`;
}

const by = new Map();
let unnamed = 0;
for (const s of samples) {
  if (only && s.action !== only) continue;
  for (const f of s.window?.frames ?? []) for (const sc of f.scripts ?? []) {
    const where = (sc.url && named(sc.url, sc.pos)) || (unnamed++, `${sc.invoker || sc.type}${sc.url ? ` ${sc.url.replace(/^.*\//, "")}:${sc.pos}` : ""}`);
    const key = `${s.action}\t${where}`;
    const had = by.get(key) ?? { ms: 0, n: 0, forced: 0, invokers: new Set() };
    had.ms += sc.ms; had.n += 1; had.forced += sc.forced; had.invokers.add(sc.invoker);
    by.set(key, had);
  }
}
const actions = new Map();
for (const [key, v] of by) { const [a, w] = key.split("\t"); if (!actions.has(a)) actions.set(a, []); actions.get(a).push([w, v]); }
const counts = new Map(); for (const s of samples) counts.set(s.action, (counts.get(s.action) ?? 0) + 1);
for (const [a, rows] of actions) {
  const n = counts.get(a) ?? 1;
  console.log(`\n${a} (${n} samples; ms a sample)`);
  for (const [w, v] of rows.sort((x, y) => y[1].ms - x[1].ms).slice(0, 15))
    console.log(`  ${(v.ms / n).toFixed(1).padStart(7)}  ${w}${v.forced ? `  [forced layout ${(v.forced / n).toFixed(1)}]` : ""}  via ${[...v.invokers].slice(0, 3).join(", ")}`);
}
if (unnamed) console.log(`\n${unnamed} script entries could not be named: no map for their build here, or no file.`);
