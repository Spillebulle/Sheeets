// Screenshots of proofreading with a bar chosen and a place on the scan
// pinned, and of Review with a doubt open, for looking at; not a test.
// node tools/shots-proof.mjs <base-url> <token-file> <out-dir> <piece-id>
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, piece] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const sizes = [
  { name: "wide", width: 1440, height: 900 },
  { name: "tablet", width: 1200, height: 1920 },
  { name: "narrow", width: 800, height: 1280 },
];
for (const scheme of ["dark", "light"]) {
  for (const size of sizes) {
    const context = await browser.newContext({
      viewport: { width: size.width, height: size.height }, colorScheme: scheme,
    });
    await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
    const page = await context.newPage();
    page.on("pageerror", (e) => console.log("pageerror", e.message));
    const shot = async (name) => {
      const path = `${out}/${name}-${size.name}-${scheme}.png`;
      await page.screenshot({ path });
      console.log(path);
    };
    await page.goto(`${base}/#/proof/${piece}`);
    await page.waitForTimeout(2500);
    // The fifth bar drawn: chosen, with the sheet of answers under the reading.
    await page.locator("rect.said").nth(4).click({ force: true });
    await page.waitForTimeout(400);
    await page.getByText("Something printed is missing here").click();
    await page.waitForTimeout(300);
    await shot("proof-bar");
    {
      await page.locator(".sheet").click({ position: { x: 120, y: 60 } });
      await page.waitForTimeout(300);
      await shot("proof-pin");
    }
    await page.goto(`${base}/#/review/${piece}`);
    await page.waitForTimeout(2500);
    await page.locator(".rows .row").first().click();
    await page.waitForTimeout(600);
    await shot("review-doubt");
    await context.close();
  }
}
await browser.close();
