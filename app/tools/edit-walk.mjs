// One edit from start to finish in a real browser, with a picture at each
// step, for looking at: not a test.  It changes the piece it is pointed at
// (a new version is saved), so point it at a local server.
// node tools/edit-walk.mjs <base-url> <token-file> <out-dir> <piece-id> [touch]
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, piece, touch] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext(touch
  ? { viewport: { width: 1200, height: 1920 }, hasTouch: true, colorScheme: "light" }
  : { viewport: { width: 1440, height: 900 }, colorScheme: "dark" });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
page.on("console", (m) => { if (m.type() === "error") console.log("console", m.text()); });
let step = 0;
const shot = async (name) => {
  await page.waitForTimeout(700);
  const path = `${out}/${String(++step).padStart(2, "0")}-${name}.png`;
  await page.screenshot({ path });
  console.log(path, "|", (await page.locator(".hint").last().textContent())?.trim(), "|",
    (await page.locator(".pane.reading .where").textContent())?.trim(), "|", (await page.locator(".note").count()) ? (await page.locator(".note").first().textContent())?.trim() : "");
};
const tap = async (locator, options) => (touch ? locator.tap(options) : locator.click(options));
const tool = (title) => page.locator(`.palette [title^="${title}"]`);

await page.goto(`${base}/#/edit/${piece}`);
await page.waitForSelector(".sheet svg");
await shot("open");

// select the last note of bar 2 (a cross on G5) and move it down, then make it a normal head
const second = page.locator("#m-0-1");
const notes = second.locator("g.note");
console.log("bar 2 notes", await notes.count());
await tap(notes.last().locator(".notehead"));
await shot("note-selected");
await tap(tool("Down a step"));
await shot("moved-down");
await tap(tool("Cross notehead"));
await shot("head-toggled");

// a run of notes: shift-click (mouse) or one by one; make them crosses
if (!touch) {
  await notes.nth(0).locator(".notehead").click();
  await notes.nth(3).locator(".notehead").click({ modifiers: ["Shift"] });
  await shot("run-selected");
  await page.keyboard.press("x");
  await shot("run-crossed");
  await page.keyboard.press("Control+z");
  await shot("undone");
  // keyboard: length, dot, rest, arrows
  await notes.nth(4).locator(".notehead").click();
  await page.keyboard.press("5");
  await shot("made-quarter-bar-long");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Delete");
  await shot("next-deleted");
}

// write mode: put a note into the empty first bar by tapping its staff
await tap(tool("Write:"));
await tap(tool("Eighth note"));
const staff = page.locator("#m-0-0 g.staff").first();
const box = await staff.boundingBox();
if (touch) await page.touchscreen.tap(box.x + box.width * 0.5, box.y + box.height * 0.42);
else await page.mouse.click(box.x + box.width * 0.5, box.y + box.height * 0.42);
await shot("written-into-empty-bar");
const again = await page.locator("#m-0-0 g.staff").first().boundingBox();
if (touch) await page.touchscreen.tap(again.x + again.width * 0.8, again.y + again.height * 0.9);
else await page.mouse.click(again.x + again.width * 0.8, again.y + again.height * 0.9);
await shot("second-note-written");
await tap(tool("Select:"));

// the bar panel: a bar after, a time signature
await tap(page.locator(".pane .seg button:visible", { hasText: "Bar" }));
await tap(page.locator("button", { hasText: "Empty bar after" }));
await shot("bar-put-in");
await tap(page.locator(".pane .seg button:visible", { hasText: "Changes" }));
await shot("changes-listed");
await tap(page.locator(".pane .seg button:visible", { hasText: "Doubts" }));
if (await page.locator(".pane.side .row").count()) await tap(page.locator(".pane.side .row").first());
await shot("doubt-picked");
await tap(page.locator(".pane .seg button:visible", { hasText: "Scan" }));

await tap(page.locator("button", { hasText: "Save as new version" }));
await page.waitForTimeout(1500);
await shot("saved");
await page.goto(`${base}/#/library`);
await page.waitForTimeout(800);
await tap(page.locator(".fold").last());
await page.waitForTimeout(800);
await page.screenshot({ path: `${out}/${String(++step).padStart(2, "0")}-library-versions.png` });
await browser.close();
