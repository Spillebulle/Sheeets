// The editor under a finger on the owner's tablet held upright (800 x 1280),
// for what the owner found on 2026-12-05: a tap in the hole of a half note,
// no handles on one note, a pulled head that follows the finger, a sideways
// sweep that turns the page, the tools' tab following what is selected, and
// undo and redo shown from pages drawn before.  Checks what it can count and
// leaves pictures to look at.  Makes a piece of its own on the server it is
// pointed at, so point it at a local one.
// node tools/touch-walk.mjs <base-url> <token-file> <out-dir>
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
const made = await call("POST", "/api/pieces/new", { title: "Touch walk", instruments: [{ name: "Marimba", clefs: ["treble"] }], bars: 160 });
const ops = [];
for (let m = 0; m < 160; m++) for (const [k, step] of [[0, "C"], [2, "E"]]) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: String(k), type: "half", dots: 0, step, octave: 5 });
ops.push({ op: "dynamic", part: "P1", measure: 1, note: 0, value: "ff" });
await call("POST", `/api/versions/${made.version}/edits`, { ops });

const browser = await chromium.launch({ channel: "msedge" });
let failed = 0;
const check = (what, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) failed++; console.log(ok ? "ok  " : "FAIL", what, ok ? "" : `${JSON.stringify(got)} is not ${JSON.stringify(want)}`); };

for (const scheme of ["light", "dark"]) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, colorScheme: scheme });
  await context.addInitScript((t) => { localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.editzoom", "1"); }, token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { failed++; console.log("pageerror", e.message); });
  const cdp = await context.newCDPSession(page);
  const touch = (type, points) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) });
  const idle = async () => { await page.waitForTimeout(80); await page.waitForSelector('.editor[data-busy="false"]'); await page.waitForTimeout(150); };
  await page.goto(`${base}/#/piece/${made.piece}/edit`);
  await page.waitForSelector(".ink:not(.off) g.measure");
  await page.waitForTimeout(3500);
  if (await page.locator('.editor[data-writing="true"]').count()) await page.locator('[data-mode="select"]').tap();
  const head = (m, k) => page.evaluate(([m, k]) => { const r = document.querySelectorAll(`.ink:not(.off) [id="m-0-${m}"] g.note .notehead`)[k].getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, h: r.height }; }, [m, k]);
  const selected = () => page.evaluate(() => [...document.querySelectorAll(".ink:not(.off) g.note.sel")].map((n) => n.id));
  const tab = () => page.evaluate(() => document.querySelector(".tab.on")?.dataset.tab ?? null);
  const handles = () => page.locator("[data-end]").count();

  // the hole of a half note
  const hole = await head(2, 1);
  await page.touchscreen.tap(hole.x, hole.y); await idle();
  check(`${scheme}: a tap in the hole of a half note selects it`, await selected(), ["n-0-2-1"]);
  check(`${scheme}: one note selected has no handles to drag`, await handles(), 0);
  check(`${scheme}: and the tools open at Notes`, await tab(), "notes");

  // a pulled head follows the finger before it is let go
  const before = await head(2, 1);
  await touch("touchStart", [[before.x, before.y]]);
  for (let k = 1; k <= 4; k++) await touch("touchMove", [[before.x, before.y - (before.h / 4) * k]]);
  await page.waitForTimeout(60);
  const during = await head(2, 1);
  check(`${scheme}: a pulled head stands two places higher while the finger is still down`, Math.round((before.y - during.y) / (before.h / 2)), 2);
  await page.screenshot({ path: `${out}/${scheme}-pulling.png` });
  await touch("touchEnd", []); await idle();
  const after = await head(2, 1);
  check(`${scheme}: and stays where it was shown once let go`, Math.round((before.y - after.y) / (before.h / 2)), 2);

  // undo and redo, from pages drawn before
  const drawnBefore = await page.evaluate(() => document.querySelector(".paper").dataset.drawn);
  await page.locator('button[aria-label="Undo"]').tap(); await page.waitForTimeout(120);
  check(`${scheme}: undo puts the head back`, Math.round(((await head(2, 1)).y - before.y)), 0);
  await page.locator('button[aria-label="Redo"]').tap(); await page.waitForTimeout(120);
  check(`${scheme}: redo moves it again`, Math.round((before.y - (await head(2, 1)).y) / (before.h / 2)), 2);
  check(`${scheme}: neither asked for a page to be drawn anew`, Number(await page.evaluate(() => document.querySelector(".paper").dataset.drawn)) - Number(drawnBefore), 2);

  // a dynamic selected: Dynamics
  const ff = await page.evaluate(() => { const r = document.querySelector(".ink:not(.off) g.dynam").getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
  await page.touchscreen.tap(ff.x, ff.y); await idle();
  check(`${scheme}: a dynamic selected opens Dynamics`, await tab(), "dynamics");
  await page.screenshot({ path: `${out}/${scheme}-dynamic.png` });

  // two notes: handles
  await page.locator('[data-tab="passage"]').tap();
  await page.locator('[data-tool="gather"]').tap();
  const a = await head(3, 0), b = await head(3, 1);
  await page.touchscreen.tap(a.x, a.y); await idle(); await page.touchscreen.tap(b.x, b.y); await idle();
  check(`${scheme}: picking notes one by one, the tools open at Notes`, await tab(), "notes");
  await page.locator('[data-tab="passage"]').tap(); await page.locator('[data-tool="gather"]').tap();
  check(`${scheme}: two notes selected next to each other have their handles`, await handles(), 2);

  // a sweep sideways turns the page where it fits, and not when it is larger
  const pageNo = () => page.evaluate(() => Number(document.querySelector(".editor").dataset.deskPage));
  const sweep = async (dx) => { const y = 700, x = 400; await touch("touchStart", [[x, y]]); for (let k = 1; k <= 6; k++) await touch("touchMove", [[x + (dx * k) / 6, y + k]]); await touch("touchEnd", []); await idle(); };
  const first = await pageNo();
  await sweep(-260);
  check(`${scheme}: a sweep to the left turns to the next page`, await pageNo(), first + 1);
  await sweep(260);
  check(`${scheme}: and to the right back again`, await pageNo(), first);
  await page.locator('button[aria-label="Page larger"]').tap(); await page.locator('button[aria-label="Page larger"]').tap(); await idle();
  await sweep(-260);
  check(`${scheme}: made larger, a sweep moves the page and turns nothing`, await pageNo(), first);
  while (await page.locator('button[aria-label="Page smaller"]:not([disabled])').count()) { await page.locator('button[aria-label="Page smaller"]').tap(); await page.waitForTimeout(150); }
  await idle();

  // Write: the switch in sight, and the tab no longer follows
  await page.locator('[data-mode="write"]').tap(); await idle();
  await page.screenshot({ path: `${out}/${scheme}-writing.png` });
  await context.close();
}
await browser.close();
console.log(failed ? `${failed} FAILED` : "all well");
process.exit(failed ? 1 : 0);
