// How long a page turn takes in a real browser, from the key to the picture.
// A measurement to write down, not a test.
//
// node tools/turn-latency.mjs <base-url> <token-file> <piece> [<piece-with-scan>] [animations]
//
// With "animations" as the last word only the three ways a turn is shown are
// measured (at once, sliding, fading), each set as the common viewer setting
// and what was there put back afterwards.
//
// Two clocks per turn, both started at the key's own timestamp:
//   frame  the first animation frame after the key was handled: everything
//          this app does for a turn is done by then.
//   after  the animation frame after that one: the frame that carries the
//          turned page has been handed over for drawing by then, so this is
//          an upper bound on the page side of a turn.  "first" and "quick"
//          are on this clock.
//   paint  what the browser itself reports as "to the next paint" for the
//          key (Event Timing; in steps of 8 ms, and nothing under 16 ms is
//          reported at all, which is shown as "<16").
//   settled  where a turn is shown moving: the moment the animation has
//          finished and the new page stands still (the app's own
//          "sheeets-turn-settled" mark).  A turn shown at once has no such
//          moment and "after" is when it stands still.
//   long   long tasks (over 50 ms, the browser's own report) that start in the
//          second after each of the 24 turns, added up per turn; and "still":
//          those in the 3 s after the last turn, where the desk's page for
//          Edit is made ready ("desk" says whether it was).  "aside": the
//          time Play spent laying a picture's drawing out aside to find its
//          staves ("staff boxes aside"), since the open, and "read" the time
//          spent reading them off the drawing's text instead ("staff boxes
//          read", 2026-12-08).  "pictures": pages
//          rasterized from their drawing in the turns, and those put back
//          from the pictures kept (lib/piece/pictures.ts).
// The processor is slowed 1, 4 and 6 times with Chrome's own throttle to
// stand in for a slow tablet.  That is a stand-in and not the tablet.
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const args = process.argv.slice(2);
const animations = args[args.length - 1] === "animations";
if (animations) args.pop();
const [base, tokenFile, piece, scanned] = args;
const token = readFileSync(tokenFile, "utf8").trim();
const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
const browser = await chromium.launch({ channel: "msedge" });

// Markings to turn onto: sixty strokes spread over the piece's bars, taken off again at the end.
const version = (await (await fetch(`${base}/api/pieces/${piece}`, { headers })).json()).current_version_id;
const index = await (await fetch(`${base}/api/versions/${version}/view/page`, { headers })).json();
const bars = [...new Set(index.boxes.map((b) => b[1]))];
const strokes = Array.from({ length: 60 }, (_, i) => ({
  id: `latency-${Date.now().toString(36)}-${i}`, kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.07,
  anchor: { surface: "score", version, measure: bars[Math.floor((i * bars.length) / 60)], staff: 0, fx: 0.5, sy: -0.6 },
  points: Array.from({ length: 24 }, (_, k) => [k * 0.12 - 1.4, Math.sin(k / 2) * 0.4, 0.5]).flat(),
}));
const push = (ops) => fetch(`${base}/api/pieces/${piece}/annotations`, { method: "POST", headers, body: JSON.stringify({ ops }) });

function summary(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const at = (q) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
  return `median ${at(0.5).toFixed(0)}  worst ${sorted[sorted.length - 1].toFixed(0)}`;
}

async function run(label, options, hash, slow, prepare) {
  const context = await browser.newContext(options);
  await context.addInitScript((t) => {
    localStorage.setItem("sheeets.token", t);
    window.__turns = [];
    window.__nexts = [];
    window.__paints = [];
    window.__settled = [];
    window.__began = 0;
    window.__keys = [];
    window.__long = [];
    try { new PerformanceObserver((list) => { for (const e of list.getEntries()) window.__long.push([e.startTime, e.duration]); }).observe({ type: "longtask" }); } catch { /* none */ }
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) if (entry.name === "sheeets-turn-settled") window.__settled.push(entry.startTime - window.__began);
    }).observe({ type: "mark" });
    addEventListener("keydown", (e) => {
      if (e.key !== "PageDown" && e.key !== "PageUp") return;
      const began = e.timeStamp;
      window.__began = began;
      window.__keys.push(began);
      requestAnimationFrame(() => {
        window.__turns.push(performance.now() - began);
        requestAnimationFrame(() => window.__nexts.push(performance.now() - began));
      });
    }, true);
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) if (entry.name === "keydown") window.__paints.push(entry.duration);
    }).observe({ type: "event", durationThreshold: 16, buffered: true });
  }, token);
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await page.goto(`${base}/#/${hash}`);
  await page.waitForSelector(".piece .spot.seen .page:not([data-drawn='0']), .piece .spot.seen .paper canvas", { timeout: 30000 });
  await page.waitForTimeout(1500);              // the screens either side drawn too
  if (prepare) await prepare(page);
  if (slow > 1) await cdp.send("Emulation.setCPUThrottlingRate", { rate: slow });
  // the very first turn, as soon as the first page is up
  await page.keyboard.press("PageDown");
  await page.waitForTimeout(700);
  const first = await page.evaluate(() => { const v = window.__nexts[0]; window.__turns = []; window.__nexts = []; window.__paints = []; window.__settled = []; window.__keys = []; window.__long = []; performance.clearMeasures("picture made"); performance.clearMeasures("picture kept"); performance.clearMarks("sheeets-desk-made-ready"); return v; });
  for (let i = 0; i < 24; i++) {
    await page.keyboard.press(i % 4 < 2 ? "PageDown" : "PageUp");
    await page.waitForTimeout(450);
  }
  await page.waitForTimeout(3000 - 450);
  const { turns, nexts, paints, settled, keys, long, aside, read, desk, made, madeAll, keptBack } = await page.evaluate(() => ({ turns: window.__turns, nexts: window.__nexts, paints: window.__paints, settled: window.__settled,
    keys: window.__keys, long: window.__long, aside: performance.getEntriesByName("staff boxes aside").map((e) => e.duration),
    read: performance.getEntriesByName("staff boxes read").map((e) => e.duration),
    made: performance.getEntriesByName("picture painted").map((e) => e.duration), madeAll: performance.getEntriesByName("picture made").length,
    keptBack: performance.getEntriesByName("picture kept").map((e) => e.duration),
    desk: performance.getEntriesByName("sheeets-desk-made-ready").map((e) => e.startTime) }));
  const lastKey = keys[keys.length - 1];
  const perTurn = keys.map((k) => long.filter(([at]) => at >= k && at < k + 1000).reduce((n, [, d]) => n + d, 0));
  const stillLong = long.filter(([at]) => at >= lastKey + 450 && at < lastKey + 3000);
  const deskAfter = desk.filter((at) => at >= keys[0]).map((at) => Math.round(at - lastKey));
  // quick turns: the pedal pressed again before the page after next has been drawn
  await page.evaluate(() => { window.__turns = []; window.__nexts = []; });
  await page.keyboard.press("Home");
  await page.waitForTimeout(600);
  for (let i = 0; i < 6; i++) { await page.keyboard.press(i < 3 ? "PageDown" : "PageUp"); await page.waitForTimeout(90); }
  await page.waitForTimeout(500);
  const quick = await page.evaluate(() => window.__nexts);
  const painted = paints.length ? `${paints.length} of 24 reported: ${summary(paints)}` : "all 24 <16";
  const still = settled.length ? `   settled (${settled.length} of 24): ${summary(settled)}` : "";
  console.log(`${label.padEnd(46)} x${slow}  first ${first?.toFixed(0).padStart(3)}  frame: ${summary(turns)}   after: ${summary(nexts)}   paint: ${painted}   quick: ${summary(quick)}${still}`);
  console.log(`${"".padEnd(46)}      long in the 1 s after a turn: ${summary(perTurn)}, ${perTurn.filter((v) => v > 0).length} of ${perTurn.length} turns with any   still (3 s after the last): ${stillLong.length} long, ${stillLong.reduce((n, [, d]) => n + d, 0).toFixed(0)} ms, largest ${Math.max(0, ...stillLong.map(([, d]) => d)).toFixed(0)}   desk ${deskAfter.length ? deskAfter.map((v) => `+${v}`).join(" ") + " ms" : "not made ready"}   aside (since the open): ${aside.length} x, ${aside.reduce((n, v) => n + v, 0).toFixed(0)} ms, largest ${Math.max(0, ...aside).toFixed(0)}   read: ${read.length} x, ${read.reduce((n, v) => n + v, 0).toFixed(0)} ms, largest ${Math.max(0, ...read).toFixed(0)}   pictures made in the turns: ${madeAll}, drawn in ${made.length ? summary(made) : "-"}; put back from those kept: ${keptBack.length}${keptBack.length ? ", " + summary(keptBack) : ""}`);
  await context.close();
}

const upright = { viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5 };   // 1200 x 1920 pixels
const lying = { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 1.5 };
const scan = async (page) => {
  await page.locator(".bar .seg button", { hasText: "Original" }).click();
  await page.waitForFunction(() => { const c = document.querySelector(".spot.seen .paper canvas"); return c && c.width > 300 && !document.querySelector(".spot.seen .wait"); });
  await page.waitForTimeout(800);
};

console.log("milliseconds from the key; 24 turns each, 450 ms apart, then 6 turns 90 ms apart");
if (animations) {
  const put = (path, body) => fetch(`${base}${path}`, { method: "PUT", headers, body: JSON.stringify(body) });
  const held = await (await fetch(`${base}/api/viewer-settings`, { headers })).json();
  await put(`/api/viewer-settings/piece/${piece}`, {});
  try {
    for (const animation of ["none", "slide", "fade"]) {
      await put("/api/viewer-settings/common", { ...held.common, animation });
      for (const slow of [1, 4, 6]) {
        await run(`${animation}: engraving, upright`, upright, `piece/${piece}/play`, slow);
        await run(`${animation}: engraving, lying down, two pages`, lying, `piece/${piece}/play`, slow);
      }
    }
  } finally {
    await put("/api/viewer-settings/common", held.common ?? {});
    await put(`/api/viewer-settings/piece/${piece}`, held.pieces?.[piece] ?? {});
  }
  await browser.close();
  process.exit(0);
}
for (const slow of [1, 4, 6]) {
  await run("engraving, upright, no markings", upright, `piece/${piece}/play`, slow);
  await run("engraving, lying down, two pages", lying, `piece/${piece}/play`, slow);
}
await push(strokes.map((annotation) => ({ op: "add", annotation })));
for (const slow of [1, 4, 6]) await run("engraving, upright, 60 strokes over 3 pages", upright, `piece/${piece}/play`, slow);
await push(strokes.map((s) => ({ op: "remove", id: s.id })));
if (scanned) for (const slow of [1, 4, 6]) await run("scan, upright", upright, `piece/${scanned}/play`, slow, scan);
await browser.close();
