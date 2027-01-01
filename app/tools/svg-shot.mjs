#!/usr/bin/env node
// An SVG file as a picture, drawn by Edge:  node tools/svg-shot.mjs <file.svg> ...
import { readFileSync } from "node:fs";
import { chromium } from "playwright-core";
const browser = await chromium.launch({ channel: "msedge" });
await Promise.all(process.argv.slice(2).map(async (file) => {
  const page = await browser.newPage({ viewport: { width: 860, height: 1200 }, deviceScaleFactor: 1.5 });
  await page.setContent(`<body style="margin:0;background:#fff">${readFileSync(file, "utf8")}</body>`); await page.screenshot({ path: file.replace(/\.svg$/, ".png") });
}));
await browser.close();
