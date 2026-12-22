#!/usr/bin/env node
// What the app's memory is made of, asked of Chromium itself (its memory-infra dump), by process and by owner:
// decoded pictures, canvases, layers, the scripts' memory, textures.  Works on the tablet's page and on a browser's.
//
//   node app/tools/what-holds.mjs [--port 9229] [--tag x] [--least 1] [--deep 2] [--gc] [--raw <file>]
//
// --least: MB a row needs to be printed; --deep: how many parts of an owner's name are told apart; --gc: garbage collected first.
import { writeFileSync } from "node:fs";
const args = process.argv.slice(2), option = (name, or) => { const k = args.indexOf(name); return k < 0 ? or : args.splice(k, 2)[1]; };
const port = +option("--port", 9229), tag = option("--tag", ""), least = +option("--least", 1), deep = +option("--deep", 2), raw = option("--raw", ""), gc = args.includes("--gc");
export async function dump(port, { gc = false } = {}) {
  let url;
  try { url = (await (await fetch(`http://127.0.0.1:${port}/json/version`)).json()).webSocketDebuggerUrl; } catch { /* the page's own */ }
  url ??= (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page").webSocketDebuggerUrl;
  const ws = new WebSocket(url); await new Promise((ok) => (ws.onopen = ok));
  let id = 0; const waiting = new Map(), events = []; let ended;
  const end = new Promise((ok) => (ended = ok));
  ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.id) { const w = waiting.get(m.id); waiting.delete(m.id); w?.(m); } else if (m.method === "Tracing.dataCollected") events.push(...m.params.value); else if (m.method === "Tracing.tracingComplete") ended(); };
  const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, (m) => (m.error ? no(new Error(`${method}: ${m.error.message}`)) : ok(m.result))); ws.send(JSON.stringify({ id, method, params })); });
  await send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { includedCategories: ["disabled-by-default-memory-infra"], excludedCategories: ["*"], memoryDumpConfig: { triggers: [] } } });
  await send("Tracing.requestMemoryDump", { deterministic: gc, levelOfDetail: "detailed" });
  await send("Tracing.end"); await end; ws.close();
  return events;
}
/** By process: its totals, and every owner's effective size to a depth. */
export function read(events) {
  const names = new Map(events.filter((e) => e.name === "process_name").map((e) => [e.pid, e.args.name]));
  const out = [];
  for (const pid of new Set(events.map((e) => e.pid))) {
    const dumps = events.filter((e) => e.pid === pid && e.ph === "v").map((e) => e.args.dumps);
    if (!dumps.length) continue;
    const all = Object.assign({}, ...dumps.map((d) => d.allocators ?? {})), totals = Object.assign({}, ...dumps.map((d) => d.process_totals ?? {}));
    const edges = dumps.flatMap((d) => d.allocators_graph ?? []);
    out.push({ pid, name: names.get(pid) ?? "?", totals, all, edges });
  }
  return out;
}
const num = (a, k = "size") => parseInt(a?.attrs?.[k]?.value ?? "0", 16);
if (process.argv[1]?.endsWith("what-holds.mjs")) {
  const events = await dump(port, { gc }); if (raw) writeFileSync(raw, JSON.stringify(events));
  for (const p of read(events)) {
    const rows = new Map();
    for (const [name, a] of Object.entries(p.all)) {
      if (name.startsWith("global/")) continue;
      const parts = name.split("/"); if (parts.length > deep) continue;
      // (an owner that gives no size of its own is the sum of what is under it)
      let size = num(a);
      if (!size) size = Object.entries(p.all).filter(([n]) => n.startsWith(`${name}/`) && !Object.keys(p.all).some((m) => m !== name && m.startsWith(`${name}/`) && n.startsWith(`${m}/`))).reduce((s, [, b]) => s + num(b), 0);
      rows.set(name, size / 1048576);
    }
    const t = p.totals;
    console.log(`${tag} ${p.name} ${p.pid}: private ${(parseInt(t.private_footprint_bytes ?? "0", 16) / 1048576).toFixed(0)} MB, resident ${(parseInt(t.resident_set_bytes ?? "0", 16) / 1048576).toFixed(0)} MB`);
    for (const [n, mb] of [...rows].filter(([, mb]) => mb >= least).sort()) console.log(`   ${mb.toFixed(1).padStart(7)}  ${n}`);
  }
}
