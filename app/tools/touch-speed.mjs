// How soon the editor answers a finger, on a tablet held upright (800 x 1280)
// with the browser's processor slowed down `cpu` times to stand in for the
// owner's tablet: a note written on lift, undo and redo from their buttons,
// a two-finger pinch, and a sideways swipe.  For each: the first change on
// the page, the frame after it, the page drawn again (its drawing put in the
// document) and painted (the frame after that, done: what is laid out after
// the drawing goes in is in this one, not in "drawn").  The pinch says how
// long each step of it waited for its frame.
// Opens a piece of its own on the server it is pointed at, so point it at a
// local one.
// node tools/touch-speed.mjs <base-url> <token-file> [piece-id] [cpu]
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, given, cpu = "6"] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};

let piece = given;
if (!piece) {
  // The same two hundred bars of eighths as tools/edit-speed.mjs.
  const made = await call("POST", "/api/pieces/new", { title: "Touch walk", instruments: [{ name: "Timpani", clefs: ["bass"] }], bars: 200 });
  const ops = [];
  const steps = ["F", "C", "G", "D", "A"];
  for (let m = 0; m < 200; m++) for (let k = 0; k < 8; k++) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}/2`, type: "eighth", dots: 0, step: steps[(m + k) % 5], octave: 2 + ((m + k) % 2) });
  await call("POST", `/api/versions/${made.version}/edits`, { ops });
  piece = made.piece;
}

const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
await context.addInitScript((t) => { localStorage.setItem("sheeets.token", t); }, token);
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
const cdp = await context.newCDPSession(page);
await page.goto(`${base}/#/piece/${piece}/edit`);
await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure");
await page.waitForTimeout(8000);           // the device's desk starts in 2 to 3 s
if (cpu !== "1") await cdp.send("Emulation.setCPUThrottlingRate", { rate: Number(cpu) });

await page.evaluate(() => {
  const t = { press: 0, first: 0, frame: 0, swap: 0, painted: 0, armed: false };
  window.__t = t;
  addEventListener("pointerup", () => { if (!t.armed) return; t.armed = false; t.press = performance.now(); t.first = t.frame = t.swap = t.painted = 0; }, true);
  // (the piece screen: Edit's page is the desk's, beside the tools, not inside them)
  const root = document.querySelector(".piece");
  new MutationObserver((list) => {
    if (!t.press) return;
    const now = performance.now();
    const ink = list.some((m) => m.attributeName === "data-drawn" || (m.type === "childList" && m.target instanceof Element && m.target.classList.contains("ink")));
    if (ink && !t.swap) { t.swap = now; requestAnimationFrame(() => setTimeout(() => { t.painted = performance.now(); }, 0)); }
    const onPage = list.some((m) => m.target instanceof Element && m.target.closest(".spot.desk-row .paper"));
    if (!t.first && onPage) { t.first = now; requestAnimationFrame(() => { t.frame = performance.now(); }); }
  }).observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["class", "style", "transform", "x1", "x2", "y1", "data-drawn"] });
});

const touch = (type, points) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) });
const idle = async () => { await page.waitForSelector('.editor[data-busy="false"]', { timeout: 20000 }); await page.waitForTimeout(400); };
const arm = () => page.evaluate(() => { window.__t.armed = true; window.__t.press = 0; });
async function measured(what, act) {
  await arm();
  await act();
  await page.waitForFunction(() => window.__t.press && (window.__t.swap || performance.now() - window.__t.press > 4000), null, { timeout: 20000 }).catch(() => {});
  await idle();
  const t = await page.evaluate(() => ({ ...window.__t }));
  return { what, first: t.first ? t.first - t.press : null, frame: t.frame ? t.frame - t.press : null, swap: t.swap ? t.swap - t.press : null, painted: t.painted ? t.painted - t.press : null };
}
const rows = [];

// Write: a tap on the staff, written on lift.
const write = page.locator('[data-mode="write"], .palette .mode button:nth-child(2)');
await write.tap(); await idle();
for (let k = 0; k < 4; k++) {
  const box = await page.evaluate((k) => {
    const lines = [...document.querySelectorAll(`.spot.desk-row .ink:not(.off) g.measure`)][2 + k].querySelector("g.staff").querySelectorAll(":scope > path");
    const a = lines[0].getBoundingClientRect(), b = lines[lines.length - 1].getBoundingClientRect();
    return { x: a.left + a.width * 0.55, y: (a.top + b.top) / 2 };
  }, k);
  rows.push(await measured("write, lift", async () => { await touch("touchStart", [[box.x, box.y]]); await page.waitForTimeout(60); await touch("touchEnd", []); }));
}
// Undo and redo, from their buttons.
for (let k = 0; k < 3; k++) rows.push(await measured("undo", () => page.locator('button[aria-label="Undo"]').tap()));
for (let k = 0; k < 3; k++) rows.push(await measured("redo", () => page.locator('button[aria-label="Redo"]').tap()));

const show = (v) => (v === null ? "   -" : String(Math.round(v)).padStart(5));
const median = (list) => { const s = list.filter((v) => v !== null).sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };
console.log(`cpu x${cpu}, 800 x 1280, touch; ms after the finger is lifted, median: the first change on the page, the frame it is in, the page drawn again, and painted`);
for (const what of [...new Set(rows.map((r) => r.what))]) {
  const mine = rows.filter((r) => r.what === what);
  console.log(`${what.padEnd(12)} shown ${show(median(mine.map((r) => r.first)))}  frame ${show(median(mine.map((r) => r.frame)))}  drawn ${show(median(mine.map((r) => r.swap)))}  painted ${show(median(mine.map((r) => r.painted)))}   (each: ${mine.map((r) => show(r.frame).trim()).join(", ")})`);
}

// A pinch: two fingers apart in twelve steps.  Each step's wait for its frame.
await page.evaluate(() => {
  window.__steps = [];
  window.__long = 0;
  addEventListener("touchmove", (e) => { if (e.touches.length === 2) { const at = performance.now(); requestAnimationFrame(() => window.__steps.push(performance.now() - at)); } }, true);
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__long += e.duration; }).observe({ type: "longtask" }); } catch { /* none */ }
});
const mid = await page.evaluate(() => { const r = document.querySelector(".spot.desk-row .page").getBoundingClientRect(); return { x: r.left + r.width / 2, y: Math.min(r.top + 500, innerHeight / 2) }; });
const pinchFrom = Date.now();
await touch("touchStart", [[mid.x - 60, mid.y], [mid.x + 60, mid.y]]);
for (let k = 1; k <= 12; k++) { await touch("touchMove", [[mid.x - 60 - 12 * k, mid.y], [mid.x + 60 + 12 * k, mid.y]]); await page.waitForTimeout(16); }
await touch("touchEnd", []);
const pinchEnd = Date.now();
await page.waitForTimeout(1500);
const pinch = await page.evaluate(() => ({ steps: window.__steps, long: window.__long, zoom: Math.round(document.querySelector(".spot.desk-row .page").getBoundingClientRect().width) + " px wide" }));
console.log(`pinch, 12 steps in ${pinchEnd - pinchFrom} ms: each step's wait for its frame median ${show(median(pinch.steps))} worst ${show(Math.max(...pinch.steps))}; long tasks ${Math.round(pinch.long)} ms; zoom now ${pinch.zoom}`);
await browser.close();
