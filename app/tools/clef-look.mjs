// The clef question opened on a made-up piece, its list open, in both themes
// and at desktop and tablet size.  It makes a piece of its own on the server
// it is pointed at, so point it at a local one.
// node tools/clef-look.mjs <base-url> <token-file> <out-dir>
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const r = await fetch(base + "/api/pieces/new", { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
  body: JSON.stringify({ title: "Clef look", instruments: [{ name: "Marimba", clefs: ["treble"] }], bars: 8 }) });
const { piece } = await r.json();
const browser = await chromium.launch({ channel: "msedge" });
for (const [scheme, touch] of [["dark", false], ["light", false], ["dark", true]]) {
  const context = await browser.newContext(touch
    ? { viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, colorScheme: scheme }
    : { viewport: { width: 1440, height: 900 }, colorScheme: scheme });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.goto(`${base}/#/piece/${piece}/edit`);
  await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure");
  await page.waitForTimeout(800);
  const m = page.locator(".spot.desk-row .ink:not(.off) #m-0-2 g.staff").first();
  const box = await m.boundingBox();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  if (!(await page.locator('.tab.on[data-tab="bars"]').count())) await page.locator('.tab[data-tab="bars"]').click();
  await page.locator('[data-tool="clef"]').click();
  await page.waitForSelector('select[data-ask="clef"]');
  const name = `${scheme}-${touch ? "tablet" : "desktop"}`;
  console.log(name, "drawn:", await page.locator("select.drawn").count(), "signs:", await page.locator("select.drawn option .sign").count());
  await page.screenshot({ path: `${out}/${name}-closed.png` });
  await page.locator('select[data-ask="clef"]').click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${out}/${name}-open.png` });
  await page.keyboard.press("ArrowDown"); await page.keyboard.press("Enter");
  await page.waitForTimeout(300);
  console.log(name, "picked:", await page.locator('select[data-ask="clef"]').inputValue());
  await page.screenshot({ path: `${out}/${name}-picked.png` });
  await context.close();
}
await browser.close();
