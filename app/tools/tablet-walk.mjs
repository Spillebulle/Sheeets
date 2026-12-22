// What a player does on a tablet, in a browser that says it is one: the editor
// with the music on the whole screen, a page in the screen's own shape, and two
// fingers on a page while writing on it.
// node tools/tablet-walk.mjs <base-url> <token-file> <piece-id> <out-dir>
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, piece, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
const check = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${what}${more !== "" ? ` (${more})` : ""}`); };

for (const [name, width, height] of [["upright", 800, 1280], ["lying", 1280, 800]]) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
  const shot = (what) => page.screenshot({ path: `${out}/${name}-${what}.png` });

  // ------------------------------------------------------------- the editor
  await page.goto(`${base}/#/piece/${piece}/edit`);
  await page.locator(".spot.desk-row .ink:not(.off) g.note").first().waitFor();
  const paper = await page.locator(".piece .stage.desk").boundingBox();
  check(`${name}: the music has most of the screen`, paper.width > width * 0.95 && paper.height > height * (name === "upright" ? 0.7 : 0.5), `${Math.round(paper.width)}x${Math.round(paper.height)}`);
  check(`${name}: the staff lines have ink`, (await page.locator(".spot.desk-row .ink:not(.off) g.staff > path").first().evaluate((p) => getComputedStyle(p).stroke)) === "rgb(0, 0, 0)");
  await shot("editor");
  // (Edit keeps Piece and Changes, and Bar on a piece with no original: F15)
  for (const side of ["piece", "changes", "bar"]) {
    // (held upright the three are behind one button)
    if (!(await page.locator(`[data-side-button="${side}"]:visible`).count()) && (await page.locator("[data-sides-menu]:visible").count())) await page.locator("[data-sides-menu]").tap();
    if (!(await page.locator(`[data-side-button="${side}"]:visible`).count())) { check(`${name}: ${side} is offered`, false); continue; }
    await page.locator(`[data-side-button="${side}"]:visible`).tap();
    const pane = await page.locator("section.side").boundingBox();
    check(`${name}: ${side} opens`, !!pane && pane.height > 100);
    await shot(`editor-${side}`);
    await page.locator("section.side [aria-label^=Close]").first().tap();
    check(`${name}: ${side} closes`, !(await page.locator("section.side").isVisible()));
  }

  // ------------------------------------------------------------- the viewer
  // (Play on the piece screen since Task 9: its pages are `.spot.seen .page`)
  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.locator(".spot.seen .page:not([data-drawn='0'])").first().waitFor();
  await page.waitForTimeout(1500);
  await page.touchscreen.tap(width / 2, height / 2);
  const sheet = await page.locator(".spot.seen .paper").first().boundingBox();
  const print = await page.locator(".viewer").getAttribute("data-print");
  check(`${name}: the page fills the height`, sheet.height > height * 0.975, `${print}, ${Math.round(sheet.width)}x${Math.round(sheet.height)}`);
  await shot("viewer");

  const cdp = await context.newCDPSession(page);
  const touch = (type, points) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) });
  const zoom = async () => Number(await page.locator(".viewer").getAttribute("data-zoom"));
  const spread = async (x, y, from, to) => {
    await touch("touchStart", [[x - from, y]]);
    await touch("touchStart", [[x - from, y], [x + from, y]]);
    for (let k = 1; k <= 10; k++) { const d = from + ((to - from) * k) / 10; await touch("touchMove", [[x - d, y], [x + d, y]]); }
    await touch("touchEnd", []);
    await page.waitForTimeout(300);
  };
  await page.touchscreen.tap(width / 2, height / 2).catch(() => {});
  if (!(await page.getByRole("button", { name: "Write on the page" }).isVisible())) await page.touchscreen.tap(width / 2, height / 2);
  await page.getByRole("button", { name: "Write on the page" }).tap();
  const marks = () => page.locator(".spot.seen svg.marks path").count();
  await page.waitForTimeout(800);              // those from before have come
  const before = await marks();
  await spread(width / 2, height / 3, 60, 180);
  check(`${name}: two fingers hold the page closer`, Math.abs((await zoom()) - 300) < 12, `${await zoom()}%`);
  check(`${name}: and draw nothing`, (await marks()) === before);
  await shot("zoomed");
  // One finger draws until a pen is seen: the stroke is where the finger was.
  await touch("touchStart", [[300, 300]]);
  for (let k = 1; k <= 8; k++) await touch("touchMove", [[300 + k * 12, 300 + (k % 2) * 6]]);
  await touch("touchEnd", []);
  await page.waitForTimeout(300);
  const ink = await page.locator(".spot.seen svg.marks path").last().boundingBox();
  check(`${name}: a stroke on the page held closer is where it was drawn`, (await marks()) === before + 1 && Math.abs(ink.x - 300) < 12 && Math.abs(ink.width - 96) < 24, `${Math.round(ink.x)} +${Math.round(ink.width)}`);
  await shot("written");
  await page.getByRole("button", { name: "Undo" }).tap();
  await page.getByRole("button", { name: "The whole page" }).tap();
  check(`${name}: and the whole page again`, (await zoom()) === 100);
  await page.waitForTimeout(800);
  check(`${name}: writing did not move the music to another layout`, (await page.locator(".viewer").getAttribute("data-print")) === print);

  if (name === "upright") {
    await page.getByRole("button", { name: "Done" }).tap();
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.waitForTimeout(1500);
    check("turned round, the pages are the same ones, two of them", (await page.locator(".viewer").getAttribute("data-print")) === print && (await page.locator(".spot.seen .page").count()) === 2);
    if (!(await page.locator(".viewer .bar").count())) await page.touchscreen.tap(640, 400);
    await page.getByRole("button", { name: "View settings" }).tap();
    const shape = page.getByLabel("Paper shape");
    await shape.scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${out}/paper-shape.png` });
    check("the paper is this screen's", /10:16/.test(await shape.textContent()), await shape.textContent());
    const became = async (value, wanted) => {
      await shape.tap();
      await page.locator(`.dropdown-sheet [data-choice="${value}"]`).tap();
      await page.waitForFunction((w) => document.querySelector(".viewer").dataset.print.startsWith(w), wanted, { timeout: 15000 }).catch(() => {});
      check(`another shape: ${value}`, (await page.locator(".viewer").getAttribute("data-print")).startsWith(wanted), await page.locator(".viewer").getAttribute("data-print"));
    };
    await became("3x4", "s2100x2800");
    await became("page", "page");
    await became("window", "s2100x2600");
    await became("screen", print);
  }
  await context.close();
}
await browser.close();
console.log(bad ? `${bad} wrong` : "all right");
process.exit(bad ? 1 : 0);
