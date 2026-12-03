// How long after a press the screen answers it, with the server held back:
// what a person feels.  Goes through Proofread, Review and the editor and
// fails where a mark waits for the server, or where the server ends up with
// something else than the screen showed.
// node tools/press-latency.mjs <base-url> <token-file> <piece-id> [ms the server is held back]
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, piece, held = "3000"] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
let bad = 0;
page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
const get = async (path) => (await context.request.get(`${base}${path}`, { headers: { Authorization: `Bearer ${token}` } })).json();
const held_back = async (route) => { if (route.request().method() !== "GET") await new Promise((r) => setTimeout(r, Number(held))); await route.continue(); };
await page.route("**/api/**", held_back);

async function timed(what, act, until, most = 400) {
  const from = performance.now();
  await act();
  await until();
  const took = Math.round(performance.now() - from);
  if (took > most) bad++;
  console.log(`${String(took).padStart(6)} ms  ${what}${took > most ? "   TOO SLOW" : ""}`);
}
const check = (what, ok) => { if (!ok) bad++; console.log(`           ${what}: ${ok ? "yes" : "NO"}`); };

// ------------------------------------------------------------- proofread
await timed("Proofread opened", () => page.goto(`${base}/#/proof/${piece}`), () => page.locator("[data-reading] rect[data-bar]").nth(6).waitFor({ state: "attached" }), 4000);
const badge = page.locator("[data-progress]");
const tap = async (n) => { const r = await page.locator("[data-reading] rect[data-bar]").nth(n).boundingBox(); await page.mouse.click(r.x + r.width / 2, r.y + r.height / 2); };
for (const bar of [3, 4, 5]) {
  await tap(bar);
  const before = await badge.textContent();
  await timed(`bar ${bar + 1} marked right`, () => page.getByRole("button", { name: "Right", exact: true }).click(),
    () => page.waitForFunction((t) => document.querySelector("[data-progress]")?.textContent !== t, before));
}
await tap(6);
await timed("a bar marked wrong", () => page.getByRole("button", { name: "Wrong", exact: true }).click(),
  () => page.waitForFunction(() => /1 marked wrong/.test(document.querySelector("[data-progress]")?.textContent ?? "")));
await timed("and taken back at once", () => page.getByRole("button", { name: "Wrong", exact: true }).click(),
  () => page.waitForFunction(() => !/marked wrong/.test(document.querySelector("[data-progress]")?.textContent ?? "")));
await timed("the next page of the reading", () => page.getByRole("button", { name: "Next page", exact: true }).click(),
  () => page.waitForFunction(() => document.querySelector("[data-reading]")?.dataset.page === "2"));
const shown = await badge.textContent();
await page.waitForTimeout(Number(held) * 6 + 1500);
const now = await get(`/api/pieces/${piece}/feedback`);
check("the server has the three marks and no remark", now.truth.right.length === 3 && now.truth.wrong.length === 0 && now.remarks.length === 0);
check("the screen still says the same", (await badge.textContent()) === shown);

// ---------------------------------------------------------------- review
await timed("Review opened on its first doubt", () => page.goto(`${base}/#/review/${piece}`), () => page.locator(".row .card svg, .choices svg, .choice svg").first().waitFor(), 6000);
const first = (await get(`/api/pieces/${piece}`)).current_version_id;
const doubtOf = () => page.locator("[data-doubt]").evaluateAll((rows) => rows.findIndex((r) => r.querySelector("svg g.measure")));
await page.waitForTimeout(1500);
for (const key of ["2", "1", "2", "2"]) {
  const was = await doubtOf();
  await timed(`a doubt ${key === "1" ? "answered" : "taken"}, the next one shown`, () => page.keyboard.press(key),
    () => page.waitForFunction((w) => { const r = [...document.querySelectorAll("[data-doubt]")]; const n = r.findIndex((x) => x.querySelector("svg g.measure")); return n >= 0 && n !== w; }, was, { timeout: 20000 }));
  await page.waitForTimeout(700);
}
await page.waitForTimeout(Number(held) * 4 + 4000);
const version = await get(`/api/versions/${(await get(`/api/pieces/${piece}`)).current_version_id}`);
const states = version.doubts.map((d) => d.state).filter((s) => s !== "open").sort().join(" ");
check(`the server has one answer and three bars taken (${states})`, states === "right taken taken taken" && version.id !== first);
check("no error on the screen", (await page.locator("p.error").count()) === 0);
await page.keyboard.press("z");
await page.waitForTimeout(Number(held) + 2500);
const undone = await get(`/api/versions/${(await get(`/api/pieces/${piece}`)).current_version_id}`);
check("undo takes the last one back", undone.doubts.filter((d) => d.state === "taken").length === 2);

// ---------------------------------------------------------------- editor
await page.unroute("**/api/**", held_back);
await timed("the editor opened", () => page.goto(`${base}/#/edit/${piece}`), () => page.locator("[data-page] g.note").first().waitFor(), 4000);
await page.locator("[data-page] g.note .notehead").nth(3).click({ force: true });
for (const step of [1, 2, 3]) {
  const answered = page.waitForResponse((r) => r.url().includes("/edit/preview"));
  await timed(`a note moved (${step})`, () => page.keyboard.press("ArrowUp"), () => answered, 1200);
  await page.waitForTimeout(200);
}
await browser.close();
console.log(bad ? `${bad} wrong` : "all right");
process.exit(bad ? 1 : 0);
