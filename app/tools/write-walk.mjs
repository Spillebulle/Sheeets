// Writes in Edit as a player makes them, a bar further down the page each
// round: a note selected in bar k, N (write), G twice, Ctrl+Z twice.  For
// each write: how the page was put in (patched by bars, by systems, or laid
// out whole) and the long animation frame that put it in.
//   node tools/write-walk.mjs <base> <token-file> <piece> <out.json> [cpu] [bars...]
// The piece: the stress part imported (GET /api/measure/part.musicxml, then
// POST /api/pieces/import) on a local server; never the owner's.  Run before
// and after interleaved (NOTES.md, "Writes that re-break the lines, patched
// by systems").
import { chromium } from "playwright-core";
import { readFileSync, writeFileSync } from "node:fs";
const [base, tokenFile, piece, out, cpu = "6", ...given] = process.argv.slice(2);
const bars = given.length ? given.map(Number) : [3, 6, 10, 24, 26, 30, 34, 38];   // (a bar with no note: the next one that has one)
const token = readFileSync(tokenFile, "utf8").trim();
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5 });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
await context.addInitScript(() => {
  const frames = (window.__frames = []), marks = (window.__marks = []);
  new PerformanceObserver((l) => { for (const e of l.getEntries()) frames.push({ start: e.startTime, duration: e.duration, render: e.renderStart, style: e.styleAndLayoutStart, blocking: e.blockingDuration }); }).observe({ type: "long-animation-frame", buffered: true });
  new PerformanceObserver((l) => { for (const e of l.getEntries()) marks.push({ name: e.name, start: e.startTime, duration: e.duration, detail: e.detail ?? null }); }).observe({ entryTypes: ["mark", "measure"] });
});
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
if (cpu !== "1") await (await context.newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: Number(cpu) });
await page.goto(`${base}/#/piece/${piece}/edit`);
const ink = ".spot.desk-row .ink:not(.off)";
await page.waitForSelector(`${ink} g.measure`, { timeout: 120000 });
await page.waitForTimeout(10000);           // the device's desk starts
const drawn = () => page.evaluate(() => Number(document.querySelector(".spot.desk-row .page")?.dataset.drawn ?? 0));
const idle = async () => { await page.waitForSelector('.editor[data-busy="false"]', { timeout: 60000 }); await page.waitForTimeout(400); };
async function step(name, key) {
  const was = await drawn();
  await page.evaluate((n) => performance.mark(`T ${n}`), name);
  await page.keyboard.press(key);
  await page.waitForFunction((w) => Number(document.querySelector(".spot.desk-row .page")?.dataset.drawn ?? 0) !== w, was, { timeout: 60000 }).catch(() => console.log(`  ${name}: nothing drawn`));
  await idle();
}
for (const [r, want] of bars.entries()) {
  await page.locator('[data-mode="select"]').click(); await idle();
  // the first bar from `want` on with a note in it
  const k = await page.evaluate(([ink, want]) => Math.min(...[...document.querySelectorAll(`${ink} g.measure`)].filter((m) => m.querySelector("g.note")).map((m) => Number(m.id.split("-")[2])).filter((n) => n >= want)), [ink, want]);
  if (!Number.isFinite(k)) { console.log(`from bar ${want}: no note to select`); continue; }
  const box = await page.locator(`${ink} g.measure[id="m-0-${k}"] g.note`).first().boundingBox();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2); await idle();
  await page.keyboard.press("n"); await idle();
  await step(`write ${r} 0 bar ${k}`, "g");
  await step(`write ${r} 1 bar ${k}`, "g");
  await step(`undo ${r} 0`, "Control+z");
  await step(`undo ${r} 1`, "Control+z");
}
await page.waitForTimeout(1000);
const got = await page.evaluate(() => ({ frames: window.__frames, marks: window.__marks }));
writeFileSync(out, JSON.stringify(got));
// each press: what put its page in, and the longest frame from the press to the next press
const presses = got.marks.filter((m) => m.name.startsWith("T "));
for (const [i, p] of presses.entries()) {
  const end = presses[i + 1]?.start ?? Infinity;
  const how = got.marks.filter((m) => m.start >= p.start && m.start < end && /^page (patched|laid out whole)/.test(m.name)).map((m) => m.name === "page patched" ? `patched ${JSON.stringify(m.detail)}` : "whole");
  const long = got.frames.filter((f) => f.start + f.duration >= p.start && f.start < end).sort((a, b) => b.duration - a.duration)[0];
  console.log(`${p.name.slice(2).padEnd(18)} ${how.join(", ").padEnd(42)} longest frame ${long ? long.duration.toFixed(0) : "-"} ms`);
}
await browser.close();
