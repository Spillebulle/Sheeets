#!/usr/bin/env node
// Two things made certain that by chance happen seldom (found on the tablet, 2027-01-01), on invented pieces of places_seed.mjs (97 bars, markings):
//   hold  the pen is on the page while its new drawing arrives (another device's edit, the pages held back 3 s): is the stroke kept once it is lifted?
//   gap   eight edits in one stay in Edit's session, and after each Play, the answer with the markings' places held back 4 s: are the markings on the page meanwhile?
//   node tools/qa/hold_and_gap.mjs <local base> <token-file> <web dir> <out dir> hold=<piece> ... gap=<piece> ...
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { extname, join, resolve } from "node:path";
const { chromium } = createRequire(resolve("app/package.json"))("playwright-core"), [base, tokenFile, web, out, ...asked] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim(), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
if (!/^http:\/\/127\.0\.0\.1/.test(base)) throw new Error("only against a local server"); mkdirSync(out, { recursive: true });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".mjs": "text/javascript", ".wasm": "application/wasm", ".zip": "application/zip" };
const api = async (path, body) => { const r = await fetch(base + path, { method: body ? "POST" : "GET", headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body && JSON.stringify(body) }); if (!r.ok) throw new Error(`${path}: ${r.status}`); return r.json(); };
const browser = await chromium.launch({ channel: "msedge" }); let bad = 0; const say = (ok, what, more = "") => { if (!ok) bad++; console.log(ok ? "ok " : "BAD", what, more); };
async function one(name, piece) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, serviceWorkers: "block" }); let slow = 0, late = 0;
  await context.addInitScript(([t, b]) => { window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); }, [token, base]);
  await context.route((u) => u.href.startsWith(base), async (route) => { const path = new URL(route.request().url()).pathname; if (slow && /preview|view\/page/.test(path)) await sleep(slow); if (late && route.request().method() === "GET" && /annotations$/.test(path)) await sleep(late);
    if (path.startsWith("/api/")) return route.continue().catch(() => {}); const at = join(web, path), file = existsSync(at) && extname(at) ? at : join(web, "index.html"); return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" }).catch(() => {}); });
  const p = await context.newPage(); p.setDefaultTimeout(20000); p.on("pageerror", (e) => say(false, `${name}: page error`, e.message.slice(0, 200))); const cdp = await context.newCDPSession(p), current = async () => (await api(`/api/pieces/${piece}`)).current_version_id;
  const live = async () => (await api(`/api/pieces/${piece}/annotations?version=${await current()}`)).added.map((m) => m.id), pen = (type, x, y) => cdp.send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1, pointerType: "pen", force: 0.5 });
  const DRAWN = `!!document.querySelector(".piece .spot.seen .page:not([data-drawn='0'])")`, go = (h) => p.goto(`${base}/#/${h}`), look = () => p.evaluate(() => { const g = document.querySelector(".spot.seen .page"); return [g?.dataset.drawn, g?.querySelectorAll("svg.marks path").length, [...(g?.querySelectorAll("canvas") ?? [])].map((c) => c.width).join()].join(" "); });
  const INK = `(()=>{const c=[...document.querySelectorAll(".spot.seen .page canvas")].filter(c=>!c.classList.contains("ink")).at(-1),v=document.querySelectorAll(".spot.seen svg.marks path").length;if(!c||!c.width)return v;const o=new OffscreenCanvas(150,240),x=o.getContext("2d");x.drawImage(c,0,0,150,240);const d=x.getImageData(0,0,150,240).data;let n=v;for(let i=3;i<d.length;i+=4)if(d[i]>40)n++;return n})()`;
  try {
    await go(`piece/${piece}/play`); await p.waitForFunction(DRAWN); await sleep(3000);
    if (name === "hold") for (const k of [0, 1, 2]) {
      await go("library"); await sleep(1500); const v = await current(), had = await live(); await api(`/api/versions/${v}/edits`, { ops: [{ op: k % 2 ? "delete-bar" : "insert-bar", part: "P1", measure: 6 }], previous: v, since: 0 });
      slow = 3000; await go(`piece/${piece}/play`); await p.waitForFunction(DRAWN); await sleep(300 * k); const y = 500 + k * 90, seen = [await look()]; await pen("mousePressed", 300, y);
      for (let j = 1; j <= 24; j++) { await pen("mouseMoved", 300 + j * 4, y + (j % 2) * 3); await sleep(220); const now = await look(); if (now !== seen.at(-1)) seen.push(now); } await pen("mouseReleased", 396, y); await sleep(600); const after = await look(); slow = 0;
      let fresh = []; for (let j = 0; j < 16 && !fresh.length; j++) { fresh = (await live()).filter((i) => !had.includes(i)); await sleep(500); } say(fresh.length === 1, `hold ${k + 1}: a stroke with the pen down while the new page comes is ${fresh.length ? "kept" : "LOST"}`, JSON.stringify({ seen, after })); await p.screenshot({ path: `${out}/hold-${k}.png` });
      const done = p.getByRole("button", { name: "Done" }); if (await done.isVisible().catch(() => false)) await done.click(); }
    else for (let k = 0; k < 8; k++) {
      await go(`piece/${piece}/edit`); await p.waitForFunction(`!!document.querySelector(".spot.desk-row .ink:not(.off) g.note .notehead")&&document.querySelector(".editor")?.dataset.busy==="false"`, null, { timeout: 60000 }); await sleep(1200); const was = await current();
      await p.evaluate(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); document.activeElement?.blur(); }); const at = await p.evaluate((n) => { const r = [...document.querySelectorAll(".spot.desk-row .ink:not(.off) g.note .notehead")][n].getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }, 20 + k);
      await p.mouse.click(...at); await sleep(500); late = 4000; await p.keyboard.press("ArrowUp"); for (let j = 0; j < 40 && (await current()) === was; j++) await sleep(150); await p.getByRole("button", { name: "Play", exact: true }).first().click(); await p.waitForFunction(DRAWN);
      const seen = [], t = Date.now(); while (Date.now() - t < 5500) { const n = await p.evaluate(INK); if (!seen.length || (n > 0) !== (seen.at(-1)[1] > 0)) seen.push([Date.now() - t, n]); await sleep(120); } late = 0; const gone = seen.some(([w, n]) => n <= 0 && w > 400) || (seen.length > 1 && seen.some(([, n]) => n <= 0)); say(!gone, `gap ${k + 1}: after edit ${k + 1} the markings are ${gone ? "GONE for a while" : "there all the time"}`, JSON.stringify(seen)); if (gone) await p.screenshot({ path: `${out}/gap-${k}.png` }); await sleep(600); }
  } catch (e) { say(false, `${name}: to the end`, e.message.split("\n")[0].slice(0, 250)); await p.screenshot({ path: `${out}/${name}-bad.png` }).catch(() => {}); } await context.close();
}
await Promise.all(asked.map((a) => one(...a.split("=")))); await browser.close(); process.exit(bad ? 1 : 0);
