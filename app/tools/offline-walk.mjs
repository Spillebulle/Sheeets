// The app with its network cut, closed and opened again, used, and connected
// again. The browser is told it is the app and only `/api` is cut: the app's
// own files are on the device.
// node tools/offline-walk.mjs <base-url> <token-file> <piece-with-scan-and-reading> <out-dir> <a.pdf> [<another-piece>]
// It renames the piece, draws on it, answers a doubt in Check and makes a set
// list.  The piece wants doubts ("checked" from tools/walk-pieces.mjs).
// The piece is opened once before the cut and opened again during it through
// its address and through the 0.6.2 one; <another-piece>, never opened here,
// is opened during the cut too.  The server is unreachable during the cut:
// its /api and the device editor's code it makes (/desk/sheeets.zip) are
// refused.  Pyodide is among the app's own files and is not.
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, piece, out, pdf, never] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0, n = 0;
const check = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${what}${more !== "" ? ` (${more})` : ""}`); };
const server = async (path) => (await fetch(base + path, { headers: { Authorization: `Bearer ${token}` } })).json();

const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
await context.addInitScript(([t, b]) => {
  window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 };
  localStorage.setItem("sheeets.token", t);
  localStorage.setItem("sheeets.server", b);
}, [token, base]);
const page = await context.newPage();
page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
page.on("dialog", (d) => d.accept());
const shot = (what) => page.screenshot({ path: `${out}/${String(++n).padStart(2, "0")}-${what}.png` });
// A page of the piece screen is shown: the reading drawn, or the original's picture.
const SHOWN = ".piece .spot.seen .page:not([data-drawn='0']), .piece .spot.seen .paper canvas";
const where = () => page.locator(".viewer").getAttribute("data-where");
const at = async (hash, what) => { await page.goto(`${base}/#/${hash}`); await page.reload(); await page.locator(what).first().waitFor({ timeout: 15000 }); };

// ------------------------------------------------------- everything comes here
await at("settings", "text=Keep the whole library");
let t0 = Date.now();
await page.locator("text=Everything was here").waitFor({ timeout: 300000 });
console.log(`   ${((Date.now() - t0) / 1000).toFixed(1)} s to fetch it: ${(await page.locator("text=Everything was here").textContent()).trim()}`);
await shot("settings");

// ---------------------------------------------------- opened once, online
await at(`piece/${piece}/play`, SHOWN);
await page.waitForTimeout(2500);               // drawn, kept, and the device's editor ready
check("the piece opens online", true, await where());

// --------------------------------------------------------------- the cut
let cut = true, asked = 0;
const refuse = (route) => { if (cut) { asked++; return route.abort("internetdisconnected"); } return route.continue(); };
await context.route("**/api/**", refuse);
await context.route("**/desk/sheeets.zip", refuse);     // the server makes it; Pyodide is the app's own
const old = await server(`/api/pieces/${piece}`);

t0 = Date.now();
await at("library", ".piece .title");
check("the library opens with no network", (await page.locator(".piece").count()) === (await server("/api/pieces")).length, `${Date.now() - t0} ms`);
await page.locator(".topbar .badge", { hasText: "Offline" }).waitFor();
check("and says so", true);
await shot("library");

const turns = async () => {
  const was = await where();
  await page.keyboard.press("PageDown");
  await page.waitForFunction((w) => document.querySelector(".viewer")?.dataset.where !== w, was, { timeout: 5000 }).catch(() => {});
  await page.locator(SHOWN).first().waitFor({ timeout: 10000 }).catch(() => {});
  const now = await where();
  await page.keyboard.press("Home");
  return `${was} -> ${now}`;
};
if (never) {
  t0 = Date.now();
  await at(`piece/${never}/play`, SHOWN);
  check("a piece never opened on this device opens", true, `${Date.now() - t0} ms, ${await where()}`);
}
for (const hash of [`piece/${piece}/play`, `view/${piece}`]) {
  t0 = Date.now();
  await at(hash, SHOWN);
  const opened = Date.now() - t0;
  const turned = await turns();
  check(`opened again through #/${hash}, the page shows and turns`, page.url().endsWith(`#/piece/${piece}/play`) && /Page 2 /.test(turned), `${opened} ms, ${turned}`);
}
await page.waitForTimeout(700);
await shot("stand");
await page.setViewportSize({ width: 1280, height: 800 });
await page.waitForTimeout(1500);
check("and lying down", (await page.locator(".piece .spot.seen .page:not([data-drawn='0'])").count()) === 2, await where());
await shot("stand-lying");
await page.setViewportSize({ width: 800, height: 1280 });
await page.waitForTimeout(1500);

const bar = async () => { if (!(await page.locator(".viewer .bar").count())) await page.touchscreen.tap(400, 640); await page.locator(".viewer .bar").waitFor(); };
await bar();
await page.locator(".bar .seg button", { hasText: "Original" }).tap();
await page.locator(".spot.seen .paper canvas").first().waitFor();
await page.waitForTimeout(600);
await shot("scan");
check("and its scan", /Page 1 of/.test(await where()));
await bar();
await page.locator(".bar .seg button", { hasText: "Engraved" }).tap();
await page.waitForTimeout(600);
await bar();

await page.getByRole("button", { name: "Write on the page" }).tap();
await page.waitForTimeout(800);
const marks = () => page.locator(".spot.seen svg.marks path").count();
const drawn = await marks();
const cdp = await context.newCDPSession(page);
const touch = (type, points) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map(([x, y]) => ({ x, y })) });
await touch("touchStart", [[300, 400]]);
for (let k = 1; k <= 8; k++) await touch("touchMove", [[300 + k * 15, 400 + (k % 2) * 8]]);
await touch("touchEnd", []);
await page.waitForTimeout(800);
check("a stroke is drawn", (await marks()) === drawn + 1);

// ------------------------------------------------- what is said meanwhile
await at("library", ".piece .title");
const row = page.locator(".piece", { hasText: old.title }).first();
await row.getByRole("button", { name: /^Rename/ }).tap();
await page.getByLabel("Title").fill("Renamed offline");
await page.keyboard.press("Enter");
await page.locator(".piece .title", { hasText: "Renamed offline" }).waitFor();
check("a piece is renamed", true);

await at("setlists", "input");
await page.getByPlaceholder(/name/i).first().fill("Made offline");
await page.keyboard.press("Enter");
await page.waitForFunction(() => /setlists\/.+/.test(location.hash));
const list = (await page.evaluate(() => location.hash)).split("/").pop();
await page.getByRole("button", { name: /Add pieces/i }).first().tap();
await page.getByRole("button", { name: /Renamed offline/ }).first().tap();
await page.waitForTimeout(1200);
await shot("set-list");

await at(`piece/${piece}/check`, "[data-sidebar] .rows .row.selected");
// one answered "right": the reading's own bar where its choices were kept here, else the plain question's Yes
const rightOne = page.locator('[data-sidebar] .top .doubt.on [data-choice="file"], [data-sidebar] .top .doubt.on .other.plain button:first-child').first();
await page.locator("[data-sidebar] .rows [data-doubt]", { hasText: "read this bar differently" }).first().tap({ position: { x: 40, y: 12 } });
await rightOne.waitFor();
await page.waitForTimeout(800);
await shot("check");
const open = (await server(`/api/versions/${old.current_version_id}`)).doubts.filter((d) => d.state === "open").length;
await rightOne.tap();
await page.waitForTimeout(600);

await at("upload", ".drop");
await page.locator("input[type=file]").setInputFiles(pdf);
await page.getByRole("button", { name: "Keep the original only" }).tap();
await page.getByRole("button", { name: "Upload 1 piece" }).tap();
await page.locator("text=On this device only").waitFor();
check("an upload waits on the device", true);
await shot("upload");

await at(`edit/${piece}`, ".editor, .error, .piece");
// The device draws the edits itself now (Task 7): the editor either opens on
// this device or says it needs the server; it is not left opening.
t0 = Date.now();
await page.waitForFunction(() => Number(document.querySelector(".spot.desk-row .paper[data-drawn]")?.dataset.drawn ?? 0) > 0
  || [...document.querySelectorAll(".pill.bad")].some((p) => /offline|server/i.test(p.textContent)), null, { timeout: 30000 }).catch(() => {});
await shot("editor");
const drewHere = Number(await page.locator(".spot.desk-row .paper[data-drawn]").first().getAttribute("data-drawn").catch(() => "0")) > 0;
check("the editor opens on this device or says it needs the server", drewHere || (await page.locator(".pill.bad", { hasText: /offline|server/i }).count()) > 0,
  `${Date.now() - t0} ms, ${drewHere ? "drawn here" : (await page.locator(".pill.bad").allTextContents()).join("; ")}`);

// --------------------------------------------------- closed, opened, the same
await at(`piece/${piece}/play`, SHOWN);
await page.waitForTimeout(800);
check("closed and opened again, the stroke is still there", (await marks()) === drawn + 1, `${await marks()} of ${drawn + 1}`);
await at("settings", "text=Keep the whole library");
const waiting = Number(/(\d+) changes? (?:is|are) waiting/.exec(await page.locator("body").innerText())?.[1] ?? 0);
check("and everything said is waiting", waiting >= 6, waiting);
await shot("waiting");
check("the server knows nothing of it", (await server(`/api/pieces/${piece}`)).title === old.title);

// ------------------------------------------------------------ connected again
cut = false;
t0 = Date.now();
await page.waitForFunction(() => !/waiting now/.test(document.body.innerText) && !document.querySelector(".topbar .badge"), null, { timeout: 60000 });
console.log(`   ${((Date.now() - t0) / 1000).toFixed(1)} s from the network being back to everything sent`);
check("nothing was refused", (await page.locator(".refused").count()) === 0, (await page.locator(".refused").allTextContents()).join("; "));
const now = await server(`/api/pieces/${piece}`);
check("the server has the name", now.title === "Renamed offline", now.title);
const made = await server(`/api/setlists/${list}`);
check("and the set list with its piece", made.name === "Made offline" && made.items?.[0]?.piece_id === piece, JSON.stringify(made).slice(0, 120));
check("and the answer", (await server(`/api/versions/${old.current_version_id}`)).doubts.filter((d) => d.state === "open").length === open - 1);
const annotations = await server(`/api/pieces/${piece}/annotations?after=0&history=0`);
check("and the stroke", annotations.added.filter((m) => m.kind === "ink").length >= 1, annotations.added.length);
check("and the upload", (await server("/api/pieces")).some((p) => p.uploads.length && !p.job && !p.current_version_id));
await at("library", ".piece .title");
check("and the library shows it as any piece", (await page.locator("text=On this device only").count()) === 0);
await shot("after");
console.log(`   ${asked} requests met the cut`);
await browser.close();
console.log(bad ? `${bad} wrong` : "all right");
process.exit(bad ? 1 : 0);
