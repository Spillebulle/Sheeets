// What is done to a set list and the page gone within 50 ms, before anything was sent: there after the next start, and on the server.
// (Opened at once it can be sent twice, by the start and by its screen: the same whole list, one after the other.)
//   node tools/setlist-kill-walk.mjs <local base> <token-file> <web dir>     (localhost only: it makes a set list and deletes it)
import { existsSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
const [base, tokenFile, web] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim();
if (!/^http:\/\/(localhost|127\.0\.0\.1)/.test(base)) throw new Error("only against a local server");
const api = async (method, path, body) => (await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) })).json().catch(() => null);
const pieces = (await api("GET", "/api/pieces")).slice(0, 3);
const list = await api("POST", "/api/setlists", { name: "Walk" });
await api("PUT", `/api/setlists/${list.id}`, { name: "Walk", items: pieces.map((p, i) => ({ id: `walk000${i}`, piece_id: p.id, note: "" })) });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml" };
const browser = await chromium.launch({ channel: "msedge" }), context = await browser.newContext({ serviceWorkers: "block" });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
await context.route((u) => u.href.startsWith(base) && !u.pathname.startsWith("/api/"), (route) => {
  const at = join(web, new URL(route.request().url()).pathname), file = existsSync(at) && extname(at) ? at : join(web, "index.html");
  return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
});
let puts = 0;
context.on("request", (r) => { if (r.method() === "PUT" && r.url().includes("/api/setlists/")) puts++; });
const start = async (hash) => { const p = await context.newPage(); await p.goto(`${base}/${hash}`); return p; };
const there = async () => { const l = await api("GET", `/api/setlists/${list.id}`); return `${l.name}: ${l.items.map((i) => i.id.slice(-1)).join("")}`; };
let bad = 0;
const says = (what, got, want) => { const ok = got === want; if (!ok) bad++; console.log(ok ? "ok " : "BAD", what, ok ? "" : `got ${got}, wanted ${want}`); };
for (const [what, does, want, next] of [
  ["taken out, then the list opened", (p) => p.locator(".entry button[aria-label^='Take']").first().click(), "Walk: 12", `#/setlists/${list.id}`],
  ["moved, then only the library opened", (p) => p.locator(".entry button[aria-label*='later']").first().click(), "Walk: 21", "#/library"],
  ["named, then the lists opened", (p) => p.locator("input.name").fill("Walked"), "Walked: 21", "#/setlists"],
]) {
  const had = await there();
  const p = await start(`#/setlists/${list.id}`);
  await p.waitForSelector(".entry"); await p.waitForTimeout(600);
  puts = 0;
  await does(p); await p.waitForTimeout(50); await p.close();
  says(`${what}: nothing sent before the page went`, `${puts} ${await there()}`, `0 ${had}`);
  const q = await start(next); await q.waitForTimeout(2500);
  says(what, `${puts > 0 && puts < 3} ${await there()}`, `true ${want}`);
  await q.close();
}
await browser.close();
await api("DELETE", `/api/setlists/${list.id}`);
process.exit(bad ? 1 : 0);
