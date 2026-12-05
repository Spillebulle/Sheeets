// Screenshots of the running app for looking at, not a test.
// node tools/shots.mjs <base-url> <token-file> <out-dir> [hash ...]
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, ...hashes] = process.argv.slice(2);
const token = tokenFile && tokenFile !== "-" ? readFileSync(tokenFile, "utf8").trim() : null;
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const sizes = [
  { name: "wide", width: 1440, height: 900 },
  { name: "tablet", width: 1200, height: 1920, scale: 1, portraitOfM11: true },
  { name: "narrow", width: 800, height: 1280 },
  { name: "phone", width: 390, height: 844 },
];
for (const scheme of ["dark", "light"]) {
  for (const size of sizes) {
    const context = await browser.newContext({
      viewport: { width: size.width, height: size.height }, colorScheme: scheme,
    });
    if (token) await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
    const page = await context.newPage();
    page.on("pageerror", (e) => console.log("pageerror", e.message));
    for (const hash of hashes.length ? hashes : ["upload"]) {
      await page.goto(`${base}/#/${hash}`);
      await page.waitForTimeout(2500);
      const name = `${out}/${hash.replace(/\W+/g, "_")}-${size.name}-${scheme}.png`;
      await page.screenshot({ path: name });
      console.log(name);
    }
    await context.close();
  }
}
await browser.close();
