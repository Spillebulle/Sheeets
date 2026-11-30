// A walk through the doubts on the Review screen in a real browser, with what
// each step leaves in the feedback checked through the API.  Not a unit test:
// it needs a running server holding a piece that two engines read (so that
// some doubts offer the second engine's bar), and it answers doubts on it, so
// point it at a copy.
//
//   node tools/doubts-walk.mjs <base-url> <token-file> <piece-id> [out-dir]
//
// The steps: choose the file's bar on one doubt; take the second engine's on
// another and undo it; "neither" and into the editor at that bar; the keys
// (1, 2, Z, U, the arrows); and the larger view.  Exits 1 at the first step
// that is not as it should be.  With an out-dir, a screenshot after each step.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, piece, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
if (out) mkdirSync(out, { recursive: true });

async function api(path, init = {}) {
  const response = await fetch(base + path, { ...init, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" } });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}
const current = async () => (await api(`/api/pieces/${piece}`)).current_version_id;
const truth = async () => (await api(`/api/pieces/${piece}/feedback`)).truth;
const stateOf = async (index) => (await api(`/api/versions/${await current()}`)).doubts[index].state;
const has = (list, part, measure, how) => list.some((row) => row[0] === part && row[1] === measure && (how === undefined || row[2] === how));

let step = 0;
function check(ok, what) {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) { process.exitCode = 1; throw new Error(what); }
}

// Which doubts to use: in the order shown, the first ones still open that
// offer the second engine's bar to take, and the first with nothing to choose.
const start = await current();
const version = await api(`/api/versions/${start}`);
const order = [...version.doubts].sort((a, b) => a.rank - b.rank);
const withTake = [], plain = [];
for (const doubt of order) {
  if (doubt.state !== "open" || doubt.resolved) continue;
  if (doubt.measure === null) { if (plain.length < 1) plain.push(doubt); continue; }
  if (withTake.length >= 5) continue;
  const look = await api(`/api/versions/${start}/doubts/${doubt.index}/choices`);
  if (look.choices.length >= 2 && look.choices[1].take && look.choices[1].doubt === doubt.index
      && !withTake.some((d) => d.measure === doubt.measure)) withTake.push(doubt);
}
check(withTake.length >= 5 && plain.length === 1, `found five open doubts that offer a bar to take, and one with nothing to choose`);
const [A, B, C, E, F] = withTake;

const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
const page = await context.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
const shot = async (name) => { if (out) await page.screenshot({ path: `${out}/${String(++step).padStart(2, "0")}-${name}.png` }); };
const selected = async () => Number(await page.locator(".rows .row.selected").getAttribute("data-doubt"));
const open = async (doubt) => {
  await page.locator(`.rows [data-doubt="${doubt.index}"]`).click({ position: { x: 40, y: 12 } });
  await page.waitForSelector(`.rows [data-doubt="${doubt.index}"].selected .choice`);
};
const settled = () => page.waitForTimeout(700);

try {
  await page.goto(`${base}/#/review/${piece}`);
  await page.waitForSelector(".rows .row.selected", { timeout: 60000 });
  check(true, "the review opens on a doubt, ready to answer");

  // 1. The file's bar on one doubt: today's "right".
  await open(A);
  check(await page.locator(".row.selected .crop img").count() === 1, `bar ${A.number}: the bar is cut out of the scan`);
  check(await page.locator(".row.selected .choice").count() >= 2, `bar ${A.number}: the file's bar and another are drawn`);
  check(await page.locator(".row.selected .choice g.differs").count() > 0, `bar ${A.number}: the notes that differ are marked`);
  check(await page.locator(".paper .mark").count() === 1, `bar ${A.number}: the bar is outlined on the scan`);
  await shot("choices");
  await page.locator('.row.selected .choice[data-choice="file"]').click();
  await settled();
  check(await stateOf(A.index) === "right", `bar ${A.number}: choosing the file's bar answers "right"`);
  check(has((await truth()).right, A.part, A.measure, "verdict"), `bar ${A.number}: the feedback has the bar as a verdict`);
  check(await current() === start, "no version was made by it");
  check(await selected() !== A.index, "the next doubt to answer is selected by itself");
  check((await page.locator(".last .said").innerText()).includes("the file is right"), "the last choice is said, with Undo beside it");
  await shot("file-chosen");

  // 2. The second engine's bar on another: today's take.  Then undo.
  await open(B);
  await page.locator(".row.selected .choice").nth(1).click();
  await page.waitForFunction(() => document.querySelector(".last .said")?.textContent?.includes("put in the file"));
  await settled();
  const made = await current();
  check(made !== start, `bar ${B.number}: choosing the second engine's bar made a new version`);
  check(await stateOf(B.index) === "taken", `bar ${B.number}: the doubt is "taken"`);
  check(has((await truth()).right, B.part, B.measure, "taken"), `bar ${B.number}: the feedback has the bar as taken`);
  check(has((await truth()).right, A.part, A.measure, "verdict"), `bar ${A.number}: its answer came along to the new version`);
  await shot("second-taken");
  await page.locator(".last .undo").click();
  await page.waitForFunction(() => document.querySelector(".doubts .note")?.textContent?.includes("Undone"));
  await settled();
  check(await current() === start, `bar ${B.number}: Undo went back to the version before`);
  check(await stateOf(B.index) === "open", `bar ${B.number}: the doubt is open again`);
  check(!has((await truth()).right, B.part, B.measure), `bar ${B.number}: the feedback claims nothing about the bar any more`);
  check(has((await truth()).right, A.part, A.measure, "verdict"), `bar ${A.number}: its answer is still there`);
  check(await selected() === B.index, `bar ${B.number}: it is selected again, to choose again`);
  await shot("undone");

  // 3. Neither: wrong, and into the editor at that bar.
  await open(C);
  await page.locator(".row.selected .other button").first().click();
  await settled();
  check(await stateOf(C.index) === "wrong", `bar ${C.number}: "Neither" answers "wrong"`);
  check(has((await truth()).wrong, C.part, C.measure), `bar ${C.number}: the feedback has the bar as known wrong`);
  await shot("neither");
  await page.locator(".last a").click();
  await page.waitForFunction((n) => [...document.querySelectorAll(".eyebrow")].some((e) => e.textContent?.trim() === `Bar ${n}`), C.number, { timeout: 60000 });
  check(page.url().endsWith(`#/edit/${piece}/${C.index}`), `bar ${C.number}: the editor opened at this doubt`);
  check(true, `bar ${C.number}: the editor stands on bar ${C.number}`);
  await shot("editor");
  await page.goBack();
  await page.waitForSelector(".rows .row.selected", { timeout: 60000 });

  // 4. The keys.
  await open(E);
  await page.keyboard.press("1");
  await settled();
  check(await stateOf(E.index) === "right", `bar ${E.number}: the key 1 chose the file's bar`);
  check(has((await truth()).right, E.part, E.measure, "verdict"), `bar ${E.number}: and the feedback has it as a verdict`);
  const after = await selected();
  await page.keyboard.press("ArrowRight");
  await settled();
  const moved = await selected();
  check(moved !== after, "the right arrow moved to the next doubt");
  await page.keyboard.press("ArrowLeft");
  await settled();
  check(await selected() === after, "the left arrow moved back");
  await open(F);
  await page.keyboard.press("2");
  await page.waitForFunction(() => document.querySelector(".last .said")?.textContent?.includes("put in the file"));
  await settled();
  check(await current() !== start && await stateOf(F.index) === "taken", `bar ${F.number}: the key 2 took the second engine's bar`);
  await page.keyboard.press("z");
  await page.waitForFunction(() => document.querySelector(".doubts .note")?.textContent?.includes("Undone"));
  await settled();
  check(await current() === start && await stateOf(F.index) === "open", `bar ${F.number}: the key Z undid it`);
  await page.keyboard.press("u");
  await settled();
  check(await stateOf(F.index) === "unclear", `bar ${F.number}: the key U answered "the page is unclear"`);
  check(has((await truth()).unclear, F.part, F.measure), `bar ${F.number}: and the feedback leaves the bar out as unclear`);
  await page.keyboard.press("z");
  await settled();
  check(await stateOf(F.index) === "open", `bar ${F.number}: Z took that back as well`);

  // 5. A doubt with nothing to choose between is the plain question.
  await page.locator(`.rows [data-doubt="${plain[0].index}"]`).click({ position: { x: 40, y: 12 } });
  await page.waitForSelector(".row.selected .other.plain");
  check(await page.locator(".row.selected .choice").count() === 0, "a doubt with no other version shows Right, Wrong and Unclear");
  await shot("plain");

  // 6. The larger view, which stays open from doubt to doubt.
  await open(F);
  await page.keyboard.press("Enter");
  await page.waitForSelector('[role="dialog"] .choice');
  check(await page.locator('[role="dialog"] .crop.tall img').count() === 1, "Enter opened the larger view, with the scan across the top");
  await shot("larger");
  await page.keyboard.press("1");
  await settled();
  check(await stateOf(F.index) === "right", `bar ${F.number}: 1 in the larger view chose the file's bar`);
  check(await page.locator('[role="dialog"]').count() === 1 && await selected() !== F.index, "the larger view stayed open, on the next doubt");
  await page.keyboard.press("Escape");
  await settled();
  check(await page.locator('[role="dialog"]').count() === 0, "Escape closed it");
  check(errors.length === 0, `no error on the page${errors.length ? `: ${errors[0]}` : ""}`);
} catch (error) {
  if (out) await page.screenshot({ path: `${out}/failed.png` });
  console.log(String(error.message ?? error));
  process.exitCode = 1;
}
await browser.close();
