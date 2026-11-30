// The head of the first page under a few placings, as pictures to look at.
// It sets the common viewer settings and puts back what was there.
//
// node tools/head-look.mjs <base-url> <token-file> <out-dir> <piece>
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, piece] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
mkdirSync(out, { recursive: true });
const put = (body) => fetch(`${base}/api/viewer-settings/common`, { method: "PUT", headers, body: JSON.stringify(body) });
const held = await (await fetch(`${base}/api/viewer-settings`, { headers })).json();
const all = (at, row, size) => Object.fromEntries(["Title", "Subtitle", "Composer", "Arranger", "Part", "Movement"].flatMap((k, i) =>
  [[`at${k}`, at[i]], [`row${k}`, row[i]], [`size${k}`, size[i]]]));
const looks = {
  "as-printed": {},
  classic: all(["centre", "centre", "right", "right", "left", "centre"], ["1", "2", "2", "2", "2", "2"], Array(6).fill("normal")),
  compact: all(["centre", "centre", "right", "right", "left", "centre"], Array(6).fill("1"), Array(6).fill("small")),
  "title-left-large": { atTitle: "left", sizeTitle: "large", atPart: "right", rowPart: "1" },
  "all-large-in-the-middle": all(Array(6).fill("centre"), Array(6).fill("1"), Array(6).fill("large")),
};
const browser = await chromium.launch({ channel: "msedge" });
try {
  for (const [name, settings] of Object.entries(looks)) {
    await put(settings);
    const context = await browser.newContext({ viewport: { width: 800, height: 1100 }, deviceScaleFactor: 1.5 });
    await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
    const page = await context.newPage();
    await page.goto(`${base}/#/view/${piece}`);
    await page.waitForFunction(() => { const c = document.querySelector(".screen.shown canvas"); return c && c.width > 300 && !document.querySelector(".screen.shown .wait"); });
    await page.mouse.click(400, 800);               // a tap in the middle takes the bar away
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${out}/head-${name}.png`, clip: { x: 0, y: 0, width: 800, height: 420 } });
    console.log(`${out}/head-${name}.png`);
    await context.close();
  }
} finally {
  await put(held.common ?? {});
  await browser.close();
}
