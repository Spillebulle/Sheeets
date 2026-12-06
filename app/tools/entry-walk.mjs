// Writing notes as a percussionist does, in a real browser: aimed with the
// mouse and with a finger, on a drum kit, a one-line snare drum and a
// xylophone; drums written from their buttons, moved drum by drum, pulled
// up and down; cue notes; and a scroll that writes nothing.  Checks what it
// can count and leaves pictures to look at.  It makes a piece of its own on
// the server it is pointed at, so point it at a local one.
// node tools/entry-walk.mjs <base-url> <token-file> <out-dir>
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
// Every change is saved by itself since Task 12, so each pass has a piece of its own.
const fresh = () => call("POST", "/api/pieces/new", { title: "Entry walk", instruments: [
  { name: "Drum kit", clefs: ["percussion"] }, { name: "Snare drum", clefs: ["percussion"], lines: 1 }, { name: "Xylophone", clefs: ["treble"] }], bars: 8, key: 2 });
const pieces = [];

const browser = await chromium.launch({ channel: "msedge" });
let failed = 0, step = 0;
const check = (what, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) failed++; console.log(ok ? "ok  " : "FAIL", what, ok ? "" : `${JSON.stringify(got)} is not ${JSON.stringify(want)}`); };

async function opened(viewport, touch, scheme) {
  const made = await fresh();
  pieces.push(made.piece);
  const context = await browser.newContext({ viewport, deviceScaleFactor: touch ? 2 : 1, hasTouch: touch, isMobile: touch, colorScheme: scheme });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { failed++; console.log("pageerror", e.message); });
  await page.goto(`${base}/#/piece/${made.piece}/edit`);
  await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure");
  await page.waitForTimeout(3500);                       // the device's desk
  if (!(await page.locator('.editor[data-writing="true"]').count())) await page.locator("[data-mode=\"write\"]").click();
  return page;
}
// (and no note shown ahead of its drawing, as in edit-walk)
const idle = async (page) => { await page.waitForTimeout(60); await page.waitForSelector('.editor[data-busy="false"]'); await page.waitForFunction(() => !document.querySelector(".spot.desk-row [data-ghost]"), null, { timeout: 15000 }).catch(() => {}); await page.waitForTimeout(80); };
const staff = (page, p, m) => page.evaluate(([p, m]) => {
  const lines = [...document.querySelectorAll(`.ink:not(.off) [id="m-0-${m}"] > g.staff`)][p].querySelectorAll(":scope > path");
  const a = lines[0].getBoundingClientRect(), b = lines[lines.length - 1].getBoundingClientRect();
  return { x: a.left, y: a.top + a.height / 2, w: a.width, h: b.top + b.height / 2 - (a.top + a.height / 2) };
}, [p, m]);
const label = (page) => page.evaluate(() => document.querySelector("[data-aim] text")?.textContent ?? null);
const notes = (page, p, m) => page.evaluate(([p, m]) => [...document.querySelectorAll(`.ink:not(.off) [id="m-0-${m}"] > g.staff`)][p].querySelectorAll("g.note").length, [p, m]);
const heads = (page, p, m) => page.evaluate(([p, m]) => [...[...document.querySelectorAll(`.ink:not(.off) [id="m-0-${m}"] > g.staff`)][p].querySelectorAll("g.note use")]
  .map((u) => (u.getAttribute("xlink:href") ?? u.getAttribute("href") ?? "").slice(1, 5)), [p, m]);
const shot = async (page, name) => { await idle(page); await page.screenshot({ path: `${out}/${String(++step).padStart(2, "0")}-${name}.png` }); };

// ---- with a mouse: aimed, then written
{
  const page = await opened({ width: 1440, height: 900 }, false, "light");
  const kit = await staff(page, 0, 1), space = kit.h / 4;
  await page.mouse.move(kit.x + kit.w * 0.15, kit.y + 1.5 * space);       // the third space, beat 1
  await page.waitForTimeout(100);
  check("the place under the mouse is named before anything is written", await label(page), "Snare drum · Beat 1");
  await page.mouse.click(kit.x + kit.w * 0.15, kit.y + 1.5 * space); await idle(page);
  await page.mouse.move(kit.x + kit.w * 0.4, kit.y - 0.5 * space); await page.waitForTimeout(100);
  check("over the staff it is the hi-hat, at the beat it falls on", (await label(page))?.startsWith("Hi-hat · Beat"), true);
  await page.mouse.click(kit.x + kit.w * 0.4, kit.y - 0.5 * space); await idle(page);
  check("a hi-hat is written with a cross where no head was chosen", (await heads(page, 0, 1)).includes("E0A9"), true);
  await shot(page, "mouse-kit");
  // a drum's own button chooses what the next tap writes, at whatever height
  await page.locator('[data-drum="1"]').click();
  check("the bass drum button writes nothing by itself", await notes(page, 0, 1), 2);
  await page.mouse.move(kit.x + kit.w * 0.65, kit.y - 1.5 * space); await page.waitForTimeout(100);
  check("with the bass drum chosen a place over the staff is named the bass drum", (await label(page))?.split(" · ")[0], "Bass drum");
  await page.mouse.click(kit.x + kit.w * 0.65, kit.y - 1.5 * space); await idle(page);
  check("and the tap writes it there, on the bass drum's place", await notes(page, 0, 1), 3);
  await page.locator('[data-drum="any"]').click();
  // up and down from drum to drum
  const selectedY = () => page.evaluate(() => { const el = document.querySelector(".ink:not(.off) g.note.sel .notehead") ?? document.querySelector(".ink:not(.off) g.note.sel"), r = el?.getBoundingClientRect(); return r ? r.top + r.height / 2 : null; });
  const low = await selectedY();
  await page.keyboard.press("ArrowUp"); await idle(page);
  check("up from the bass drum is the floor tom, a space higher", Math.round(((low ?? 0) - ((await selectedY()) ?? 0)) / space), 1);
  await page.keyboard.press("ArrowUp"); await page.keyboard.press("ArrowUp"); await page.keyboard.press("ArrowUp"); await idle(page);
  check("and three drums on, the snare drum less a step under the bass drum's place", Math.round(((low ?? 0) - ((await selectedY()) ?? 0)) / (space / 2)), 5);
  // xylophone in two sharps: the name says the sharp
  const xyl = await staff(page, 2, 2);
  await page.mouse.move(xyl.x + xyl.w * 0.15, xyl.y); await page.waitForTimeout(100);
  check("a place on a pitched staff is named as the key makes it", await label(page), "F♯5 · Beat 1");
  await page.mouse.click(xyl.x + xyl.w * 0.15, xyl.y); await idle(page);
  const scales = () => page.evaluate(() => [...[...document.querySelectorAll('.ink:not(.off) [id="m-0-2"] > g.staff')][2].querySelectorAll("g.note")]
    .map((n) => Number(/scale\(([\d.]+)/.exec(n.querySelector(".notehead use")?.getAttribute("transform") ?? "")?.[1] ?? 0)));
  // While writing, Q makes the next notes cues; with notes selected, those.
  await page.keyboard.press("q");
  await page.mouse.click(xyl.x + xyl.w * 0.4, xyl.y + xyl.h / 4); await idle(page);
  await page.keyboard.press("q");
  let k = await scales();
  check("a note written as a cue is drawn small, beside a note of the player's own", [k[0] > 0.65, k[1] < 0.65], [true, true]);
  await page.locator("[data-mode=\"select\"]").click();
  const first = await page.evaluate(() => { const r = [...document.querySelectorAll('.ink:not(.off) [id="m-0-2"] > g.staff')][2].querySelector("g.note .notehead").getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
  await page.mouse.click(first.x, first.y); await idle(page);
  await page.keyboard.press("q"); await idle(page);
  k = await scales();
  check("a note selected and made a cue is drawn small", k[0] < 0.65, true);
  await shot(page, "mouse-cue");
  await page.close();
}

// ---- with a finger, on the owner's tablet held upright
for (const scheme of ["dark", "light"]) {
  const page = await opened({ width: 800, height: 1280 }, true, scheme);
  const snare = await staff(page, 1, 4);
  const before = await notes(page, 1, 4);
  await page.touchscreen.tap(snare.x + snare.w * 0.2, snare.y); await idle(page);
  check(`${scheme}: a tap on the one-line staff writes a note there`, await notes(page, 1, 4), before + 1);
  // a finger that moves at once scrolls and writes nothing
  const cdp = await page.context().newCDPSession(page);
  const touch = (type, x, y) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });
  const kit = await staff(page, 0, 4), space = kit.h / 4, x = kit.x + kit.w * 0.6;
  const drawn = await notes(page, 0, 4);
  await touch("touchStart", x, kit.y + space); for (let k = 1; k <= 6; k++) await touch("touchMove", x, kit.y + space + 8 * k); await touch("touchEnd");
  await idle(page);
  check(`${scheme}: a finger that scrolls writes nothing`, await notes(page, 0, 4), drawn);
  // held still, the finger aims: the note follows it up, and is written where it is let go
  await touch("touchStart", x, kit.y + 3 * space); await page.waitForTimeout(500);
  await touch("touchMove", x, kit.y + 2 * space); await touch("touchMove", x, kit.y + 1.5 * space); await page.waitForTimeout(100);
  check(`${scheme}: a held finger names where the note will go`, (await label(page))?.split(" · ")[0], "Snare drum");
  await page.screenshot({ path: `${out}/${String(++step).padStart(2, "0")}-${scheme}-aiming.png` });
  await touch("touchEnd"); await idle(page);
  check(`${scheme}: and it is written where the finger was let go`, await notes(page, 0, 4), drawn + 1);
  // the note just written, pulled up a drum with the finger
  const head = await page.evaluate(() => { const r = (document.querySelector(".ink:not(.off) g.note.sel .notehead") ?? document.querySelector(".ink:not(.off) g.note.sel"))?.getBoundingClientRect(); return r ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null; });
  if (head) {
    await touch("touchStart", head.x, head.y); await touch("touchMove", head.x, head.y - space * 0.6); await touch("touchMove", head.x, head.y - space); await page.waitForTimeout(80);
    check(`${scheme}: a selected note pulled up says the drum it will be`, await label(page), "High tom");
    await touch("touchEnd"); await idle(page);
  } else { failed++; console.log("FAIL no note selected after writing"); }
  await shot(page, `${scheme}-tablet`);
  await page.close();
}

// ---- a phone, to see that the writing strip leaves the music room
{
  const page = await opened({ width: 390, height: 844 }, true, "light");
  await page.locator('.tab[data-tab="marks"]').tap();
  await shot(page, "phone-marks");
  await page.close();
}
await browser.close();
for (const id of pieces) await call("DELETE", `/api/pieces/${id}`).catch(() => {});
console.log(failed ? `${failed} FAILED` : "all well");
process.exit(failed ? 1 : 0);
