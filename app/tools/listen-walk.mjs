// Listening to a piece on the stand (Play), in a real browser: the bar that sounds is
// marked, the pages follow, a tap on a bar goes on from there.
// node tools/listen-walk.mjs <base-url> <token-file> <piece> <out-dir>
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, piece, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });
let bad = 0;
const check = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok  " : "BAD "} ${what}${more !== "" ? ` (${more})` : ""}`); };

for (const [name, width, height, touch, dark] of [["desk", 1440, 900, false, false], ["upright", 800, 1280, true, true]]) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, hasTouch: touch, isMobile: touch, colorScheme: dark ? "dark" : "light" });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
  const shot = (what) => page.screenshot({ path: `${out}/${name}-${what}.png` });
  const mark = () => page.evaluate(() => { const r = document.querySelector(".spot.seen [data-heard]")?.getBoundingClientRect(); return r ? [Math.round(r.x), Math.round(r.y)] : null; });
  const leaf = () => page.locator(".viewer").getAttribute("data-leaf").then(Number);

  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.locator(".piece .spot.seen .page:not([data-drawn='0'])").first().waitFor();
  await page.waitForTimeout(1200);
  await page.locator("[data-listen-start]").click();
  await page.locator(".spot.seen [data-heard]").waitFor({ timeout: 20000 });
  const first = await mark();
  await shot("plays");
  await page.locator("[data-listen] button[aria-label=Faster]").click({ clickCount: 20 });
  await page.waitForTimeout(9000);
  const later = await mark();
  check(`${name}: the mark moves on with the sound`, !!later && String(later) !== String(first), `${first} -> ${later}`);
  // the last bar of the page: it turns by itself
  const was = await leaf();
  const paper = await page.locator(".spot.seen .paper").last().boundingBox();
  await page.mouse.click(paper.x + paper.width * 0.9, paper.y + paper.height * 0.91);
  await page.waitForTimeout(150);
  check(`${name}: a tap on a bar goes on from there`, (await mark())?.[1] > paper.y + paper.height * 0.6, String(await mark()));
  await page.waitForFunction((l) => Number(document.querySelector(".viewer").dataset.leaf) > l, was, { timeout: 15000 }).catch(() => {});
  check(`${name}: the page turns when the music gets there`, (await leaf()) > was, `${was} -> ${await leaf()}`);
  await page.waitForTimeout(300);
  await shot("turned");
  await page.locator("[data-listen] [data-play]").click();
  await page.waitForTimeout(400);
  const stopped = await mark();
  check(`${name}: stopped, it stays where it was`, !!stopped);
  await page.locator("[data-listen] button[aria-label='How fast, and the rest']").click();
  await page.locator("[data-listen] button[aria-label='Stop listening']").click();
  check(`${name}: and is gone when it is closed`, (await mark()) === null && !(await page.locator("[data-listen]").count()));
  await context.close();
}
await browser.close();
console.log(bad ? `${bad} bad` : "all ok");
process.exit(bad ? 1 : 0);
