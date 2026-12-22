#!/usr/bin/env node
// Is what a press shows from copies laid ready as the finger lands what the page then holds?  The library's rows (sorted,
// unfolded, folded; `lib/sheet.ts`) and Edit's lines of music (`Page.lay`), by touch in Edge: every element of the copy is
// looked for in the page drawn under it, by place, size and colour.  Says "0 missing" where they are the same.
//   node app/tools/laid-check.mjs <base> <token-file> <piece id> [ms the finger is down=300]
// Localhost only: it edits the piece (and undoes it).  "not laid": the press went the ordinary way.
import { readFileSync } from "node:fs";
import { chromium } from "playwright-core";
const [base, tokenFile, piece, hold = "300"] = process.argv.slice(2);
if (!/^https?:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(base ?? "")) throw new Error("a local server only");
const token = readFileSync(tokenFile, "utf8").trim(), browser = await chromium.launch({ channel: "msedge" });
let wrong = 0;
const say = (what, laid, missing) => { if (missing?.length) wrong += 1; console.log(what.padEnd(28), laid ? `${laid} laid, ${missing.length} missing` : "not laid", missing?.length ? missing.slice(0, +(process.env.SAY ?? 2)) : ""); };
async function open(width, height, hash, ready) {
  const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1.5, hasTouch: true });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await context.newPage();
  page.on("pageerror", (e) => { wrong += 1; console.log("error in the page:", e.message); });
  await page.goto(`${base}/${hash}`); await page.waitForSelector(ready, { timeout: 90000 }); await page.waitForTimeout(6000);
  const cdp = await context.newCDPSession(page), touch = (type, at) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: at ? [at] : [] });
  await page.evaluate(() => { window.__seen = (roots) => {
    const out = [];
    for (const root of roots) for (const e of root.querySelectorAll("*")) {
      const r = e.getBoundingClientRect(); if ((!r.width && !r.height) || r.bottom < 0 || r.top > innerHeight || e.matches(".sheet, svg.strip, .ahead > :last-child")) continue;   // (what only holds the rest; the last row has no line under it, off the screen)
      const s = getComputedStyle(e); if (s.visibility === "hidden") continue;
      out.push([e.localName, [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.data.trim()).join(""), ...[r.x, r.y, r.width, r.height].map((n) => n.toFixed(1)), s.color, s.backgroundColor, s.fill, s.stroke, s.fillOpacity].join("|"));
    }
    return out; }; });
  return { context, page, touch };
}
const missing = (laid, now) => { const left = new Map(); for (const x of now) left.set(x, (left.get(x) ?? 0) + 1); return laid.filter((x) => { const n = left.get(x) ?? 0; left.set(x, n - 1); return n <= 0; }); };

for (const [w, h] of process.env.EDIT ? [] : [[800, 1280], [390, 844], [1280, 800]]) {
  const { context, page, touch } = await open(w, h, "#/", "[data-piece] .fold");
  const seen = (css) => page.evaluate((css) => { const el = document.querySelector(css); return el ? window.__seen([el]) : null; }, css);
  const press = async (what, css) => {
    const at = await page.evaluate((css) => { const e = document.querySelector(css); if (!e) return null; e.scrollIntoView({ block: "nearest" }); const r = e.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }, css);
    if (!at) { console.log(what, "is not there"); return; }
    await page.waitForTimeout(400); await touch("touchStart", at); await page.waitForTimeout(+hold);
    const laid = await seen(".list.ahead"); await touch("touchEnd"); await page.waitForTimeout(900);
    say(`${w} ${what}`, laid?.length, laid ? missing(laid, await seen(".list:not(.ahead)")) : null);
  };
  for (const n of [1, 2, 3, 4, 2]) await press(`order ${n}`, `.seg button:nth-child(${n})`);
  for (const n of [2, 2, 5, 5]) await press(`row ${n}`, `.list > [data-piece]:nth-child(${n}) .fold`);
  await context.close();
}

const INK = ".spot.desk-row .ink:not(.off):not(.copy)", { page, touch } = await open(800, 1280, `#/piece/${piece}/edit`, `.spot.desk-row .ink:not(.off) g.measure`);
// (the page is read as the bar is drawn into it, right after the frame with the copy: a frame later the desk's own drawing may be there)
await page.evaluate((INK) => {
  const measure = performance.measure.bind(performance); let laid = null;
  addEventListener("pointerup", () => { const copy = [...document.querySelectorAll(".spot.desk-row .ink.copy")].at(-1); laid = copy ? window.__seen([copy]) : []; window.__laid = null; }, true);
  performance.measure = (name, ...rest) => {
    if (name === "press shown as laid") window.__laid = { laid, now: [] };
    if (name === "bar drawn ahead" && window.__laid && !window.__laid.now.length) queueMicrotask(() => { window.__laid.now = window.__seen(document.querySelectorAll(`${INK}:not(.kept) svg.strip`)); });
    return measure(name, ...rest);
  };
}, INK);
const idle = async () => { await page.waitForSelector('.editor[data-busy="false"]', { timeout: 60000 }); await page.waitForTimeout(800); };
const tap = async (what, at) => {
  await idle(); await touch("touchStart", at); await page.waitForTimeout(+hold); await touch("touchEnd"); await page.waitForTimeout(1500);
  const got = await page.evaluate(() => window.__laid);
  if (what) say(what, got?.laid?.length, got?.laid ? missing(got.laid, got.now) : null);
};
const middle = (css, k = 0) => page.evaluate(([css, k]) => { const e = document.querySelectorAll(css)[k]; if (!e || e.disabled) return null; e.scrollIntoView({ block: "nearest", inline: "nearest" }); const r = e.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; }, [css, k]);
await tap("", await middle(`${INK} g.note .notehead`, 14));
for (const t of ["eighth", "tie", "up", "down", "head-x", "rest", "quarter", "dot"]) { const at = await middle(`[data-tool="${t}"]`); if (at) await tap(`tool ${t}`, at); else console.log("tool", t, "cannot be pressed"); }
await page.click('[data-mode="write"]'); await idle();
for (let k = 0; k < 6; k++) await tap(`write in bar ${k + 4}`, await page.evaluate(([INK, k]) => {
  const bars = [...document.querySelectorAll(`${INK} g.measure`)].filter((m) => { const r = m.getBoundingClientRect(); return r.top > 200 && r.bottom < 900; }), r = bars[(3 + k) % bars.length].querySelector("g.staff").getBoundingClientRect();
  return { x: r.left + r.width * (.4 + .07 * k), y: r.top + r.height * .3 };
}, [INK, k]));
for (let k = 0; k < 60; k++) { if (await page.evaluate(() => { const b = document.querySelector('.editor button[aria-label="Undo"]'); if (!b || b.disabled) return true; b.click(); return false; })) break; await idle(); }
await browser.close();
console.log(wrong ? `${wrong} not as the page` : "all that was laid is what the page holds");
process.exit(wrong ? 1 : 0);
