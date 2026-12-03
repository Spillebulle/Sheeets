// Proofreading and the doubts in a real browser: the page is the viewer's, a
// bar is called right, wrong, put right in the editor, and the way back is to
// the same place.  It says things about the piece and saves an edit of it, so
// point it at a copy.
// node tools/proof-walk.mjs <base-url> <token-file> <piece-with-scan-and-doubts> <out-dir> [desk|upright|lying]
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, piece, out, only] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const get = async (path) => (await fetch(base + path, { headers: { Authorization: `Bearer ${token}` } })).json();
const truth = async () => (await get(`/api/pieces/${piece}/feedback`)).truth;
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
const check = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok  " : "BAD "} ${what}${more !== "" ? ` (${more})` : ""}`); };

const SIZES = { desk: [1440, 900, false], upright: [800, 1280, true], lying: [1280, 800, true] };
for (const [name, [width, height, touch]] of Object.entries(SIZES)) {
  if (only && only !== name) continue;
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: touch ? 2 : 1, hasTouch: touch, isMobile: touch, colorScheme: name === "lying" ? "dark" : "light" });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
  const shot = (what) => page.screenshot({ path: `${out}/${name}-${what}.png` });
  const paper = async (of) => { const r = await page.locator(of).first().boundingBox(); return { width: Math.round(r.width), height: Math.round(r.height) }; };
  const reading = () => page.locator("[data-reading]");
  const settled = () => page.waitForTimeout(500);

  await page.goto(`${base}/#/view/${piece}`);
  await page.locator(".screen.shown canvas").first().waitFor();
  await page.waitForTimeout(1200);
  const played = await paper(".screen.shown .paper");
  const pages = await page.evaluate(() => document.querySelector(".viewer")?.dataset.print);

  // --------------------------------------------------------------- proofread
  await page.goto(`${base}/#/proof/${piece}`);
  await page.locator("[data-reading] rect[data-bar]").nth(4).waitFor({ state: "attached" });
  await settled();
  const here = await paper("[data-reading] .paper");
  check(`${name}: the page has the shape it is played in`, Math.abs(here.height / here.width - played.height / played.width) < 0.01, `${JSON.stringify(played)} ${JSON.stringify(here)} ${pages}`);
  if (name === "upright") check(`${name}: and the size`, Math.abs(here.width - played.width) < 6);
  await shot("proof");
  const tap = async (n) => {
    const rect = page.locator("[data-reading] rect[data-bar]").nth(n);
    const bar = Number(await rect.getAttribute("data-bar"));
    await rect.evaluate((r) => r.scrollIntoView({ block: "center" }));
    const at = await rect.boundingBox();
    await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
    await settled();
    return bar;
  };
  const tone = (bar) => page.locator(`[data-reading] rect[data-bar="${bar}"]`).getAttribute("data-tone");
  const one = await tap(2);
  check(`${name}: a tap chooses the bar`, (await page.locator("[data-reading] rect.on").getAttribute("data-bar")) === String(one));
  await shot("proof-bar");
  const answer = page.locator("[data-ask] .answers button");
  const was = await tone(one);
  await answer.nth(0).click(); await settled();
  check(`${name}: "Right" colours it`, (await tone(one)) === (was === "good" ? "" : "good"), `${was} -> ${await tone(one)}`);
  if (was === "good") { await answer.nth(0).click(); await settled(); }
  check(`${name}: and the server has it`, (await truth()).right.some((b) => b.measure === one || b[1] === one || JSON.stringify(b).includes(`${one}`)));
  const two = await tap(3);
  if ((await tone(two)) !== "critical") { await answer.nth(1).click(); await settled(); }
  check(`${name}: "Wrong" colours it`, (await tone(two)) === "critical");

  // ---------------------------------------------------- put right in the editor
  const version = (await get(`/api/pieces/${piece}`)).current_version_id;
  await page.locator("[data-fix]").click();
  await page.locator('.editor[data-busy="false"] [data-page] g.measure').first().waitFor();
  await page.waitForTimeout(900);
  check(`${name}: "Correct it" opens the editor at the bar, with the scan`, new RegExp(`/edit/${piece}/b${two}\\.0$`).test(page.url()) && (await page.locator(".editor [data-scan]").count()) === 1 && (await page.locator(".editor .over rect.range").count()) > 0);
  const edited = await paper(".editor [data-page]");
  check(`${name}: it is the same page`, Math.abs(edited.height / edited.width - here.height / here.width) < 0.01, JSON.stringify(edited));
  await shot("correct");
  await page.keyboard.press("Delete");
  await page.waitForTimeout(900);
  await page.locator(".editor .vbtn.solid").click();
  await page.waitForFunction(() => location.hash.startsWith("#/proof/"), null, { timeout: 15000 });
  await page.locator("[data-reading] rect[data-bar]").first().waitFor({ state: "attached" });
  await settled();
  const made = (await get(`/api/pieces/${piece}`)).current_version_id;
  check(`${name}: saving makes a version and goes back`, made !== version && (await reading().getAttribute("data-version")) === made);
  check(`${name}: to the same page, where the bar is the one that was corrected`, (await page.locator(`[data-reading] rect[data-bar="${two}"]`).count()) === 1 || (await reading().getAttribute("data-page")) === "1", await reading().getAttribute("data-page"));
  await page.locator("[data-list]").click(); await settled();
  await shot("said");
  await page.getByRole("button", { name: "Close the list" }).click();

  // ------------------------------------------------------------------ doubts
  await page.locator('[data-mode="review"]').click();
  await page.locator(".row.selected").waitFor();
  await page.waitForTimeout(1500);
  const picked = async () => Number(await page.locator(".row.selected").getAttribute("data-doubt"));
  const doubts = (await get(`/api/versions/${made}`)).doubts;
  const first = doubts.find((d) => d.index === undefined) ?? doubts[await picked()];
  check(`${name}: the doubts open on one, its bar outlined in the reading`, (await page.locator("[data-reading] rect.on").count()) === 1 || first.measure === null);
  await shot("review");
  if (await page.locator(".swap:visible").count()) {
    await page.locator(".swap button").nth(1).click(); await settled(); await shot("review-scan");
    check(`${name}: the scan is shown instead`, await page.locator("[data-scan]").isVisible() && !(await reading().isVisible()));
    await page.locator(".swap button").nth(0).click(); await settled();
  }
  const marked = page.locator('[data-reading] rect[data-tone="doubt"]');
  if (await marked.count()) {
    const rect = marked.last(), bar = Number(await rect.getAttribute("data-bar"));
    await rect.evaluate((r) => r.scrollIntoView({ block: "center" }));
    const at = await rect.boundingBox();
    await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2); await page.waitForTimeout(900);
    check(`${name}: a tap on a doubted bar opens its doubt`, (await page.locator("[data-reading] rect.on").getAttribute("data-bar")) === String(bar));
  }
  const before = await picked();
  await page.locator(".row.selected .fix").click();
  await page.locator('.editor[data-busy="false"] [data-page] g.measure').first().waitFor();
  await page.waitForTimeout(700);
  await page.getByRole("button", { name: "Close the editor" }).click();
  await page.locator(".row.selected").waitFor();
  check(`${name}: the editor goes back to the doubts`, page.url().includes("#/review/") && (await picked()) !== undefined, `${before} then ${await picked()}`);
  await page.locator("[data-more]").click(); await settled(); await shot("menu");
  await context.close();
}
await browser.close();
console.log(bad ? `${bad} wrong` : "all as it should be");
process.exit(bad ? 1 : 0);
