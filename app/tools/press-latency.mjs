// How long after a press the screen answers it, with the server held back:
// what a person feels.  Goes through Check (bars marked, doubts answered and
// taken) and the editor, and fails where a mark waits for the server, or
// where the server ends up with something else than the screen showed.
// Point it at a copy of a piece with doubts that offer a bar to take
// (`tools/walk-pieces.mjs` makes one, "checked", given a worker token).
// node tools/press-latency.mjs <base-url> <token-file> <piece-id> [ms the server is held back]
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";
import { boxesWhereNone } from "./walk-pieces.mjs";

const [base, tokenFile, piece, held = "3000"] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
let bad = 0;
page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
const get = async (path) => (await context.request.get(`${base}${path}`, { headers: { Authorization: `Bearer ${token}` } })).json();
await boxesWhereNone(page, 40);
const held_back = async (route) => { if (route.request().method() !== "GET") await new Promise((r) => setTimeout(r, Number(held))); await route.fallback(); };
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

// ------------------------------------------------------- bars marked, in Check
const rects = ".spot.seen .tones rect[data-bar]";
await timed("Check opened", () => page.goto(`${base}/#/piece/${piece}/check`), () => page.locator(rects).nth(6).waitFor({ state: "attached" }), 6000);
await page.waitForTimeout(1500);
const tap = async (n) => { const r = await page.locator(rects).nth(n).boundingBox(); await page.mouse.click(r.x + r.width / 2, r.y + r.height / 2); await page.waitForTimeout(150); return page.locator(rects).nth(n).getAttribute("data-bar"); };
const toneIs = (bar, tone) => page.waitForFunction(([b, t]) => document.querySelector(`.spot.seen .tones rect[data-bar="${b}"]`)?.getAttribute("data-tone") === t, [bar, tone]);
const big = (n) => page.locator("[data-sidebar] .top button.big").nth(n);
const marked = [];
// (bars 2, 4 and 6 of the piece: no doubt on any)
for (const n of [1, 3, 5]) {
  const bar = await tap(n);
  marked.push(bar);
  await timed(`bar ${Number(bar) + 1} marked right`, () => big(0).click(), () => toneIs(bar, "good"));
}
const wrong = await tap(7);
await timed("a bar marked wrong", () => big(1).click(), () => toneIs(wrong, "critical"));
await timed("and taken back at once", () => big(1).click(), () => toneIs(wrong, ""));
await page.waitForTimeout(Number(held) * 6 + 1500);
const now = await get(`/api/pieces/${piece}/feedback`);
check("the server has the three marks and no remark", now.truth.right.length === 3 && now.truth.wrong.length === 0 && now.remarks.length === 0);
const tones = await Promise.all(marked.map((b) => page.locator(`.spot.seen .tones rect[data-bar="${b}"]`).getAttribute("data-tone")));
check("the screen still says the same", tones.every((t) => t === "good"));

// ------------------------------------------------------ doubts, in Check
const first = (await get(`/api/pieces/${piece}`)).current_version_id;
const selected = () => page.locator("[data-sidebar] .rows .row.selected").getAttribute("data-doubt");
// (the first doubt that offers a bar to take: a doubt about a whole page is listed first)
const takeable = (await get(`/api/versions/${first}`)).doubts.filter((d) => d.take === "second-engine-bar").sort((a, b) => a.rank - b.rank)[0];
await page.locator(`[data-sidebar] .rows [data-doubt="${takeable.index}"]`).click({ position: { x: 40, y: 12 } });
await page.locator("[data-sidebar] .top .doubt.on .choice").first().waitFor({ timeout: 20000 });
await page.waitForTimeout(1500);
for (const key of ["2", "1", "2", "2"]) {
  const was = await selected();
  await timed(`a doubt ${key === "1" ? "answered" : "taken"}, the next one shown`, () => page.keyboard.press(key),
    () => page.waitForFunction((w) => { const s = document.querySelector("[data-sidebar] .rows .row.selected")?.getAttribute("data-doubt"); return !!s && s !== w && !!document.querySelector("[data-sidebar] .top .doubt.on .choice"); }, was, { timeout: 20000 }));
  await page.waitForTimeout(700);
}
await page.waitForTimeout(Number(held) * 4 + 4000);
const version = await get(`/api/versions/${(await get(`/api/pieces/${piece}`)).current_version_id}`);
const states = version.doubts.map((d) => d.state).filter((s) => s !== "open").sort().join(" ");
check(`the server has one answer and three bars taken (${states})`, states === "right taken taken taken" && version.id !== first);
check("no error on the screen", (await page.locator("[data-sidebar] .note.bad, p.error").count()) === 0);
const pressed = Date.now();
await page.keyboard.press("z");
let undone = null;
for (let t = 0; t < 60; t++) {
  await page.waitForTimeout(500);
  undone = await get(`/api/versions/${(await get(`/api/pieces/${piece}`)).current_version_id}`);
  if (undone.doubts.filter((d) => d.state === "taken").length === 2) break;
}
console.log(`           (the server had it ${Date.now() - pressed} ms after the key)`);
check("undo takes the last one back", undone.doubts.filter((d) => d.state === "taken").length === 2);
console.log(`           (the screen says: ${await page.locator("[data-sidebar] .list p.note").first().textContent().catch(() => "nothing")})`);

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
