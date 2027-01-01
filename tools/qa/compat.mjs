#!/usr/bin/env node
// Apps and servers of different versions together, in a browser told it is the app (origin http://tauri.localhost, the web build of that
// app, the server called across origins as the app does), and the badge about the graphics card, pictured.  Invented music only.
//
//   node tools/qa/compat.mjs walk <out> <token-file> <worker-token-file> <piece> <app name>=<web dir>@<server> ...
//   node tools/qa/compat.mjs starts <out> <token-file> <worker-token-file> <starts of each> <app name>=<web dir>@<server> ...
//   node tools/qa/compat.mjs badge <out> <token-file> <worker-token-file> <piece> <web dir>@<server>
import { existsSync, mkdirSync, readFileSync, statSync } from "node:fs";
import { extname, join, resolve } from "node:path";
import { createRequire } from "node:module";
import { client, differ } from "./music.mjs";
const { chromium } = createRequire(resolve("app/package.json"))("playwright-core");
const [what, out, tokenFile, workerFile, piece, ...pairs] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim(), worker = readFileSync(workerFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm", ".ttf": "font/ttf", ".svg": "image/svg+xml" };
let bad = 0; const check = (name, ok, more = "") => { if (!ok) bad++; console.log(ok ? "ok " : "BAD", name, more === "" ? "" : `(${more})`); };
const browser = await chromium.launch({ channel: "chrome", args: ["--disable-features=LocalNetworkAccessChecks,LocalNetworkAccessChecksWarn,BlockInsecurePrivateNetworkRequests,PrivateNetworkAccessSendPreflights,PrivateNetworkAccessRespectPreflightResults"] }), sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function open(web, base, look = {}) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, hasTouch: true, serviceWorkers: "block", ...look }), wrong = [];
  await context.route("http://tauri.localhost/**", (route) => { const path = join(web, decodeURIComponent(new URL(route.request().url()).pathname)), file = existsSync(path) && statSync(path).isFile() ? path : join(web, "index.html"); return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" }); });
  await context.addInitScript(([t, at]) => { const none = { safe_names: [], safe_heads: [], safe_room: 7e10 }; window.__TAURI_INTERNALS__ = { invoke: async (c) => { if (c === "safe_get") throw "not there"; return none[c] ?? null; }, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", at); }, [token, base]);
  await context.grantPermissions(["local-network-access"], { origin: "http://tauri.localhost" }).catch(() => {});   // (this page is not from the network, the server is on this machine: Chrome would ask)
  const page = await context.newPage(), refused = [];
  page.on("requestfailed", (q) => refused.push(`${q.failure()?.errorText} ${q.url()}`.slice(0, 160)));
  page.on("pageerror", (e) => wrong.push("page error: " + e.message.slice(0, 200)));
  page.on("response", (r) => { if (r.status() >= 400 && !([403, 429].includes(r.status()) && r.url().startsWith("https://api.github.com/"))   /* (GitHub's own limit, for the address this machine shares) */ && !/\/sounds\/builtin\/[0-9a-f]{64}/.test(r.url()))   /* (a test server has no recordings) */ wrong.push(`${r.status()} ${r.request().method()} ${r.url().replace(base, "")}`.slice(0, 160)); });
  page.on("dialog", (d) => d.accept());
  return { page, context, wrong, refused, go: async (hash, wait, ms = 60000) => { await page.goto("http://tauri.localhost/#/" + hash); await page.waitForFunction(wait, null, { timeout: ms }); } };
}
const DRAWN = `!!document.querySelector(".piece .spot.seen .page:not([data-drawn='0'])")`;

if (what === "walk") await Promise.all(pairs.map(async (pair) => {
  const [, name, web, base] = /^(.*?)=(.*)@(http.*)$/.exec(pair), server = client(base, token), own = await server.bring(`Invented study for ${name}`, 16), was = await server.music(own);
  const { page, wrong, refused, go, context } = await open(web, base), say = (x, ok, more) => check(`${name}: ${x}`, ok, more), step = async (x, f) => { if (gone) return say(x, false, "not tried"); try { const more = await Promise.race([f(), sleep(150000).then(() => { throw new Error("no end after 150 s"); })]); say(x, true, more ?? ""); } catch (e) { say(x, false, e.message.split("\n")[0].slice(0, 220)); await page.screenshot({ path: `${out}/${name}-${x.replace(/\W+/g, "-")}.png`, timeout: 15000 }).catch(() => {}); } };
  let gone = false; await step("library", () => go("", `document.querySelectorAll("[data-piece]").length>=9`, 30000)); if (!(await page.locator("[data-piece]").count())) { gone = true; console.log("    ", name, [...new Set(refused)].slice(0, 4), (await page.innerText("body")).slice(0, 200)); }
  await step("a piece shows its music", () => go(`piece/${piece}/play`, DRAWN, 90000));
  await step("pages turn", async () => { const at = () => page.locator(".viewer").getAttribute("data-where"), a = await at(); await page.keyboard.press("PageDown"); await page.waitForFunction((w) => document.querySelector(".viewer")?.dataset.where !== w, a, { timeout: 8000 }); return `${a} -> ${await at()}`; });
  await step("Check shows its doubts", () => go(`piece/${piece}/check`, `document.querySelectorAll("[data-doubt]").length>3`));
  await step("an edit is saved", async () => {
    await go(`piece/${own}/edit`, `!!document.querySelector(".spot.desk-row .ink:not(.off) g.note .notehead")&&document.querySelector(".editor")?.dataset.busy==="false"`, 120000); await sleep(2500);
    await page.evaluate(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); document.activeElement?.blur(); }); await sleep(300);
    const [x, y] = await page.evaluate(() => { const r = document.querySelectorAll(".spot.desk-row .ink:not(.off) g.note .notehead")[5].getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; });
    await page.touchscreen.tap(x, y); await sleep(700); await page.keyboard.press("ArrowUp");
    let d; for (let k = 0; k < 60; k++) { d = JSON.stringify(differ(was, await server.music(own))); if (d === "[1]") return "one note, one step"; await sleep(500); } throw new Error("the server has " + d); });
  await step("a stroke is sent", async () => {
    await go(`piece/${own}/play`, DRAWN); await sleep(1500); const pen = page.getByRole("button", { name: "Write on the page" });
    for (let k = 0; k < 4 && !(await pen.isVisible().catch(() => false)); k++) { await page.touchscreen.tap(400, 640); await sleep(1000); } await pen.tap(); await sleep(900);
    const cdp = await context.newCDPSession(page), t = (type, p) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: p }); await t("touchStart", [{ x: 300, y: 500 }]); for (let k = 1; k < 9; k++) await t("touchMove", [{ x: 300 + k * 15, y: 500 + (k % 2) * 8 }]); await t("touchEnd", []);
    for (let k = 0; k < 40; k++) { if ((await server.ink(own)).length === 1) return; await sleep(500); } throw new Error("no stroke on the server"); });
  await step("a set list is made", async () => { await go("setlists", `!!document.querySelector('input[placeholder="Name of a new set list"]')`); await page.getByPlaceholder("Name of a new set list").fill(`List of ${name}`); await page.keyboard.press("Enter"); for (let k = 0; k < 40; k++) { if ((await server.json("/api/setlists")).filter((l) => l.name === `List of ${name}`).length === 1) return; await sleep(500); } throw new Error("not on the server"); });
  await step("Settings open", async () => { await go("settings", `/Paper shape|Appearance/.test(document.body.innerText)`); await page.evaluate(() => { [...document.querySelectorAll("[role=tab],button")].find(b=>b.textContent.trim()==="This device")?.click(); }); await page.waitForFunction(`/Keep the whole library/.test(document.body.innerText)`, null, { timeout: 15000 }); });
  await page.screenshot({ path: `${out}/${name}-settings.png` }); say("nothing failed on the way", !wrong.length, [...new Set(wrong)].slice(0, 6).join("; ")); await context.close();
}));

// First starts, with no database there: does each have its offline copy?  A start without one says nothing, so why is written down here:
// what the database refused, and how old the early opening (`early.js`) was when the app took it over.
if (what === "starts") for (const pair of pairs) {
  const [, name, web, base] = /^(.*?)=(.*)@(http.*)$/.exec(pair), all = Array.from({ length: +piece }, (_, k) => k), without = [];
  await Promise.all([0, 1, 2].map(async () => { while (all.length) {
    const k = all.shift(), { page, context } = await open(web, base);
    await page.addInitScript(() => { const log = (window.__idb = []), t = () => Math.round(performance.now()), was = IDBDatabase.prototype.transaction, opened = IDBFactory.prototype.open;
      IDBDatabase.prototype.transaction = function (...a) { try { return was.apply(this, a); } catch (e) { if (log.length < 12) log.push(`${t()} transaction refused: ${e.name}: ${e.message}`); throw e; } };
      IDBFactory.prototype.open = function (...a) { const r = opened.apply(this, a), n = log.push(`${t()} open ${a[0]}`); for (const w of ["upgradeneeded", "success", "error"]) r.addEventListener(w, () => log.push(`${t()} ${a[0]} #${n}: ${w} ${r.error?.name ?? ""}`)); return r; }; });
    try {
      await page.goto("http://tauri.localhost/#/"); await page.waitForFunction(`document.querySelectorAll("[data-piece]").length>=9`, null, { timeout: 30000 }); await sleep(1500);
      const there = await page.evaluate(async () => (await indexedDB.databases()).some((d) => d.name === "sheeets"));
      if (!there) { without.push(k); console.log(`     ${name}, start ${k}: no offline copy.`, JSON.stringify(await page.evaluate("window.__idb")).slice(0, 900)); if (without.length === 1) await page.screenshot({ path: `${out}/${name}-no-copy.png` }); }
    } catch (e) { without.push(k); console.log(`     ${name}, start ${k}:`, e.message.split("\n")[0]); }
    await context.close();
  } }));
  check(`${name}: a first start has its offline copy`, !without.length, `${without.length} of ${piece} without`);
}

if (what === "badge") {
  const [, web, base] = /^(.*)@(http.*)$/.exec(pairs[0]), card = (missing) => fetch(base + "/api/worker/card", { method: "POST", headers: { Authorization: `Bearer ${worker}`, "content-type": "application/json" }, body: JSON.stringify({ missing }) });
  const SIZES = { phone: [390, 844], small: [360, 640], tablet: [800, 1280], lying: [1280, 800], desktop: [1440, 900] }, SAYS = { missing: "No graphics card", silent: "Fast reader away", ok: null };
  await card("no CUDA device");
  for (const [state, words] of Object.entries(SAYS)) await Promise.all(["dark", "light"].flatMap((scheme) => Object.entries(SIZES).map(async ([size, [width, height]]) => {
    const { page, context, go, wrong } = await open(web, base, { viewport: { width, height }, colorScheme: scheme, deviceScaleFactor: 2 }), name = `${state}-${size}-${scheme}`;
    // (what the server says is asked of it; only "silent", ten minutes of quiet, and two pieces being read are put into its answer)
    await page.route("**/api/health", async (route) => { const r = await route.fetch(), h = await r.json(); if (state === "silent") h.card = "silent"; if (state === "ok") h.card = "ok"; if (scheme === "light") { h.running = 1; h.queued = 12; } await route.fulfill({ response: r, json: h }); });
    try {
      await go("", `document.querySelectorAll("[data-piece]").length>=9&&/Idle|reading/.test(document.querySelector(".topbar")?.innerText??"")`, 30000); await sleep(700);
      const seen = await page.evaluate(() => { const bar = document.querySelector(".topbar"), b = bar.querySelector(".badge.caution"), box = (e) => { const r = e.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; }; const kids = [...bar.children].filter((e) => e.getBoundingClientRect().width).map((e) => [e.className.toString().slice(0, 18) + ":" + e.innerText.slice(0, 18), ...box(e)]);
        const over = kids.flatMap((a, i) => kids.slice(i + 1).filter((c) => a[1] < c[3] - 1 && c[1] < a[3] - 1 && a[2] < c[4] - 1 && c[2] < a[4] - 1).map((c) => a[0] + " x " + c[0]));
        return { text: b?.innerText ?? null, title: b?.title, role: b?.getAttribute("role"), lines: b ? new Set((() => { const r = document.createRange(); r.selectNodeContents(b); return [...r.getClientRects()].map((c) => Math.round(c.top / 6)); })()).size : 0, box: b && box(b), bar: box(bar), wide: document.documentElement.scrollWidth, over, cut: kids.filter((k) => k[3] > innerWidth + 1).map((k) => k[0]) }; });
      check(`${name} says ${words}`, seen.text === words); if (words) check(`${name} on one line`, seen.lines === 1, `${seen.lines}`); check(`${name} fits`, seen.wide <= width && !seen.over.length && !seen.cut.length, JSON.stringify({ wide: seen.wide, over: seen.over, cut: seen.cut, box: seen.box, bar: seen.bar }));
      await page.screenshot({ path: `${out}/badge-${name}.png`, clip: { x: 0, y: 0, width, height: Math.min(height, 320) } });
      if (state === "missing") await page.screenshot({ path: `${out}/badge-${name}-whole.png` });
      if (wrong.length) check(`${name}: nothing failed`, false, wrong.slice(0, 3).join("; "));
    } catch (e) { check(name, false, e.message.split("\n")[0]); await page.screenshot({ path: `${out}/badge-${name}-FAILED.png` }).catch(() => {}); }
    await context.close();
  })));
  await card("");
}
await browser.close(); console.log(bad ? `${bad} BAD` : "all right"); process.exit(bad ? 1 : 0);
