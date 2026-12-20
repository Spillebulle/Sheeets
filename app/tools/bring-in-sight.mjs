// Whether Instruments' "Sample libraries" button is wholly in sight at desktop
// sizes (the owner saw its lower edge cut off by the window, 0.8.0 try build).
// node tools/bring-in-sight.mjs <web-dir>
import { chromium } from "playwright-core";
import { readFileSync, existsSync } from "node:fs";
import { extname, join } from "node:path";
const [web] = process.argv.slice(2);
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".ttf": "font/ttf" };
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
for (const [w, h] of [[1440, 900], [1280, 800], [1100, 700], [1024, 600], [1920, 1040]]) {
  const context = await browser.newContext({ viewport: { width: w, height: h } });
  await context.route("http://sheeets.test/**", async (r) => {
    const url = new URL(r.request().url());
    if (url.pathname.startsWith("/api/")) return r.fulfill({ contentType: "application/json", body: url.pathname === "/api/setup" ? '{"needed":false}' : url.pathname.startsWith("/api/pieces") || url.pathname.startsWith("/api/setlists") ? "[]" : url.pathname === "/api/sounds" ? '{"sets":[],"bytes":0,"limit":1,"chunk":1,"max_file":1}' : "{}" });
    let file = join(web, decodeURIComponent(url.pathname));
    if (url.pathname === "/" || !existsSync(file)) file = join(web, "index.html");
    return r.fulfill({ contentType: TYPES[extname(file)] ?? "application/octet-stream", body: readFileSync(file) });
  });
  await context.addInitScript(() => localStorage.setItem("sheeets.token", "seeded"));
  const page = await context.newPage();
  await page.goto("http://sheeets.test/#/instruments");
  await page.locator("[data-bring]").waitFor({ timeout: 20000 });
  await page.waitForTimeout(1500);
  const r = await page.evaluate(() => { const b = document.querySelector("[data-bring]").getBoundingClientRect(); return { bottom: Math.round(b.bottom), h: innerHeight, pageScrolls: document.querySelector(".content").scrollHeight > document.querySelector(".content").clientHeight + 1 }; });
  const ok = r.bottom <= r.h;
  if (!ok) bad++;
  console.log(`${ok ? "ok " : "BAD"} ${w}x${h}: button bottom ${r.bottom} of ${r.h}; content scrolls: ${r.pageScrolls}`);
  await context.close();
}
await browser.close();
process.exit(bad ? 1 : 0);
