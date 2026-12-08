#!/usr/bin/env node
// How much reactive marking a press costs, and through which values.
//
//   node app/tools/marks.mjs <server> <piece id> [--mode play] [--key ArrowRight] [--times 3]
//
// Starts the app's dev build on port 5199 with Svelte's `mark_reactions` counted, the API proxied to
// <server> (the test server, or a local `sheeets serve`), opens the piece signed in with
// SHEEETS_TOKEN (or SHEEETS_DEVICE_TOKEN from ~/.secrets/sheeets.env), presses the key and prints,
// for each press: the marking calls, the source each walk began from, the values marked most often,
// and (the first press) the busiest edges "value > value it marked".
//
// Why: Svelte 5 marks a derived again for every path that reaches it (no check that it is already
// marked until a walk passes 100,000), so a value many deriveds depend on, set on every turn, can mark
// a large subtree many times over.  On the owner's piece a turn was 22,931 marks, 6,655 of them the
// doubt list's headings, through a derived entry index that did not change (2026-12-08).  A dev build
// labels each value with its variable's name, which is what makes this readable; "?" is an unnamed one
// (an {#each} item, a prop's getter).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const APP = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args.splice(i, 2)[1] : d; };
const mode = opt("mode", "play"), key = opt("key", "ArrowRight"), times = Number(opt("times", "3"));
const [server, id] = args;
if (!server || !id) { console.error("marks.mjs <server> <piece id> [--mode play] [--key ArrowRight] [--times 3]"); process.exit(2); }
const secrets = path.join(os.homedir(), ".secrets", "sheeets.env");
const token = process.env.SHEEETS_TOKEN
  ?? (fs.existsSync(secrets) ? fs.readFileSync(secrets, "utf8").split(/\r?\n/).find((l) => l.startsWith("SHEEETS_DEVICE_TOKEN="))?.split("=", 2)[1]?.trim() : undefined);
if (!token) { console.error("no token: set SHEEETS_TOKEN"); process.exit(2); }

const { createServer } = await import("vite");
const { svelte } = await import("@sveltejs/vite-plugin-svelte");
const { chromium } = await import("playwright-core");

const HEAD = "function mark_reactions(signal, status, updated_during_traversal) {";
const counter = {
  name: "count-marks", enforce: "pre",
  transform(code, file) {
    if (!(file.includes("reactivity") && file.split("?")[0].endsWith("sources.js"))) return;
    if (!code.includes(HEAD)) throw new Error("Svelte's mark_reactions has changed: this tool needs its new signature");
    return code.replace(HEAD, `var __d = 0, __st = []; globalThis.__marksOn = true;
function mark_reactions(signal, status, updated_during_traversal) {
  var m = globalThis.__marks, l = signal.label || "?";
  if (m) { if (__d === 0) { m.root = l; if (l === "?") { var k = (new Error().stack || "").split(String.fromCharCode(10)).slice(3, 7).map(function (x) {
      var i = x.indexOf("/src/"), j = x.indexOf("/node_modules/");
      x = i >= 0 ? x.slice(i + 1) : j >= 0 ? x.slice(j + 14) : x.trim();
      var q = x.indexOf("?"); if (q >= 0) { var c = x.indexOf(":", q); x = x.slice(0, q) + (c >= 0 ? x.slice(c) : ""); }
      return x.replace(")", ""); }).join(" < "); m.sites[k] = (m.sites[k] || 0) + 1; } } m.by[m.root] = (m.by[m.root] || 0) + 1; m.lab[l] = (m.lab[l] || 0) + 1;
    var e = (__st[__st.length - 1] || "^") + " > " + l; m.edges[e] = (m.edges[e] || 0) + 1; }
  __st.push(l); __d++;
  try { return mark_reactions__counted(signal, status, updated_during_traversal); } finally { __d--; __st.pop(); }
}
function mark_reactions__counted(signal, status, updated_during_traversal) {`);
  },
};
const vite = await createServer({
  root: APP, configFile: false, logLevel: "error",
  plugins: [counter, svelte({ configFile: path.join(APP, "svelte.config.js") })],
  optimizeDeps: { exclude: ["svelte"] },
  server: { port: 5199, strictPort: true, proxy: { "/api": { target: server, changeOrigin: true, secure: true } } },
});
await vite.listen();
const base = "http://localhost:5199";
const browser = await chromium.launch({ channel: "msedge" });
try {
  const page = await browser.newPage({ viewport: { width: 800, height: 1181 } });
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  // (the first load of a dev build optimises its dependencies: minutes, not seconds)
  await page.goto(`${base}/`, { waitUntil: "commit", timeout: 180000 });
  await page.evaluate((t) => localStorage.setItem("sheeets.token", t), token);
  await page.goto(`${base}/#/piece/${id}/${mode}`, { waitUntil: "load", timeout: 180000 });
  await page.waitForFunction(() => document.querySelector(".page:not([data-drawn='0'])"), null, { timeout: 120000 }).catch(() => {});
  await page.waitForTimeout(5000);
  console.log(await page.evaluate(() => `counter ${globalThis.__marksOn ? "on" : "NOT LOADED"}, ${document.querySelectorAll("*").length} elements`));
  const top = (o, n) => Object.entries(o).sort((a, b) => b[1] - a[1]).slice(0, n);
  for (let i = 0; i < times; i++) {
    await page.evaluate(() => { globalThis.__marks = { by: {}, lab: {}, edges: {}, sites: {} }; });
    await page.keyboard.press(key);
    await page.waitForTimeout(1500);
    const r = await page.evaluate(() => { const m = globalThis.__marks; globalThis.__marks = null; return m; });
    const all = Object.values(r.by).reduce((a, b) => a + b, 0);
    console.log(`\n${key} ${i + 1}: ${all} marks`);
    console.log("  walks from:", top(r.by, 8).map(([k, v]) => `${k} ${v}`).join(", "));
    console.log("  marked most:", top(r.lab, 14).map(([k, v]) => `${k} ${v}`).join(", "));
    if (i === 0) for (const [k, v] of top(r.edges, 30)) console.log(`  ${String(v).padStart(7)}  ${k}`);
    if (i === 0) for (const [k, v] of top(r.sites, 6)) console.log(`  unnamed, set at ${v}x: ${k}`);
  }
} finally {
  await browser.close();
  await vite.close();
}
