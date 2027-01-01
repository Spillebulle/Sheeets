#!/usr/bin/env node
// What is stored when something is put on a bar just after a bar was put in or taken out and saved: a pen's stroke, a marking moved or rubbed out, a remark
// in Check. Each case on an invented piece of its own (99 bars, markings on some), in one app build. A thing stored on another bar than the one touched is BAD.
// Cases: in, out, move, check, offline (early: before the device's editor is up), other, and upgrade (the bar put in with the app in OLD=<web dir>, this one begun after it on the same device),
// restart (begun again with no network), goto (to a printed number there are two of). TURNS=<n>: written and said that many pages further on, at the second tune.
//   node tools/save-places-walk.mjs <local base> <token-file> <web dir of the app> <desk zip it holds> <out dir> <case>=<piece> ...
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
const [base, tokenFile, web, zip, out, ...asked] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim();
if (!/^http:\/\/(localhost|127\.0\.0\.1)/.test(base) || !asked.length) throw new Error("only against a local server, with a piece for each case");
mkdirSync(out, { recursive: true });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".mjs": "text/javascript", ".wasm": "application/wasm", ".zip": "application/zip" };
const api = async (path, body) => { const r = await fetch(base + path, { method: body ? "POST" : "GET", headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path}: ${r.status} ${(await r.text()).slice(0, 200)}`); return r.json(); };
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

async function walk(name, piece) {
  const say = (ok, what, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${name}: ${what}${more ? ` (${more})` : ""}`); };
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, serviceWorkers: "block" });
  await context.addInitScript(([t, b]) => { window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); }, [token, base]);
  let cut = false, slow = 0, app = name === "upgrade" ? process.env.OLD : web;
  await context.route((u) => u.href.startsWith(base), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (cut && (path.startsWith("/api/") || path === "/desk/sheeets.zip")) return route.abort("internetdisconnected");
    if (slow && /preview|view\/page/.test(path)) await wait(slow);
    if (path.startsWith("/api/")) return route.continue();
    if (path === "/desk/sheeets.zip") return route.fulfill({ body: readFileSync(zip), contentType: TYPES[".zip"] });
    const at = join(app, path), file = existsSync(at) && extname(at) ? at : join(app, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" });
  });
  const p = await context.newPage(); p.setDefaultTimeout(12000);
  p.on("pageerror", (e) => say(false, "page error", e.message.slice(0, 200)));
  const cdp = await context.newCDPSession(p);
  const shot = (what) => p.screenshot({ path: `${out}/${name}-${what}.png` });
  const current = async () => (await api(`/api/pieces/${piece}`)).current_version_id;
  const go = (mode) => p.goto(`${base}/#/piece/${piece}/${mode}`);
  // markings as the server has them, by the bar of the version that is current
  const stored = async () => { const v = await current(), kept = await api(`/api/pieces/${piece}/annotations?version=${v}`);
    return kept.added.map((m) => ({ id: m.id, bar: m.anchor.version === v ? m.anchor.measure : kept.maps[m.anchor.version]?.[m.anchor.measure] ?? null })); };
  // zoomed in, Play has the notation and the markings in the document: the bars on the screen and the markings in them
  const near = async () => { await p.evaluate(() => document.activeElement?.blur()); if (!(await p.$(".spot.seen .page g.measure"))) await p.keyboard.press("Control+Equal");
    await p.waitForFunction(() => document.querySelector(".spot.seen .page g.measure"), null, { timeout: 8000 });
    // (a page's lines are put in one after another: on a busy machine a marking was counted to the nearest line that was in)
    await p.waitForFunction(() => { const d = [...document.querySelectorAll(".spot.seen .page g.measure")].map((g) => +g.id.split("-")[2]).sort((a, b) => a - b); return d.every((v, k) => !k || v - d[k - 1] < 2); }, null, { timeout: 15000 });
    await p.waitForTimeout(500); };
  const far = async () => { await p.keyboard.press("Control+0"); await p.waitForTimeout(400); };
  const inSight = () => p.evaluate(() => { const at = (e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height }; };
    const page = [...document.querySelectorAll(".spot.seen .page")].filter((e) => e.querySelector("g.measure"));
    return page.flatMap((one) => { const bars = [...one.querySelectorAll("g.measure")].map((g) => ({ d: +g.id.split("-")[2], ...at(g), staff: at(g.querySelector(":scope > g.staff")) })).filter((b) => b.w);
      const marks = [...one.querySelectorAll("svg.marks path")].map(at).filter((m) => m.w).map((m) => { const x = m.x + m.w / 2, y = m.y + m.h / 2;
        return { x, y, d: bars.filter((b) => b.x <= x && x <= b.x + b.w).sort((a, b) => Math.abs(a.staff.y + a.staff.h / 2 - y) - Math.abs(b.staff.y + b.staff.h / 2 - y))[0]?.d ?? null }; });
      return [{ bars, marks }]; }); });
  const shown = async () => { await p.evaluate(() => document.activeElement?.blur()); await p.keyboard.press("Home"); await p.waitForTimeout(900); const all = [];
    for (let k = 0; k < 3; k++) { await near(); all.push(...(await inSight()).flatMap((o) => o.marks.map((m) => m.d))); await far(); await p.keyboard.press("PageDown"); await p.waitForTimeout(900); }
    return [...new Set(all)].sort((a, b) => a - b).join(" "); };
  const compare = async (what) => { const want = [...new Set((await stored()).map((m) => m.bar))].sort((a, b) => a - b).join(" "), got = await shown(); say(got === want, `${what}: markings shown`, got === want ? got : `shown ${got}; stored ${want}`); await shot(what.replace(/\W+/g, "-")); };
  const pen = async (points) => { for (const [k, [x, y]] of points.entries()) await cdp.send("Input.dispatchMouseEvent", { type: k === 0 ? "mousePressed" : "mouseMoved", x, y, button: "left", buttons: 1, clickCount: 1, pointerType: "pen", force: 0.5 });
    const [x, y] = points.at(-1); await cdp.send("Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1, pointerType: "pen" }); await p.waitForTimeout(400); };
  // a stroke in the middle of a bar in sight; the bar touched
  const turn = async () => { for (let k = 0; k < Number(process.env.TURNS ?? 0); k++) { await p.keyboard.press("PageDown"); await p.waitForTimeout(900); } };
  const write = async (only) => { await turn(); await near(); const here = (await inSight())[0], free = here.bars.filter((b) => b.staff.x > 60 && b.staff.x + b.staff.w < 740 && b.staff.y > 250 && b.staff.y < 1000 && !here.marks.some((m) => m.d === b.d));
    if (!here.bars.length) throw new Error("no bars in sight"); const b = only === undefined ? free[Math.floor(free.length / 2)] : here.bars.find((o) => o.d === only); if (!b) throw new Error(`no bar ${only ?? ""} to write on`); const x = b.staff.x + b.staff.w / 2, y = b.staff.y + b.staff.h / 2; await pen([[x - 8, y - 6], [x, y], [x + 8, y + 6]]); return b.d; };
  // whether the last page in sight is still the version's without the bar put in (97 bars, 98 with it)
  const without = async () => Math.max(...(await inSight())[0].bars.map((b) => b.d)) < 97;
  const wrote = async (what, before, d, touched = d) => { let now; for (let k = 0; k < 20; k++) { now = (await stored()).filter((m) => !before.some((o) => o.id === m.id)); if (now.length) break; await wait(500); }
    say(now.length === 1 && now[0].bar === d, `${what}: written on bar ${touched}, which is ${d} now`, now.length ? `stored on ${now.map((m) => m.bar).join(" ")}` : "nothing stored"); };
  const bar = async (d, tool) => { await p.waitForSelector(".desk-row.seen .page svg g.measure", { timeout: 30000, state: "attached" }); await p.waitForTimeout(2500);
    for (let k = 0; k < 4; k++) { await p.keyboard.press("PageUp"); await p.waitForTimeout(250); } await p.waitForTimeout(500);
    for (let k = 0; k < 8 && !(await p.evaluate((b) => [...document.querySelectorAll(`.desk-row.seen g#m-0-${b}`)].some((g) => { const r = g.getBoundingClientRect(); return r.width && r.x >= 0 && r.right <= innerWidth && r.y > 0; }), d)); k++) { await p.keyboard.press("PageDown"); await p.waitForTimeout(900); }
    const at = await p.evaluate((b) => { const g = [...document.querySelectorAll(`.desk-row.seen g#m-0-${b}`)].at(-1); g.scrollIntoView({ block: "center" }); const r = g.querySelector(":scope > g.staff").getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height - 2]; }, d);
    await p.mouse.click(...at); await p.waitForTimeout(600); if (!(await p.locator('[data-tool="bars"]').isVisible())) { await p.click('[data-tab="bars"]'); await p.waitForTimeout(400); }
    if (tool === "in") { await p.click('[data-tool="bars"]'); await p.waitForTimeout(400); await p.getByRole("button", { name: "Put them in" }).click(); } else await p.click('[data-tool="bars-out"]'); };
  const saved = async (was) => { for (let k = 0; k < 40 && (await current()) === was; k++) await wait(250); await p.waitForTimeout(1500); return current(); };
  try {
    const first = await current(), change = async (d, tool) => { await go("edit"); await bar(d, tool); return saved(first); };
    await go("play"); await p.waitForSelector(".spot.seen .page", { timeout: 30000 }); await p.waitForTimeout(2500); await compare("before");
    if (name === "in" || name === "out") {
      await change(6, name); await go("play"); await p.waitForTimeout(2500); await compare("saved");
      const before = await stored(); await p.keyboard.press("Home"); await p.waitForTimeout(900); await wrote("just after the save", before, await write()); await far(); await shot("written");
      await p.goto(`${base}/#/library`); await p.waitForTimeout(2500); await go("play"); await p.waitForTimeout(3000); await compare("left and opened again");
      const then = await stored(); await p.keyboard.press("Home"); await p.waitForTimeout(900); await wrote("left and opened again", then, await write()); await far();
      await p.reload(); await p.waitForTimeout(4000); await compare("the app begun again");
      const last = await stored(); await p.keyboard.press("Home"); await p.waitForTimeout(900); await wrote("the app begun again", last, await write());
    } else if (name === "restart") {
      await p.waitForTimeout(6000); cut = true; await p.reload(); await p.waitForTimeout(6000); await compare("begun again with no network").catch((e) => { throw e; });
      const before = await stored(); await p.keyboard.press("Home"); await p.waitForTimeout(900); const d = await write(); await p.waitForTimeout(800); await far(); await p.reload(); await p.waitForTimeout(5000); cut = false; await p.evaluate(() => window.dispatchEvent(new Event("online"))); await wrote("with no network", before, d);
      await compare("connected again");
    } else if (name === "goto") {
      const numbers = (await api(`/api/versions/${first}/view/page`)).numbers, twice = numbers.map((n, k) => [n, k]).filter(([n], k) => numbers.indexOf(n) !== k).map(([n, k]) => [n, numbers.indexOf(n), k]), [n, one, two] = twice[Math.floor(twice.length * 0.8)] ?? [];
      const ask = async () => { await p.evaluate(() => document.activeElement?.blur()); await p.keyboard.press("g"); await p.waitForTimeout(500); await p.getByLabel("Bar number").fill(n); await p.waitForTimeout(400); };
      const lands = async (what, want) => { await p.waitForTimeout(1200); await near(); const d = (await inSight()).flatMap((o) => o.bars.map((b) => b.d)); await far(); say(d.includes(want), what, `bars ${d[0]} to ${d.at(-1)}`); };
      await p.keyboard.press("Home"); await p.waitForTimeout(900); await ask(); await shot("asked"); const offered = await p.locator("button", { hasText: /^Page \d+$/ }).count(); say(offered === 2, `bar ${n} is offered on both its pages`, `${offered} buttons`);
      await p.getByLabel("Bar number").press("Enter"); await lands(`to bar ${n} from the first page: the first tune's, bar ${one} of the part`, one);
      await p.keyboard.press("End"); await p.waitForTimeout(900); await p.keyboard.press("Home"); await p.waitForTimeout(900); await ask(); await p.locator("button", { hasText: /^Page \d+$/ }).last().click(); await lands(`by the other page's button: the second tune's, bar ${two}`, two);
    } else if (name === "upgrade") {
      await change(6, "in"); await go("play"); await p.waitForTimeout(2500); app = web; await p.reload(); await p.waitForTimeout(4000); await compare("the new app on the old one's pages");
      const before = await stored(); await p.keyboard.press("Home"); await p.waitForTimeout(900); await wrote("the new app on the old one's pages", before, await write());
    } else if (name === "move") {
      await change(6, "in"); await go("play"); await p.waitForTimeout(2500); await p.keyboard.press("Home"); await p.waitForTimeout(900);
      // the marking seen is rubbed out and another is dragged along its bar: both by where they are on the screen
      const before = await stored(); await near(); await p.keyboard.press("Control+0"); await p.waitForTimeout(300); await near();
      let here = (await inSight())[0]; const m = here.marks.filter((o) => o.y > 130 && o.y < 1000 && o.x > 30 && o.x < 720 && o.d > 7)[0]; if (!m) throw new Error(`no marking in sight: ${JSON.stringify(here.marks)}`);
      const fresh = await write(); await wait(1500); const own = (await stored()).find((o) => !before.some((q) => q.id === o.id)); say(own?.bar === fresh, `written on bar ${fresh}`, `stored on ${own?.bar}`);
      await p.getByRole("button", { name: "Select and" }).first().click(); await p.waitForTimeout(500); here = (await inSight())[0]; const g = here.marks.reduce((a, b) => (Math.hypot(a.x - m.x, a.y - m.y) < Math.hypot(b.x - m.x, b.y - m.y) ? a : b));
      const ids = await stored(); await p.mouse.move(g.x, g.y); await p.mouse.down(); await p.mouse.move(g.x + 6, g.y + 3, { steps: 4 }); await p.mouse.move(g.x + 14, g.y + 3, { steps: 4 }); await p.mouse.up(); await wait(1500);
      const now = await stored(), came = now.filter((o) => !ids.some((q) => q.id === o.id)), went = ids.filter((o) => !now.some((q) => q.id === o.id)), lies = (await inSight())[0].marks.filter((o) => Math.hypot(o.x - g.x - 14, o.y - g.y - 3) < 12)[0]?.d;
      say(came.length === 1 && came[0].bar === lies && went[0]?.bar === came[0].bar, "a marking moved a little within its bar", `it was stored on ${went[0]?.bar}, is now on ${came[0]?.bar}, lies on ${lies}`); await shot("moved");
      await p.getByRole("button", { name: "Eraser" }).first().click(); await p.waitForTimeout(400); const r = (await inSight())[0].marks.filter((o) => o.y > 130 && o.y < 1000 && o.x > 30 && o.x < 740 && o.d > 7)[0], had = await stored();
      await p.mouse.move(r.x - 12, r.y - 8); await p.mouse.down(); await p.mouse.move(r.x + 12, r.y + 8, { steps: 8 }); await p.mouse.up(); await wait(1500); const left = await stored(), gone = had.filter((o) => !left.some((q) => q.id === o.id));
      say(gone.length >= 1 && gone.some((o) => o.bar === r.d), "a marking rubbed out", `seen on ${r.d}, the one gone was stored on ${gone.map((o) => o.bar).join(" ") || "none"}`);
    } else if (name === "check") {
      await change(6, "in"); await go("check"); await p.waitForTimeout(4000); await turn(); await shot("check");
      const b = await p.evaluate(() => { const all = [...document.querySelectorAll(".page g.measure")].map((g) => [+g.id.split("-")[2], g.querySelector(":scope > g.staff").getBoundingClientRect()]).filter(([, r]) => r.width && r.x > 20 && r.right < innerWidth - 20 && r.y > 120 && r.y < 700); const [d, r] = all.find(([d]) => d > 12) ?? all.at(-1); return { d, x: r.x + r.width / 2, y: r.y + r.height / 2 }; });
      await p.mouse.click(b.x, b.y); await p.waitForTimeout(1200); await shot("tapped");
      // (the bar outlined where the press fell, as the page shown numbers its bars)
      b.d = await p.evaluate(([x, y]) => { const on = [...document.querySelectorAll(".spot.seen rect.bar.on")].find((e) => { const r = e.getBoundingClientRect(); return r.x <= x && x <= r.right && r.y <= y && y <= r.bottom; }); return on ? +on.dataset.bar : null; }, [b.x, b.y]);
      const was = await api(`/api/pieces/${piece}/feedback`); await p.getByRole("button", { name: /wrong/i }).first().click(); await p.waitForTimeout(2500); await shot("said");
      const f = await api(`/api/pieces/${piece}/feedback`), at = (o) => o.bars.flatMap((x) => (x.states ?? x.marks ?? []).flatMap((s, k) => (s === "wrong" || s?.state === "wrong" ? [k] : []))), fresh = f.remarks.filter((r) => !was.remarks.some((q) => q.id === r.id)).map((r) => r.measure);
      console.log("    ", JSON.stringify({ touched: b.d, wrong: at(f), remarks: fresh, keys: Object.keys(f), bar: Object.keys(f.bars[0]) }));
      say(at(f).includes(b.d) || fresh.includes(b.d), `said wrong of bar ${b.d}`, `stored: bars ${at(f).join(" ")}, remarks ${fresh.join(" ")}`);
    } else if (name === "offline" || name === "early") {
      await go("edit"); await p.waitForSelector(".desk-row.seen .page svg g.measure", { timeout: 30000, state: "attached" }); await p.waitForTimeout(3000); let from = first;
      if (name === "offline") { await bar(6, "in"); from = await saved(first); await p.waitForTimeout(22000); } const at = name === "offline" ? 20 : 6; cut = true; await bar(at, "in"); await p.waitForTimeout(2500);
      if (name === "offline") await p.waitForFunction(() => [...document.querySelectorAll(".desk-row.seen g#m-0-21")].some((g) => g.getBoundingClientRect().width && !g.querySelector(".note")), null, { timeout: 25000 });
      const before = await stored(); await go("play"); await p.waitForTimeout(2500); await p.keyboard.press("Home"); await p.waitForTimeout(900); const old = name === "early", d = await write() + (old ? 1 : 0); await p.waitForTimeout(500); await far(); await shot("written");
      const onNew = old || !process.env.NEW ? "" : (await write(21).catch((e) => e.message)); await far(); cut = false; await p.evaluate(() => window.dispatchEvent(new Event("online"))); await saved(from); await wait(4000);
      const now = (await stored()).filter((m) => !before.some((o) => o.id === m.id)).map((m) => m.bar); say(now.includes(d), `written on the bar that is ${d} now, with the save unsent`, `stored on ${now.join(" ")}`);
      // (a bar the server has not heard of yet has no name there: what is written on it is stored from its neighbour's edge)
      if (onNew !== "") console.log(`     ${name}: written on the new bar ${onNew} itself, with the save unsent: stored on ${now.join(" ")}`); await compare("connected again");
    } else if (name === "other") {
      // another device puts a bar in while this one has the piece on its screen or in its copy
      await p.goto(`${base}/#/library`); await p.waitForTimeout(2500); await api(`/api/versions/${first}/edits`, { ops: [{ op: "insert-bar", part: "P1", measure: 6 }], previous: first, since: 0 }).catch(async (e) => { console.log("    ", e.message); });
      say((await current()) !== first, "the other device saved"); slow = 4000; await go("play"); await p.waitForTimeout(1800); const before = await stored(); await near(); const old = await without(), d = await write(); await wrote(`while the new pages are on their way (${old ? "the old page" : "the new page"})`, before, d + (old ? 1 : 0), d); await shot("while");
      slow = 0; await far(); await p.waitForTimeout(5000); await compare("the other device's version"); const then = await stored(); await p.keyboard.press("Home"); await p.waitForTimeout(900); await wrote("the other device's version", then, await write());
    }
  } catch (e) { say(false, e.message.split("\n")[0]); await shot("bad"); }
  await context.close();
}
await Promise.all(asked.map((one) => { const at = one.indexOf("="); return walk(one.slice(0, at), one.slice(at + 1)); }));
await browser.close();
process.exit(bad ? 1 : 0);
