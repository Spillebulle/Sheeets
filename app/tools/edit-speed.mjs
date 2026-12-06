// How soon a press in the editor shows, and when the page drawn again lands.
// For each press: the first change on the page (anything: a note faded, moved
// or put in, the caret), the frame after it, and the drawing swapped in.
// Opens a piece of its own on the server it is pointed at, so point it at a
// local one.  `cpu` slows the browser's processor down that many times, to
// stand in for a tablet.
// node tools/edit-speed.mjs <base-url> <token-file> [piece-id] [cpu]
// VERBOSE=1 lists each press's trips; HOLD=ms holds the server's answers back.
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, given, cpu = "1"] = process.argv.slice(2);
const verbose = !!process.env.VERBOSE;
const token = readFileSync(tokenFile, "utf8").trim();
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};

let piece = given;
if (!piece) {
  // Two hundred bars of a timpani part in eighths: invented, and long enough
  // that a page is a page among many.
  const made = await call("POST", "/api/pieces/new", { title: "Speed walk", instruments: [{ name: "Timpani", clefs: ["bass"] }], bars: 200 });
  const ops = [];
  const steps = ["F", "C", "G", "D", "A"];
  for (let m = 0; m < 200; m++) for (let k = 0; k < 8; k++) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}/2`, type: "eighth", dots: 0, step: steps[(m + k) % 5], octave: 2 + ((m + k) % 2) });
  await call("POST", `/api/versions/${made.version}/edits`, { ops });
  piece = made.piece;
}

const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
// HOLD=ms: the server's answers to an edit come that much later, as from a
// server far away, so that this device draws.
if (process.env.HOLD) await page.route("**/edit/**", async (route) => { if (route.request().method() === "POST") await new Promise((r) => setTimeout(r, Number(process.env.HOLD))); await route.continue(); });
if (cpu !== "1") (await context.newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: Number(cpu) });
await page.goto(`${base}/#/piece/${piece}/edit`);
await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure");
await page.waitForTimeout(8000);           // the device's desk starts in 2 to 3 s

await page.evaluate(() => {
  const t = { press: 0, first: 0, frame: 0, swap: 0 };
  window.__t = t;
  addEventListener("keydown", () => { t.press = performance.now(); t.first = t.frame = t.swap = 0; t.what = ""; }, true);
  const root = document.querySelector(".spot.desk-row .page");
  new MutationObserver((list) => {
    if (!t.press) return;
    const now = performance.now();
    const swapped = list.some((m) => m.attributeName === "data-drawn" || (m.type === "childList" && m.target instanceof Element && m.target.classList.contains("ink")));
    if (swapped) t.swap ||= now;
    if (!t.first) {
      t.first = now;
      const m = list[0], el = m.target;
      t.what = swapped ? "drawing" : m.type === "childList" ? `${[...m.addedNodes].map((n) => n.getAttribute?.("class")).join(" ") || "removed"}` : `${m.attributeName} ${el.getAttribute?.("class") ?? ""}`;
      requestAnimationFrame(() => { t.frame = performance.now(); });
    }
  }).observe(root, { subtree: true, childList: true, attributes: true, attributeFilter: ["class", "style", "transform", "x1", "x2", "y1", "data-drawn"] });
});

const idle = async () => { await page.waitForSelector('.editor[data-busy="false"]'); await page.waitForTimeout(250); };
const rows = [];
async function press(what, key, repeat = 4) {
  for (let k = 0; k < repeat; k++) {
    await page.evaluate(() => performance.clearMeasures());
    await page.keyboard.press(key);
    await page.waitForFunction(() => window.__t.swap || (window.__t.first && performance.now() - window.__t.first > 1500), null, { timeout: 10000 }).catch(() => {});
    await idle();
    const t = await page.evaluate(() => ({ ...window.__t, by: performance.getEntriesByType("measure").filter((m) => m.name.startsWith("desk ")).map((m) => `${m.name.slice(5)} ${Math.round(m.duration)}`).join(", ") }));
    rows.push({ what, by: t.by, how: t.what, first: t.first ? t.first - t.press : null, frame: t.frame ? t.frame - t.press : null, swap: t.swap ? t.swap - t.press : null });
  }
}

// a note in the middle of the first page, selected (a piece written here opens writing)
await page.locator('[data-mode="select"], .palette .mode button:nth-child(1)').click(); await idle();
const head = await page.locator(".spot.desk-row .ink:not(.off) g.note .notehead").nth(12).boundingBox();
await page.mouse.click(head.x + head.width / 2, head.y + head.height / 2);
await idle();
await press("pitch up", "ArrowUp");
await press("pitch down", "ArrowDown");
await press("length", "4", 1); await press("length", "3", 1); await press("length", "4", 1); await press("length", "3", 1);
await press("select next", "ArrowRight");
await page.mouse.click(head.x + head.width / 2, head.y + head.height / 2); await idle();
await press("delete", "Delete", 1);
await page.locator('[data-mode="write"], .palette .mode button:nth-child(2)').click(); await idle();
await press("write note", "c");
await press("write note", "e");

// Typed as fast as a person types: a key every 60 ms.  Each should show in
// the frame it is pressed in, and the page come once, after the last.
await page.evaluate(() => {
  window.__burst = [];
  addEventListener("keydown", () => window.__burst.push({ at: performance.now(), ghosts: 0 }), true);
  new MutationObserver(() => {
    const last = window.__burst.at(-1), n = document.querySelectorAll("[data-ghost]").length;
    if (last && !last.shown && n > last.ghosts) last.shown = performance.now();
  }).observe(document.querySelector(".spot.desk-row .page .over"), { childList: true, subtree: true });
});
const burstFrom = performance.now();
for (const key of "cdefgab") {
  await page.evaluate(() => { const b = window.__burst; if (b.length) b.at(-1).ghosts = document.querySelectorAll("[data-ghost]").length; });
  await page.keyboard.press(key);
  await page.waitForTimeout(60);
}
await idle();
const burst = await page.evaluate(() => window.__burst.map((b) => (b.shown ? Math.round(b.shown - b.at) : null)));
console.log(`typed 7 notes a key every 60 ms: each note shown after ${burst.join(", ")} ms; all drawn ${Math.round(performance.now() - burstFrom - 250)} ms after the first key`);

const show = (v) => (v === null ? "   -" : String(Math.round(v)).padStart(4));
const median = (list) => { const s = list.filter((v) => v !== null).sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : null; };
console.log(`cpu x${cpu}; ms after the key, median of the presses: the first change on the page, the frame it is in, the page drawn again`);
for (const what of [...new Set(rows.map((r) => r.what))]) {
  const mine = rows.filter((r) => r.what === what);
  console.log(`${what.padEnd(12)} shown ${show(median(mine.map((r) => r.first)))}  frame ${show(median(mine.map((r) => r.frame)))}  drawn ${show(median(mine.map((r) => r.swap)))}   (${mine.length}: ${[...new Set(mine.map((r) => r.how))].join(", ")})`);
  if (verbose) console.log("             ", mine.map((r) => r.by || "no trip").join("; "));
}
await browser.close();
