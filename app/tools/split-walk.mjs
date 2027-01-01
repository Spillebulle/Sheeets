#!/usr/bin/env node
// "Split into separate pieces" pressed through on a COPY of a made-up piece (`seed_parts.py`), a picture at each step; the copy and the pieces made are deleted.
//
//   node tools/split-walk.mjs <http://localhost:port> <token-file> <web-dir> <out-dir> <piece-id> [wide|lying|tablet|phone] [dark|light]
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";

const [base, tokenFile, web, out, n, size = "tablet", scheme = "dark"] = process.argv.slice(2);
if (!n || !/localhost|127\.0\.0\.1/.test(base)) throw new Error("node tools/split-walk.mjs <http://localhost:port> <token-file> <web-dir> <out-dir> <piece-id> [size] [scheme]");
const token = readFileSync(tokenFile, "utf8").trim(); mkdirSync(out, { recursive: true });
const S = { wide: [1440, 900], lying: [1280, 800], tablet: [800, 1280], phone: [390, 844] };
const T = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".wasm": "application/wasm" };
const api = async (m, p, b) => (await fetch(base + p, { method: m, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: b && JSON.stringify(b) })).json().catch(() => null);
const had = new Set((await api("GET", "/api/pieces")).map((p) => p.id));
const copy = await api("POST", `/api/pieces/${n}/duplicate`, {});
const browser = await chromium.launch({ channel: "msedge" });
const c = await browser.newContext({ viewport: { width: S[size][0], height: S[size][1] }, colorScheme: scheme, serviceWorkers: "block" });
await c.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
await c.route((u) => u.href.startsWith(base) && !u.pathname.startsWith("/api/"), (r) => { const at = join(web, new URL(r.request().url()).pathname), f = existsSync(at) && extname(at) ? at : join(web, "index.html"); return r.fulfill({ body: readFileSync(f), contentType: T[extname(f)] ?? "application/octet-stream" }); });
const p = await c.newPage(); p.setDefaultTimeout(8000);
p.on("pageerror", (e) => console.log("PAGEERROR", e.message.slice(0, 300)));
p.on("response", (r) => r.status() >= 400 && console.log(r.status(), r.url().slice(0, 140)));
const shot = (name) => p.screenshot({ path: `${out}/split-${name}-${size}-${scheme}.png` });
try {
  await p.goto(`${base}/#/piece/${copy.id}/check`); await p.waitForSelector(".page svg", { timeout: 30000 }); await p.waitForTimeout(2500);
  const at = await p.evaluate(() => { for (const b of document.querySelectorAll("[data-more]")) { const r = b.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2; if (b.contains(document.elementFromPoint(x, y))) return [x, y]; } }); await p.mouse.click(...at); await p.waitForTimeout(500); await shot("menu");
  console.log((await p.locator("[data-more-menu]:visible button").allInnerTexts()).join(" | "));
  await p.locator("[data-split]:visible").click(); await p.waitForSelector("[data-split-parts]"); await p.waitForTimeout(400); await shot("ask");
  console.log((await p.locator("[data-split-dialog]").innerText()).replace(/\n+/g, " / ").slice(0, 700));
  const t = Date.now(); await p.click("[data-split-make]"); await p.waitForTimeout(600); await shot("doing");
  await p.waitForSelector("text=Done", { timeout: 90000 }); console.log("made in", Date.now() - t, "ms"); await p.waitForTimeout(300); await shot("done");
  await p.locator("[data-split-dialog] button:has-text('Open')").nth(1).click(); await p.waitForTimeout(4000); await shot("opened"); console.log(p.url());
} catch (e) { console.log("BAD", e.message.split("\n")[0]); await shot("bad"); }
await browser.close();
for (const one of await api("GET", "/api/pieces")) if (!had.has(one.id)) { console.log("made:", one.title, "| part:", one.part, "| doubts"); await api("DELETE", `/api/pieces/${one.id}`); }
