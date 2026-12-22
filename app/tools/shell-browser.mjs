#!/usr/bin/env node
// An Edge of its own that is told it is the app (its offline copy, its pages kept), showing a web build against a local
// server, with a DevTools port for the tools that take one (turn-rate.mjs, edit-check.mjs).  Runs until stopped.
//
//   node tools/shell-browser.mjs <http://localhost:port> <token-file> <web-dir> <DevTools port>
import { existsSync, readFileSync, statSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
const [base, tokenFile, web, port] = process.argv.slice(2);
if (!port || !/localhost|127\.0\.0\.1/.test(base)) throw new Error("node tools/shell-browser.mjs <http://localhost:port> <token-file> <web-dir> <DevTools port>");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".ttf": "font/ttf", ".svg": "image/svg+xml" };
const browser = await chromium.launch({ channel: "msedge", args: [`--remote-debugging-port=${port}`] });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, serviceWorkers: "block" });
await context.route((url) => url.origin === new URL(base).origin && !url.pathname.startsWith("/api/") && url.pathname !== "/desk/sheeets.zip", (route) => {
  const path = join(web, decodeURIComponent(new URL(route.request().url()).pathname)), file = existsSync(path) && statSync(path).isFile() ? path : join(web, "index.html");
  return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
});
await context.addInitScript(([t, at]) => {
  window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 };
  localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", at);
}, [readFileSync(tokenFile, "utf8").trim(), base]);
const page = await context.newPage();
page.on("response", (r) => { if (r.status() >= 400) console.log(r.status(), r.url()); });
page.on("requestfailed", (r) => console.log("failed", r.url(), r.failure()?.errorText));
page.on("pageerror", (e) => console.log("page error:", e.message));
page.on("console", (m) => { if (["error", "warning"].includes(m.type())) console.log(m.type(), m.text().slice(0, 300)); });
await page.goto(`${base}/#/`);
console.log("ready");
await new Promise(() => {});
