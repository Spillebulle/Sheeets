// Changing mode in a piece, with the processor slowed down: Play -> Edit ->
// Check -> Play, after the piece was turned to page 3 and pinched to 150 %.
// For each switch: the frame it took, the /api/ requests it made, and the page
// drawings that appeared (new .page layers, canvas and img, by a
// MutationObserver).  A PC-side regression check on 800 x 1280 with a
// slowed processor: never the tablet's figures (the measuring page in
// Settings gives those).
//
// Makes a piece of its own on the server it is pointed at, so point it at a
// local one.
//
// node tools/mode-switch.mjs <base-url> <token-file> <out-dir> [--old] [--cpu N] [--setlist] [--bars N]
//
//   --old      drive the 0.6.2 screens (#/view, #/edit, #/review, #/view) and
//              check nothing: the figures to hold the new screen against
//   --cpu N    slow the processor N times (default 6)
//   --setlist  enter through a set list holding the piece (#/play/<list>)
//   --bars N   bars in the made piece (default 160)
//
// Without --old it prints "ok" / "FAIL" per check and exits 1 on a FAIL.
// Checks added by later tasks go in the block marked "checks" below.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const args = process.argv.slice(2);
const flag = (name) => { const at = args.indexOf(name); if (at < 0) return false; args.splice(at, 1); return true; };
const option = (name, fallback) => { const at = args.indexOf(name); if (at < 0) return fallback; const [, v] = args.splice(at, 2); return v; };
const old = flag("--old");
const setlist = flag("--setlist");
const cpu = Number(option("--cpu", "6"));
const bars = Number(option("--bars", "160"));
const [base, tokenFile, out] = args;
if (!base || !tokenFile || !out) { console.error("node tools/mode-switch.mjs <base-url> <token-file> <out-dir> [--old] [--cpu N] [--setlist] [--bars N]"); process.exit(2); }
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};

// A piece of eighths on the timpani staff, as tools/touch-speed.mjs makes.
const made = await call("POST", "/api/pieces/new", { title: "Mode switch walk", instruments: [{ name: "Timpani", clefs: ["bass"] }], bars });
const ops = [];
const steps = ["F", "C", "G", "D", "A"];
for (let m = 0; m < bars; m++) for (let k = 0; k < 8; k++) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}/2`, type: "eighth", dots: 0, step: steps[(m + k) % 5], octave: 2 + ((m + k) % 2) });
await call("POST", `/api/versions/${made.version}/edits`, { ops });
const piece = made.piece;
let list = null;
if (setlist) list = (await call("POST", "/api/setlists", { name: "Mode switch walk", items: [{ piece_id: piece }] })).id;

const tidy = async () => {
  for (const [path] of [[`/api/pieces/${piece}`], list && [`/api/setlists/${list}`]].filter(Boolean)) await fetch(base + path, { method: "DELETE", headers: { Authorization: `Bearer ${token}` } }).catch(() => {});
};
const browser = await chromium.launch({ channel: "msedge" });
const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
await context.addInitScript((t) => { localStorage.setItem("sheeets.token", t); }, token);
const page = await context.newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
const cdp = await context.newCDPSession(page);
let requests = [];
page.on("request", (r) => { const u = new URL(r.url()); if (u.pathname.startsWith("/api/")) requests.push(u.pathname); });

let failed = 0;
const check = (what, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failed++;
  console.log(`${ok ? "ok  " : "FAIL"} ${what}${ok ? "" : `  (got ${JSON.stringify(got)}, wanted ${JSON.stringify(want)})`}`);
};
const attr = (selector, name) => page.locator(selector).first().getAttribute(name).catch(() => null);

const enter = list ? `play/${list}` : `view/${piece}`;
await page.goto(`${base}/#/${enter}`);
await page.waitForSelector("canvas, .page, img", { timeout: 30000 });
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
if (!old && (await buttonOf("edit").count()) === 0) {
  check("the piece has its mode buttons", 0, "three");
  await tidy(); await browser.close();
  console.log("1 check(s) failed (the one screen does not exist yet)");
  process.exit(1);
}
for (const mode of modes) {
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
    ? await page.evaluate((hash) => new Promise((done) => { const began = window.__began = performance.now(); location.hash = hash; requestAnimationFrame(() => done(performance.now() - began)); }), `/${mode}/${piece}`)
    : await page.evaluate((mode) => new Promise((done) => { const button = document.querySelector(`[data-piece-mode-button="${mode}"]`); if (!button) return done(null); const began = window.__began = performance.now(); button.click(); requestAnimationFrame(() => done(performance.now() - began)); }), mode);
  if (frame === null) { check(`the ${mode} button exists`, 0, 1); await tidy(); await browser.close(); process.exit(1); }
  await page.waitForTimeout(2500);
  const s = await page.evaluate(() => { window.__observer.disconnect(); return { drawn: window.__drawn, last: window.__last, began: window.__began }; });
  switches.push({ mode, frame, requests: [...requests], drawn: s.drawn, settled: s.last ? Math.max(0, s.last - s.began) : 0 });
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
  check("no page is fetched or drawn on a mode change", switches.every((s) => s.requests.filter((p) => /\/view\/|\/edit\/preview|\/scan\//.test(p)).length === 0 && s.drawn === 0), true);
  check("Play comes back on the page and zoom it left", [await attr(".piece", "data-shown-page"), await attr(".viewer", "data-zoom")], ["3", "150"]);
  check("there is no Save button anywhere", await page.getByRole("button", { name: /^Save/ }).count(), 0);
}
await tidy();
await browser.close();
if (!old && failed) { console.log(`${failed} check(s) failed`); process.exit(1); }
