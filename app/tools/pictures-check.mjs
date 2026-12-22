#!/usr/bin/env node
// The library's rows and the pictures under them (`src/lib/rowpics.ts`), on a list of invented pieces of every kind (no
// byline, long texts, a title the original prints otherwise, being read, never read, not sent): every row as tall as any
// other at each width, made or not, nothing in it cut off or over its edge, and each row's picture held against the row
// itself: how much ink of the one has none of the other within 3 px.  Then the same after a rename, the other theme,
// another order and a search.
//   node app/tools/pictures-check.mjs <base url> <token file> <out dir>       (any local server: its own list is not asked for)
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";
const [base, tokenFile, out] = process.argv.slice(2);
if (!out) throw new Error("node app/tools/pictures-check.mjs <base url> <token file> <out dir>");
mkdirSync(out, { recursive: true });
const LONG = "A very long name that goes on and on past any room there is for it on a row, and further still";
const job = (state, more = {}) => ({ id: "j", state, stage: "Reading the pages", done: 3, total: 12, error: "", mode: "read", ...more });
const kinds = [
  { composer: "A. Writer", instrument: "Snare Drum" }, {}, { composer: "B. Writer", arranger: "C. Other", part: "Percussion 2", instrument: "Glockenspiel, Xylophone, Triangle, Suspended Cymbal and Tam-tam" },
  { title: LONG, subtitle: LONG, composer: LONG }, { read: { title: "What Its First Page Prints" } }, { read: { title: LONG }, composer: "D. Writer" }, { subtitle: "Second movement" },
  { current_version_id: null, versions: [] }, { current_version_id: null, versions: [], job: job("running") }, { current_version_id: null, versions: [], job: job("failed") },
  { job: job("running"), read: { title: "Another One" } }, { unsent: true, current_version_id: null, versions: [] }, { uploads: [], origin: "written" }, { current_version_id: null, versions: [], job: job("done", { mode: "front" }) },
];
const invented = Array.from({ length: 160 }, (_, k) => ({ id: `p${k}`, title: `Invented Fanfare no. ${k}`, created: 1.76e9 - k * 86400, current_version_id: `v${k}`, uploads: [{ position: 0, filename: "a.pdf", media_type: "application/pdf" }],
  versions: [{ id: `v${k}`, created: 1.76e9, parent_id: null }], job: null, ...kinds[k % kinds.length] }));

const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
const tell = (fine, what) => { if (!fine) bad++; console.log(`${fine ? "ok " : "BAD"} ${what}`); };
async function open(theme, width, touch) {
  const context = await browser.newContext({ viewport: { width, height: width < 700 ? 844 : 1280 }, deviceScaleFactor: 1.5, hasTouch: touch, isMobile: touch, serviceWorkers: "block" });
  await context.addInitScript(([t, th]) => { localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.theme", th); localStorage.getItem("sheeets.library.order") ?? localStorage.setItem("sheeets.library.order", "recent"); }, [readFileSync(tokenFile, "utf8").trim(), theme]);
  const page = await context.newPage(), all = structuredClone(invented);
  await page.route((u) => /^\/api\/pieces(\/p\d+)?$/.test(u.pathname), (route) => {
    const id = new URL(route.request().url()).pathname.split("/")[3];
    if (!id) return route.fulfill({ json: all });
    const one = all.find((p) => p.id === id);
    if (route.request().method() === "PUT") Object.assign(one, route.request().postDataJSON(), { edited: ["title"] });
    return route.fulfill({ json: one });
  });
  await page.goto(base + "/#/", { waitUntil: "commit" });
  await page.waitForSelector("[data-piece] .row", { timeout: 60000 });
  return { page, context };
}

for (const theme of ["dark", "light"]) for (const [width, touch] of [[390, true], [540, true], [600, true], [800, true], [1000, true], [1440, false]]) {
  const { page, context } = await open(theme, width, touch);
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${out}/${theme}-${width}.png` });
  const said = await page.evaluate(async () => {
    const all = [...document.querySelectorAll("[data-piece]")], box = all[0].closest("main"), before = new Set(all.map((e) => e.getBoundingClientRect().height)), unmade = all.filter((e) => !e.querySelector(".row")).length;
    // (where a title stands before its row is made, and after: in its row's own place)
    const spot = (e) => { const r = document.createRange(); r.selectNodeContents(e.querySelector(".title").firstChild); const t = r.getBoundingClientRect(), b = e.getBoundingClientRect(); return [t.left - b.left, t.top - b.top]; }, bare = new Map(all.filter((e) => !e.querySelector(".row")).slice(0, 30).map((e) => [e, spot(e)]));
    for (let y = 0; y < box.scrollHeight; y += 500) { box.scrollTop = y; await new Promise((r) => setTimeout(r, 160)); }
    const over = [];
    for (const e of all) {
      const row = e.querySelector(".row"); if (!row) { over.push("not made"); continue; }
      const r = row.getBoundingClientRect();
      for (const c of row.querySelectorAll(".btn, .title, .who, .meta, .badge")) { const b = c.getBoundingClientRect(); if (b.width && (b.top < r.top - .6 || b.bottom > r.bottom + .6 || (!c.matches(".badge") && b.right > r.right + .6) || b.left < r.left - .6)) over.push(`${c.className.replace(/svelte-\w+/, "")} ${c.textContent.slice(0, 14)} ${[r.top - b.top, b.bottom - r.bottom, b.right - r.right].map((n) => n.toFixed(1))}`); }
      const text = row.querySelector(".grow").getBoundingClientRect(); for (const c of row.querySelectorAll(".acts > *")) { const b = c.getBoundingClientRect(); if (b.left < text.right - .6 && b.right > text.left && b.top < text.bottom - .6) over.push(`${c.dataset.act} over the text`); }
    }
    const moved = Math.max(0, ...[...bare].map(([e, was]) => { const now = spot(e); return Math.max(Math.abs(now[0] - was[0]), Math.abs(now[1] - was[1])); }));
    return { moved, heights: [...new Set([...before, ...all.map((e) => e.getBoundingClientRect().height)])], unmade, over: [...new Set(over)].slice(0, 6), wide: document.documentElement.scrollWidth - innerWidth };
  });
  tell(said.heights.length === 1 && said.moved < .75 && !said.over.length && said.wide <= 0, `${theme} ${width}: rows ${said.heights.map((h) => +h.toFixed(2))} px tall (${said.unmade} of them before they were made, their titles ${said.moved.toFixed(1)} px from where they are then)${said.over.length ? `, not as it should be: ${said.over.join("; ")}` : ""}${said.wide > 0 ? `, ${said.wide} px too wide` : ""}`);
  await context.close();
}

for (const [theme, width] of [["dark", 800], ["light", 800], ["dark", 1280]]) {
  const { page, context } = await open(theme, width, true);
  await page.waitForSelector(".pictures[data-whole]", { state: "attached", timeout: 60000 });
  const shot = async (css, name) => { const s = await page.addStyleTag({ content: css }); await page.waitForTimeout(200); const b = await page.screenshot({ path: `${out}/${theme}-${width}-${name}.png` }); await s.evaluate((n) => n.remove()); return b.toString("base64"); };
  const compare = async (when) => {
    await page.evaluate(async () => { const box = document.querySelector("[data-piece]").closest("main"); box.scrollTop = 0; await new Promise((r) => setTimeout(r, 200)); box.scrollTop = Math.min(1500, box.scrollHeight / 3); await new Promise((r) => setTimeout(r, 1500)); });
    const rows = await shot(".pictures canvas{visibility:hidden}", "rows"), pictures = await shot(".room .list{visibility:hidden}.room .list *{visibility:hidden!important}", "pictures");
    const said = await page.evaluate(async ([a, b]) => {
      const list = document.querySelector(".list").getBoundingClientRect(), ink = async (src) => {
        const i = new Image(); i.src = "data:image/png;base64," + src; await i.decode();
        const w = Math.floor(list.width * 1.5) - 12, h = i.height - 300, c = new OffscreenCanvas(w, h), g = c.getContext("2d"); g.drawImage(i, -Math.round(list.left * 1.5) - 6, -200);
        const d = g.getImageData(0, 0, w, h).data, seen = new Map(); for (let k = 0; k < d.length; k += 28) seen.set(d[k + 1], (seen.get(d[k + 1]) ?? 0) + 1);
        const ground = [...seen].sort((x, y) => y[1] - x[1])[0][0], m = new Uint8Array(w * h); for (let k = 0; k < m.length; k++) m[k] = Math.abs(d[k * 4 + 1] - ground) > 70 ? 1 : 0; return { m, w, h };
      };
      const A = await ink(a), B = await ink(b), lone = (p, q, far = 3) => { let all = 0, alone = 0; for (let y = far; y < p.h - far; y += 1) for (let x = far; x < p.w - far; x++) if (p.m[y * p.w + x]) { all++; let near = false; for (let yy = -far; yy <= far && !near; yy++) for (let xx = -far; xx <= far; xx++) if (q.m[(y + yy) * p.w + x + xx]) { near = true; break; } if (!near) alone++; } return all ? alone / all : 1; };
      return { rowOnly: lone(A, B), pictureOnly: lone(B, A) };
    }, [rows, pictures]);
    tell(said.rowOnly < .06 && said.pictureOnly < .06, `${theme} ${width}${when}: ink of the rows with none in the pictures ${(100 * said.rowOnly).toFixed(1)} %, the other way ${(100 * said.pictureOnly).toFixed(1)} %`);
  };
  await compare("");
  // The next start has them from the device: none of their text is written again.
  await page.waitForTimeout(8000);
  await context.addInitScript(() => { window.__written = 0; const was = CanvasRenderingContext2D.prototype.fillText; CanvasRenderingContext2D.prototype.fillText = function (...a) { window.__written++; return was.apply(this, a); }; });
  await page.reload({ waitUntil: "commit" });
  await page.waitForSelector("[data-piece] .row", { timeout: 60000 });
  const after = Date.now();
  await page.waitForSelector(".pictures[data-whole]", { state: "attached", timeout: 60000 });
  const took = Date.now() - after, written = await page.evaluate(() => window.__written);
  tell(written === 0, `${theme} ${width}: after a start all pictures were there ${took} ms after the rows, ${written} texts written`);
  await compare(", after a start");
  const id = await page.evaluate(() => [...document.querySelectorAll("[data-piece] > .row")].find((e) => e.getBoundingClientRect().top > 400).parentElement.dataset.piece);
  await page.locator(`[data-piece="${id}"] [data-act="rename"]`).click();
  await page.locator(`[data-piece="${id}"] input`).fill("Quite Another Name For This One WWWW");
  await page.keyboard.press("Enter");
  await page.waitForTimeout(1500);
  await compare(", renamed");
  await page.evaluate((to) => document.documentElement.setAttribute("data-theme", to), theme === "dark" ? "light" : "dark");
  await page.waitForTimeout(1500);
  await compare(", the other theme");
  await page.getByRole("button", { name: "By title" }).or(page.getByText("By title", { exact: true })).first().click();
  await page.waitForTimeout(700);
  await compare(", by title");
  await page.locator(".search input").fill("Fanfare no. 1");
  await page.waitForTimeout(700);
  await compare(", a search");
  await context.close();
}
await browser.close();
console.log(bad ? `${bad} bad` : "all as it should be");
process.exit(bad ? 1 : 0);
