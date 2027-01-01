#!/usr/bin/env node
// Pieces of several printed parts on a local server (invented ones): opened in Play, turned, Edit opened and a note
// moved, Check on a doubt of a later part (whose page of the original is shown?), each with a picture.
//
//   node tools/parts-walk.mjs <http://localhost:port> <token-file> <out-dir> <name=piece-id> ...
import { mkdirSync, readFileSync } from "node:fs";
import { chromium } from "playwright-core";

const [base, tokenFile, out, ...named] = process.argv.slice(2);
if (!named.length || !/localhost|127\.0\.0\.1/.test(base)) throw new Error("node tools/parts-walk.mjs <http://localhost:port> <token-file> <out-dir> <name=piece-id> ...");
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const step = async (said, name, what, run) => { const t = Date.now(); try { await run(); said.push(`${what} ${((Date.now() - t) / 1000).toFixed(1)} s`); } catch (e) { said.push(`${what} FAILED after ${((Date.now() - t) / 1000).toFixed(1)} s: ${e.message.split("\n")[0]}`); } };
await Promise.all(named.map(async (one) => {
  const [name, id] = one.split("="), said = [];
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, serviceWorkers: "block" });
  await context.addInitScript(([t]) => localStorage.setItem("sheeets.token", t), [token]);
  const page = await context.newPage(), shot = (what) => page.screenshot({ path: `${out}/${name}-${what}.png` });
  page.on("pageerror", (e) => said.push(`page error: ${e.message}`));
  await page.goto(`${base}/#/piece/${id}/play`);
  await step(said, name, "Play open", () => page.waitForSelector(".piece .spot.seen .paper canvas", { timeout: 40000 }));
  await page.waitForTimeout(1500); await shot("play");
  await step(said, name, "turn", async () => { await page.keyboard.press("PageDown"); await page.waitForFunction(() => [...document.querySelectorAll(".spot.seen .page, .spot.seen .paper")].some((p) => p.dataset.page === "2"), null, { timeout: 15000 }); });
  await page.waitForTimeout(600); await shot("turned");
  await page.goto("about:blank"); await page.goto(`${base}/#/piece/${id}/edit`);
  await step(said, name, "Edit open", () => page.waitForSelector('.piece[data-piece-mode="edit"] .desk-row.seen .page svg g.measure', { timeout: 40000 }));
  await page.waitForTimeout(2500); await shot("edit");
  await page.goto("about:blank"); await page.goto(`${base}/#/piece/${id}/check`);
  await step(said, name, "Check open", () => page.waitForSelector('.piece[data-piece-mode="check"] .spot.seen .page:not([data-drawn="0"])', { timeout: 40000 }));
  await page.waitForTimeout(2500); await shot("check");
  const rows = page.locator("[data-doubt]");
  said.push(`${await rows.count()} rows of doubts`);
  console.log(`${name}: ${said.join("; ")}`);
}));
await browser.close();
