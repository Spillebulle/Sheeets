// Ctrl+wheel and Ctrl+plus/minus/0 zoom the piece, not the whole app, in Play and Edit;
// over the bar the browser is kept from zooming too, and on the Library it is not.
// node tools/zoom-walk.mjs <base-url> <token-file> <out-dir>   (a made-up piece; never a score)
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
const [base, tokenFile, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const auth = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: auth, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.status === 204 ? null : r.json();
};
const made = await call("POST", "/api/pieces/new", { title: "Zoom walk", instruments: [{ name: "Timpani", clefs: ["bass"] }], bars: 24 });
const ops = []; for (let m = 0; m < 24; m++) for (let k = 0; k < 4; k++) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}`, type: "quarter", dots: 0, step: "C", octave: 3 });
await call("POST", `/api/versions/${made.version}/edits`, { ops });

let bad = 0;
const check = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${what}${more !== "" ? ` (${more})` : ""}`); };
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
await context.addInitScript((t) => {
  localStorage.setItem("sheeets.token", t);
  window.__kept = 0;
  addEventListener("wheel", (e) => setTimeout(() => { if (e.ctrlKey && e.defaultPrevented) window.__kept++; }, 0), { passive: true });
}, token);
const page = await context.newPage();
page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });

// ------------------------------------------------------------------ Play
await page.goto(`${base}/#/piece/${made.piece}/play`);
await page.locator(".piece .viewer .spot .page g.staff").first().waitFor({ state: "attached", timeout: 30000 });
await page.waitForTimeout(1500);
const zoomNow = async () => Number(await page.locator("[data-zoom]").first().getAttribute("data-zoom"));
const z0 = await zoomNow();
await page.mouse.move(640, 400);
await page.keyboard.down("Control");
for (let i = 0; i < 4; i++) { await page.mouse.wheel(0, -120); await page.waitForTimeout(60); }
await page.keyboard.up("Control");
await page.waitForTimeout(400);
const z1 = await zoomNow();
check("Play: Ctrl+wheel up makes the piece larger", z1 > z0, `${z0} -> ${z1}`);
// Held closer and rested, the page in sight is the drawing itself (sharp at any
// size), not its picture scaled up; at the whole page the picture again.
const drawnAs = () => page.evaluate(() => {
  const seen = document.querySelector(".piece .viewer .spot.seen");
  return seen?.querySelector("canvas") ? "picture" : seen?.querySelector("svg g.staff") ? "drawing" : "nothing";
});
await page.waitForTimeout(400);
check("Play: held closer, the page in sight is drawn as the drawing, not a picture", (await drawnAs()) === "drawing", await drawnAs());
check("Play: and nothing holds it as a layer at the old size", await page.locator(".piece .viewer .spot.seen.sharp").count() > 0);
await page.screenshot({ path: `${out}/play-close.png` });
await page.keyboard.press("Control+0"); await page.waitForTimeout(300);
check("Play: Ctrl+0 is the whole page again", (await zoomNow()) === 100, `${await zoomNow()}`);
await page.waitForTimeout(400);
check("Play: at the whole page, the picture again", (await drawnAs()) === "picture", await drawnAs());
// A slow turn of a smooth wheel or a touchpad: many small steps, each under the
// 1.08 that counts as the whole page (beta.13 went back to it at every step).
await page.mouse.move(640, 400);
await page.keyboard.down("Control");
for (let i = 0; i < 12; i++) { await page.mouse.wheel(0, -15); await page.waitForTimeout(90); }
await page.keyboard.up("Control");
await page.waitForTimeout(500);
check("Play: a slow Ctrl+wheel from the whole page gets it closer too", (await zoomNow()) > 115, `${await zoomNow()}`);
await page.keyboard.press("Control+0"); await page.waitForTimeout(300);
await page.keyboard.press("Control+Equal"); await page.waitForTimeout(300);
check("Play: Ctrl+= makes it larger", (await zoomNow()) > 100, `${await zoomNow()}`);
await page.keyboard.press("Control+Minus"); await page.waitForTimeout(300);
check("Play: Ctrl+- makes it smaller again", (await zoomNow()) <= 101, `${await zoomNow()}`);
await page.screenshot({ path: `${out}/play.png` });

// ------------------------------------------------------------------ Edit
await page.goto(`${base}/#/piece/${made.piece}/edit`); await page.reload();
await page.waitForTimeout(5000);
const sheetW = async () => page.evaluate(() => {
  const els = [...document.querySelectorAll(".piece .desk .spot, .piece .spot")].filter((e) => e.getBoundingClientRect().width > 0);
  return Math.round(Math.max(0, ...els.map((e) => e.getBoundingClientRect().width)));
});
const w0 = await sheetW();
await page.mouse.move(640, 400);
await page.keyboard.down("Control");
for (let i = 0; i < 4; i++) { await page.mouse.wheel(0, -120); await page.waitForTimeout(40); }
await page.keyboard.up("Control");
await page.waitForTimeout(800);
const w1 = await sheetW();
check("Edit: Ctrl+wheel up makes the page larger", w1 > w0 * 1.1, `${w0} -> ${w1}`);
await page.keyboard.press("Control+0"); await page.waitForTimeout(600);
const w2 = await sheetW();
check("Edit: Ctrl+0 is the size it is played from", Math.abs(w2 - w0) <= 2, `${w2}`);
await page.keyboard.press("Control+Equal"); await page.waitForTimeout(600);
check("Edit: Ctrl+= makes it larger", (await sheetW()) > w0, `${await sheetW()}`);
await page.keyboard.press("Control+0"); await page.waitForTimeout(400);

// ---------------------------------------------- over the bar, and the count
const before = await page.evaluate(() => window.__kept);
await page.mouse.move(400, 20);
await page.keyboard.down("Control"); await page.mouse.wheel(0, -120); await page.keyboard.up("Control");
await page.waitForTimeout(200);
check("Ctrl+wheel over the bar is kept from the browser", (await page.evaluate(() => window.__kept)) > before);
await page.screenshot({ path: `${out}/edit.png` });

// -------------------------------------------- elsewhere the browser's own
await page.goto(`${base}/#/library`); await page.waitForTimeout(1500);
const lib = await page.evaluate(() => window.__kept);
await page.mouse.move(400, 300);
await page.keyboard.down("Control"); await page.mouse.wheel(0, -120); await page.keyboard.up("Control");
await page.waitForTimeout(200);
check("on the Library the browser's own zoom is left alone", (await page.evaluate(() => window.__kept)) === lib);

await browser.close();
await fetch(`${base}/api/pieces/${made.piece}`, { method: "DELETE", headers: auth }).catch(() => {});
console.log(bad ? `${bad} BAD` : "all right");
process.exit(bad ? 1 : 0);
