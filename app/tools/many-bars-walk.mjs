#!/usr/bin/env node
// Check with a doubt that is about many bars (`seed_many_bars.py`): each of its bars gone to, pictures at four sizes in both themes, the printed notehead
// written in all of them by one press and taken back, and a Dal Segno written at its bar.
//   node tools/many-bars-walk.mjs <local base> <token-file> <web dir of the app> <out dir> <piece>
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
const [base, tokenFile, web, out, piece] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim();
if (!/^http:\/\/(localhost|127\.0\.0\.1)/.test(base) || !piece) throw new Error("only against a local server, with a piece");
mkdirSync(out, { recursive: true });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".wasm": "application/wasm", ".zip": "application/zip" };
const api = async (path) => (await fetch(base + path, { headers: { Authorization: `Bearer ${token}` } })).json();
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
const say = (ok, what, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${what}${more ? ` (${more})` : ""}`); };
async function open(size, theme) {
  const context = await browser.newContext({ viewport: size, serviceWorkers: "block", colorScheme: theme });
  await context.addInitScript(([t, b, th]) => { window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); localStorage.setItem("sheeets.theme", th); }, [token, base, theme]);
  await context.route((u) => u.href.startsWith(base), (route) => {
    const path = new URL(route.request().url()).pathname; if (path.startsWith("/api/")) return route.continue();
    const at = join(web, path), file = existsSync(at) && extname(at) ? at : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  const p = await context.newPage(); p.setDefaultTimeout(12000); p.on("pageerror", (e) => say(false, "page error", e.message.slice(0, 200)));
  await p.goto(`${base}/#/piece/${piece}/check`); await p.waitForSelector("[data-doubt]", { timeout: 30000 }); await p.waitForTimeout(2500);
  return p;
}
const now = async () => { const v = (await api(`/api/pieces/${piece}`)).current_version_id; return { v, doubts: (await api(`/api/versions/${v}`)).doubts }; };
const first = await now(), many = first.doubts.find((d) => d.kind === "notehead-differs"), sign = first.doubts.find((d) => d.kind === "playing-order");
const heads = async (v) => ((await (await fetch(`${base}/api/versions/${v}/files/score.musicxml`, { headers: { Authorization: `Bearer ${token}` } })).text()).match(/<notehead>x<\/notehead>/g) ?? []).length;
const sizes = [["tablet", { width: 800, height: 1280 }], ["wide", { width: 1440, height: 900 }], ["low", { width: 1280, height: 800 }], ["phone", { width: 390, height: 844 }]];
await Promise.all(sizes.flatMap(([name, size]) => ["dark", "light"].map(async (theme) => {
  const p = await open(size, theme);
  for (const d of [many, sign]) {
    await p.locator(`[data-doubt="${d.index}"]`).click(); await p.waitForTimeout(2200);
    if (d === many) { await p.locator('[data-steps] [aria-label="The next bar"]').click(); await p.waitForTimeout(1200); }
    await p.screenshot({ path: `${out}/${name}-${theme}-${d.kind}.png` });
    const wide = await p.evaluate(() => document.documentElement.scrollWidth > innerWidth); if (wide) say(false, `${name} ${theme}: scrolls sideways`);
  }
  await p.context().close();
})));
const p = await open(sizes[0][1], "dark"), steps = () => p.locator("[data-steps] .step-said").innerText();
await p.locator(`[data-doubt="${many.index}"]`).click(); await p.waitForTimeout(1500);
const toned = await p.evaluate(() => [...document.querySelectorAll(".spot.seen rect.bar[data-tone=doubt]")].map((e) => +e.dataset.bar));
say(many.bars.every((b) => toned.includes(b)), `${many.bars.length} bars are marked on the reading`, toned.join(" "));
const seen = [];
for (let k = 0; k < many.bars.length; k++) { await p.waitForTimeout(350); seen.push([await steps(), await p.evaluate(() => +(document.querySelector(".spot.seen rect.bar.on")?.dataset.bar ?? -1))]); await p.locator('[data-steps] [aria-label="The next bar"]').click(); }
say(JSON.stringify(seen.map(([, b]) => b)) === JSON.stringify(many.bars), "each of them gone to in turn, the doubt staying", seen.map(([t]) => t.replace(/\s+/g, " ")).join("; "));
await p.waitForTimeout(600); await p.getByText("With the printed notehead").first().click(); for (let k = 0; k < 30 && (await now()).v === first.v; k++) await p.waitForTimeout(300);
const then = await now(); say(await heads(then.v) === many.heads.length && then.doubts[many.index].state === "taken", "one press writes the head in all of them", `${await heads(then.v)} crosses`);
await p.waitForTimeout(2500); await p.screenshot({ path: `${out}/written.png` }); await p.locator(".undo").click(); await p.waitForTimeout(3500);
const back = await now(); say(await heads(back.v) === 0 && back.doubts[many.index].state === "open", "and Undo takes them back", `${await heads(back.v)} crosses, ${back.doubts[many.index].state}`);
await p.locator(`[data-doubt="${sign.index}"]`).click(); await p.waitForTimeout(1500); await p.locator("[data-write-here]").click(); for (let k = 0; k < 30 && (await now()).v === back.v; k++) await p.waitForTimeout(300);
const last = await now(), played = (await api(`/api/versions/${last.v}/sound`)).bars.map((b) => b[0]), at = played.findIndex((b, k) => k && b < played[k - 1]);
say(last.doubts[sign.index].state === "taken" && played[at] === 4 && played[at - 1] === sign.measure, "the Dal Segno is written at its bar and played", `after bar ${played[at - 1]} comes ${played[at]}`);
await browser.close(); process.exit(bad ? 1 : 0);
