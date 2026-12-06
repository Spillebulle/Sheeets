// Edit on the piece screen from an empty piece to a saved one in a real browser: written by
// key and by tap, selected by drag, handles and held finger, copied into
// another piece, its signs put in and taken out, and back to Play.  Checks
// what it can count and leaves a picture of every step to look at.  (Moved to
// the piece screen in Task 12: the desk's page is `.spot.desk-row`, and only
// its drawing shown counts, not the ones it keeps for undo.)  It makes pieces of its own
// on the server it is pointed at, so point it at a local one.
// node tools/edit-walk.mjs <base-url> <token-file> <out-dir> [touch]
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, touch] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
const SNARE = { name: "Snare drum", clefs: ["percussion"], lines: 1 }, PIANO = { name: "Piano", clefs: ["treble", "bass"] };
const solo = await call("POST", "/api/pieces/new", { title: "Walk one", composer: "The walk", instruments: [{ name: "Vibraphone", clefs: ["treble"] }], bars: 12, key: 1 });
const duo = await call("POST", "/api/pieces/new", { title: "Walk two", instruments: [PIANO, SNARE], bars: 16 });

const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext(touch
  ? { viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, colorScheme: "dark" }
  : { viewport: { width: 1440, height: 900 }, colorScheme: "dark" });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
let failed = 0, step = 0;
page.on("pageerror", (e) => { if (page.url() === "about:blank") return; failed++; console.log("pageerror", e.message); });
page.on("console", (m) => { if (m.type() === "error") console.log("console", m.text()); });
// (and no note shown ahead of its drawing: presses typed fast are drawn after their frame)
const idle = async () => { await page.waitForTimeout(60); await page.waitForSelector('.editor[data-busy="false"]'); await page.waitForFunction(() => !document.querySelector(".spot.desk-row [data-ghost]"), null, { timeout: 15000 }).catch(() => {}); await page.waitForTimeout(60); };
const shot = async (name) => { await idle(); await page.screenshot({ path: `${out}/${String(++step).padStart(2, "0")}-${name}.png` }); };
const check = (what, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) failed++; console.log(ok ? "ok  " : "FAIL", what, ok ? "" : `${JSON.stringify(got)} is not ${JSON.stringify(want)}`); };
const tap = async (x, y, options) => (touch ? page.touchscreen.tap(x, y) : page.mouse.click(x, y, options));
const press = async (selector) => { await (touch ? page.locator(selector).tap() : page.locator(selector).click()); await idle(); };
const key = async (name) => { await page.keyboard.press(name); await idle(); };
const tab = async (id) => { if (!(await page.locator(`.tab.on[data-tab="${id}"]`).count())) await press(`.tab[data-tab="${id}"]`); };
const tool = async (id, at) => { await tab(at); await press(`[data-tool="${id}"]`); };
const SHOWN = ".spot.desk-row .ink:not(.off)";
const count = (selector) => page.locator(`${SHOWN} ${selector}`).count();
const notes = (m) => count(`#m-0-${m} g.note`);
const staffBox = async (m, k = 0) => page.evaluate(([m, k]) => {
  const lines = [...document.querySelectorAll(`.spot.desk-row .ink:not(.off) #m-0-${m} > g.staff`)][k].querySelectorAll(":scope > path");
  const a = lines[0].getBoundingClientRect(), b = lines[lines.length - 1].getBoundingClientRect();
  return { x: a.left, y: a.top, w: a.width, h: b.bottom - a.top };
}, [m, k]);
const open = async (piece) => { await page.goto("about:blank"); await page.goto(`${base}/#/piece/${piece}/edit`); await page.waitForSelector(`${SHOWN} g.measure`); await idle(); };
const saved = () => page.waitForSelector('.piece[data-unsent="0"][data-save-line="Saved"]', { timeout: 30000 }).then(() => true, () => false);
const ranges = () => page.locator("rect.range").count();

// ---- written by key
await open(solo.piece);
check("an empty piece opens for writing", await page.locator(".editor").getAttribute("data-writing"), "true");
await shot("empty");
for (const k of ["c", "d", "e", "f"]) await page.keyboard.press(k);      // faster than the server draws
await idle();
check("four quarters typed at once", await notes(0), 4);
await key("4");
for (const k of "gabcdefg") await page.keyboard.press(k);
await idle();
check("eight eighths in the next bar", await notes(1), 8);
// (Alt+1..3 change mode on the piece screen: the triplet is the tool's)
await key("5"); await tool("tuplet-3", "notes");
for (const k of "cde") await page.keyboard.press(k);
await idle();
check("a triplet", [await notes(2), await count("#m-0-2 g.tuplet")], [3, 1]);
await shot("typed");

// ---- written by tap
let s = await staffBox(3);
await tool("quarter", "notes");
await tap(s.x + s.w * 0.1, s.y + s.h / 2); await idle();
s = await staffBox(3);
check("a tap at the left of an empty bar writes on its first beat", await notes(3), 1);
await shot("tapped");

// ---- selected and marked
await key("Escape"); await key("Escape");
const head = async (m, k) => { const r = await page.locator(`${SHOWN} #m-0-${m} g.note .notehead`).nth(k).boundingBox(); return [r.x + r.width / 2, r.y + r.height / 2]; };
await tap(...await head(0, 0)); await idle();
check("one note selected", await count("g.note.sel"), 1);
if (touch) { await tool("extend", "passage"); await tap(...await head(1, 7)); } else await page.mouse.click(...await head(1, 7), {}), await page.mouse.click(...await head(0, 0)), await page.keyboard.down("Shift"), await page.mouse.click(...await head(1, 7)), await page.keyboard.up("Shift");
await idle();
check("a run of notes selected", await count("g.note.sel"), 12);
await shot("run");
await tool("crescendo", "dynamics");
check("a hairpin over them", await count("g.hairpin"), 1);
await tool("slur", "marks");
check("a slur over them", await count("g.slur"), 1);
await tap(...await head(1, 0)); await idle();
await tool("accent", "marks"); await tool("dyn-f", "dynamics");
check("an accent and a dynamic", [await count("#m-0-1 g.artic"), await count("#m-0-1 g.dynam")], [1, 1]);
await shot("signs");
const box = await page.locator(`${SHOWN} g.dynam`).first().boundingBox();
await tap(box.x + box.width / 2, box.y + box.height / 2); await idle();
check("a tap on the dynamic selects it", await page.locator(".signs b").textContent(), "f");
await shot("sign-selected");
await press('.bar [aria-label="Delete"]');
check("and it is taken out", await count("g.dynam"), 0);

// ---- notes picked one by one
await key("Escape"); await key("Escape");
if (touch) await tool("gather", "passage"); else await page.keyboard.down("Control");
for (const k of [0, 2, 5]) { await tap(...await head(1, k)); await idle(); }
check("three notes picked, with nothing between them", [await count("g.note.sel"), await ranges()], [3, 0]);
await tap(...await head(1, 5)); await idle();
check("and one left out again", await count("g.note.sel"), 2);
if (touch) await tool("gather", "passage"); else await page.keyboard.up("Control");
await shot("picked");
await press('.bar [aria-label="Copy"]');
const e4 = await staffBox(4);
await tap(e4.x + e4.w * 0.5, e4.y + e4.h * 0.5); await idle();
await press('.bar [aria-label="Paste"]');
check("the two are pasted with a rest between", [await notes(4), (await count("#m-0-4 g.rest")) > 0], [2, true]);
await shot("picked-pasted");
await key("Control+z");

// ---- dragged over bars
const a = await staffBox(0), b = await staffBox(2);
const from = [a.x + a.w * 0.97, a.y + a.h * 0.5], to = [b.x + b.w * 0.97, b.y + b.h * 0.5];
if (touch) {
  const cdp = await context.newCDPSession(page);
  const send = (type, x, y) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y }] });
  await send("touchStart", a.x + 30, from[1]); await page.waitForTimeout(500);
  for (let k = 1; k <= 8; k++) await send("touchMove", a.x + 30 + ((to[0] - a.x - 30) * k) / 8, from[1] + ((to[1] - from[1]) * k) / 8);
  await send("touchEnd");
} else {
  await page.mouse.move(a.x + a.w * 0.15, from[1]); await page.mouse.down(); await page.mouse.move(to[0], to[1], { steps: 8 }); await page.mouse.up();
}
await idle();
check("a drag selects a stretch", (await ranges()) > 0, true);
await shot("dragged");
await press('.bar [aria-label="Copy"]');
await shot("copied");

// ---- bars
const c = await staffBox(5);
await tap(c.x + c.w * 0.5, c.y + c.h * 0.5); await idle();
check("a tap on an empty bar selects it", [await ranges(), await page.locator(".hint").textContent()].slice(0, 1), [1]);
await tool("multi-rest", "bars");
await page.locator('[data-ask="count"]').fill("11"); await page.keyboard.press("Enter"); await idle();
check("a rest of eleven bars", await count("g.multiRest"), 1);
await shot("multi-rest");
const r = await staffBox(5);
await tap(r.x + r.w * 0.5, r.y + r.h * 0.5); await idle();
check("the rest says what can be done with it", (await page.locator("[data-resting] b").textContent()).replace(/\s+/g, " "), "A rest of 11 bars, 6 to 16");
await shot("rest-chosen");
await press("[data-resting] .primary");
check("the bar in the middle is offered", await page.locator('[data-ask="bar"]').inputValue(), "11");
await page.locator('[data-ask="bar"]').fill("9"); await page.keyboard.press("Enter"); await idle();
check("opened: a rest, a bar, a rest", [await count("g.multiRest"), await page.locator(".editor").getAttribute("data-writing")], [2, "true"]);
await key("5"); await key("g");
check("and written in", [await notes(8), await count("g.multiRest")], [1, 2]);
await shot("rest-opened");
for (let k = 0; k < 2; k++) await key("Control+z");
await key("Escape"); await key("Escape");
check("one rest again", await count("g.multiRest"), 1);
await tap(r.x + r.w * 0.5, r.y + r.h * 0.5); await idle();
await tool("rehearsal", "text"); await page.locator('[data-ask="text"]').fill("A"); await page.keyboard.press("Enter"); await idle();
check("a rehearsal mark", await count("g.reh"), 1);
await tool("repeat-end", "bars");
await tool("ending-1", "bars");
await tool("tempo", "text"); await page.locator('[data-ask="text"]').fill("Allegro 1/4 = 132"); await page.keyboard.press("Enter"); await idle();
check("a tempo", await count("g.tempo"), 1);
await shot("bars");
// (no Save: every change is sent by itself)
check("there is no Save button", await page.getByRole("button", { name: /^Save/ }).count(), 0);
check("saved by itself", await saved(), true);
await shot("saved");

// ---- pasted into another piece
await open(duo.piece);
await shot("other-piece");
const d = await staffBox(2, 0);
await key("Escape");
await tap(d.x + d.w * 0.5, d.y + d.h * 0.5); await idle();
await press('.bar [aria-label="Paste"]');
check("what was copied is in the other piece", (await count("#m-0-2 g.note")) + (await count("#m-0-3 g.note")) + (await count("#m-0-4 g.note")) > 8, true);
await shot("pasted");
await press('.bar [aria-label="Delete"]');
check("and the selection is emptied", await count("g.note"), 0);
await key("Control+z");
await tool("bars-out", "bars");
await shot("removed");

// ---- back to Play, at the same place and the same size
const width = (await page.locator(".spot.desk-row .page").boundingBox()).width;
const deskPage = await page.locator(".spot.desk-row").getAttribute("data-page");
await page.keyboard.press("Alt+1");
await page.waitForSelector('.piece[data-piece-mode="play"]');
await page.waitForTimeout(900);
check("Play is on the page Edit left", await page.locator(".piece").getAttribute("data-shown-page"), deskPage);
check("the page is as wide as in Edit", Math.abs((await page.locator(".spot.seen:not(.desk-row) .page").first().boundingBox()).width - width) < 2, true);
check("and the last change is saved", await saved(), true);
await page.screenshot({ path: `${out}/${String(++step).padStart(2, "0")}-play.png` });
for (const p of [solo.piece, duo.piece]) await call("DELETE", `/api/pieces/${p}`).catch(() => {});
await browser.close();
console.log(failed ? `${failed} failed` : "all as it should be");
process.exit(failed ? 1 : 0);
