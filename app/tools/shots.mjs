// Screenshots of the running app for looking at, not a test, in both themes at
// 390 x 844, 800 x 1280 (the owner's tablet upright), 1280 x 800 (lying down)
// and 1440 x 900.
// node tools/shots.mjs <base-url> <token-file> <out-dir> [hash ...]
// e.g. piece/<id>/play piece/<id>/edit piece/<id>/check play/<setlist>/1/edit
// Without hashes: Play, Edit and Check of the newest piece on the server.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, ...hashes] = process.argv.slice(2);
const token = tokenFile && tokenFile !== "-" ? readFileSync(tokenFile, "utf8").trim() : null;
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const sizes = [
  { name: "wide", width: 1440, height: 900 },
  { name: "lying", width: 1280, height: 800 },
  { name: "narrow", width: 800, height: 1280 },
  { name: "phone", width: 390, height: 844 },
];
let given = hashes;
if (!given.length && token) {
  const listed = await (await fetch(`${base}/api/pieces`, { headers: { Authorization: `Bearer ${token}` } })).json();
  const newest = [...listed].sort((a, b) => b.created - a.created)[0];
  if (newest) given = ["play", "edit", "check"].map((m) => `piece/${newest.id}/${m}`);
}
if (!given.length) given = ["upload"];
for (const scheme of ["dark", "light"]) {
  for (const size of sizes) {
    const context = await browser.newContext({
      viewport: { width: size.width, height: size.height }, colorScheme: scheme,
    });
    if (token) await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
    const page = await context.newPage();
    page.on("pageerror", (e) => console.log("pageerror", e.message));
    for (const hash of given) {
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
