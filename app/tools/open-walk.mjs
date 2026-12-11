#!/usr/bin/env node
// The first seconds of a piece, on the PC with the processor slowed down: a
// piece opened in Play right after the app starts, turned by real key presses
// at the times the owner's tablet was turned in its trace (2.15, 4.53, 6.05
// and 7.56 s after the press), then Check entered by its key.  For each round:
// each turn's press to its handler (how long it was stuck behind other work)
// and to the next frame, the frames drawn in the 1.5 s after it and the frames
// a page in sight was white; the long tasks in the 6 s after opening
// (PerformanceObserver "longtask", with the long animation frames' scripts
// where the browser names them); and the time into Check (press to the frame
// Check's page shows).  PC figures with a slowed processor: never the tablet's.
//
//   node tools/open-walk.mjs <base-url> <token-file> <out-dir> [--piece <id> | --worker <worker-token-file>]
//        [--cpu 6] [--rounds 3] [--doubts 300] [--label x]
//
// --worker makes the piece: the server's stress part for one percussionist
// (`/api/measure/part.musicxml`, its drawn pages as the original) read with
// --doubts doubts, as a worker would hand them in; the id is printed, and
// `--piece` uses it again.  Each round is a new browser profile: the piece is
// opened once and turned through its first ten pages and back, so that they
// are kept on the device, the app started again, and the piece opened and
// measured, as on the tablet "right after a fresh app start".  Every round's
// detail is written to <out-dir>/<label>-round<k>.json.
import { chromium } from "playwright-core";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";

const args = process.argv.slice(2);
const option = (name, fallback) => { const at = args.indexOf(name); if (at < 0) return fallback; const [, v] = args.splice(at, 2); return v; };
const cpu = Number(option("--cpu", "6"));
const rounds = Number(option("--rounds", "3"));
const doubtCount = Number(option("--doubts", "300"));
const workerFile = option("--worker", "");
const label = option("--label", "run");
let piece = option("--piece", "");
// --storage key=value: put in the page's localStorage before it starts (a switch a build reads)
const storage = option("--storage", "");
const [base, tokenFile, out] = args;
if (!base || !tokenFile || !out || (!piece && !workerFile)) {
  console.error("node tools/open-walk.mjs <base-url> <token-file> <out-dir> [--piece <id> | --worker <file>] [--cpu 6] [--rounds 3]");
  process.exit(2);
}
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const auth = { Authorization: `Bearer ${token}` };

if (!piece) {
  const worker = { Authorization: `Bearer ${readFileSync(workerFile, "utf8").trim()}` };
  const musicxml = await (await fetch(`${base}/api/measure/part.musicxml`, { headers: auth })).text();
  const pdf = await (await fetch(`${base}/api/measure/part.pdf`, { headers: auth })).blob();
  const up = new FormData();
  up.append("files", pdf, "open-walk.pdf");
  up.append("title", "Open walk (stress part, many doubts)");
  up.append("read", "1");
  const made = await fetch(`${base}/api/pieces`, { method: "POST", headers: auth, body: up });
  if (!made.ok) throw new Error(`upload: ${made.status} ${await made.text()}`);
  piece = (await made.json()).piece.id;
  const job = (await (await fetch(`${base}/api/worker/claim`, { method: "POST", headers: worker })).json()).job.id;
  const bars = (musicxml.match(/<measure\b/g) ?? []).length;
  const kinds = ["engines-differ", "engines-differ", "metre", "instrument", "text"];
  const doubts = [];
  for (let k = 0; k < doubtCount; k++) {
    const measure = Math.floor((k * bars) / doubtCount), kind = kinds[k % kinds.length];
    const d = { kind, detail: `the engines read bar ${measure + 1} differently`, page: 1, part: "P1", staff: 1, measure, number: String(measure + 1),
      suggestions: kind === "engines-differ" ? ["the second program: E"] : [], resolved: "" };
    if (kind === "instrument") Object.assign(d, { detail: "which instrument", text: "To Bells", written: false, instruments: ["glockenspiel", "chimes"] });
    if (kind === "text") Object.assign(d, { detail: "a word beside the staff", text: "dampen" });
    doubts.push(d);
  }
  doubts.push({ kind: "missing-bars", detail: "the page may hold bars the reading lacks", page: 2, part: null, measure: null, number: null, suggestions: [], resolved: "" });
  const result = new FormData();
  result.append("musicxml", new Blob([musicxml], { type: "application/xml" }), "score.musicxml");
  result.append("doubts", new Blob([JSON.stringify({ doubts, measures: bars, pages: [{ page: 1, first_measure: 0, parts: 1, readings: 1, measures: bars }] })], { type: "application/json" }), "d.json");
  result.append("second", new Blob([musicxml.replaceAll("<display-step>F</display-step>", "<display-step>E</display-step>")], { type: "application/xml" }), "second.musicxml");
  result.append("provenance", new Blob(['{"engines": "made up for a walk"}'], { type: "application/json" }), "p.json");
  const posted = await fetch(`${base}/api/worker/jobs/${job}/result`, { method: "POST", headers: worker, body: result });
  if (!posted.ok) throw new Error(`the made-up reading: ${posted.status} ${await posted.text()}`);
  console.log(`piece ${piece} (${bars} bars, ${doubts.length} doubts)`);
}

// In the page from its start: the long tasks and long frames, by their time on performance.now()'s clock.
const watch = () => {
  window.__long = []; window.__loaf = [];
  try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__long.push([e.startTime, e.duration]); }).observe({ type: "longtask", buffered: true }); } catch { /* none */ }
  try {
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) window.__loaf.push([e.startTime, e.duration, e.blockingDuration,
        (e.scripts ?? []).map((s) => [Math.round(s.duration), s.invokerType, s.invoker, (s.sourceFunctionName || ""), (s.sourceURL || "").split("/").pop() + ":" + s.sourceCharPosition, Math.round(s.forcedStyleAndLayoutDuration)])]);
    }).observe({ type: "long-animation-frame", buffered: true });
  } catch { /* none */ }
};

const TURNS = [2150, 4530, 6050, 7560];
const shownSelector = ".piece .spot.seen .paper canvas, .piece .spot.seen .page:not([data-drawn='0'])";
const browser = await chromium.launch({ channel: "msedge", headless: true });
const all = [];
for (let round = 0; round < rounds; round++) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true });
  await context.addInitScript(([t, kv]) => {
    localStorage.setItem("sheeets.token", t);
    if (kv) localStorage.setItem(kv.slice(0, kv.indexOf("=")), kv.slice(kv.indexOf("=") + 1));
  }, [token, storage]);
  await context.addInitScript(watch);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("page error:", e.message));
  const cdp = await context.newCDPSession(page);
  // Kept on the device: opened once and turned through, as the owner's piece had been.
  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.waitForSelector(shownSelector, { timeout: 60000 });
  for (const key of [...Array(10).fill("ArrowRight"), ...Array(10).fill("ArrowLeft")]) { await page.keyboard.press(key); await page.waitForTimeout(700); }
  await page.waitForTimeout(2000);
  // The app started again, on the library, then the piece.
  await page.goto(`${base}/#/library`);
  await page.reload();
  await page.waitForTimeout(2500);
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
  await page.waitForTimeout(500);
  // Opened, then turned by real key presses: they queue behind whatever the page is doing, as a pedal's do.
  await page.evaluate((piece) => {
    const white = () => [...document.querySelectorAll(".piece .spot.seen")].filter((s) =>
      s.querySelector(".paper.waiting") || s.querySelector(".page[data-drawn='0']") ||
      (!s.querySelector(".page") && !s.querySelector("img, canvas, svg"))).length;
    window.__frames = []; window.__on = true; window.__keys = [];
    const loop = () => { if (!window.__on) return; window.__frames.push([performance.now(), white()]); requestAnimationFrame(loop); };
    // Each press: when it happened, when its handler ran, and when the next frame began after it.
    addEventListener("keydown", (e) => {
      const rec = [e.key, e.timeStamp, performance.now(), 0];
      window.__keys.push(rec);
      requestAnimationFrame(() => { rec[3] = performance.now(); });
    }, true);
    window.__t0 = performance.now();
    performance.mark("T open");
    location.hash = `#/piece/${piece}/play`;
    requestAnimationFrame(loop);
  }, piece);
  const began = Date.now();
  for (const at of TURNS) {
    const wait = began + at - Date.now();
    if (wait > 0) await page.waitForTimeout(wait);
    await page.keyboard.press("ArrowRight");
  }
  await page.waitForTimeout(1600);
  // Into Check by its key (Alt+3), timed from the press to the frame its page shows.
  await page.keyboard.press("Alt+3");
  const got = await page.evaluate(async () => {
    const checkShown = () => !!document.querySelector(".piece[data-piece-mode='check'] [data-check]:not(.resting)")
      && !!document.querySelector(".piece[data-piece-mode='check'] .spot.seen .page:not([data-drawn='0'])");
    const pressed = window.__keys.at(-1)?.[1] ?? performance.now();
    let check = -1;
    for (let k = 0; k < 400 && check < 0; k++) { if (checkShown()) check = performance.now() - pressed; else await new Promise((r) => requestAnimationFrame(r)); }
    await new Promise((r) => setTimeout(r, 500));
    window.__on = false;
    const t0 = window.__t0, rel = (t) => Math.round(t - t0);
    const turns = window.__keys.filter((k) => k[0] === "ArrowRight");
    return {
      presses: turns.map((k) => rel(k[1])),
      // press to its handler (time stuck behind other work), and press to the next frame
      waits: turns.map((k) => [Math.round(k[2] - k[1]), Math.round(k[3] - k[1])]),
      check: Math.round(check),
      frames: window.__frames.map(([t, w]) => [rel(t), w]),
      long: window.__long.map(([s, d]) => [rel(s), Math.round(d)]),
      loaf: window.__loaf.map(([s, d, b, sc]) => [rel(s), Math.round(d), Math.round(b), sc]),
      // the app's own marks and measures ("picture made", "page laid out in parts", ...)
      marks: performance.getEntries().filter((e) => (e.entryType === "measure" || e.entryType === "mark") && e.startTime >= t0 - 50)
        .map((e) => [rel(e.startTime), Math.round(e.duration), e.name, e.detail ?? null]),
    };
  });
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
  // Per turn: frames drawn in the 1.5 s after it, frames with white in sight, the longest gap between frames.
  const turns = got.presses.map((p, k) => {
    const inside = got.frames.filter(([t]) => t >= p && t < p + 1500);
    let gap = 0; for (let j = 1; j < inside.length; j++) gap = Math.max(gap, inside[j][0] - inside[j - 1][0]);
    const whites = inside.filter(([, w]) => w);
    return { at: p, handler: got.waits[k][0], frame: got.waits[k][1], frames: inside.length, white: whites.length,
      whiteMs: whites.length ? whites.at(-1)[0] - p : 0, gap: Math.round(gap) };
  });
  const long6 = got.long.filter(([s]) => s >= 0 && s <= 6000);
  const r = { round, check: got.check, turns, long: long6, over50: long6.filter(([, d]) => d > 50).length, longest: Math.max(0, ...long6.map(([, d]) => d)),
    sum: long6.reduce((a, [, d]) => a + d, 0) };
  all.push(r);
  console.log(`round ${round}: into Check ${r.check} ms; long tasks in 6 s: ${long6.length} (${r.over50} over 50 ms, longest ${r.longest}, total ${r.sum})`);
  console.log(`  tasks: ${long6.map(([s, d]) => `${s}+${d}`).join(" ")}`);
  for (const t of turns) console.log(`  turn at ${t.at}: handled ${t.handler} ms after the press, next frame ${t.frame}; ${t.frames} frames in 1.5 s, white in ${t.white} (${t.whiteMs} ms), longest gap ${t.gap} ms`);
  writeFileSync(`${out}/${label}-round${round}.json`, JSON.stringify({ ...got, summary: r }, null, 1));
  await context.close();
}
await browser.close();
const med = (xs) => { const s = [...xs].filter((x) => !Number.isNaN(x)).sort((a, b) => a - b); return s.length ? s[Math.floor(s.length / 2)] : NaN; };
console.log(`\n${label}, medians over ${rounds} rounds at x${cpu}:`);
console.log(`  into Check ${med(all.map((r) => r.check))} ms; long tasks over 50 ms in 6 s ${med(all.map((r) => r.over50))}, longest ${med(all.map((r) => r.longest))}, total ${med(all.map((r) => r.sum))}`);
for (let k = 0; k < TURNS.length; k++) {
  const of = (f) => med(all.map((r) => (r.turns[k] ? f(r.turns[k]) : NaN)));
  console.log(`  turn ${k + 1}: press to handler ${of((t) => t.handler)} ms, to frame ${of((t) => t.frame)}; frames in 1.5 s ${of((t) => t.frames)}, white ${of((t) => t.whiteMs)} ms, longest gap ${of((t) => t.gap)} ms`);
}
