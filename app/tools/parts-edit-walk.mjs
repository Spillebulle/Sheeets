// A bar put into one printed part of several, seen on the page, and taken back: bars on each line, and how soon.
//   node tools/parts-edit-walk.mjs <local base> <token-file> <web dir> <piece of several printed parts> [picture]     (works on a copy, deleted after)
import { existsSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
const [base, tokenFile, web, piece, picture] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim();
if (!/^http:\/\/(localhost|127\.0\.0\.1)/.test(base)) throw new Error("only against a local server");
const api = async (method, path, body) => (await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) })).json().catch(() => null);
const copy = await api("POST", `/api/pieces/${piece}/duplicate`, {});
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".wasm": "application/wasm" };
const browser = await chromium.launch({ channel: "msedge" }), context = await browser.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: "block" });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
await context.route((u) => u.href.startsWith(base) && !u.pathname.startsWith("/api/"), (route) => {
  const at = join(web, new URL(route.request().url()).pathname), file = existsSync(at) && extname(at) ? at : join(web, "index.html");
  return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
});
const p = await context.newPage();
p.setDefaultTimeout(8000);
p.on("pageerror", (e) => console.log("error on the page:", e.message));
// bars on each line of the page shown, then the notes of bars 5 to 8 on each staff
const seen = () => p.evaluate(() => {
  const shown = [...document.querySelectorAll(".desk-row.seen .page svg")].filter((s) => s.querySelector("g.measure") && getComputedStyle(s.closest("[style*=opacity]") ?? s).opacity !== "0");
  const svg = shown.filter((s) => s.querySelector("#m-0-5"))
    .sort((a, b) => b.querySelectorAll("g.measure").length - a.querySelectorAll("g.measure").length)[0];
  const lines = shown.flatMap((s) => [...s.querySelectorAll("g.system")]).map((s) => s.querySelectorAll("g.measure").length);
  const notes = [4, 5, 6, 7].map((m) => [...svg?.querySelectorAll(`#m-0-${m} > g.staff`) ?? []].map((s) => s.querySelectorAll("g.note").length).join("/"));
  return `lines ${lines.join(" ")} | bars 5-8 ${notes.join("  ")}`;
});
const follow = async (ms, t = Date.now(), last = "") => { for (; Date.now() - t < ms; await p.waitForTimeout(100)) { const now = await seen(); if (now !== last) console.log(`${Date.now() - t} ms`.padStart(9), last = now); } return last; };
let bad = 0;
try {
  await p.goto(`${base}/#/piece/${copy.id}/edit`);
  await p.waitForSelector(".desk-row.seen .page svg g.measure", { timeout: 30000 }); await p.waitForTimeout(6000);
  const was = await seen(); console.log("   before", was);
  const at = await p.evaluate(() => { const s = [...document.querySelectorAll("g#m-0-5")].at(-1).querySelectorAll(":scope > g.staff")[1].getBoundingClientRect(); return [s.x + s.width / 2, s.y + s.height - 2]; });
  await p.mouse.click(...at); await p.waitForTimeout(600);
  if (!(await p.locator('[data-tool="bars"]').isVisible())) { await p.click('[data-tab="bars"]'); await p.waitForTimeout(400); }
  await p.click('[data-tool="bars"]', { timeout: 5000 }); await p.waitForTimeout(400);
  await p.getByRole("button", { name: "Put them in" }).click();
  const put = await follow(9000);
  if (picture) await p.screenshot({ path: picture });
  await p.keyboard.press("Control+z"); console.log("   undone");
  const back = await follow(6000);
  const most = Math.max(...put.split("|")[0].match(/\d+/g).map(Number)), had = Math.max(...was.split("|")[0].match(/\d+/g).map(Number));
  if (most > had + 1) { bad++; console.log(`BAD  ${most} bars on one line`); }
  if (put.split("|")[1] === was.split("|")[1]) { bad++; console.log("BAD  the bar is not seen"); }
  if (back.split("|")[1] !== was.split("|")[1]) { bad++; console.log("BAD  undone, the page is not as it was"); }
} catch (e) { bad++; console.log("BAD ", e.message.split("\n")[0]); if (picture) await p.screenshot({ path: picture }); }
finally { await browser.close(); await api("DELETE", `/api/pieces/${copy.id}`); }
console.log(bad ? "" : "ok");
process.exit(bad ? 1 : 0);
