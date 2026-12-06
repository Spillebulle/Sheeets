// Changing mode in a piece, with the processor slowed down: Play -> Edit ->
// Check -> Play, after the piece was turned to page 3 and pinched to 150 %.
// For each switch: the frame it took, the /api/ requests it made, and the page
// drawings that appeared (new .page layers, canvas and img, by a
// MutationObserver).  A PC-side regression check on 800 x 1280 with a
// slowed processor: never the tablet's figures (the measuring page in
// Settings gives those).
//
// Makes pieces of its own on the server it is pointed at, so point it at a
// local one: one written in the editor (no scan, so no Check), one with the
// original and the reading (tools/walk-pieces.mjs), on which the modes are
// changed, and one of 600 bars to turn through.
//
// node tools/mode-switch.mjs <base-url> <token-file> <out-dir> [--old] [--cpu N] [--setlist] [--bars N] [--worker <worker-token-file>]
// (--worker: a piece read with two doubts, for Check's "Correct this bar" into Edit; without it that check is said to be skipped)
//
//   --old      drive the 0.6.2 screens (#/view, #/edit, #/review, #/view) and
//              check nothing: the figures to hold the new screen against
//   --cpu N    slow the processor N times (default 6)
//   --setlist  enter through a set list holding the piece (#/play/<list>)
//   --bars N   bars in the made pieces (default 160)
//
// Without --old it prints "ok" / "FAIL" per check and exits 1 on a FAIL.
// Checks added by later tasks go in the block marked "checks" below.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";
import { caller, madePiece, scannedPiece } from "./walk-pieces.mjs";

const args = process.argv.slice(2);
const flag = (name) => { const at = args.indexOf(name); if (at < 0) return false; args.splice(at, 1); return true; };
const option = (name, fallback) => { const at = args.indexOf(name); if (at < 0) return fallback; const [, v] = args.splice(at, 2); return v; };
const old = flag("--old");
const setlist = flag("--setlist");
const cpu = Number(option("--cpu", "6"));
const bars = Number(option("--bars", "160"));
const workerFile = option("--worker", "");
const [base, tokenFile, out] = args;
if (!base || !tokenFile || !out) { console.error("node tools/mode-switch.mjs <base-url> <token-file> <out-dir> [--old] [--cpu N] [--setlist] [--bars N]"); process.exit(2); }
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};

const made = caller(base, token);
const piece = (await madePiece(made, "Mode switch walk", bars)).piece;
const scanned = (await scannedPiece(made, "Mode switch walk with a scan", bars)).piece;
const doubted = workerFile && !old ? (await scannedPiece(made, "Mode switch walk with doubts", 12, 3, base, readFileSync(workerFile, "utf8").trim())).piece : null;
const big = bars >= 600 ? piece : (await madePiece(made, "Mode switch walk, 600 bars", 600)).piece;
let list = null;
if (setlist) list = (await call("POST", "/api/setlists", { name: "Mode switch walk", items: [{ piece_id: scanned }] })).id;
// Three pieces in a set list: opening it makes one drawing (Task 9 fix round 1).
const three = (await call("POST", "/api/setlists", { name: "Mode switch walk, three pieces", items: [piece, scanned, big].map((id) => ({ piece_id: id })) })).id;

const tidy = async () => {
  for (const [path] of [[`/api/pieces/${piece}`], [`/api/pieces/${scanned}`], [`/api/pieces/${big}`], doubted && [`/api/pieces/${doubted}`], list && [`/api/setlists/${list}`], [`/api/setlists/${three}`]].filter(Boolean)) await fetch(base + path, { method: "DELETE", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
};
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
await context.addInitScript((t) => { localStorage.setItem("sheeets.token", t); }, token);
let page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
let cdp = await context.newCDPSession(page);
let requests = [];
let asked = [];                               // [when, path] of every request, for the second open
page.on("request", (r) => { const u = new URL(r.url()); if (u.pathname.startsWith("/api/")) requests.push(u.pathname); asked.push([Date.now(), u.pathname]); });

let failed = 0;
const check = (what, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failed++;
  console.log(`${ok ? "ok  " : "FAIL"} ${what}${ok ? "" : `  (got ${JSON.stringify(got)}, wanted ${JSON.stringify(want)})`}`);
};
const attr = (selector, name) => page.locator(selector).first().getAttribute(name).catch(() => null);

const enter = list ? `play/${list}` : old ? `view/${scanned}` : `piece/${scanned}/play`;
await page.goto(`${base}/#/${enter}`);
await page.waitForSelector("canvas, .page:not([data-drawn='0']), img", { timeout: 30000 });
await page.waitForFunction(() => { const c = document.querySelector("canvas"); return !c || c.width > 300; });
await page.waitForTimeout(3000);              // the first drawing and the device's desk settle

if (cpu > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });

// To page 3, then 150 %.
for (let k = 0; k < 2; k++) { await page.keyboard.press("PageDown"); await page.waitForTimeout(700); }
const mid = await page.evaluate(() => { const r = (document.querySelector(".viewer") ?? document.body).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
const touch = (type, points) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) });
await touch("touchStart", [[mid.x - 60, mid.y], [mid.x + 60, mid.y]]);
for (let k = 1; k <= 12; k++) { await touch("touchMove", [[mid.x - 60 - 2.5 * k, mid.y], [mid.x + 60 + 2.5 * k, mid.y]]); await page.waitForTimeout(16); }
await touch("touchEnd", []);
await page.waitForTimeout(1500);
const before = { page: await attr(old ? ".viewer" : ".piece", old ? "data-leaf" : "data-shown-page"), zoom: await attr(".viewer", "data-zoom") };
console.log(`before the switches: page/leaf ${before.page}, zoom ${before.zoom} %`);
await page.screenshot({ path: `${out}/before.png` });
// The start must be what the figures say it is: page 3 (the old viewer counts leaves from 0) at 150 %.
if (before.page !== (old ? "2" : "3") || before.zoom !== "150") {
  console.log(`FAIL the walk did not reach page 3 at 150 % (page/leaf ${before.page}, zoom ${before.zoom})`);
  await tidy(); await browser.close(); process.exit(1);
}

// The switches.  Frame ms: from the press to the frame after it; settled ms:
// to the last drawing or request that followed it.
const modes = old ? ["edit", "review", "view"] : ["edit", "check", "play"];
const buttonOf = (mode) => page.locator(`[data-piece-mode-button="${mode}"]`).first();
const switches = [];
// The bar is away after turning: a tap in the middle brings it, as a person does.
if (!old && (await buttonOf("edit").count()) === 0) {
  await touch("touchStart", [[mid.x, mid.y]]); await touch("touchEnd", []);
  await page.waitForTimeout(600);
}
if (!old && (await buttonOf("edit").count()) === 0) {
  check("the piece has its mode buttons", 0, "three");
  await tidy(); await browser.close();
  console.log("1 check(s) failed (the one screen does not exist yet)");
  process.exit(1);
}
async function switchTo(mode) {
  requests = [];
  // One observer per switch, taken off again after it.  A page drawing is a
  // page container (.page, [data-page], .paper) added, or a canvas, img or svg
  // added inside one (.page, [data-page], .paper, .screen); toolbar and icon
  // svgs are outside those and not counted.  Counted in place: a data-drawn
  // change, and a width or height change on a canvas.  Not counted: an svg
  // whose content is replaced without a new element.
  await page.evaluate(() => {
    window.__drawn = 0; window.__last = 0;
    const holder = ".page, [data-page], .paper, .screen";
    const kinds = "canvas, img, svg:not(.lucide)";
    const all = (n, selector) => [...(n.matches(selector) ? [n] : []), ...n.querySelectorAll(selector)];
    const count = (n) => (n instanceof Element ? all(n, ".page, [data-page], .paper").length + all(n, kinds).filter((e) => e.closest(holder)).length : 0);
    window.__observer = new MutationObserver((list) => {
      window.__last = performance.now();
      for (const m of list) {
        if (m.type === "childList") { for (const n of m.addedNodes) window.__drawn += count(n); }
        else if (m.attributeName === "data-drawn" || (m.target instanceof HTMLCanvasElement && /^(width|height)$/.test(m.attributeName))) window.__drawn++;
      }
    });
    window.__observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-drawn", "width", "height"] });
  });
  // The press, the same in both: the clock starts inside the page on the line
  // before the click or the hash change.
  const frame = old
    ? await page.evaluate((hash) => new Promise((done) => { const began = window.__began = performance.now(); location.hash = hash; requestAnimationFrame(() => done(performance.now() - began)); }), `/${mode}/${scanned}`)
    : await page.evaluate((mode) => new Promise((done) => { const button = document.querySelector(`[data-piece-mode-button="${mode}"]`); if (!button) return done(null); const began = window.__began = performance.now(); button.click(); requestAnimationFrame(() => done(performance.now() - began)); }), mode);
  if (frame === null) { check(`the ${mode} button exists`, 0, 1); await tidy(); await browser.close(); process.exit(1); }
  await page.waitForTimeout(2500);
  const s = await page.evaluate(() => { window.__observer.disconnect(); return { drawn: window.__drawn, last: window.__last, began: window.__began }; });
  return { mode, frame, requests: [...requests], drawn: s.drawn, settled: s.last ? Math.max(0, s.last - s.began) : 0 };
}
for (const mode of modes) {
  switches.push(await switchTo(mode));
  await page.screenshot({ path: `${out}/${mode}.png` });
}

console.log(`${old ? "0.6.2 screens (#/view, #/edit, #/review, #/view)" : "one screen"}, cpu x${cpu}, 800 x 1280, touch, ${bars} bars${setlist ? ", through a set list" : ""}`);
console.log("switch      frame ms  last change ms  pages drawn  /api/ requests");
for (const s of switches) {
  const paths = s.requests.length ? s.requests.join(" ") : "none";
  console.log(`-> ${s.mode.padEnd(8)} ${String(Math.round(s.frame)).padStart(8)}  ${String(Math.round(s.settled)).padStart(14)}  ${String(s.drawn).padStart(11)}  ${s.requests.length}: ${paths}`);
}

if (!old) {
  // ---- checks (later tasks add theirs here) ----
  // TODO(Task 14): Check is left out of this check because its switch still
  // mounts the 0.6.2 review, which fetches and draws its own pages; Task 14
  // removes this filter.  Until then its cost is printed on its own line.
  for (const s of switches.filter((s) => s.mode === "check")) {
    const pages = s.requests.filter((p) => /\/view\/|\/edit\/preview|\/scan\//.test(p)).length;
    console.log(`     Check, left out of the next check until Task 14: ${s.drawn} pages drawn, ${pages} page requests, ${s.requests.length} requests in all`);
  }
  check("no page is fetched or drawn on a mode change", switches.filter((s) => s.mode !== "check").every((s) => s.requests.filter((p) => /\/view\/|\/edit\/preview|\/scan\//.test(p)).length === 0 && s.drawn === 0), true);
  check("Play comes back on the page and zoom it left", [await attr(".piece", "data-shown-page"), await attr(".viewer", "data-zoom")], ["3", "150"]);
  check("there is no Save button anywhere", await page.getByRole("button", { name: /^Save/ }).count(), 0);

  // Task 9: the old addresses, the kept drawing, Check only with a scan, and
  // how many pages the stand holds.  At full speed: none of these is a time.
  if (cpu > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
  const go = async (hash) => {
    await page.goto(`${base}/${hash}`);
    await page.waitForFunction(() => location.hash.startsWith("#/piece/") && !!document.querySelector(".piece"), null, { timeout: 15000 }).catch(() => {});
    return page.url();
  };
  // Reopened (a reload, as a person closing and opening the app): the drawing
  // kept on the device is on the screen before any page is asked of the server.
  const secondOpen = async () => {
    await page.goto(`${base}/#/piece/${scanned}/play`);
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    await page.waitForTimeout(2500);             // kept, and the desk settled
    let drawnAt = 0;
    await page.exposeFunction("__drawn", () => { drawnAt ||= Date.now(); }).catch(() => {});
    await page.addInitScript(() => {
      const seen = () => document.querySelector(".piece .spot.seen .page:not([data-drawn='0'])");
      new MutationObserver((_, me) => { if (seen()) { me.disconnect(); window.__drawn?.(); } })
        .observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-drawn"] });
    });
    asked = [];
    await page.reload();
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    await page.waitForTimeout(1500);
    const first = asked.find(([, path]) => /^\/api\/.*(\/edit\/preview|\/view\/)/.test(path));
    if (!(drawnAt && (!first || drawnAt <= first[0]))) console.log(`     drawn ${drawnAt ? drawnAt - (asked[0]?.[0] ?? drawnAt) : "never"} ms after the first request; first page request ${first ? `${first[1]} at ${first[0] - (asked[0]?.[0] ?? first[0])} ms` : "none"}`);
    return { drawnBeforeRequest: !!drawnAt && (!first || drawnAt <= first[0]) };
  };
  // Lying down, two pages a screen: the screens either side are kept, no more.
  const countPagesWhileTurning = async (id, turns) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto(`${base}/#/piece/${id}/play`);
    await page.reload();
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    await page.waitForTimeout(1500);
    // (the stand's pages: the desk's one, laid out for Edit, is beside them in both arrangements)
    const stand = ".spot:not(.desk-row) .page";
    let most = await page.locator(stand).count();
    for (let k = 0; k < turns; k++) {
      await page.keyboard.press("PageDown");
      for (let t = 0; t < 6; t++) { await page.waitForTimeout(120); most = Math.max(most, await page.locator(stand).count()); }
    }
    console.log(`     ${await attr(".viewer", "data-where")} after ${turns} turns, at most ${most} pages`);
    await page.setViewportSize({ width: 800, height: 1280 });
    return { most: most <= 6 ? 6 : most };       // "at most six": the count itself is printed above
  };
  check("an old link to the stand lands on the piece screen in Play", (await go(`#/view/${piece}`)).endsWith(`#/piece/${piece}/play`), true);
  check("a second open shows the kept drawing before any page is asked for", await secondOpen(), { drawnBeforeRequest: true });
  await go(`#/piece/${piece}/play`);
  await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
  check("Check is not offered on a piece with no scan", await page.locator('[data-piece-mode-button="check"]').count(), 0);
  const landed = (await go(`#/edit/${scanned}/0`)).endsWith(`#/piece/${scanned}/edit/0`);
  await page.waitForSelector(".piece[data-piece-mode='edit']", { timeout: 15000 }).catch(() => {});
  check("an old link to correct a doubt lands in Edit at its bar, not back in Check", [landed, await attr(".piece", "data-piece-mode")], [true, "edit"]);
  // Review, Task 12 fix round 1: Check's "Correct this bar" opens Edit at the
  // doubt's bar every time, not only on the first entry into Edit.
  if (doubted) {
    await go(`#/piece/${doubted}/play`);
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    await page.waitForTimeout(2500);
    const barOf = { 0: "0.0", 1: "0.2" };       // the two doubts made up: bars 1 and 3
    await page.keyboard.press("Alt+2");
    await page.waitForSelector(".editor:not(.resting)[data-busy='false']", { timeout: 15000 });
    await page.waitForTimeout(800);
    await page.keyboard.press("Escape");
    const opened = [];
    for (let k = 0; k < 2; k++) {
      await page.keyboard.press("Alt+Shift+Digit3");
      const link = page.locator(".old a", { hasText: "Correct this bar" }).first();
      await link.waitFor({ timeout: 15000 });
      const href = await link.getAttribute("href");
      // the first time Review's own link; the second, the same link for the other doubt (Review offers the first again)
      const index = k === 0 ? Number(href.split("/").pop()) : 1 - opened[0][0];
      if (k === 0) await link.click();
      else await page.evaluate((to) => { location.hash = to; }, href.replace(/\/\d+$/, `/${index}`));
      await page.waitForSelector(".piece[data-piece-mode='edit']", { timeout: 15000 });
      await page.waitForFunction((want) => document.querySelector(".editor")?.getAttribute("data-bar") === want, barOf[index], { timeout: 8000 }).catch(() => {});
      opened.push([index, await attr(".editor", "data-bar")]);
      await page.keyboard.press("Escape");        // nothing selected: the next bar is the link's doing
      await page.waitForTimeout(300);
    }
    console.log(`     Play -> Edit -> Check -> "Correct this bar" twice: ${opened.map(([i, b]) => `doubt ${i} at ${b}`).join(", ")}`);
    check("after Edit was entered once, Check's \"Correct this bar\" opens Edit at that doubt's bar, each time", opened.every(([i, b]) => barOf[i] === b), true);
  } else console.log("     skipped: \"Correct this bar\" into Edit (needs --worker)");
  check("on a 600-bar piece the stand keeps at most six pages in the document", await countPagesWhileTurning(big, 20), { most: 6 });

  // Task 9 fix round 1.  A set list of three opens one drawing and lays one
  // piece out in the device's editor; the others are counted from their index.
  const versions = await Promise.all([piece, scanned, big].map(async (id) => (await call("GET", `/api/pieces/${id}`)).current_version_id));
  await page.goto(`${base}/#/play/${three}`);
  requests = [];
  await page.reload();
  await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
  await page.waitForTimeout(3000);
  const desks = requests.filter((p) => p.endsWith("/edit/desk"));
  const drawnOf = requests.filter((p) => /\/edit\/preview$/.test(p)).map((p) => p.split("/")[3]);
  console.log(`     set list of three: ${await attr(".piece", "data-drawings")} drawing(s), edit/desk ${desks.length}, previews of ${[...new Set(drawnOf)].map((v) => versions.indexOf(v)).join(",") || "none"}, indexes ${requests.filter((p) => p.includes("/view/")).length}`);
  check("opening a set list of three makes one drawing and asks for edit/desk once",
    [await attr(".piece", "data-drawings"), desks.length, desks[0]?.split("/")[3] === versions[0], drawnOf.every((v) => v === versions[0])], ["1", 1, true, true]);
  // Straight into Edit: the desk's page is drawn, from the one drawing.
  await page.goto(`${base}/#/piece/${piece}/edit`);
  requests = [];
  await page.reload();
  await page.waitForSelector(".spot.desk-row .page:not([data-drawn='0'])", { timeout: 30000 });
  await page.waitForTimeout(1500);
  check("opening straight into Edit draws the desk's page from the one drawing", [await page.locator(".editor").count(), await attr(".piece", "data-drawings")], [1, "1"]);

  // ---- Task 12: Edit on the piece screen.  Counts, at full speed.
  const modeButton = (mode) => ({ tap: async () => { await barShown(); await buttonOf(mode).tap(); await page.waitForTimeout(400); } });
  const barShown = async () => {
    if (await buttonOf("edit").count()) return;
    const m = await page.evaluate(() => { const r = (document.querySelector(".viewer") ?? document.body).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
    await page.touchscreen.tap(m.x, m.y); await page.waitForTimeout(600);
  };
  const switchCost = async (mode) => { await barShown(); const s = await switchTo(mode); console.log(`     -> ${mode}: drawn ${s.drawn}, requests ${s.requests.join(" ") || "none"}`); return { drawn: s.drawn, requests: s.requests.length }; };
  const open = async (id) => {
    await page.goto(`${base}/#/piece/${id}/play`);
    await page.reload();
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    await page.waitForTimeout(2500);                // the desk's page made ready after the turns stop
  };
  const showOriginal = async () => { await barShown(); await page.getByRole("button", { name: "Scan", exact: true }).tap(); await page.waitForSelector(".piece .spot.seen img, .piece .spot.seen canvas", { timeout: 15000 }).catch(() => {}); await page.waitForTimeout(2500); };
  const inEdit = async () => {
    if ((await attr(".piece", "data-piece-mode")) !== "edit") await modeButton("edit").tap();
    await page.waitForSelector('.editor[data-busy="false"] .spot.desk-row .page, .spot.desk-row .page g.note', { timeout: 15000 }).catch(() => {});
    await page.waitForSelector('.editor[data-busy="false"]', { timeout: 15000 });
  };
  const deskInk = () => attr(".spot.desk-row .page", "data-ink");
  const standInk = () => attr(".spot.seen:not(.desk-row) .page", "data-ink");
  // A note picked on the desk's page (the first in bar 1) and taken out:
  // one change in bar 1, and a drawing plainly not the one before.
  let inkBefore = null;
  const pickFirst = async () => {
    const head = page.locator(".spot.desk-row .ink:not(.off) #m-0-0 g.note .notehead").first();
    const r = await head.boundingBox();
    await page.touchscreen.tap(r.x + r.width / 2, r.y + r.height / 2); await page.waitForTimeout(300);
  };
  const writeOneNote = async () => {
    await inEdit();
    inkBefore = await standInk();
    await pickFirst();
    await page.keyboard.press("Delete");
    await page.waitForSelector('.editor[data-busy="false"]'); await page.waitForTimeout(600);
  };
  const noteVisibleInPlay = async () => {
    for (let t = 0; t < 50; t++) {
      const [d, s] = [await deskInk(), await standInk()];
      if (s && s === d && s !== inkBefore) return true;
      await page.waitForTimeout(100);
    }
    console.log(`     stand ${await standInk()}, desk ${await deskInk()}, before ${inkBefore}`);
    return false;
  };
  const saveStateText = () => attr(".piece", "data-save-line");
  const waitForText = (line) => page.waitForSelector(`.piece[data-save-line="${line}"][data-unsent="0"]`, { timeout: 30000 }).catch(() => {});
  // The piece's history (`/events`), newest first.
  const history = async (id) => { const got = await call("GET", `/api/pieces/${id}/events?limit=50`); return (got.events ?? got.items ?? got).map((e) => e.line ?? ""); };
  const historyLines = async (re) => (await history(scanned)).filter((l) => re.test(l)).length;
  const historyTop = async () => (await history(scanned))[0];
  const pinchAt = async () => page.evaluate(() => { const r = (document.querySelector(".viewer") ?? document.body).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
  const pinchStart = async () => {
    const m = await pinchAt();
    await touch("touchStart", [[m.x - 60, m.y], [m.x + 60, m.y]]);
    for (let k = 1; k <= 8; k++) { await touch("touchMove", [[m.x - 60 - 3 * k, m.y], [m.x + 60 + 3 * k, m.y]]); await page.waitForTimeout(16); }
  };
  const pinchEnd = () => touch("touchEnd", []);
  // No connection, as offline-walk cuts it: /api refused, the app's own files
  // still on the device (a browser told it is offline cannot reload at all).
  const cut = async (off) => { if (off) await page.route("**/api/**", (r) => r.abort("internetdisconnected")); else await page.unroute("**/api/**"); };
  const pressNotesFast = async (n) => { await inEdit(); await pickFirst(); for (let k = 0; k < n; k++) await page.keyboard.press("ArrowUp"); };

  // A piece with a stretch of empty bars, which Play prints as one rest.
  const rested = await (async () => {
    const madeOne = await call("POST", "/api/pieces/new", { title: "Mode switch walk with a rest", instruments: [{ name: "Timpani", clefs: ["bass"] }], bars: 40 });
    const ops = [];
    for (let m = 0; m < 40; m++) if (m < 4 || m >= 16) for (let k = 0; k < 4; k++) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}`, type: "quarter", dots: 0, step: "F", octave: 2 });
    await call("POST", `/api/versions/${madeOne.version}/edits`, { ops });
    return madeOne.piece;
  })();
  try {
    await open(rested);
    check("entering Edit draws nothing, not even a multi-bar rest opened", await switchCost("edit"), { drawn: 0, requests: 0 });
    await open(scanned); await showOriginal();
    check("entering Edit from the original on the stand draws nothing either", await switchCost("edit"), { drawn: 0, requests: 0 });
    check("a piece with an original has no Bar panel in Edit", await page.locator("[data-edit-panel=bar]").count(), 0);
    await page.screenshot({ path: `${out}/edit-from-original.png` });
    // back to the reading on the stand, for the notes
    await modeButton("play").tap(); await barShown();
    await page.getByRole("button", { name: "Engraved", exact: true }).tap(); await page.waitForTimeout(2500);
    await writeOneNote(); await modeButton("play").tap();
    check("Play shows the note just written", await noteVisibleInPlay(), true);
    await page.screenshot({ path: `${out}/play-after-edit.png` });
    await waitForText("Saved");
    // The app, not a browser tab (as offline-walk): its own files stay on the device.
    const app = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await app.addInitScript(([t, b]) => { window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); }, [token, base]);
    page = await app.newPage();
    cdp = await app.newCDPSession(page);
    page.on("pageerror", (e) => console.log("pageerror", e.message));
    await open(scanned);
    await cut(true); await writeOneNote(); await page.reload();
    await page.waitForSelector(".piece", { timeout: 15000 }); await page.waitForTimeout(1500);
    check("an edit made offline is still there after the app is closed", [await attr(".piece", "data-unsent"), await saveStateText()], ["1", "Not sent yet: no connection"]);
    await cut(false); await waitForText("Saved");
    check("it is sent once and is in the history", await historyLines(/^Saved 1 change/), 2);
    await page.waitForTimeout(1000);
    if ((await attr(".piece", "data-piece-mode")) !== "play") { await page.keyboard.press("Alt+Shift+Digit1"); await page.waitForTimeout(800); }
    await pinchStart(); await page.keyboard.press("Alt+2"); await pinchEnd(); await page.waitForTimeout(400); await page.keyboard.press("Alt+Shift+Digit1");
    await page.waitForTimeout(800);
    check("a pinch cut short by a mode change leaves the page whole", await attr(".viewer", "data-zoom"), "100");
    await pressNotesFast(3); await page.keyboard.press("Alt+Shift+Digit1"); await page.waitForTimeout(300); await waitForText("Saved");
    check("presses still queued at a mode change are sent in its batch", await historyTop(), "Saved 3 changes in bar 1 as a new version");
  } finally {
    await cut(false).catch(() => {});
    await fetch(base + `/api/pieces/${rested}`, { method: "DELETE", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
  }
}
await tidy();
await browser.close();
if (!old && failed) { console.log(`${failed} check(s) failed`); process.exit(1); }
