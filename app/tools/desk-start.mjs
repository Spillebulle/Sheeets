#!/usr/bin/env node
// The device's editor starting, on the PC: Edit entered from the first time (nothing kept) and again after
// the page is loaded anew (the start kept), with the times of lib/desk.ts's marks, and whether both draw the same page.
//   node app/tools/desk-start.mjs <base-url> <token-file> <piece> [rounds]        (localhost only)
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
const [base, tokenFile, piece, rounds = "3"] = process.argv.slice(2);
if (!/^http:\/\/localhost/.test(base)) throw new Error("localhost only");
const browser = await chromium.launch({ channel: "msedge" }), context = await browser.newContext({ viewport: { width: 800, height: 1280 }, serviceWorkers: "block" });
await context.addInitScript((t) => { localStorage["sheeets.token"] = t;
  const real = Worker.prototype.postMessage; window.__asked = [];
  Worker.prototype.postMessage = function (m, ...r) { if (m?.call) window.__asked.push([m.call, Math.round(performance.now())]); return real.call(this, m, ...r); };
}, readFileSync(tokenFile, "utf8").trim());
for (let k = 0; k < Number(rounds); k++) {
  const page = await context.newPage();
  page.on("console", (m) => { if (/warn|error/.test(m.type())) console.log("  said:", m.text().slice(0, 300)); });
  await page.goto(`${base}/#/piece/${piece}/play`); await page.waitForTimeout(4000);
  const from = await page.evaluate((p) => { location.hash = `#/piece/${p}/edit`; return performance.now(); }, piece);
  await page.waitForFunction(() => performance.getEntriesByName("desk warm").length && performance.getEntriesByName("desk lines").length, null, { timeout: 120000 });
  const marks = await page.evaluate((f) => Object.fromEntries(performance.getEntries().filter((e) => /^desk (up|laid|lines|warm)$/.test(e.name)).map((e) => [e.name, Math.round(e.startTime + e.duration - f)])), from);
  await page.waitForTimeout(3000);
  console.log(`round ${k + 1}: ${JSON.stringify(marks)}  kept: ${await page.evaluate(() => localStorage["sheeets.desk-started"] ?? "no")}  asked: ${(await page.evaluate(() => window.__asked.map((a) => a[0]))).join(" ")}`);
  await page.close();
}
await browser.close();
