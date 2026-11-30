// Where does a tap on a staff land?  Writes a note at the first staff line of
// a bar and one and two spaces above it, and prints what each became: for
// checking the tap geometry against a staff by eye and by name, not a test.
// node tools/tap-staff.mjs <base-url> <token-file> <out-png> <piece-id> [bar-index]
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, out, piece, barIndex = "1"] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
await page.goto(`${base}/#/edit/${piece}`);
await page.waitForSelector(".sheet svg");
await page.locator('.palette [title^="Write:"]').click();
const geometry = async () => page.evaluate((index) => {
  const staff = document.querySelector(`#m-0-${index} g.staff`);
  const lines = [...staff.children].filter((c) => c.tagName === "path").map((c) => c.getBoundingClientRect());
  const head = document.querySelector(".notehead").getBoundingClientRect();
  return { left: lines[0].left, right: lines[0].right, ys: lines.map((r) => r.top + r.height / 2), space: head.height };
}, barIndex);
for (const [k, up] of [0, 1, 2].entries()) {
  const g = await geometry();
  const x = g.left + (g.right - g.left) * (0.3 + 0.25 * k);
  await page.mouse.click(x, g.ys[0] - up * g.space);
  await page.waitForTimeout(900);
  console.log(`tap ${up} space(s) above the first line ->`, (await page.locator(".hint").textContent()).trim().slice(0, 60));
  await page.locator('.palette [title^="Select:"]').click();
  await page.waitForTimeout(100);
  console.log("   selected:", (await page.locator(".hint").textContent()).trim());
  await page.locator('.palette [title^="Write:"]').click();
}
await page.screenshot({ path: out });
await browser.close();
