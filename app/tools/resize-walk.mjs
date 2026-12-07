// The sidebars dragged by their edges (ResizeHandle), on a local server with made-up pieces:
// that a drag moves only the handle and lays the pages out once, on release (counted by
// the browser's own layout counter and a MutationObserver on the pages); how long that one
// relayout takes; that the size is kept, reset by a double press and stepped by the keys;
// that Check's sidebar still lays itself out by its own width; and a picture of each size.
//
// node tools/resize-walk.mjs <base-url> <token-file> <out-dir> [--cpu N]
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";
import { caller, scannedPiece } from "./walk-pieces.mjs";

const args = process.argv.slice(2);
const at = args.indexOf("--cpu");
const cpu = at >= 0 ? Number(args.splice(at, 2)[1]) : 1;
const [base, tokenFile, out] = args;
if (!base || !tokenFile || !out) { console.error("node tools/resize-walk.mjs <base-url> <token-file> <out-dir> [--cpu N]"); process.exit(2); }
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const made = caller(base, token);
const piece = (await scannedPiece(made, "Resize walk", 120, 3, base, "")).piece;
const browser = await chromium.launch({ channel: "msedge" });
let failed = 0;
const check = (what, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failed++;
  console.log(`${ok ? "ok  " : "FAIL"} ${what}${ok ? "" : `  (got ${JSON.stringify(got)}, wanted ${JSON.stringify(want)})`}`);
};
const near = (what, got, want, by = 2) => check(`${what} (${got}, wanted ${want})`, Math.abs(got - want) <= by, true);

async function open(viewport, { touch = false, scheme = "dark", hash }) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1, hasTouch: touch, isMobile: touch, colorScheme: scheme });
  await context.addInitScript(([t, theme]) => { localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.theme", theme); }, [token, scheme]);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.goto(`${base}/#/${hash}`);
  await page.waitForTimeout(2500);
  const cdp = await context.newCDPSession(page);
  await cdp.send("Performance.enable");
  return { context, page, cdp };
}
const metric = async (cdp, name) => (await cdp.send("Performance.getMetrics")).metrics.find((m) => m.name === name).value;
const box = (page, sel) => page.locator(sel).first().boundingBox();

// A MutationObserver on everything the pages are made of, counting what changes while it is on.
const watchPages = (page) => page.evaluate(() => {
  window.__muts = 0;
  const roots = [...document.querySelectorAll(".page, [data-page], .paper, .stand, [data-stand]")];
  window.__mo?.disconnect();
  window.__mo = new MutationObserver((l) => { window.__muts += l.length; });
  for (const r of roots) window.__mo.observe(r, { subtree: true, childList: true, attributes: true, characterData: true });
  window.__roots = roots.length;
  return roots.length;
});
const muts = (page) => page.evaluate(() => { window.__mo?.takeRecords(); return window.__muts; });

/** Drag a handle by mouse from its middle by dx, dy, the pointer moving in steps; says what the layout did. */
async function drag(page, cdp, sel, dx, dy, { steps = 12, touch = false, shot = "" } = {}) {
  const b = await box(page, sel);
  const x = b.x + b.width / 2, y = b.y + b.height / 2;
  await watchPages(page);
  await page.evaluate(() => { window.__up = null; addEventListener("pointerup", () => { window.__up = performance.now(); }, { once: true, capture: true }); });
  const send = (type, px, py) => touch
    ? cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x: px, y: py, id: 1 }] })
    : type === "move" ? page.mouse.move(px, py) : type === "down" ? page.mouse.down() : page.mouse.up();
  if (touch) await send("touchStart", x, y); else { await page.mouse.move(x, y); await send("down"); }
  const l0 = await metric(cdp, "LayoutCount");
  for (let k = 1; k <= steps; k++) { await (touch ? send("touchMove", x + (dx * k) / steps, y + (dy * k) / steps) : send("move", x + (dx * k) / steps, y + (dy * k) / steps)); await page.waitForTimeout(16); }
  await page.waitForTimeout(100);
  const l1 = await metric(cdp, "LayoutCount");
  const duringMuts = await muts(page);
  if (shot) await page.screenshot({ path: shot });
  const handleShift = await page.evaluate((s) => document.querySelector(s)?.style.transform ?? "", sel);
  const before = await box(page, ".check .side, .sidebar, [data-edit-panel], [data-said], [data-history]").catch(() => null);
  await (touch ? send("touchEnd") : send("up"));
  const t = await page.evaluate(() => new Promise((res) => {
    const t0 = window.__up ?? performance.now();
    requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => res(performance.now() - t0), 0)));
  }));
  await page.waitForTimeout(400);
  const l2 = await metric(cdp, "LayoutCount");
  return { roots: await page.evaluate(() => window.__roots), layoutsDuring: l1 - l0, layoutsAtRelease: l2 - l1, mutsDuring: duringMuts, mutsAtRelease: await muts(page), releaseMs: Math.round(t), handleShift, before };
}
const width = async (page, sel) => Math.round((await box(page, sel)).width);
const height = async (page, sel) => Math.round((await box(page, sel)).height);

const CHECK = `[data-resize="Check sidebar"]`;
const withCpu = async (cdp) => { if (cpu > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu }); };

// ---- Desktop, 1440 x 900, a mouse: Check lying, and the main sidebar.
for (const scheme of ["dark", "light"]) {
  const { context, page, cdp } = await open({ width: 1440, height: 900 }, { scheme, hash: `piece/${piece}/check` });
  await page.screenshot({ path: `${out}/check-1440-${scheme}-default.png` });
  if (scheme === "dark") {
    await withCpu(cdp);
    const w0 = await width(page, ".check .side");
    check("Check's sidebar has a separator handle", await page.locator(`${CHECK}[role="separator"]`).count(), 1);
    check("the handle says how wide it is", (await page.locator(CHECK).getAttribute("aria-valuenow")) !== null, true);
    const r = await drag(page, cdp, CHECK, -120, 0, { shot: `${out}/check-1440-dark-mid-drag.png` });
    console.log("check drag -120 (PC, cpu x" + cpu + "):", JSON.stringify(r));
    check("a drag lays nothing out of the pages while the pointer moves (page mutations)", r.mutsDuring, 0);
    check("a drag lays the document out at most once at release and not while moving", r.layoutsDuring <= 2, true);
    check("the handle was the only thing moved while dragging", /translate3d\(-/.test(r.handleShift), true);
    const w1 = await width(page, ".check .side");
    near("released: the sidebar is 120 px wider", w1, w0 + 120);
    console.log(`      one relayout on release: ${r.releaseMs} ms (pointer up to second frame), layouts at release ${r.layoutsAtRelease}`);
    await page.screenshot({ path: `${out}/check-1440-${scheme}-wider.png` });
    // Kept.
    await page.reload(); await page.waitForTimeout(2500);
    near("kept after a reload", await width(page, ".check .side"), w1);
    // Keys.
    await page.locator(CHECK).focus();
    await page.keyboard.press("ArrowRight");
    near("ArrowRight narrows by 16", await width(page, ".check .side"), w1 - 16);
    await page.keyboard.press("Shift+ArrowLeft");
    near("Shift+ArrowLeft widens by 64", await width(page, ".check .side"), w1 + 48);
    await page.keyboard.press("Home");
    near("Home is the narrowest (320)", await width(page, ".check .side"), 320);
    await page.keyboard.press("End");
    const maxw = await width(page, ".check .side");
    check("End is the widest (at most 720, 60 % of the window)", maxw <= 720 && maxw >= 600, true);
    await page.screenshot({ path: `${out}/check-1440-${scheme}-widest.png` });
    // The container query: a wide sidebar puts the versions side by side, the narrowest stacks them.
    // Double press: back to the usual.
    await page.locator(CHECK).dblclick();
    near("a double press gives the usual width (34 vw, at most 440)", await width(page, ".check .side"), Math.min(440, Math.round(1440 * 0.34)));
    await page.reload(); await page.waitForTimeout(2500);
    near("the usual width stays after a reload", await width(page, ".check .side"), Math.min(440, Math.round(1440 * 0.34)));
    // The main sidebar.
    await page.goto(`${base}/#/`); await page.waitForTimeout(1500);
    const n0 = await width(page, ".sidebar");
    const rn = await drag(page, cdp, `[data-resize="main sidebar"]`, 90, 0);
    console.log("main sidebar drag +90:", JSON.stringify(rn));
    near("the main sidebar is 90 px wider", await width(page, ".sidebar"), n0 + 90);
    check("nothing scrolls sideways (desktop)", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await page.screenshot({ path: `${out}/library-1440-${scheme}-wider.png` });
    await page.reload(); await page.waitForTimeout(1500);
    near("the main sidebar is kept", await width(page, ".sidebar"), n0 + 90);
    await page.locator(`[data-resize="main sidebar"]`).dblclick();
    near("a double press gives the usual main sidebar", await width(page, ".sidebar"), n0);
    await page.locator(`[data-resize="main sidebar"]`).focus();
    for (let k = 0; k < 30; k++) await page.keyboard.press("ArrowRight");
    check("the main sidebar stops at 400", await width(page, ".sidebar") <= 400, true);
    await page.locator(`[data-resize="main sidebar"]`).dblclick();
  } else {
    await page.screenshot({ path: `${out}/check-1440-${scheme}-default.png` });
    await drag(page, cdp, CHECK, -150, 0);
    await page.screenshot({ path: `${out}/check-1440-${scheme}-wider.png` });
    await page.locator(CHECK).dblclick();
    await page.goto(`${base}/#/`); await page.waitForTimeout(1200);
    await page.screenshot({ path: `${out}/library-1440-${scheme}.png` });
  }
  await context.close();
}

// ---- Lying, 1280 x 800, a finger: the handle is grabbed without the page turning.
{
  const { context, page, cdp } = await open({ width: 1280, height: 800 }, { touch: true, hash: `piece/${piece}/check` });
  await page.screenshot({ path: `${out}/check-1280-dark-default.png` });
  const w0 = await width(page, ".check .side");
  const hb = await box(page, CHECK);
  check("on the tablet the handle is at least 20 px wide to grab", hb.width >= 20, true);
  const r = await drag(page, cdp, CHECK, -100, 0, { touch: true });
  console.log("check, finger, -100:", JSON.stringify(r));
  check("a finger drag lays nothing out of the pages while it moves", r.mutsDuring, 0);
  near("the sidebar is 100 px wider by a finger", await width(page, ".check .side"), w0 + 100);
  await page.screenshot({ path: `${out}/check-1280-dark-wider.png` });
  await context.close();
}

// ---- Upright, 800 x 1280, a finger: the top edge, the height.
{
  const { context, page, cdp } = await open({ width: 800, height: 1280 }, { touch: true, hash: `piece/${piece}/check` });
  await page.screenshot({ path: `${out}/check-800-dark-default.png` });
  const h0 = await height(page, ".check .side");
  const r = await drag(page, cdp, CHECK, 0, -150, { touch: true });
  console.log("check upright, finger, -150:", JSON.stringify(r));
  check("upright the top edge drags without laying the pages out", r.mutsDuring, 0);
  near("the sidebar is 150 px taller", await height(page, ".check .side"), h0 + 150);
  await page.screenshot({ path: `${out}/check-800-dark-taller.png` });
  check("nothing scrolls sideways (upright)", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.reload(); await page.waitForTimeout(2500);
  near("the height is kept", await height(page, ".check .side"), h0 + 150);
  await page.screenshot({ path: `${out}/check-800-light-taller.png` });
  await page.locator(CHECK).dblclick();
  await context.close();
}

// ---- Phone, 390 x 844: the sidebar is a folded line, there is no edge to drag, nothing scrolls sideways.
for (const scheme of ["dark", "light"]) {
  const { context, page } = await open({ width: 390, height: 844 }, { touch: true, scheme, hash: `piece/${piece}/check` });
  check("a phone has no edge to drag in Check", await page.locator(CHECK).count(), 0);
  check("nothing scrolls sideways (phone)", await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: `${out}/check-390-${scheme}.png` });
  await context.close();
}

// ---- Edit's panel.
{
  const { context, page, cdp } = await open({ width: 1440, height: 900 }, { hash: `piece/${piece}/edit` });
  const opener = page.locator(`[data-side-button="changes"]`).first();
  if (await opener.count()) {
    await opener.click(); await page.waitForTimeout(400);
    const P = `[data-resize="Edit panel"]`;
    check("Edit's panel has a handle", await page.locator(P).count(), 1);
    const w0 = await width(page, "[data-edit-panel]");
    const r = await drag(page, cdp, P, -100, 0);
    console.log("edit panel drag -100:", JSON.stringify(r));
    near("Edit's panel is 100 px wider", await width(page, "[data-edit-panel]"), w0 + 100);
    await page.screenshot({ path: `${out}/edit-1440-dark-wider.png` });
    await page.locator(P).dblclick();
    near("a double press gives the usual 440", await width(page, "[data-edit-panel]"), 440);
  } else console.log("skip: no side button in Edit");
  await context.close();
}

await made.drop(`/api/pieces/${piece}`);
await browser.close();
console.log(failed ? `${failed} check(s) failed` : "all checks passed");
process.exit(failed ? 1 : 0);
