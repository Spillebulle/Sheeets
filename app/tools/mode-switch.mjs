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
// (--check-only: Check's checks alone, after the switches; --worker: a piece read with three doubts, for Check's doubts, taps, "Correct this bar" and a take; without it those checks are said to be skipped)
//
//   --old      drive the 0.6.2 screens (#/view, #/edit, #/review, #/view) and
//              check nothing: the figures to hold the new screen against
//   --cpu N    slow the processor N times (default 6)
//   --setlist  enter through a set list holding the piece and a second one
//              (#/play/<list>), and edit the second in place on the stand
//   --bars N   bars in the made pieces (default 160)
//
// Without --old it prints "ok" / "FAIL" per check and exits 1 on a FAIL.
// Checks added by later tasks go in the block marked "checks" below.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";
import { boxesWhereNone, caller, drawnBoxes, madePiece, scannedPiece } from "./walk-pieces.mjs";

const args = process.argv.slice(2);
const flag = (name) => { const at = args.indexOf(name); if (at < 0) return false; args.splice(at, 1); return true; };
const option = (name, fallback) => { const at = args.indexOf(name); if (at < 0) return fallback; const [, v] = args.splice(at, 2); return v; };
const old = flag("--old");
const setlist = flag("--setlist");
const cpu = Number(option("--cpu", "6"));
const bars = Number(option("--bars", "160"));
const workerFile = option("--worker", "");
const checkOnly = flag("--check-only");      // straight to Check's checks (needs --worker): for working on Check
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
// Three doubts (bars 1, 3 and 5), each offering the second program's bar to take.
const doubted = workerFile && !old ? (await scannedPiece(made, "Mode switch walk with doubts", 12, 3, base, readFileSync(workerFile, "utf8").trim(), { doubts: [0, 2, 4], second: true })).piece : null;
const big = bars >= 600 ? piece : (await madePiece(made, "Mode switch walk, 600 bars", 600)).piece;
let list = null;
// The piece with the scan first, then the one written in the editor (Task 15: Edit and Check on an entry).
if (setlist) list = (await call("POST", "/api/setlists", { name: "Mode switch walk", items: [{ piece_id: scanned }, { piece_id: piece }] })).id;
// (Task 15 fix round 1: one piece twice, which is one drawing and one edit session)
const twice = setlist ? (await call("POST", "/api/setlists", { name: "Mode switch walk, one piece twice", items: [{ piece_id: piece }, { piece_id: piece }] })).id : null;
// Three pieces in a set list: opening it makes one drawing (Task 9 fix round 1).
const three = (await call("POST", "/api/setlists", { name: "Mode switch walk, three pieces", items: [piece, scanned, big].map((id) => ({ piece_id: id })) })).id;

const tidy = async () => {
  for (const [path] of [[`/api/pieces/${piece}`], [`/api/pieces/${scanned}`], [`/api/pieces/${big}`], doubted && [`/api/pieces/${doubted}`], list && [`/api/setlists/${list}`], twice && [`/api/setlists/${twice}`], [`/api/setlists/${three}`]].filter(Boolean)) await fetch(base + path, { method: "DELETE", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
};
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
await context.addInitScript((t) => { localStorage.setItem("sheeets.token", t); }, token);
let page = await context.newPage();
const said = (e) => console.log("pageerror", e.message, (e.stack ?? "").split(/\n/).slice(1, 4).map((l) => l.trim()).join(" < "));
page.on("pageerror", said);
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
await page.waitForSelector(".spot.seen canvas, .spot.seen .page:not([data-drawn='0']), .spot.seen img", { timeout: 30000 });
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
// (a mode button in a resting layer, aria-hidden and moved aside, is not one a person can press: Play's bar
// is kept while another mode shows since Task 21)
const pressable = (mode) => `[data-piece-mode-button="${mode}"]:not([aria-hidden="true"] *)`;
const buttonOf = (mode) => page.locator(pressable(mode)).first();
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
  // (Play's bar away after turning: a tap brings it, before the clock, as a person does. Until Task 21 the
  // press below found the button in the resting Edit layer's bar instead, which no person can press.)
  if (!old && (await buttonOf(mode).count()) === 0) {
    await touch("touchStart", [[mid.x, mid.y]]); await touch("touchEnd", []);
    await page.waitForTimeout(600);
  }
  requests = [];
  // One observer per switch, taken off again after it.  A page drawing is a
  // page container (.page, [data-page], .paper) added, or a canvas, img or svg
  // added inside one (.page, [data-page], .paper, .screen); toolbar and icon
  // svgs are outside those and not counted.  Counted in place: a data-drawn
  // change, and a width or height change on a canvas.  Not counted: an svg
  // whose content is replaced without a new element.
  await page.evaluate(() => {
    window.__drawn = 0; window.__last = 0; window.__why = [];
    const holder = ".page, [data-page], .paper, .screen";
    const kinds = "canvas, img, svg:not(.lucide)";
    const all = (n, selector) => [...(n.matches(selector) ? [n] : []), ...n.querySelectorAll(selector)];
    const name = (e) => `${e.tagName.toLowerCase()}${e.className && typeof e.className === "string" ? "." + e.className.trim().split(/\s+/).join(".") : ""}${e.dataset?.page ? `[page ${e.dataset.page}]` : ""}`;
    const count = (n) => {
      if (!(n instanceof Element)) return 0;
      const hit = [...all(n, ".page, [data-page], .paper"), ...all(n, kinds).filter((e) => e.closest(holder))];
      for (const e of hit) window.__why.push(`added ${name(e)} in ${name(e.parentElement ?? e)}`);
      return hit.length;
    };
    window.__observer = new MutationObserver((list) => {
      window.__last = performance.now();
      for (const m of list) {
        if (m.type === "childList") { for (const n of m.addedNodes) window.__drawn += count(n); }
        else if (m.attributeName === "data-drawn" || (m.target instanceof HTMLCanvasElement && /^(width|height)$/.test(m.attributeName))) { window.__drawn++; window.__why.push(`${m.attributeName} on ${name(m.target)}`); }
      }
    });
    window.__observer.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-drawn", "width", "height"] });
  });
  // The press, the same in both: the clock starts inside the page on the line
  // before the click or the hash change.
  const frame = old
    ? await page.evaluate((hash) => new Promise((done) => { const began = window.__began = performance.now(); location.hash = hash; requestAnimationFrame(() => done(performance.now() - began)); }), `/${mode}/${scanned}`)
    : await page.evaluate((selector) => new Promise((done) => { const button = document.querySelector(selector); if (!button) return done(null); const began = window.__began = performance.now(); button.click(); requestAnimationFrame(() => done(performance.now() - began)); }), pressable(mode));
  if (frame === null) { check(`the ${mode} button exists`, 0, 1); await tidy(); await browser.close(); process.exit(1); }
  await page.waitForTimeout(2500);
  const s = await page.evaluate(() => { window.__observer.disconnect(); return { drawn: window.__drawn, last: window.__last, began: window.__began, why: window.__why }; });
  // Which drawings, so a count that is not 0 says where to look.
  for (const w of [...new Set(s.why)].slice(0, 8)) console.log(`     ${mode}: ${w}`);
  return { mode, frame, requests: [...requests], drawn: s.drawn, settled: s.last ? Math.max(0, s.last - s.began) : 0 };
}
for (const mode of modes) {
  switches.push(await switchTo(mode));
  await page.screenshot({ path: `${out}/${mode}.png` });
}
// Turns, at the same speed: six in Play and six in Check (Page Down, Page
// Up), each the frame after the key.  Printed, not checked: the gate (a turn
// in Check within a frame of 0.6.2's) is the tablet's.
const turnFrames = async () => {
  const ms = [];
  for (let k = 0; k < 6; k++) {
    const key = k % 2 ? "PageUp" : "PageDown";
    ms.push(await page.evaluate((key) => new Promise((done) => { const began = performance.now(); document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true })); requestAnimationFrame(() => done(performance.now() - began)); }), key));
    await page.waitForTimeout(700);
  }
  return ms.map(Math.round);
};

console.log(`${old ? "0.6.2 screens (#/view, #/edit, #/review, #/view)" : "one screen"}, cpu x${cpu}, 800 x 1280, touch, ${bars} bars${setlist ? ", through a set list" : ""}`);
console.log("switch      frame ms  last change ms  pages drawn  /api/ requests");
for (const s of switches) {
  const paths = s.requests.length ? s.requests.join(" ") : "none";
  console.log(`-> ${s.mode.padEnd(8)} ${String(Math.round(s.frame)).padStart(8)}  ${String(Math.round(s.settled)).padStart(14)}  ${String(s.drawn).padStart(11)}  ${s.requests.length}: ${paths}`);
}

if (!old) {
  // ---- checks (later tasks add theirs here) ----
  check("no page is fetched or drawn on a mode change", switches.every((s) => s.requests.filter((p) => /\/view\/|\/edit\/preview|\/scan\//.test(p)).length === 0 && s.drawn === 0), true);
  check("Play comes back on the page and zoom it left", [await attr(".piece", "data-shown-page"), await attr(".viewer", "data-zoom")], ["3", "150"]);
  check("there is no Save button anywhere", await page.getByRole("button", { name: /^Save/ }).count(), 0);
  {
    const inPlay = await turnFrames();
    await switchTo("check");
    const inCheck = await turnFrames();
    await switchTo("play");
    console.log(`     turn frames ms at x${cpu}, Play: ${inPlay.join(" ")}; Check: ${inCheck.join(" ")}`);
  }

  // Task 21: the first entry into Check and into Edit on a freshly loaded
  // piece, against the second.  On the owner's tablet the first Check was
  // slow and the later ones fast.  Times at x`cpu` from the press to the
  // mode shown and a frame after it.  Each load's first entry is held against
  // its own second, and the bound is on the middle of those gaps: one load
  // can be slow for reasons of the machine's own.  Measured on the PC, x6
  // (NOTES.md, Task 21 B and its fix round): Edit's gap was 32-55 ms
  // before the fix and -8 to 20 after, so it is held to 25.  Check's is not told
  // apart by time any more (21-29 before, 15-36 after: what the fix took out
  // is about 40 ms of script, and the rest swings as much), so what the fix
  // did is checked instead, that the spans were worked out ahead and none at
  // the entry, and the time is held only to 50.  A page turned first did not
  // take Check's gap away, so no garbage collection is moved onto the turn.
  {
    const firsts = { check: [], check2: [], edit: [], edit2: [], asked: [], turned: [], turn: [], turned2: [], spans: [], desk: [] };
    // Loads 2 and 3 turn a page first, as a person's first press after
    // opening usually is: what the first press pays then falls on the turn.
    // Six loads, Edit entered on each (Task 22 review: on two loads its gap
    // failed most runs on a busy PC; see NOTES, "The first-entry checks made
    // steady").
    const LOADS = 6;
    for (let load = 0; load < LOADS; load++) {
      const fresh = await context.newPage();
      const freshAsked = [];
      fresh.on("request", (r) => { const u = new URL(r.url()); if (u.pathname.startsWith("/api/")) freshAsked.push(u.pathname); });
      fresh.on("pageerror", said);
      await fresh.goto(`${base}/#/piece/${scanned}/play`);
      await fresh.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
      const v = await fresh.locator(".piece").first().getAttribute("data-version");
      for (let t = 0; t < 120 && !freshAsked.includes(`/api/versions/${v}/edit/desk`); t++) await fresh.waitForTimeout(250);
      await fresh.waitForTimeout(4000);         // what is made ready in idle time, made
      // (and on a busy PC that can take longer: the desk's page measured, as the idle loop does, waited for)
      const deskAhead = () => fresh.evaluate(() => performance.getEntriesByName("page measured").filter((m) => m.detail?.desk).length);
      for (let t = 0; t < 40 && !(await deskAhead()); t++) await fresh.waitForTimeout(250);
      const freshCdp = await context.newCDPSession(fresh);
      if (cpu > 1) await freshCdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
      const into = async (mode) => {
        // (the stand's bar brought by a tap where it is away; the button of the bar on the screen)
        const onScreen = (m) => fresh.evaluate((m) => [...document.querySelectorAll(`[data-piece-mode-button="${m}"]`)].some((b) => { const r = b.getBoundingClientRect(); return r.width && r.top >= 0 && r.bottom <= innerHeight; }), m);
        if (!(await onScreen(mode))) { await freshCdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: 400, y: 640, id: 0 }] }); await freshCdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); await fresh.waitForTimeout(800); }
        const n = freshAsked.length;
        const ms = await fresh.evaluate((m) => new Promise((done) => {
          const button = [...document.querySelectorAll(`[data-piece-mode-button="${m}"]`)].find((b) => { const r = b.getBoundingClientRect(); return r.width && r.top >= 0 && r.bottom <= innerHeight; });
          if (!button) return done(null);
          const shown = () => m === "edit" ? !!document.querySelector(".piece[data-piece-mode='edit'] .spot.desk-row .page:not([data-drawn='0'])")
            : m === "check" ? !!document.querySelector(".piece[data-piece-mode='check'] [data-check]:not(.resting)") && !!document.querySelector(".piece[data-piece-mode='check'] .spot.seen .page:not([data-drawn='0'])")
            : !!document.querySelector(".piece[data-piece-mode='play'] .spot.seen .page:not([data-drawn='0'])");
          const worked = () => performance.getEntriesByName("check spans worked out").length;
          const desks = () => performance.getEntriesByName("page measured").filter((e) => e.detail?.desk).length;
          const ahead = worked(), deskBefore = desks();
          window.__deskAt = { before: deskBefore, count: desks };
          const began = performance.now();
          button.click();
          const look = () => { if (shown()) requestAnimationFrame(() => done({ ms: performance.now() - began, ahead, during: worked() - ahead })); else requestAnimationFrame(look); };
          requestAnimationFrame(look);
        }), mode);
        await fresh.waitForTimeout(1500);
        firsts.asked.push(...freshAsked.slice(n));
        if (mode === "check" && ms) firsts.spans.push([ms.ahead, ms.during]);
        // (the desk's page: measured before the entry, and not again in it or the 1.5 s after)
        if (mode === "edit" && ms) firsts.desk.push(await fresh.evaluate(() => [window.__deskAt.before, window.__deskAt.count() - window.__deskAt.before]));
        return ms?.ms ?? null;
      };
      if (load === 2 || load === 3) {
        const turn = (key) => fresh.evaluate((key) => new Promise((done) => { const began = performance.now(); document.body.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true })); requestAnimationFrame(() => requestAnimationFrame(() => done(performance.now() - began))); }), key);
        firsts.turn.push(await turn("PageDown")); await fresh.waitForTimeout(1500);
        await turn("PageUp"); await fresh.waitForTimeout(1500);
        firsts.turned.push(await into("check")); await into("play");
        firsts.turned2.push(await into("check")); await into("play");
        firsts.edit.push(await into("edit")); await into("play");
        firsts.edit2.push(await into("edit")); await into("play");
        await fresh.close();
        continue;
      }
      firsts.check.push(await into("check")); await into("play");
      firsts.check2.push(await into("check")); await into("play");
      firsts.edit.push(await into("edit")); await into("play");
      firsts.edit2.push(await into("edit")); await into("play");
      await fresh.close();
    }
    console.log(`     first entries after a fresh load, x${cpu}, ms: Check ${firsts.check.map(Math.round).join(", ")} then ${firsts.check2.map(Math.round).join(", ")}; Edit ${firsts.edit.map(Math.round).join(", ")} then ${firsts.edit2.map(Math.round).join(", ")}`);
    console.log(`     with a page turned first (its turn, two frames: ${firsts.turn.map(Math.round).join(", ")}): Check ${firsts.turned.map(Math.round).join(", ")} then ${firsts.turned2.map(Math.round).join(", ")}`);
    const gaps = (a, b) => a.map((x, i) => x - b[i]);
    const middle = (list) => { const l = [...list].sort((a, b) => a - b), h = l.length / 2; return l.length % 2 ? l[Math.floor(h)] : (l[h - 1] + l[h]) / 2; };
    const checkGap = middle([...gaps(firsts.check, firsts.check2), ...gaps(firsts.turned, firsts.turned2)]);
    const editGap = middle(gaps(firsts.edit, firsts.edit2));
    console.log(`     first less second, the middle of the loads: Check ${Math.round(checkGap)} ms, Edit ${Math.round(editGap)} ms`);
    console.log(`     Check's spans worked out before each entry, and during it: ${firsts.spans.map(([a, d]) => `${a}/${d}`).join(" ")}`);
    console.log(`     Edit's desk page measured before each entry, and during it: ${firsts.desk.map(([a, d]) => `${a}/${d}`).join(" ")}`);
    check("the first entry into Check after a fresh load fetches nothing and works out no spans, all worked out ahead",
      { requests: firsts.asked.filter((p) => /\/view\/|\/edit\/|\/scan\/|\/doubts|\/feedback|\/bars/.test(p)).length, ahead: firsts.spans.every(([a]) => a > 0), during: firsts.spans.reduce((n, [, d]) => n + d, 0) },
      { requests: 0, ahead: true, during: 0 });
    check("the first entry into Edit finds the desk's page measured ahead and measures it no more",
      { ahead: firsts.desk.length > 0 && firsts.desk.every(([a]) => a > 0), during: firsts.desk.reduce((n, [, d]) => n + d, 0) }, { ahead: true, during: 0 });
    check(`the first entry into Check after a fresh load is within 50 ms of the second, in the middle of ${LOADS} loads`, checkGap <= 50, true);
    check(`the first entry into Edit after a fresh load is within 25 ms of the second, in the middle of ${LOADS} loads`, editGap <= 25, true);
  }

  // Task 9: the old addresses, the kept drawing, Check only with a scan, and
  // how many pages the stand holds.  At full speed: none of these is a time.
  if (cpu > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });

  // Task 15: Edit and Check rest moved aside, hidden from the keyboard
  // without `inert`: Tab in Play goes forward past them, never into them,
  // never thrown back (Task 14's guard sent it back) and never to the body.
  {
    // (the stand's bar shown, as a person brings it: the resting layers' bars do not count)
    if ((await page.locator(".viewer .top [data-piece-mode-button]").count()) === 0) { await touch("touchStart", [[mid.x, mid.y]]); await touch("touchEnd", []); await page.waitForTimeout(600); }
    const seen = [];
    for (let k = 0; k < 30; k++) {
      await page.keyboard.press("Tab");
      seen.push(await page.evaluate(() => {
        const a = document.activeElement;
        if (!a || a === document.body) return "body";
        if (a.closest("[data-check], .editor")) return "layer";
        return `${a.tagName}#${[...document.querySelectorAll("*")].indexOf(a)}`;
      }));
    }
    const stuck = seen.some((s, k) => k > 0 && s === seen[k - 1]);
    console.log(`     Tab in Play: ${new Set(seen).size} places in 30 presses, the bar ${await page.locator(".viewer .top").count() ? "shown" : "away"}: ${seen.slice(0, 12).join(" ")}`);
    check("Tab in Play moves forward past the resting Edit and Check, never into them and never to the body",
      { layer: seen.filter((s) => s === "layer").length, body: seen.filter((s) => s === "body").length, stuck }, { layer: 0, body: 0, stuck: false });
    await page.keyboard.press("Escape").catch(() => {});
    await page.evaluate(() => (document.activeElement)?.blur?.());
  }
  const go = async (hash) => {
    await page.goto(`${base}/${hash}`);
    await page.waitForFunction(() => location.hash.startsWith("#/piece/") && !!document.querySelector(".piece"), null, { timeout: 15000 }).catch(() => {});
    return page.url();
  };
  // The device's editor given the version shown: its Python takes two to three
  // seconds to start on this PC, asking nothing meanwhile, and Edit entered
  // before it has is laid out in the change (as it always was).
  const editorStarted = async () => {
    const version = await attr(".piece", "data-version");
    for (let t = 0; t < 120 && !asked.some(([, p]) => p === `/api/versions/${version}/edit/desk`); t++) await page.waitForTimeout(250);
    await page.waitForTimeout(500);
  };
  if (checkOnly && doubted) { await checkWalk(); await tidy(); await browser.close(); if (failed) console.log(`${failed} check(s) failed`); process.exit(failed ? 1 : 0); }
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
  // Task 14: Check on the piece screen, on the piece read with three doubts.
  if (doubted) await checkWalk();
  else console.log("     skipped: Check's doubts, taps, \"Correct this bar\" and a take (needs --worker)");
  // ---- Task 14: Check on the piece screen.  Counts, at full speed.
  async function checkWalk() {
    const doubts = [...(await call("GET", `/api/versions/${(await call("GET", `/api/pieces/${doubted}`)).current_version_id}`)).doubts].filter((d) => d.kind === "engines-differ").sort((a, b) => a.measure - b.measure);
    const settle = (ms = 600) => page.waitForTimeout(ms);
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
    const shownBar = () => page.evaluate(() => { const r = (document.querySelector(".viewer") ?? document.body).getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
    const bring = async () => { if (await buttonOf("edit").count()) return; const m = await shownBar(); await page.touchscreen.tap(m.x, m.y); await settle(); };
    // The bar selected on the music: the toned box marked chosen (drawn bars, the same as stored ones on a made piece).
    const chosenBar = async () => { const b = await attr(".spot.seen .tones rect.on", "data-bar"); return b === null ? null : Number(b); };
    // A tap in the middle of a bar of the original, from where the server says the bar is on it.
    const tapOriginalAtBar = async (measure) => {
      const box = drawnBoxes(12).P1[String(measure)];
      if (!box) { console.log(`     the original has no box for bar ${measure + 1}`); return; }
      // (the original and the reading share one place at every size: the original is shown first)
      await page.locator('[data-swap-to="original"]').tap(); await settle(200);
      await page.waitForSelector("[data-scan] .sheet img");
      const r = await page.locator("[data-scan] .sheet").boundingBox();
      await page.touchscreen.tap(r.x + r.width * (box[1] + box[3]) / 2, r.y + r.height * (box[2] + box[4]) / 2);
      await settle();
      await page.locator('[data-swap-to="reading"]').tap(); await settle(200);
    };
    const historyOf = async (id) => { const got = await call("GET", `/api/pieces/${id}/events?limit=50`); return (got.events ?? got.items ?? got).map((e) => e.line ?? ""); };
    const historyTop = async (n) => (await historyOf(doubted)).slice(0, n);
    // (where the bars are on the original: the made-up reading has no view of the pages to say)
    await boxesWhereNone(page, 12);
    const busyDone = () => page.waitForSelector('.editor[data-busy="false"]', { timeout: 15000 });

    await page.goto(`${base}/#/piece/${doubted}/play`);
    await page.reload();
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    // Check, the desk's page and the indexes made ready while Play is shown
    // (F16): until nothing has been asked of the server for two seconds.
    await bring();
    // The device's editor started and given the version (its Python takes
    // seconds to start, with no request while it does), then quiet for 1.5 s.
    await editorStarted();
    for (let quiet = 0, seen = asked.length; quiet < 1500; ) { await page.waitForTimeout(250); if (asked.length === seen) quiet += 250; else { quiet = 0; seen = asked.length; } }
    const entered = await switchTo("check");
    console.log(`     -> check on the piece with doubts: drawn ${entered.drawn}, requests ${entered.requests.join(" ") || "none"}`);
    check("entering Check draws nothing and fetches nothing, its doubts loaded while Play was shown", { drawn: entered.drawn, requests: entered.requests.length }, { drawn: 0, requests: 0 });
    await page.waitForSelector(".piece [data-scan] img", { state: "attached", timeout: 15000 }).catch(() => {});
    check("Check shows the music and the doubts, the original a press away (never both at once: the owner on beta.5)",
      [await page.locator(".piece [data-scan]").count(), await page.locator(".piece [data-scan]").isVisible(), await page.locator('.piece [data-swap-to="original"]').isVisible(),
        await page.locator(".piece .spot.seen .page").count() > 0, await page.locator(".piece [data-sidebar]").count()], [1, false, true, true, 1]);
    await page.screenshot({ path: `${out}/check.png` });
    await page.locator(`[data-sidebar] [data-doubt="${doubts[1].index}"]`).tap(); await settle();
    check("picking a doubt selects its bar on the music", await chosenBar(), doubts[1].measure);
    await tapOriginalAtBar(doubts[2].measure);
    check("a tap on a bar of the original selects that bar", await chosenBar(), doubts[2].measure);
    const toned = await page.locator(".spot.seen .tones rect[data-tone='doubt']").count();
    check("the bars with a doubt to answer are toned on the music", toned >= 3, true);

    // "Correct this bar" turns the editing on at that doubt's bar, each time, in Check.
    const barOf = { [doubts[0].index]: "0.0", [doubts[1].index]: "0.2" };
    const opened = [];
    for (const d of [doubts[0], doubts[1]]) {
      await page.locator(`[data-sidebar] [data-doubt="${d.index}"]`).tap(); await settle(400);
      await page.locator("[data-sidebar] [data-fix]").first().tap({ timeout: 8000 }).catch(async (e) => { await page.screenshot({ path: `${out}/no-fix.png` }); throw e; });
      await busyDone();
      await page.waitForFunction((want) => document.querySelector(".editor")?.getAttribute("data-bar") === want, barOf[d.index], { timeout: 8000 }).catch(() => {});
      opened.push([d.index, await attr(".editor", "data-bar"), await attr(".piece", "data-piece-mode")]);
      await page.locator("[data-check-editing]").tap(); await settle();
    }
    console.log(`     "Correct this bar" twice: ${opened.map(([i, b, m]) => `doubt ${i} at ${b} in ${m}`).join(", ")}`);
    check("Check's \"Correct this bar\" opens the editing at that doubt's bar, each time, staying in Check", opened.every(([i, b, m]) => barOf[i] === b && m === "check"), true);

    // A note written in Check, then the second program's bar taken for bar 5.
    await tapOriginalAtBar(doubts[2].measure);
    await page.locator("[data-check-editing]").tap(); await busyDone(); await settle();
    // (a note of bar 5, the bar the editing opened on: bar 1 is under the original on an upright screen)
    const head = page.locator(`.spot.desk-row .ink:not(.off) #m-0-${doubts[2].measure} g.note .notehead`).first();
    const r = await head.boundingBox();
    await page.touchscreen.tap(r.x + r.width / 2, r.y + r.height / 2); await settle(300);
    await page.keyboard.press("Delete");
    await busyDone(); await settle();
    await page.locator("[data-sidebar] [data-take]").first().tap({ timeout: 10000 }).catch(async (e) => { await page.screenshot({ path: `${out}/no-take.png` }); throw e; });
    await page.waitForSelector('.piece[data-unsent="0"]', { timeout: 30000 }).catch(() => {});
    for (let t = 0; t < 40 && !/took /.test((await historyTop(1))[0] ?? ""); t++) await settle(250);
    const top = await historyTop(2);
    console.log(`     history: ${top.join(" / ")}`);
    check("a choice is made after the note just written, on top of it", [/^Bar \d+: took /.test(top[0] ?? ""), /^Saved 1 change/.test(top[1] ?? "")], [true, true]);
    await page.screenshot({ path: `${out}/check-took.png` });
    await page.locator("[data-check-editing]").tap(); await settle();
    check("an old proofreading link lands in Check", (await go(`#/proof/${scanned}`)).endsWith(`#/piece/${scanned}/check`), true);
    check("an old review link lands in Check", (await go(`#/review/${scanned}`)).endsWith(`#/piece/${scanned}/check`), true);
  }

  check("on a 600-bar piece the stand keeps at most six pages in the document", await countPagesWhileTurning(big, 20), { most: 6 });

  // Task 9 fix round 1.  A set list of three opens one drawing and lays one
  // piece out in the device's editor; the others are counted from their index.
  const versions = await Promise.all([piece, scanned, big].map(async (id) => (await call("GET", `/api/pieces/${id}`)).current_version_id));
  await page.goto(`${base}/#/play/${three}`);
  requests = [];
  await page.reload();
  await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
  await page.waitForTimeout(3000);
  // (the editor's Python can take longer to start than that: its first request, then 1.5 s for a second)
  for (let t = 0; t < 120 && !requests.some((p) => p.endsWith("/edit/desk")); t++) await page.waitForTimeout(250);
  await page.waitForTimeout(1500);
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
    await editorStarted();
  };
  const showOriginal = async () => { await barShown(); await page.getByRole("button", { name: "Original", exact: true }).tap(); await page.waitForSelector(".piece .spot.seen img, .piece .spot.seen canvas", { timeout: 15000 }).catch(() => {}); await page.waitForTimeout(2500); };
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
  // ---- Task 18: the history, from More, and the version a row made.
  // The resting layers' bars hold a More too, moved off the screen: the one on it is tapped.
  const tapShown = async (selector) => {
    const at = await page.evaluate((sel) => [...document.querySelectorAll(sel)].map((b) => b.getBoundingClientRect())
      .filter((r) => r.width && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth).map((r) => ({ x: r.x + r.width / 2, y: r.y + r.height / 2 }))[0] ?? null, selector);
    if (!at) throw new Error(`nothing on the screen matches ${selector}`);
    await page.touchscreen.tap(at.x, at.y);
  };
  const openHistory = async () => {
    // (Play's bar away after turning: a tap in the middle brings it, as a person does)
    await tapShown("[data-more]").catch(async () => { const m = await pinchAt(); await page.touchscreen.tap(m.x, m.y); await page.waitForTimeout(600); await tapShown("[data-more]"); });
    await page.waitForTimeout(300);
    await page.locator("[data-more-menu] button", { hasText: /^History$/ }).first().tap();
    await page.waitForSelector("[data-history]", { timeout: 8000 });
    await page.waitForSelector("[data-history] [data-event], [data-history] .empty.bad", { timeout: 15000 }).catch(() => {});
  };
  const historyRows = () => page.locator("[data-history] [data-event] .what").allTextContents();

  // ---- Task 15: a set list's piece edited in place on the stand.  Counts, at full speed.
  if (setlist) {
    const settle = (ms = 600) => page.waitForTimeout(ms);
    const where = async () => (await attr(".viewer", "data-where")) ?? "";
    // The mode buttons on the screen: the resting layers hold theirs too, moved off it.
    const onScreen = (m) => page.evaluate((m) => [...document.querySelectorAll(`[data-piece-mode-button="${m}"]`)].map((b) => b.getBoundingClientRect())
      .filter((r) => r.width && r.bottom > 0 && r.top < innerHeight).map((r) => ({ x: r.x + r.width / 2, y: r.y + r.height / 2 })), m);
    const barUp = async () => { if ((await onScreen("play")).length) return; const m = await pinchAt(); await page.touchscreen.tap(m.x, m.y); await settle(); };
    const tapMode = async (m) => { await barUp(); const [b] = await onScreen(m); if (!b) throw new Error(`no ${m} button on the screen`); await page.touchscreen.tap(b.x, b.y); await settle(400); };
    await page.goto(`${base}/#/play/${list}`);
    await page.reload();
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    await settle(2500);
    const turnToEntry = async (n) => {
      for (let t = 0; t < 40 && !new RegExp(`^Page.* ${n + 1} of 2 in `).test(await where()); t++) { await page.keyboard.press("PageDown"); await settle(400); }
    };
    await turnToEntry(1);
    // The second piece played: its drawing given the device's editor, then
    // the desk's page and Edit's session made ready while Play stands still.
    const second = (await call("GET", `/api/pieces/${piece}`)).current_version_id;
    for (let t = 0; t < 120 && !asked.some(([, p]) => p === `/api/versions/${second}/edit/desk`); t++) await settle(250);
    await settle(3500);
    await barUp();
    check("Edit on the set list's second piece draws nothing and fetches nothing", await switchCost("edit"), { drawn: 0, requests: 0 });
    check("in Edit the address names the set list's entry", page.url().endsWith(`#/play/${list}/1/edit`), true);
    check("Edit uses the entry's own drawing: one drawing for each of the two pieces", await attr(".piece", "data-drawings"), "2");
    await writeOneNote(); await tapMode("play");
    check("back in Play the set list is on the entry that was edited, with the edit", [/2 of 2/.test(await where()), await noteVisibleInPlay()], [true, true]);
    check("back in Play the address is the set list's, as it was opened", page.url().endsWith(`#/play/${list}`), true);
    await page.screenshot({ path: `${out}/setlist-after-edit.png` });
    await page.keyboard.press("ArrowLeft"); await settle(400); await page.keyboard.press("ArrowLeft"); await settle(400);
    await tapMode("edit");
    for (let t = 0; t < 60 && !/^Saved 1 change/.test((await history(piece))[0] ?? ""); t++) await settle(250);
    check("Edit on another entry opens that entry, and the first one's edit was sent",
      [await attr(".piece", "data-entry"), /^Saved 1 change/.test((await history(piece))[0] ?? "")], ["0", true]);
    await tapMode("check"); await settle();
    check("Check on a set list's entry checks that entry, the address naming it", [await attr(".piece", "data-piece-mode"), page.url().endsWith(`#/play/${list}/0/check`)], ["check", true]);
    await page.keyboard.press("PageDown"); await settle(400); await page.keyboard.press("PageDown"); await settle(400);
    check("Check's turns stay inside its piece", [await attr(".piece", "data-piece-mode"), await attr(".piece", "data-entry")], ["check", "0"]);
    await tapMode("play");
    await turnToEntry(1); await page.keyboard.press("PageUp"); await settle(400);
    await barUp();
    check("a set list's card offers only Play", [/^Next piece/.test(await where()), (await onScreen("edit")).length, (await onScreen("play")).length], [true, 0, 1]);

    // Task 18: an older version of the second entry, opened over the set list and left again.
    // The set list's own stand keeps its place and draws nothing (what the older view draws is its own).
    await turnToEntry(1); await settle(1500);
    const placeBefore = [await where(), await attr(".piece", "data-entry"), await attr(".piece", "data-drawings")];
    await page.evaluate(() => {
      window.__standDrawn = 0;
      const outside = (n) => n instanceof Element && !n.closest("[data-older], [data-history]");
      const pages = (n) => [...(n.matches(".page") ? [n] : []), ...n.querySelectorAll(".page")].length;
      window.__standObserver = new MutationObserver((list) => {
        for (const m of list) {
          if (!outside(m.target)) continue;
          if (m.type === "childList") { for (const n of m.addedNodes) if (n instanceof Element) window.__standDrawn += pages(n); }
          else if (m.attributeName === "data-drawn") window.__standDrawn++;
        }
      });
      window.__standObserver.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-drawn"] });
    });
    await openHistory();
    const nowOf = (await call("GET", `/api/pieces/${piece}`)).current_version_id;
    const olderOf = await page.evaluate((now) => [...document.querySelectorAll("[data-history] button[data-version]")].map((b) => b.getAttribute("data-version")).find((v) => v !== now) ?? null, nowOf);
    await page.locator(`[data-history] button[data-version="${olderOf}"]`).first().tap();
    await page.waitForSelector("[data-older] .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 }).catch(() => {});
    check("from a set list an older version opens over the set list, at the set list's own address",
      [!!olderOf, page.url().endsWith(`#/play/${list}/1/v/${olderOf}`), await page.locator("[data-older-strip]").count(), await page.locator("[data-older] .spot.seen .page:not([data-drawn='0'])").count() > 0],
      [true, true, 1, true]);
    await page.screenshot({ path: `${out}/setlist-older-version.png` });
    await page.locator("[data-older-strip] [data-back-to-current]").tap(); await settle(1500);
    const standDrawn = await page.evaluate(() => { window.__standObserver.disconnect(); return window.__standDrawn; });
    check("back to the current version: the set list on the same entry and page, its stand having drawn nothing",
      [page.url().endsWith(`#/play/${list}`), await page.locator("[data-older]").count(), await where(), await attr(".piece", "data-entry"), await attr(".piece", "data-drawings"), standDrawn],
      [true, 0, ...placeBefore, 0]);

    // One piece twice: an edit on the second copy is on the second copy's page, in Edit and back in Play.
    await page.goto(`${base}/#/play/${twice}`);
    await page.reload();
    await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 });
    // (long enough on the first copy for Edit's session of the piece to be made there first)
    await settle(6000);
    await turnToEntry(1);
    await settle(3500);
    await barUp();
    await switchCost("edit");
    check("the piece's second copy is edited on the one drawing of the piece", [await attr(".piece", "data-entry"), await attr(".piece", "data-drawings")], ["1", "1"]);
    await writeOneNote(); await tapMode("play");
    check("an edit on the second copy shows on the second copy's page back in Play", [/2 of 2/.test(await where()), await noteVisibleInPlay()], [true, true]);
  }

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
    await page.getByRole("button", { name: "Reading", exact: true }).tap(); await page.waitForTimeout(2500);
    await writeOneNote(); await modeButton("play").tap();
    check("Play shows the note just written", await noteVisibleInPlay(), true);
    await page.screenshot({ path: `${out}/play-after-edit.png` });
    await waitForText("Saved");
    {
      const shownBefore = [await attr(".piece", "data-version"), await standInk()];
      requests = [];
      await openHistory();
      const opening = [...requests];
      check("More -> History shows the edit just saved first, and asks for one page of the history, drawing nothing",
        [(await historyRows())[0], await page.locator("[data-history] [data-unsent-line]").count(), opening.filter((p) => /\/events$/.test(p)).length,
          opening.filter((p) => /\/view\/|\/edit\/preview/.test(p)).length], ["Saved 1 change in bar 1 as a new version", 0, 1, 0]);
      await page.screenshot({ path: `${out}/history.png` });
      // The newest row of a version that is not the current one (the current one's row stays on it).
      const older = await page.evaluate((now) => [...document.querySelectorAll("[data-history] button[data-version]")].map((b) => b.getAttribute("data-version")).find((v) => v !== now) ?? null, shownBefore[0]);
      await page.locator(`[data-history] button[data-version="${older}"]`).first().tap();
      await page.waitForSelector("[data-older-strip]", { timeout: 10000 }).catch(() => {});
      await page.waitForSelector("[data-older] .spot.seen .page:not([data-drawn='0'])", { timeout: 30000 }).catch(() => {});
      const strip = (await page.locator("[data-older-strip] .what").textContent().catch(() => "")) ?? "";
      console.log(`     older version: ${page.url().split("#")[1]}, strip "${strip}"`);
      check("a tap on a row of an older version lands on its address, with the strip, played on its own drawing",
        [page.url().endsWith(`#/piece/${scanned}/play/v/${older}`), /^A version from .+, not the current one$/.test(strip), await page.locator("[data-older] .spot.seen .page:not([data-drawn='0'])").count() > 0],
        [true, true, true]);
      check("an older version offers only Play, and Make current and the way back",
        [await page.locator("[data-older] [data-piece-mode-button]").evaluateAll((b) => b.map((x) => x.getAttribute("data-piece-mode-button"))),
          await page.locator("[data-older-strip] [data-make-current]").count(), await page.locator("[data-older-strip] [data-back-to-current]").count()], [["play"], 1, 1]);
      await page.screenshot({ path: `${out}/older-version.png` });
      await page.locator("[data-older-strip] [data-back-to-current]").tap(); await page.waitForTimeout(800);
      check("back to the current version: the piece in Play, its drawing and version as they were",
        [page.url().endsWith(`#/piece/${scanned}/play`), await page.locator("[data-older]").count(), await attr(".piece", "data-version"), await standInk()],
        [true, 0, ...shownBefore]);
    }
    // The app, not a browser tab (as offline-walk): its own files stay on the device.
    const app = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
    await app.addInitScript(([t, b]) => { window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); }, [token, base]);
    page = await app.newPage();
    cdp = await app.newCDPSession(page);
    page.on("pageerror", said);
    await open(scanned);
    await cut(true); await writeOneNote(); await page.reload();
    await page.waitForSelector(".piece", { timeout: 15000 }); await page.waitForTimeout(1500);
    check("an edit made offline is still there after the app is closed", [await attr(".piece", "data-unsent"), await saveStateText()], ["1", "Not sent yet: no connection"]);
    await openHistory();
    check("the history says the edit not sent yet in a line of its own, above the rows",
      [await page.locator("[data-history] [data-unsent-line]").textContent().catch(() => null), (await historyRows()).some((l) => /^Not sent/.test(l))], ["Not sent yet: 1 change", false]);
    await page.screenshot({ path: `${out}/history-offline.png` });
    await page.locator("[data-history]").press("Escape"); await page.waitForTimeout(300);
    await cut(false); await waitForText("Saved");
    check("it is sent once and is in the history", await historyLines(/^Saved 1 change/), 2);
    await page.waitForTimeout(1000);
    if ((await attr(".piece", "data-piece-mode")) !== "play") { await page.keyboard.press("Alt+Shift+Digit1"); await page.waitForTimeout(800); }
    await pinchStart(); await page.keyboard.press("Alt+2"); await pinchEnd(); await page.waitForTimeout(400); await page.keyboard.press("Alt+Shift+Digit1");
    await page.waitForTimeout(800);
    check("a pinch cut short by a mode change leaves the page whole", await attr(".viewer", "data-zoom"), "100");
    // (Task 21 review: it failed once in six runs with "Saved 1 change" for three presses.  Said apart:
    // presses not yet counted as unsent at the mode change, or a "Saved" line read before the batch went)
    const ids = async () => { const got = await call("GET", `/api/pieces/${scanned}/events?limit=10`); return (got.events ?? got.items ?? got).map((e) => e.id); };
    const topBefore = (await ids())[0];
    await pressNotesFast(3);
    const queued = Number(await attr(".piece", "data-unsent"));
    console.log(`     data-unsent (0 or 1) after three presses, before the mode change: ${queued}`);
    check("three presses are counted as unsent before the mode change", queued > 0, true);
    await page.keyboard.press("Alt+Shift+Digit1"); await page.waitForTimeout(300); await waitForText("Saved");
    const lines = await history(scanned);
    check("the mode change's batch made one new history row, not a \"Saved\" line left from before", (await ids()).indexOf(topBefore), 1);
    check("presses still queued at a mode change are sent in its batch", lines[0], "Saved 3 changes in bar 1 as a new version");
    if (lines[0] !== "Saved 3 changes in bar 1 as a new version") console.log(`     history, newest first: ${lines.slice(0, 4).join(" | ")}`);
    // (final review, I2: kept edits left the device only when their piece was opened again)
    {
      const before = await historyLines(/^Saved 1 change/);
      await cut(true); await writeOneNote();
      await page.evaluate(() => { location.hash = "#/library"; });
      await page.waitForFunction(() => !document.querySelector(".piece[data-piece-mode]"), null, { timeout: 15000 }).catch(() => {});
      await page.waitForTimeout(1500);
      const keptOffline = await page.evaluate((id) => localStorage.getItem(`sheeets.unsent.${id}`) !== null, scanned);
      await cut(false);
      await page.evaluate(() => dispatchEvent(new Event("online")));
      let got = before;
      for (let t = 0; t < 40 && got === before; t++) { await page.waitForTimeout(500); got = await historyLines(/^Saved 1 change/); }
      await page.waitForTimeout(500);
      check("an edit made offline is sent from the Library when the connection is back, the piece not opened again",
        [keptOffline, got - before, await page.locator(".piece[data-piece-mode]").count(), await page.evaluate((id) => localStorage.getItem(`sheeets.unsent.${id}`), scanned)],
        [true, 1, 0, null]);
      await open(scanned);
    }
    // Make current, through autosave: the older version is the piece's, and said in its history.
    {
      const now = await attr(".piece", "data-version");
      await page.waitForTimeout(800);
      await openHistory();
      const older = await page.evaluate((v) => [...document.querySelectorAll("[data-history] button[data-version]")].map((b) => b.getAttribute("data-version")).find((x) => x !== v) ?? null, now);
      await page.locator(`[data-history] button[data-version="${older}"]`).first().tap();
      await page.waitForSelector("[data-older-strip] [data-make-current]:not([disabled])", { timeout: 15000 }).catch(() => {});
      await page.locator("[data-older-strip] [data-make-current]").tap();
      await page.waitForFunction(() => !document.querySelector("[data-older]"), null, { timeout: 15000 }).catch(() => {});
      await page.waitForTimeout(800);
      const top = await historyTop();
      console.log(`     made current: ${older}, the piece shows ${await attr(".piece", "data-version")}, history top "${top}"`);
      check("Make current makes the older version the piece's current one, shown in Play and said in the history",
        [page.url().endsWith(`#/piece/${scanned}/play`), await attr(".piece", "data-version"), (await call("GET", `/api/pieces/${scanned}`)).current_version_id, /^Made the version of .+ current$/.test(top ?? "")],
        [true, older, older, true]);
    }
  } finally {
    await cut(false).catch(() => {});
    await fetch(base + `/api/pieces/${rested}`, { method: "DELETE", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
  }
}
await tidy();
await browser.close();
if (!old && failed) { console.log(`${failed} check(s) failed`); process.exit(1); }
