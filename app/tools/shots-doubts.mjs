// Screenshots of the doubts in Check, on the piece's own screen, for looking
// at, not a test.
// node tools/shots-doubts.mjs <base-url> <token-file> <out-dir> <piece-id> [doubt-row ...] [--tag before]
//
// Opens the piece in Check, selects the n-th row of the doubts list (0 by
// default; several may be given) and saves the screen in both themes at four
// sizes: desktop, a tablet upright and lying down, and a phone.  Where the
// doubt has a larger view it opens that too, and where its versions to
// choose between are out of sight in the sidebar, it scrolls them into sight
// for one more.  `--tag` ends every name, so that pictures taken before and
// after a change sort side by side.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";
import { boxesWhereNone } from "./walk-pieces.mjs";

const args = process.argv.slice(2);
const at = args.indexOf("--tag");
const tag = at >= 0 ? `-${args.splice(at, 2)[1]}` : "";
const [base, tokenFile, out, piece, ...rows] = args;
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const sizes = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "tablet-upright", width: 800, height: 1280 },
  { name: "tablet-lying", width: 1280, height: 800 },
  { name: "phone", width: 390, height: 844 },
];
for (const scheme of ["dark", "light"]) {
  for (const size of sizes) {
    const context = await browser.newContext({
      viewport: { width: size.width, height: size.height }, colorScheme: scheme,
      hasTouch: size.name !== "desktop", isMobile: size.name !== "desktop",
    });
    await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
    const page = await context.newPage();
    await boxesWhereNone(page, 40);
    page.on("pageerror", (e) => console.log("pageerror", e.message));
    await page.goto(`${base}/#/piece/${piece}/check`);
    await page.waitForSelector("[data-sidebar] .rows .row", { timeout: 30000 });
    for (const row of rows.length ? rows : ["0"]) {
      await page.locator("[data-sidebar] .rows .row").nth(Number(row)).click({ position: { x: 40, y: 12 } });
      await page.waitForTimeout(2500);
      const name = `${out}/row${row}-${size.name}-${scheme}`;
      await page.screenshot({ path: `${name}${tag}.png` });
      console.log(`${name}${tag}.png`);
      const cards = page.locator("[data-sidebar] .top .cards").first();
      if (await cards.count()) {
        await cards.evaluate((node) => node.scrollIntoView({ block: "end" }));
        await page.waitForTimeout(300);
        await page.screenshot({ path: `${name}-choices${tag}.png` });
        console.log(`${name}-choices${tag}.png`);
        await page.locator("[data-sidebar] section.top").evaluate((node) => { node.scrollTop = 0; });
      }
      const larger = page.locator("[data-sidebar] button.larger").first();
      if (await larger.count()) {
        await larger.click();
        await page.waitForTimeout(800);
        await page.screenshot({ path: `${name}-compare${tag}.png` });
        console.log(`${name}-compare${tag}.png`);
        await page.keyboard.press("Escape");
        await page.waitForTimeout(200);
      }
    }
    // The headings in the list (the bars the second engine half agrees
    // with, the records), where the piece has them.
    const headings = page.locator("[data-sidebar] .rows .heading");
    for (let i = 0; i < await headings.count(); i++) {
      await headings.nth(i).evaluate((node) => node.scrollIntoView({ block: "start" }));
      await page.waitForTimeout(300);
      await page.screenshot({ path: `${out}/heading${i}-${size.name}-${scheme}${tag}.png` });
    }
    await context.close();
  }
}
await browser.close();
