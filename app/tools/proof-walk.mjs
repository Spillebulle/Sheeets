// Proofreading and the doubts in Check, on the piece's own screen, in a real
// browser: the page is Play's own, a bar is called right, wrong, put right in
// place, and the doubts are on the same page.  It says things about the piece
// and saves an edit of it, so point it at a copy (`tools/walk-pieces.mjs`
// makes one, "checked", given a worker token).
// node tools/proof-walk.mjs <base-url> <token-file> <piece-with-scan-and-doubts> <out-dir> [desk|upright|lying]
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";
import { boxesWhereNone } from "./walk-pieces.mjs";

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
  await boxesWhereNone(page, 40);
  page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
  const shot = (what) => page.screenshot({ path: `${out}/${name}-${what}.png` });
  const paper = async (of) => { const r = await page.locator(of).first().boundingBox(); return { width: Math.round(r.width), height: Math.round(r.height) }; };
  const settled = () => page.waitForTimeout(500);
  const shown = ".spot.seen .page";
  const rects = ".spot.seen .tones rect[data-bar]";
  const chosen = () => page.locator(".spot.seen .tones rect.on").first().getAttribute("data-bar").catch(() => null);
  const press = async (locator) => { if (touch) await locator.tap(); else await locator.click(); };

  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.locator(`${shown}:not([data-drawn='0'])`).first().waitFor({ timeout: 30000 });
  await page.waitForTimeout(1200);
  const played = await paper(shown);

  // --------------------------------------------------------------- proofread
  await page.goto(`${base}/#/piece/${piece}/check`);
  await page.locator(rects).nth(4).waitFor({ state: "attached", timeout: 30000 });
  await page.locator("[data-sidebar]").waitFor();
  await settled();
  const here = await paper(shown);
  check(`${name}: the page has the shape it is played in`, Math.abs(here.height / here.width - played.height / played.width) < 0.01, `${JSON.stringify(played)} ${JSON.stringify(here)}`);
  // (upright, the music's room is as wide as the screen: the page is the size it is played at)
  if (name === "upright") check(`${name}: and the size`, Math.abs(here.width - played.width) < 6, `${JSON.stringify(played)} ${JSON.stringify(here)}`);
  await shot("check");
  const tap = async (n) => {
    const rect = page.locator(rects).nth(n);
    const bar = Number(await rect.getAttribute("data-bar"));
    await rect.evaluate((r) => r.scrollIntoView({ block: "center" }));
    const at = await rect.boundingBox();
    if (touch) await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2);
    else await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
    await settled();
    return bar;
  };
  const tone = (bar) => page.locator(`${rects.replace("[data-bar]", "")}[data-bar="${bar}"]`).getAttribute("data-tone");
  // (two bars with no doubt, others at each size: a bar marked right at one
  // size is right on the version the next starts on, and pressing Right again
  // there keeps it; only a mark made on the version shown is taken back)
  const [first, second] = { desk: [1, 3], upright: [11, 13], lying: [15, 17] }[name];
  const one = await tap(first);
  check(`${name}: a tap chooses the bar`, (await chosen()) === String(one), `${await chosen()} for ${one}`);
  await shot("bar");
  const answer = page.locator("[data-sidebar] .top button.big");
  const was = await tone(one);
  await press(answer.nth(0)); await settled();
  check(`${name}: "Right" colours it`, (await tone(one)) === (was === "good" ? "" : "good"), `${was} -> ${await tone(one)}`);
  if (was === "good") { await press(answer.nth(0)); await settled(); }
  check(`${name}: and the server has it`, (await truth()).right.some((b) => b[1] === one));
  const two = await tap(second);
  if ((await tone(two)) !== "critical") { await press(answer.nth(1)); await settled(); }
  check(`${name}: "Wrong" colours it`, (await tone(two)) === "critical");

  // ------------------------------------------------- put right, in Check
  const version = (await get(`/api/pieces/${piece}`)).current_version_id;
  await press(page.locator("[data-sidebar] [data-fix-bar]"));
  await page.locator('.editor[data-busy="false"]').waitFor({ timeout: 30000 });
  await page.waitForFunction((want) => document.querySelector(".editor")?.getAttribute("data-bar") === want, `0.${two}`, { timeout: 8000 }).catch(() => {});
  check(`${name}: "Correct this bar" edits the bar in Check, with the original and the sidebar`,
    (await page.locator(".editor").getAttribute("data-bar")) === `0.${two}` && (await page.locator(".piece").getAttribute("data-piece-mode")) === "check"
      && (await page.locator("[data-sidebar]").isVisible()), await page.locator(".editor").getAttribute("data-bar"));
  if (name === "upright") {
    // (the controller's ruling on review I3: correcting upright, the sidebar folds to its top part)
    const room = await page.locator(".edit-room").boundingBox();
    console.log(`${name}: correcting, the music's room ${Math.round(room.height)} of ${height} px high`);
    check(`${name}: correcting, the music's room is at least half the screen`, room.height >= height / 2 - 1, `${Math.round(room.height)} of ${height}`);
    check(`${name}: and the list is folded behind the fold control`, !(await page.locator("[data-sidebar] .list").isVisible()) && (await page.locator("[data-list-fold]").isVisible()));
  }
  const edited = await paper(".spot.desk-row .page");
  check(`${name}: it is the same page`, Math.abs(edited.height / edited.width - here.height / here.width) < 0.01, JSON.stringify(edited));
  await shot("correct");
  await page.keyboard.press("Delete");
  await page.locator('.editor[data-busy="false"]').waitFor();
  await page.waitForTimeout(900);
  await press(page.locator("[data-check-editing]"));
  await page.waitForSelector('.piece[data-unsent="0"]', { timeout: 30000 });
  let made = version;
  for (let t = 0; t < 40 && made === version; t++) { await page.waitForTimeout(250); made = (await get(`/api/pieces/${piece}`)).current_version_id; }
  await page.waitForFunction((v) => document.querySelector(".piece")?.getAttribute("data-version") === v, made, { timeout: 15000 }).catch(() => {});
  check(`${name}: the edit is saved as a version and the screen is on it`, made !== version && (await page.locator(".piece").getAttribute("data-version")) === made);
  check(`${name}: Correct turned off, the corrected bar still chosen`, (await page.locator("[data-check-editing]").getAttribute("aria-pressed")) === "false" && (await chosen()) === String(two), await chosen());
  // (the More a person can press: the resting layers keep their bars, aria-hidden, since Task 21)
  await press(page.getByRole("button", { name: "More", exact: true })); await settled();
  await press(page.locator("[data-list]")); await settled();
  check(`${name}: More has Said and sent`, await page.locator("[data-said]").isVisible());
  await shot("said");
  await press(page.getByRole("button", { name: "Close the list" }));

  // ------------------------------------------------------------------ doubts
  const marked = page.locator('.spot.seen .tones rect[data-tone="doubt"]');
  check(`${name}: the bars with doubts are toned on the same page`, (await marked.count()) > 0);
  if (await marked.count()) {
    const rect = marked.last(), bar = Number(await rect.getAttribute("data-bar"));
    await rect.evaluate((r) => r.scrollIntoView({ block: "center" }));
    const at = await rect.boundingBox();
    if (touch) await page.touchscreen.tap(at.x + at.width / 2, at.y + at.height / 2);
    else await page.mouse.click(at.x + at.width / 2, at.y + at.height / 2);
    await page.waitForTimeout(900);
    check(`${name}: a tap on a doubted bar opens its doubt`, (await chosen()) === String(bar) && (await page.locator("[data-sidebar] .top .doubt.on").count()) === 1);
  }
  await shot("doubt");
  // (the owner on beta.5: at every size the original or the reading, one at a time, never both)
  check(`${name}: the original is not shown beside the music, the swap is there instead`,
    !(await page.locator("[data-scan]").isVisible()) && (await page.locator("[data-swap-to]:visible").count()) === 2);
  await press(page.locator('[data-swap-to="original"]')); await settled(); await shot("original");
  check(`${name}: the original is shown instead`, await page.locator("[data-scan]").isVisible());
  {
    const o = await page.locator("[data-scan]").boundingBox(), s = await page.locator("aside.side").boundingBox();
    // (the sidebar keeps its place: right when lying, under the music when upright)
    const right = s.x >= o.x + o.width - 1, under = s.y >= o.y + o.height - 1;
    check(`${name}: the sidebar is ${width > height ? "right of" : "under"} it`, width > height ? right : under, JSON.stringify({ o, s }));
  }
  await press(page.locator('[data-swap-to="reading"]')); await settled();
  check(`${name}: and the reading again`, !(await page.locator("[data-scan]").isVisible()));
  await press(page.locator("[data-sidebar] [data-fix]").first());
  await page.locator('.editor[data-busy="false"]').waitFor({ timeout: 30000 });
  await page.waitForTimeout(700);
  await press(page.locator("[data-check-editing]")); await settled();
  check(`${name}: the doubt's "Correct this bar" turns the editing on and off in place`, (await page.locator(".piece").getAttribute("data-piece-mode")) === "check" && (await page.locator("[data-sidebar] .rows .row").count()) > 0);
  await press(page.getByRole("button", { name: "More", exact: true })); await settled(); await shot("menu");
  await context.close();
}
await browser.close();
console.log(bad ? `${bad} wrong` : "all as it should be");
process.exit(bad ? 1 : 0);
