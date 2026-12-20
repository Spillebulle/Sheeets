// A PDF as Edge's own viewer shows it: node tools/pdf-shot.mjs <pdf> <png> [width] [height]
import { chromium } from "playwright-core";
const [, , pdf, png, w = "800", h = "1280"] = process.argv;
const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: Number(w), height: Number(h) } });
await page.goto(`file:///${pdf.replace(/\\/g, "/")}#toolbar=0`);
await page.waitForTimeout(3000);
await page.screenshot({ path: png });
await browser.close();
