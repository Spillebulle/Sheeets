// Saying which instrument a text means, in a real browser: in Check's doubts
// and in the editor.  It changes the piece, so point it at a copy
// (`tools/walk-pieces.mjs` makes one, "checked", given a worker token).
// node tools/instrument-walk.mjs <base-url> <token-file> <piece-with-such-a-doubt> <out-dir>
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, piece, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const get = async (path) => (await fetch(base + path, { headers: { Authorization: `Bearer ${token}` } })).json();
const version = async () => get(`/api/versions/${(await get(`/api/pieces/${piece}`)).current_version_id}`);
const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });
let bad = 0;
const check = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok  " : "BAD "} ${what}${more !== "" ? ` (${more})` : ""}`); };

for (const [name, width, height, touch, dark] of [["desk", 1440, 900, false, false], ["upright", 800, 1280, true, true]]) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1, hasTouch: touch, isMobile: touch, colorScheme: dark ? "dark" : "light" });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
  const shot = (what) => page.screenshot({ path: `${out}/${name}-${what}.png` });

  const asked = (await version()).doubts.find((d) => d.take === "instrument" && d.state === "open");
  await page.goto(`${base}/#/piece/${piece}/check`);
  await page.locator("[data-sidebar] .rows .row.selected").first().waitFor({ timeout: 30000 });
  await page.locator(`[data-sidebar] .rows [data-doubt="${asked.index}"]`).click({ position: { x: 40, y: 12 } });
  const picker = page.locator("[data-sidebar] .top .doubt.on [data-picker]");
  await picker.waitFor({ timeout: 6000 }).catch(async (e) => { await shot('lost'); throw e; });
  await page.waitForTimeout(600);
  await shot("doubt");
  const likely = await picker.locator("[data-pick]").evaluateAll((all) => all.slice(0, 2).map((b) => b.dataset.pick));
  check(`${name}: what it may be comes first`, !asked.instruments.length || likely[0] === asked.instruments[0], `${asked.text}: ${likely}`);
  await picker.locator("input").fill("rørkl");
  check(`${name}: a Norwegian name finds it`, (await picker.locator("[data-pick]").first().getAttribute("data-pick")) === "chimes");
  await picker.locator(".hear").first().click();
  await picker.locator(".hear.on").waitFor({ timeout: 8000 });
  check(`${name}: it can be heard`, true);
  await shot("doubt-found");
  await picker.locator("[data-pick]").first().click();
  await page.waitForTimeout(2500);
  const now = (await version()).doubts[asked.index];
  check(`${name}: choosing it answers the doubt`, now.state === "taken" && /tubular/i.test(now.resolved), now.resolved);

  await page.goto(`${base}/#/edit/${piece}/b6.0`);
  await page.locator('.tab[data-tab="text"]').waitFor();
  await page.waitForTimeout(1500);
  if (!(await page.locator('.tab.on[data-tab="text"]').count())) await page.locator('.tab[data-tab="text"]').click();
  await page.locator('[data-tool="instrument"]').click();
  await page.locator(".ask [data-picker] input").fill("vib");
  await page.locator(".ask [data-picker] [data-pick=vibraphone]").click();
  const said = await page.locator(".ask input[data-ask=text]").inputValue();
  check(`${name}: the editor writes its name for it`, said === "To Vib.", said);
  await page.waitForTimeout(300);
  await shot("editor");
  await context.close();
}
await browser.close();
console.log(bad ? `${bad} bad` : "all ok");
process.exit(bad ? 1 : 0);
