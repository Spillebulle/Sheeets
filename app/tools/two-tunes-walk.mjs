#!/usr/bin/env node
// Two pieces of the same invented music, one numbered through and one from 1 again at its second tune, opened and used the same way by one app build:
// markings in Play, a bar put in before the new beginning, another behind it with no network, connected again. A marking on another bar is BAD.
//   node tools/two-tunes-walk.mjs <local base> <token-file> <web dir of the app> <desk zip it holds> <out dir> <name> <piece numbered through> <piece numbered again>
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
const [base, tokenFile, web, zip, out, name, ...pieces] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim();
if (!/^http:\/\/(localhost|127\.0\.0\.1)/.test(base) || pieces.length !== 2) throw new Error("only against a local server, with two pieces");
mkdirSync(out, { recursive: true });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".wasm": "application/wasm", ".zip": "application/zip" };
const api = async (path) => (await fetch(base + path, { headers: { Authorization: `Bearer ${token}` } })).json();
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
const say = (ok, what, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${name}: ${what}${more ? ` (${more})` : ""}`); };

async function walk(piece, which) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, serviceWorkers: "block" });
  await context.addInitScript(([t, b]) => { window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); }, [token, base]);
  let cut = false; const seen = {}, bars = [];
  await context.route((u) => u.href.startsWith(base), (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith("/api/")) return cut ? route.abort("internetdisconnected") : route.continue();
    if (path === "/desk/sheeets.zip") return cut ? route.abort("internetdisconnected") : route.fulfill({ body: readFileSync(zip), contentType: TYPES[".zip"] });
    const at = join(web, path), file = existsSync(at) && extname(at) ? at : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  const p = await context.newPage(); p.setDefaultTimeout(12000);
  p.on("pageerror", (e) => { bad++; console.log("BAD page error", e.message.slice(0, 200)); });
  const shot = (what) => p.screenshot({ path: `${out}/${name}-${which}-${what}.png` });
  // the bar each marking lies in on the app's own pages: zoomed in, Play has the notation and the markings in the document
  const inPlay = async () => {
    await p.evaluate(() => document.activeElement?.blur()); await p.keyboard.press("Home"); await p.waitForTimeout(900);
    const all = []; let last = "", top = -1;
    for (let k = 1; k < 9; k++) {
      const where = await p.evaluate(() => document.querySelector(".piece")?.dataset.shownPage ?? document.querySelector(".viewer")?.dataset.where); if (where === last) break; last = where;
      await p.keyboard.press("Control+Equal"); await p.waitForFunction(() => document.querySelector(".spot.seen .page g.measure"), null, { timeout: 6000 }); await p.waitForTimeout(500);
      top = Math.max(top, await p.evaluate(() => Math.max(-1, ...[...document.querySelectorAll(".spot.seen .page g.measure")].map((g) => +g.id.split("-")[2]))));
      all.push(...await p.evaluate(() => { const at = (e) => e.getBoundingClientRect(), page = [...document.querySelectorAll(".spot.seen .page")].filter((e) => e.querySelector("g.measure"));
        return page.flatMap((one) => { const bars = [...one.querySelectorAll("g.measure")].filter((g) => at(g).width).map((g) => [+g.id.split("-")[2], at(g), at(g.querySelector(":scope > g.staff"))]);
          return [...one.querySelectorAll("svg.marks path")].filter((m) => at(m).width).map((m) => { const r = at(m), x = r.x + r.width / 2, y = r.y + r.height / 2;
            return bars.filter(([, b]) => b.x <= x && x <= b.right).sort((a, b) => Math.abs(a[2].y + a[2].height / 2 - y) - Math.abs(b[2].y + b[2].height / 2 - y))[0]?.[0] ?? null; }); }); }));
      await p.keyboard.press("Control+0"); await p.waitForTimeout(400); await p.keyboard.press("PageDown"); await p.waitForTimeout(900);
    }
    bars.push(top + 1); return all.sort((a, b) => a - b);
  };
  const numbersNow = async () => (await api(`/api/versions/${(await api(`/api/pieces/${piece}`)).current_version_id}/view/page`)).numbers;
  const putIn = async (bar) => {
    for (let k = 0; k < 6; k++) { await p.keyboard.press("PageUp"); await p.waitForTimeout(250); } await p.waitForTimeout(700);
    for (let k = 0; k < 8; k++) { if (await p.evaluate((b) => [...document.querySelectorAll(`.desk-row.seen g#m-0-${b}`)].some((g) => { const r = g.getBoundingClientRect(); return r.width && r.x >= 0 && r.right <= innerWidth && r.y > 0; }), bar)) break; await p.keyboard.press("PageDown"); await p.waitForTimeout(900); }
    const at = await p.evaluate((b) => { const g = [...document.querySelectorAll(`.desk-row.seen g#m-0-${b}`)].at(-1); g.scrollIntoView({ block: "center" }); const r = g.querySelector(":scope > g.staff").getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height - 2]; }, bar);
    await p.mouse.click(...at); await p.waitForTimeout(700);
    if (!(await p.locator('[data-tool="bars"]').isVisible())) { await p.click('[data-tab="bars"]'); await p.waitForTimeout(400); }
    await p.click('[data-tool="bars"]'); await p.waitForTimeout(400); await p.getByRole("button", { name: "Put them in" }).click(); await p.waitForTimeout(4500);
  };
  try {
    await p.goto(`${base}/#/piece/${piece}/play`); await p.waitForSelector(".spot.seen .page", { timeout: 30000 }); await p.waitForTimeout(3000);
    seen["Play"] = await inPlay(); await shot("play");
    await p.goto(`${base}/#/piece/${piece}/edit`); await p.waitForSelector(".desk-row.seen .page svg g.measure", { timeout: 30000, state: "attached" }); await p.waitForTimeout(6000);
    await putIn(6); await shot("edit-1"); await p.waitForTimeout(2500);
    await p.goto(`${base}/#/piece/${piece}/play`); await p.waitForTimeout(3000); seen["Play, a bar put in in the first tune"] = await inPlay();
    await p.goto(`${base}/#/piece/${piece}/edit`); await p.waitForTimeout(3000); cut = true;
    await putIn(52); await shot("edit-2");
    await p.goto(`${base}/#/piece/${piece}/play`); await p.waitForTimeout(3500); const off = await inPlay(); await shot("play-off");
    cut = false; await p.reload(); await p.waitForTimeout(6000);
    for (let k = 0; k < 20 && (await numbersNow()).length !== 99; k++) await p.waitForTimeout(1000);
    seen["Play, no network, one more in the second"] = off; seen.behind = bars.at(-1) === 98;
    await p.goto(`${base}/#/piece/${piece}/play`); await p.waitForTimeout(4000); seen["Play, connected again"] = await inPlay(); for (let k = 0; k < 4 && bars.at(-1) !== 99; k++) { await p.waitForTimeout(2000); seen["Play, connected again"] = await inPlay(); } await shot("play-on");
    const v = (await api(`/api/pieces/${piece}`)).current_version_id, kept = await api(`/api/pieces/${piece}/annotations?version=${v}`);
    seen["the server's markings"] = kept.added.map((m) => (m.anchor.version === v ? m.anchor.measure : kept.maps[m.anchor.version]?.[m.anchor.measure] ?? null));
    seen["the server's doubts"] = (await api(`/api/versions/${v}`)).doubts.map((d) => d.measure);
    console.log(`     ${which}: bars on the pages shown, step by step: ${bars.join(" ")}`);
    seen.numbers = (await numbersNow()).join(" ");
  } catch (e) { bad++; console.log("BAD", name, which, e.message.split("\n")[0]); await shot("bad"); }
  await context.close(); return seen;
}
const [through, again] = await Promise.all([walk(pieces[0], "through"), walk(pieces[1], "again")]);
// written at 1 20 45 46 47 60 80 of the first reading; the second has a bar more at 3; then one put in behind 6, one behind 52
const on = (...put) => [1, 20, 45, 46, 47, 60, 80].map((k) => put.reduce((b, at) => (b >= at ? b + 1 : b), k)).join(" ");
const want = { "Play": on(3), "Play, a bar put in in the first tune": on(3, 7), "Play, no network, one more in the second": on(3, 7, 53), "Play, connected again": on(3, 7, 53), "the server's markings": on(3, 7, 53) };
for (const step of Object.keys(through)) {
  if (step === "numbers" || step === "behind") continue;
  // (no network and the device's editor not up yet: the pages are those without the last bar, and the markings must be right on them)
  const late = step.includes("no network") && again.behind;
  const a = JSON.stringify(through[step]), b = JSON.stringify(again[step]), flat = (again[step] ?? []).flat().join(" ");
  const wish = late ? on(3, 7) : want[step];
  say((a === b || through.behind !== again.behind) && (!wish || flat === wish), step + (late ? ", its page not drawn yet" : ""), want[step] ? flat : `${(again[step] ?? []).flat().length} alike`);
  if (a !== b) console.log("     through", a, "\n     again  ", b);
  else if (wish && flat !== wish) console.log("     wanted ", wish);
}
const numbers = [...Array(48).keys(), ...Array(51).keys()].map((k) => k + 1).join(" ");
say(again.numbers === numbers, "the numbers begin again at the second tune, 1 to 48 and 1 to 51", again.numbers === numbers ? "" : again.numbers);
await browser.close();
process.exit(bad ? 1 : 0);
