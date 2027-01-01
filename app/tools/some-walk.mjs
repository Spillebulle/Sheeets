#!/usr/bin/env node
// "Only some of its instruments" on made-up parts (`seed_some.py`): chosen, looked at on the original, made and opened, with a picture of each step.
//   node tools/some-walk.mjs <local base> <data folder of the seed> <web dir of the app> <out dir> [pictures of every size]
// The browser is Edge, or the one in CHROME.
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
const [base, data, web, out, all] = process.argv.slice(2);
if (!/^http:\/\/(localhost|127\.0\.0\.1)/.test(base) || !out) throw new Error("only against a local server: <base> <data> <web> <out>");
mkdirSync(out, { recursive: true });
const token = readFileSync(join(data, "token"), "utf8").trim(), worker = readFileSync(join(data, "w"), "utf8").trim(), H = { Authorization: `Bearer ${token}` }, W = { Authorization: `Bearer ${worker}` };
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".wasm": "application/wasm", ".zip": "application/zip" };
const api = async (path, method = "GET", body) => { const r = await fetch(base + path, { method, headers: body instanceof FormData || !body ? H : { ...H, "Content-Type": "application/json" }, body: body instanceof FormData || !body ? body : JSON.stringify(body) }); if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`); return r.json(); };
const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME, args: ["--no-sandbox"] } : { channel: "msedge" });
let bad = 0;
const say = (ok, what, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${what}${more ? ` (${more})` : ""}`); };

/** A made-up part with an original: its own drawing as a PDF, and where each bar is on it. */
async function piece(name, title) {
  const xml = readFileSync(join(data, `${name}.musicxml`)), up = new FormData();
  up.append("file", new Blob([xml]), `${name}.musicxml`); up.append("title", `${title} (source)`);
  const source = (await api("/api/pieces/import", "POST", up)).piece, version = (await api(`/api/pieces/${source}`)).current_version_id;
  const index = await api(`/api/versions/${version}/view/page`), many = index.pages?.length ?? index.pages, p = await browser.newPage({ viewport: { width: 840, height: 1340 } });
  const svgs = []; for (let n = 1; n <= many; n++) svgs.push(await (await fetch(`${base}/api/versions/${version}/view/page/${n}.svg`, { headers: H })).text());
  await p.setContent(`<style>@page{size:840px 1340px;margin:0} body{margin:0} div{width:840px;height:1340px;overflow:hidden;break-after:page} svg{width:840px;height:auto;display:block}</style>${svgs.map((s) => `<div>${s}</div>`).join("")}`);
  const boxes = await p.evaluate(() => { const got = {}; document.querySelectorAll("div").forEach((page, n) => { const o = page.getBoundingClientRect(); page.querySelectorAll("g.measure").forEach((m) => { const s = (m.querySelector("g.staff") ?? m).getBoundingClientRect(); got[Object.keys(got).length] = [n + 1, (s.left - o.left) / 840, (s.top - o.top - 26) / 1340, (s.right - o.left) / 840, (s.bottom - o.top + 18) / 1340]; }); }); return got; });
  const pdf = await p.pdf({ width: "840px", height: "1340px", printBackground: true }); await p.close(); await api(`/api/pieces/${source}`, "DELETE").catch(() => {});
  const scan = new FormData(); scan.append("files", new Blob([pdf], { type: "application/pdf" }), "invented.pdf"); scan.append("title", title); scan.append("read", "1");
  const made = (await api("/api/pieces", "POST", scan)).piece.id, job = (await (await fetch(`${base}/api/worker/claim`, { method: "POST", headers: W })).json()).job.id, result = new FormData();
  const bars = Object.keys(boxes).length;
  result.append("musicxml", new Blob([xml]), "score.musicxml");
  result.append("doubts", new Blob([JSON.stringify({ doubts: [2, 10].map((k) => ({ kind: "bar-length", detail: "short", page: 1, part: "P1", staff: 1, measure: k, number: String(k + 1), suggestions: [], resolved: "" })), measures: bars, warnings: [], pages: [...new Set(Object.values(boxes).map((b) => b[0]))].map((page) => { const on = Object.keys(boxes).map(Number).filter((k) => boxes[k][0] === page); return { page, first_measure: on[0], measures: on.length, parts: 1, readings: 1 }; }) })]), "doubts.json");
  result.append("provenance", new Blob([JSON.stringify({ engines: "made up" })]), "p.json");
  const done = await fetch(`${base}/api/worker/jobs/${job}/result`, { method: "POST", headers: W, body: result }); if (!done.ok) throw new Error(await done.text());
  return { id: made, boxes: { P1: boxes }, bars };
}
const pieces = {}; for (const [name, title] of [["middle", "Invented parade"], ["many", "Invented kit book"], ["one", "Invented drum"]]) pieces[name] = await piece(name, title);
say(true, "made-up pieces with an original", Object.entries(pieces).map(([n, p]) => `${n}: ${p.bars} bars`).join(", "));

async function open(size, theme, which) {
  const context = await browser.newContext({ viewport: size, serviceWorkers: "block", colorScheme: theme, hasTouch: size.width < 1000, deviceScaleFactor: size.width < 500 ? 2 : 1 });
  await context.addInitScript(([t, b, th]) => { localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); localStorage.setItem("sheeets.theme", th); }, [token, base, theme]);
  await context.route((u) => u.href.startsWith(base), (route) => {
    const path = new URL(route.request().url()).pathname; if (/\/versions\/[^/]+\/bars$/.test(path)) return route.fulfill({ json: pieces[which].boxes }); if (path.startsWith("/api/")) return route.continue();
    const at = join(web, path), file = existsSync(at) && extname(at) ? at : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  const p = await context.newPage(); p.setDefaultTimeout(15000); p.on("pageerror", (e) => say(false, "page error", e.message.slice(0, 200)));
  await p.goto(`${base}/#/piece/${pieces[which].id}/check`); await p.waitForSelector(".page svg", { timeout: 30000 }); await p.waitForTimeout(1500);
  const at = await p.evaluate(() => { for (const b of document.querySelectorAll("[data-more]")) { const q = b.getBoundingClientRect(), x = q.x + q.width / 2, y = q.y + q.height / 2; if (b.contains(document.elementFromPoint(x, y))) return [x, y]; } });
  await p.mouse.click(...at); await p.waitForTimeout(400); await p.locator("[data-some-of]:visible").click();
  await p.waitForSelector("[data-some-rows], [data-one]"); await p.waitForTimeout(300);
  return p;
}
const sizes = [["tablet", { width: 800, height: 1280 }], ["phone", { width: 390, height: 844 }], ...(all ? [["wide", { width: 1440, height: 900 }], ["low", { width: 1280, height: 800 }]] : [])];
for (const [name, size] of sizes) for (const theme of all ? ["dark", "light"] : [name === "phone" ? "light" : "dark"]) for (const which of ["middle", "many"]) {
  const p = await open(size, theme, which), shot = (step) => p.screenshot({ path: `${out}/${which}-${name}-${theme}-${step}.png` }), sum = () => p.locator("[data-sum]").innerText();
  const tag = `${which}, ${name}, ${theme}`;
  await shot("1-open");
  await p.locator('[data-row="Snare drum"] input').first().click(); await p.waitForTimeout(400); await shot("2-ticked");
  say(/not decided/.test(await sum()), `${tag}: what is not decided is said`, await sum());
  if (which === "many") { const more = p.locator('[data-row] [aria-expanded="false"]').first(); if (await more.count()) { await more.click(); await shot("3-places"); } }
  await p.locator('.eye[aria-pressed="false"]').nth(which === "middle" ? 3 : 2).click(); await p.waitForSelector("[data-seen] img", { timeout: 15000 }).catch(() => say(false, `${tag}: the bar on the original`)); await p.waitForTimeout(900); await shot("4-looked");
  if (await p.evaluate(() => document.documentElement.scrollWidth > innerWidth)) say(false, `${tag}: scrolls sideways`);
  const tall = await p.evaluate(() => { const d = document.querySelector("[data-split-dialog]").getBoundingClientRect(), b = document.querySelector("[data-some-make]").getBoundingClientRect(); return d.top >= 0 && d.bottom <= innerHeight && b.bottom <= d.bottom && b.right <= d.right; }); say(tall, `${tag}: all of the dialog is on the screen`);
  await p.locator("[data-others]").click(); say(/1 not decided/.test(await sum()), `${tag}: the others are left out by one press, what may be a snare drum is not`, await sum()); await shot("5-others");
  await p.locator("[data-some-make]").click(); await p.waitForSelector("[data-made]", { timeout: 60000 }); await shot("6-made"); const said = await p.locator("[data-made]").innerText();
  say(/every note of this part/.test(said), `${tag}: made`, said.replace(/\n+/g, " "));
  await p.locator("[data-some-open]").click(); await p.waitForFunction((was) => !location.hash.includes(was), pieces[which].id); await p.waitForSelector(".page svg", { timeout: 30000 }); await p.waitForTimeout(3000); await shot("7-opened");
  const id = (await p.evaluate(() => location.hash)).split("/")[2]; await p.context().close(); await api(`/api/pieces/${id}`, "DELETE").catch(() => {});
}
{ const p = await open(sizes[0][1], "dark", "one"); say(/nothing to divide/.test(await p.locator("[data-one]").innerText()), "a part of one drum says so"); await p.screenshot({ path: `${out}/one-tablet-dark.png` }); }
await browser.close(); console.log(bad ? `${bad} BAD` : "all ok"); process.exit(bad ? 1 : 0);
