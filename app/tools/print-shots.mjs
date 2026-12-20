// Play beside the PDF "Save as PDF, as in Play" makes, for one piece:
// [SURFACE=scan] node tools/print-shots.mjs <base> <token-file> <piece> <out-dir> <tag> [hidden-layer ...]
// Writes play-<tag>.png, menu-<tag>.png and print-<tag>-white.pdf (and
// print-<tag>-paper.pdf where Play's paper is not white).
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
const [, , base, tokenFile, piece, out, tag, ...hidden] = process.argv;
const token = readFileSync(tokenFile, "utf8").trim();
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, acceptDownloads: true, serviceWorkers: "block" });
await context.addInitScript(([t, p, h, s]) => {
  localStorage.setItem("sheeets.token", t);
  localStorage.setItem(`sheeets.view.${p}`, JSON.stringify({ surface: s, page: 1, bar: null, hidden: h }));
}, [token, piece, hidden, process.env.SURFACE ?? "score"]);
const page = await context.newPage();
page.on("console", (m) => { if (m.type() === "error" && m.text().length < 400) console.log("console:", m.text()); });
async function menu(again = false) {
  if (again) await page.reload(); else await page.goto(`${base}/#/piece/${piece}/play`);
  await page.waitForTimeout(5000);
  await page.mouse.click(400, 900);
  await page.waitForTimeout(800);
  await page.click("[data-more]");
  await page.waitForTimeout(500);
}
await page.goto(`${base}/#/piece/${piece}/play`);
await page.waitForTimeout(6000);
await page.screenshot({ path: `${out}/play-${tag}.png` });
await menu();
await page.screenshot({ path: `${out}/menu-${tag}.png` });
for (const [sel, name] of [["[data-save-pdf]", "white"], ["[data-save-pdf-paper]", "paper"]]) {
  if (name !== "white") await menu(true);
  if (!(await page.$(sel))) continue;
  const started = Date.now();
  const [download] = await Promise.all([page.waitForEvent("download", { timeout: 60000 }), page.click(sel)]);
  await download.saveAs(`${out}/print-${tag}-${name}.pdf`);
  console.log(name, "PDF in", Date.now() - started, "ms");
}
await browser.close();
