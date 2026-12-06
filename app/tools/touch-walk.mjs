// The editor under a finger on the owner's tablet held upright (800 x 1280),
// for what the owner found on 2026-12-05: a tap in the hole of a half note,
// no handles on one note, a pulled head that follows the finger, a sideways
// sweep that turns the page, the tools' tab following what is selected, and
// undo and redo shown from pages drawn before, and in Play a pen that draws
// from its first touch.  Checks what it can count and
// leaves pictures to look at.  Makes a piece of its own on the server it is
// pointed at, so point it at a local one.  Given a worker token, also Check's
// list of doubts under a finger (the owner on beta.5: a row looked hovered
// and the look followed the scrolling); without one that is said to be
// skipped.
// node tools/touch-walk.mjs <base-url> <token-file> <out-dir> [<worker-token-file>]
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";
import { boxesWhereNone, caller, scannedPiece } from "./walk-pieces.mjs";

const [base, tokenFile, out, workerFile] = process.argv.slice(2);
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
// Play, a pen taken out (the owner on beta.5: "In play mode, if I take out my
// stylus and start drawing on the page, it should immediately switch to the
// drawing mode automatically and start drawing").  A pen's first touch on the
// page picks up the pen and draws from that very point; the tools' bar shows;
// a finger still turns the page and draws nothing.
{
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, isMobile: true });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { failed++; console.log("pageerror", e.message); });
  const cdp = await context.newCDPSession(page);
  let held = null;                            // the page while the pen is down
  const pen = async (points) => {
    const send = (type, [x, y]) => cdp.send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1, pointerType: "pen", force: 0.5 });
    await send("mousePressed", points[0]);
    // (held still a moment first, as a pen set down is: whatever the pick-up moves on the screen has moved by then)
    await page.waitForTimeout(300);
    held = await page.locator(".spot.seen .page").first().boundingBox();
    for (const p of points.slice(1)) await send("mouseMoved", p);
    await send("mouseReleased", points[points.length - 1]);
  };
  await page.goto(`${base}/#/piece/${made.piece}/play`);
  await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
  await page.waitForTimeout(1500);
  const leafOf = () => page.locator(".viewer").getAttribute("data-leaf");
  const strokes = () => page.locator(".spot.seen .marks path.pen").count();
  check("Play: no tool in the hand before the pen", await page.locator(".viewer").getAttribute("data-tool"), "none");
  const box = await page.locator(".spot.seen .page").first().boundingBox();
  const y = box.y + box.height * 0.45, x0 = box.x + box.width * 0.3, x1 = box.x + box.width * 0.6;
  const line = []; for (let k = 0; k <= 12; k++) line.push([x0 + ((x1 - x0) * k) / 12, y]);
  await pen(line); await page.waitForTimeout(400);
  check("Play: a pen put on the page picks up the pen", await page.locator(".viewer").getAttribute("data-tool"), "pen");
  check("and the drawing tools' bar shows", await page.locator(".tray").isVisible(), true);
  check("and its stroke is drawn", await strokes(), 1);
  // (a person aims each point at the music on the screen: the page must not move under the pen while it is down)
  check("the page did not move or change size under the pen while it drew", [held.x, held.y, held.width].map(Math.round), [box.x, box.y, box.width].map(Math.round));
  // Where the stroke is on the page, in page widths, against where the pen went
  // (0.3 to 0.6): the page may be smaller once the tools' bar takes its room,
  // and the stroke is drawn on the music, so it is measured by the page.
  const drawn = (await strokes()) ? await page.locator(".spot.seen .marks path.pen").first().boundingBox() : { x: NaN, width: NaN };
  const now = await page.locator(".spot.seen .page").first().boundingBox();
  const from = (drawn.x - now.x) / now.width, to = (drawn.x + drawn.width - now.x) / now.width;
  console.log(`     the stroke from ${from.toFixed(3)} to ${to.toFixed(3)} of the page's width, drawn from 0.300 to 0.600`);
  // (its ends are round, half the pen's width past each point: within 0.01 of a page width, 8 px here)
  check("from the pen's first point to its last, on the music where it was drawn", Math.abs(from - 0.3) < 0.01 && Math.abs(to - 0.6) < 0.01, true);
  await page.screenshot({ path: `${out}/pen-picked-up.png` });
  const here = await leafOf();
  await page.touchscreen.tap(box.x + box.width * 0.94, box.y + box.height * 0.5); await page.waitForTimeout(700);
  check("a finger then turns the page and draws nothing", [Number(await leafOf()) === Number(here) + 1, await strokes()], [true, 0]);
  await context.close();
}
// The same with a hand already on the glass, as a tablet is held: a finger
// rests on the page (and slides a little) before the pen comes down.  The pen
// still picks up and draws from its first point, and the page the hand began
// to slide goes back where it was, unturned (Task 22 review).
{
  // (turned by sliding, so that the hand's touch moves the page as it would on a tablet set so)
  await call("PUT", `/api/viewer-settings/piece/${made.piece}`, { animation: "slide", turnBy: "both", fit: "page" });
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, isMobile: true });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { failed++; console.log("pageerror", e.message); });
  const cdp = await context.newCDPSession(page);
  await page.goto(`${base}/#/piece/${made.piece}/play`);
  await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
  await page.waitForTimeout(1500);
  const leaf = () => page.locator(".viewer").getAttribute("data-leaf");
  const strokes = () => page.locator(".spot.seen .marks path.pen").count();
  const box = await page.locator(".spot.seen .page").first().boundingBox();
  const before = await leaf(), had = await strokes();   // (the stroke above is kept on this page)
  let held = null;
  // The hand: down near the bottom left of the page, then 40 px to the left, far enough to start a page sliding.
  const hand = (type, x, y) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y, id: 7 }] });
  const hx = box.x + box.width * 0.5, hy = box.y + box.height * 0.85;
  await hand("touchStart", hx, hy);
  for (let k = 1; k <= 4; k++) { await hand("touchMove", hx - 10 * k, hy); await page.waitForTimeout(16); }
  await page.waitForTimeout(150);
  const slid = await page.locator(".spot.seen .page").first().boundingBox();
  console.log(`     the hand moved the page ${Math.round(slid.x - box.x)} px before the pen came down`);
  check("the hand's touch began to slide the page (else this step proves nothing)", slid.x < box.x - 5, true);
  const send = (type, [x, y]) => cdp.send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1, pointerType: "pen", force: 0.5 });
  const y = box.y + box.height * 0.3, x0 = box.x + box.width * 0.3, x1 = box.x + box.width * 0.6;
  const line = []; for (let k = 0; k <= 12; k++) line.push([x0 + ((x1 - x0) * k) / 12, y]);
  await send("mousePressed", line[0]); await page.waitForTimeout(300);
  held = await page.locator(".spot.seen .page").first().boundingBox();
  for (const p of line.slice(1)) await send("mouseMoved", p);
  await send("mouseReleased", line[line.length - 1]);
  await page.waitForTimeout(200);
  await hand("touchEnd"); await page.waitForTimeout(800);
  check("with a hand resting on the page first, a pen still picks up the pen", await page.locator(".viewer").getAttribute("data-tool"), "pen");
  check("and draws its stroke", await strokes() - had, 1);
  check("the page did not move under the pen, the hand's slide let go", [held.x, held.y, held.width].map(Math.round), [box.x, box.y, box.width].map(Math.round));
  const now = await page.locator(".spot.seen .page").first().boundingBox();
  // (the new stroke is the one level with where the pen went, 0.3 of the page's height)
  const boxes = await page.locator(".spot.seen .marks path.pen").evaluateAll((ps) => ps.map((q) => { const r = q.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }));
  const drawn = boxes.find((r) => Math.abs((r.y + r.height / 2 - now.y) / now.height - 0.3) < 0.02) ?? { x: NaN, width: NaN };
  const from = (drawn.x - now.x) / now.width, to = (drawn.x + drawn.width - now.x) / now.width;
  console.log(`     with a hand down first: the stroke from ${from.toFixed(3)} to ${to.toFixed(3)} of the page's width, drawn from 0.300 to 0.600`);
  check("from the pen's first point to its last, with the hand down", Math.abs(from - 0.3) < 0.01 && Math.abs(to - 0.6) < 0.01, true);
  check("and the page the hand began to slide did not turn", await leaf(), before);
  await page.screenshot({ path: `${out}/pen-hand-first.png` });
  await context.close();
}

// Check's list of doubts upright, under a finger.  The owner (beta.5): "It
// highlights the bottom visible doubt in the list as if my cursor was
// hovering over it; if I scroll it moves to whichever doubt is visible latest
// in the list."  The browser keeps a hover where the last touch was, and
// moves it to whatever is under that place after a scroll; a pen held over
// the screen hovers too.  A touch device shows no hover state: after a tap,
// a scroll, and a pointer over a row the way the browser sends one, no row
// but the picked doubt looks any different from the rest.
if (workerFile) {
  const worker = readFileSync(workerFile, "utf8").trim();
  const doubts = []; for (let m = 0; m < 60; m += 2) doubts.push(m);
  const doubted = (await scannedPiece(caller(base, token), "Touch walk with doubts", 80, 3, base, worker, { doubts, second: true })).piece;
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, isMobile: true });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { failed++; console.log("pageerror", e.message); });
  await boxesWhereNone(page, 80);
  const cdp = await context.newCDPSession(page);
  const touch = (type, points) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) });
  await page.goto(`${base}/#/piece/${doubted}/check`);
  await page.waitForSelector("[data-sidebar] .rows .row");
  await page.waitForTimeout(1500);
  const list = await page.locator("[data-sidebar] .rows").boundingBox();
  // Every row in sight that looks other than a plain row, and whether it is the picked doubt.
  const marked = () => page.evaluate(() => {
    const rows = [...document.querySelectorAll("[data-sidebar] .rows .row")];
    const plain = rows.find((r) => !r.classList.contains("selected") && !r.matches(":hover"));
    const look = plain ? getComputedStyle(plain).backgroundColor : "rgba(0, 0, 0, 0)";
    return rows.filter((r) => { const b = r.getBoundingClientRect(); return b.bottom > 0 && b.top < innerHeight; })
      .filter((r) => !r.classList.contains("selected") && getComputedStyle(r).backgroundColor !== look).map((r) => r.dataset.doubt);
  });
  const swipe = async () => {
    const x = list.x + 300, y = list.y + list.height - 12;
    await touch("touchStart", [[x, y]]);
    for (let k = 1; k <= 10; k++) { await touch("touchMove", [[x, y - 9 * k]]); await page.waitForTimeout(16); }
    await touch("touchEnd", []); await page.waitForTimeout(500);
  };
  await page.touchscreen.tap(list.x + 300, list.y + list.height - 30); await page.waitForTimeout(600);
  await swipe();
  const top = await page.locator("[data-sidebar] .rows").evaluate((r) => r.scrollTop);
  // (the place the browser keeps a hover at: the bottom row in sight)
  await page.mouse.move(list.x + 300, list.y + list.height - 20); await page.waitForTimeout(300);
  check(`the list scrolled under a finger (${top} px)`, top > 0, true);
  check("after a tap and a scroll, no row in the list looks hovered or picked but the picked doubt", await marked(), []);
  await swipe();
  await page.mouse.move(list.x + 300, list.y + list.height - 20); await page.waitForTimeout(300);
  check("nor after scrolling again", await marked(), []);
  await page.screenshot({ path: `${out}/doubts-list-scrolled.png` });
  await context.close();
} else console.log("     skipped: Check's list of doubts under a finger (needs a worker token)");
await browser.close();
console.log(failed ? `${failed} FAILED` : "all well");
process.exit(failed ? 1 : 0);
