#!/usr/bin/env node
// The library's row pictures (`src/lib/rowpics.ts`) held against the rows they stand for: every row made, its picture and
// itself photographed, and how much ink of the one has none of the other within 3 px.  Also how long they took.
//   node app/tools/pictures-check.mjs <base url> <token file> <out dir>       (a local server with pieces that are nobody's: one is renamed, and back)
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
const [base, tokenFile, out] = process.argv.slice(2);
if (!out) throw new Error("node app/tools/pictures-check.mjs <base url> <token file> <out dir>");
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
for (const [theme, width] of [["dark", 800], ["light", 800], ["dark", 1280]]) {
  const context = await browser.newContext({ viewport: { width, height: 1280 }, deviceScaleFactor: 1.5, hasTouch: true, isMobile: true });
  await context.addInitScript(([t, th]) => { localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.theme", th); }, [readFileSync(tokenFile, "utf8").trim(), theme]);
  const page = await context.newPage();
  await page.goto(base + "/#/", { waitUntil: "commit" });
  await page.waitForSelector("[data-piece] .row", { timeout: 60000 });
  await page.waitForSelector(".pictures[data-whole]", { state: "attached", timeout: 60000 });
  // How tall rows not made yet are thought to be, beside how tall they are.
  const heights = await page.evaluate(async () => {
    const all = [...document.querySelectorAll("[data-piece]")], was = new Map(all.map((e) => [e, e.classList.contains("unmade") ? e.getBoundingClientRect().height : null])), box = all[0].closest("main"), off = {};
    for (let y = 0; y < box.scrollHeight; y += 700) { box.scrollTop = y; await new Promise((r) => setTimeout(r, 90)); }
    for (const [e, h] of was) if (h !== null) { const k = `${e.className.replace(/piece|svelte-\w+|unmade/g, "").trim() || "plain"}: thought ${h.toFixed(1)}, is ${e.getBoundingClientRect().height.toFixed(1)}`; off[k] = (off[k] ?? 0) + 1; }
    box.scrollTop = 1500; await new Promise((r) => setTimeout(r, 1500));
    return off;
  });
  const shot = async (css, name) => { const s = await page.addStyleTag({ content: css }); await page.waitForTimeout(200); const b = await page.screenshot({ path: `${out}/${theme}-${width}-${name}.png` }); await s.evaluate((n) => n.remove()); return b.toString("base64"); };
  const compare = async (when) => {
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
  const fine = said.rowOnly < .06 && said.pictureOnly < .06;
  if (!fine) bad++;
  console.log(`${fine ? "ok " : "BAD"} ${theme} ${width}${when}: ink of the rows with none in the pictures ${(100 * said.rowOnly).toFixed(1)} %, the other way ${(100 * said.pictureOnly).toFixed(1)} %`);
  };
  await compare("");
  console.log("   ", heights);
  // A piece called something else, the theme changed: its picture follows (and the name is put back).
  const name = async (to) => {
    const id = await page.evaluate(() => [...document.querySelectorAll("[data-piece] > .row")].find((e) => e.getBoundingClientRect().top > 400).parentElement.dataset.piece);
    const was = await page.locator(`[data-piece="${id}"] .title`).evaluate((e) => e.firstChild.data);
    await page.locator(`[data-piece="${id}"] [data-act="rename"]`).click();
    await page.locator(`[data-piece="${id}"] input`).fill(to);
    await page.keyboard.press("Enter");
    await page.waitForTimeout(2500);
    return { id, was };
  };
  const { id, was } = await name("Quite Another Name For This One WWWW");
  await compare(", renamed");
  await page.evaluate((to) => document.documentElement.setAttribute("data-theme", to), theme === "dark" ? "light" : "dark");
  await page.waitForTimeout(2500);
  await compare(", the other theme");
  await page.locator(`[data-piece="${id}"] [data-act="rename"]`).click();
  await page.locator(`[data-piece="${id}"] input`).fill(was);
  await page.keyboard.press("Enter");
  await page.waitForTimeout(1000);
  await context.close();
}
await browser.close();
process.exit(bad ? 1 : 0);
