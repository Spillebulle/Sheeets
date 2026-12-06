// A score in a real browser: instruments put in, moved, renamed and taken
// out, the piece played back with its pages following, and each player's part
// written out, changed and written out again.  It makes pieces of its own, so
// point it at a local server.
// node tools/score-walk.mjs <base-url> <token-file> <out-dir> [touch]
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, touch] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};
const SNARE = { name: "Snare drum", short: "S. Dr.", clefs: ["percussion"], lines: 1 };
const made = await call("POST", "/api/pieces/new", { title: "Walk for two", instruments: [{ name: "Flute", short: "Fl.", clefs: ["treble"] }, SNARE], bars: 60, tempo: "1/4 = 240" });
const ops = [];
for (let m = 0; m < 60; m++) for (let k = 0; k < 4; k++) {
  ops.push({ op: "write", part: "P1", measure: m, onset: String(k), step: "CDEFGAB"[(m + k) % 7], octave: 5, type: "quarter" });
  if (k % 2) ops.push({ op: "write", part: "P2", measure: m, onset: String(k), step: "E", octave: 4, type: "quarter" });
}
await call("POST", `/api/versions/${made.version}/edits`, { ops });

const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=user-gesture-required"] });
const context = await browser.newContext(touch
  ? { viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, colorScheme: "dark" }
  : { viewport: { width: 1440, height: 900 }, colorScheme: "dark" });
await context.addInitScript((t) => {
  localStorage.setItem("sheeets.token", t);
  // what reaches the loudspeaker
  const real = window.AudioContext;
  window.AudioContext = class extends real {
    constructor() { super(); window.ear = this.createAnalyser(); window.sounds = this; window.ear.connect(this.destination); Object.defineProperty(this, "destination", { value: window.ear }); }
  };
}, token);
const page = await context.newPage();
let failed = 0, step = 0;
page.on("pageerror", (e) => { if (page.url() === "about:blank") return; failed++; console.log("pageerror", e.message); });
page.on("console", (m) => { if (m.type() === "error") console.log("console", m.text()); });
const check = (what, ok, got = "") => { if (!ok) failed++; console.log(ok ? "ok  " : "FAIL", what, ok ? "" : got); };
const idle = async () => { await page.waitForTimeout(80); await page.waitForSelector('.editor[data-busy="false"]'); await page.waitForTimeout(80); };
const press = async (selector) => { const at = page.locator(selector).first(); await (touch ? at.tap() : at.click()); await idle(); };
const shot = async (name) => page.screenshot({ path: `${out}/${String(++step).padStart(2, "0")}-${name}.png` });
const loud = () => page.evaluate(async () => {
  let most = 0;
  const data = new Float32Array(window.ear.fftSize);
  for (let k = 0; k < 60; k++) { window.ear.getFloatTimeDomainData(data); most = Math.max(most, ...data.map(Math.abs)); await new Promise((r) => setTimeout(r, 25)); }
  return { most, state: window.sounds.state };
});
const names = () => page.locator("[data-instruments] input.name").evaluateAll((all) => all.map((i) => i.value));
const pageNow = () => page.locator(".editor").getAttribute("data-desk-page");
const side = async (which) => { if (!(await page.locator(`[data-side-button="${which}"]:visible`).count())) await press("[data-sides-menu]"); await press(`[data-side-button="${which}"]:visible`); };

await page.goto(`${base}/#/piece/${made.piece}/edit`);
await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure");
await idle();

// ---- played back
await press('[data-play]');
await page.waitForSelector("rect.heard");
const ear = await loud();
console.log("     at its loudest", ear.most.toFixed(3));
check("it sounds", ear.most > 0.02 && ear.most < 1.2, JSON.stringify(ear));
const first = Number(await page.locator("rect.heard").getAttribute("data-heard"));
await page.waitForTimeout(2200);
check("the bar that sounds goes on", Number(await page.locator("rect.heard").getAttribute("data-heard")) > first);
await press('[aria-label="Instruments"]');
await shot("playing");
await press('[aria-label="Click"]');
for (let k = 0; k < 4; k++) await press('[aria-label="Faster"]');
// (Edit draws in Play's print since Task 12: lying down, 54 of the 60 bars
// are on page 1, so it is begun again from the page's last bar)
await page.keyboard.press(" "); await page.waitForTimeout(400);
await press('[data-mode="select"]');
const lastBar = await page.evaluate(() => { const all = [...document.querySelectorAll(".spot.desk-row .ink:not(.off) g.measure > g.staff")]; all.at(-2).scrollIntoView({ block: "center" }); const r = all.at(-2).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
await (touch ? page.touchscreen.tap(lastBar.x, lastBar.y) : page.mouse.click(lastBar.x, lastBar.y));
await idle();
await press('[data-play]');
await page.waitForSelector("rect.heard");
await page.waitForFunction((was) => document.querySelector(".editor").dataset.deskPage !== was, await pageNow(), { timeout: 45000 }).then(() => check("the page goes along", true), async () => check("the page goes along", false, `${await pageNow()}, bar heard ${await page.locator("rect.heard").getAttribute("data-heard").catch(() => "none")}`));
check("and the bar that sounds is on it", await page.waitForSelector("rect.heard", { timeout: 3000 }).then(() => true, () => false));
await shot("next-page");
await page.keyboard.press(" ");
await page.waitForTimeout(700);
check("Space stops it", !(await page.locator("rect.heard").count()) && (await loud()).most < 0.01);
await page.keyboard.press(" ");
await page.waitForSelector("rect.heard");
await page.keyboard.press(" ");

// ---- instruments
await side("piece");
await page.locator("[data-instruments]").scrollIntoViewIfNeeded();
check("the instruments are listed", JSON.stringify(await names()) === '["Flute","Snare drum"]', JSON.stringify(await names()));
await press("[data-add-instrument]");
await page.locator('input[aria-label="Find an instrument"]').fill("flute");
await press('[data-instrument="Flute"]');
check("a second flute is put in, and both are numbered", JSON.stringify(await names()) === '["Flute 1","Snare drum","Flute 2"]', JSON.stringify(await names()));
await press('[aria-label="Flute 2 up"]');
check("and moved up", JSON.stringify(await names()) === '["Flute 1","Flute 2","Snare drum"]', JSON.stringify(await names()));
await page.locator("[data-instruments] input.name").nth(1).fill("Oboe");
await page.locator("[data-instruments] input.name").nth(1).press("Enter");
await idle();
check("and called something else", JSON.stringify(await names()) === '["Flute 1","Oboe","Snare drum"]', JSON.stringify(await names()));
check("parts wait for a save", (await page.locator("[data-parts]").count()) === 0);
await shot("instruments");
await press('[aria-label="Take Oboe out"]');
check("and taken out", JSON.stringify(await names()) === '["Flute 1","Snare drum"]', JSON.stringify(await names()));

// ---- parts (no Save since Task 12: they are offered once the changes are sent by themselves)
await page.waitForSelector('.piece[data-unsent="0"][data-save-line="Saved"]', { timeout: 30000 });
await page.waitForSelector("[data-parts]");
await page.waitForSelector("[data-parts] .part");
await page.locator("[data-write-parts]").scrollIntoViewIfNeeded();
await press("[data-write-parts]");
await page.waitForSelector("[data-parts] .part button");
const parts = await call("GET", `/api/pieces/${made.piece}/parts`);
check("each player has a part", parts.length === 2 && parts.every((p) => p.piece), JSON.stringify(parts));
await shot("parts");
await press("[data-write-parts]");
await page.waitForTimeout(400);
check("written out again they are as they were", (await page.locator("[data-parts] small", { hasText: "as it was" }).count()) === 2);
await page.goto("about:blank");
await page.goto(`${base}/#/view/${parts[1].piece}`);
await page.waitForTimeout(2500);
await shot("the-part");
await page.goto("about:blank");
await page.goto(`${base}/#/library`);
await page.waitForTimeout(1200);
await shot("library");

console.log(failed ? `${failed} wrong` : "all right");
await browser.close();
process.exit(failed ? 1 : 0);
