#!/usr/bin/env node
// What is put on a page just as its new drawing arrives (found on the tablet, 2027-01-01: 4 strokes of 45 gone without a word).  Another device has changed the piece; Play shows
// the page as it was; the pen goes down; the new drawing's answer is let through, and the pen is lifted so many ms after that drawing is on the page, graded (on the tablet it was about 30 ms).
//   node tools/qa/lift.mjs <local base> <token-file> <web dir> <out dir> ink=<piece> text=<piece> stamp=<piece> [--cpu 4] [--step 10] [--to 150]
// With down=<piece> and downstamp=<piece> the pen comes DOWN so many ms after the answer was let through (0-320, a stroke of about 100 ms): a stroke takes its page as it is at pen-down.
// own=<piece>: no other device; a note moved in Edit, then Play, and the pen down so many ms after that press (0-960).
// killed=<piece>: as down=, and the page is crashed (no goodbye to the app) 0, 60 or 200 ms after the lift; then begun again: is the stroke on the server?
// ownoff=<piece>: as own=, with no network; counted on the server once the network is back.
// where=<piece>: as down=, with a stroke at the same place before (on the page as it was) and after (on the new one): the one at the moment belongs to the bar that was
// under the pen: the first's, if the pen came down before the new drawing was shown, else the last's.
// Pieces of places_seed.mjs.  A round where the new drawing was not waited for, or came at another time than the pen was down, is counted apart: it proves nothing.
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { extname, join, resolve } from "node:path";
const { chromium } = createRequire(resolve("app/package.json"))("playwright-core"), args = process.argv.slice(2), option = (n, d) => { const i = args.indexOf(`--${n}`); return i < 0 ? d : Number(args.splice(i, 2)[1]); };
const CPU = option("cpu", 4), STEP = option("step", 10), TO = option("to", 150), [base, tokenFile, web, out, ...asked] = args, token = readFileSync(tokenFile, "utf8").trim(), sleep = (ms) => new Promise((r) => setTimeout(r, ms));
if (!/^http:\/\/127\.0\.0\.1/.test(base)) throw new Error("only against a local server");
mkdirSync(out, { recursive: true });
const TYPES = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".ttf": "font/ttf", ".json": "application/json", ".svg": "image/svg+xml", ".mjs": "text/javascript", ".wasm": "application/wasm", ".zip": "application/zip" };
const api = async (path, body) => {
  const r = await fetch(base + path, { method: body ? "POST" : "GET", headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
};
// In the page: which drawing is shown, each time it changes, and when the pen or the key that ends it came.
const LOG = () => {
  const log = (window.__lift = []); let was;
  const look = () => { const d = document.querySelector(".spot.seen .page")?.dataset.drawn; if (d !== was) { was = d; log.push(["drawn", d, Math.round(performance.now())]); if (Number(d) > 1) window.__came?.(d); } requestAnimationFrame(look); };
  requestAnimationFrame(look);
  for (const t of ["pointerdown", "pointerup"]) addEventListener(t, () => log.push([t, was, Math.round(performance.now())]), true);
  addEventListener("keydown", (e) => e.key === "Enter" && log.push(["enter", was, Math.round(performance.now())]), true);
};
const browser = await chromium.launch({ channel: "msedge" }), totals = [];
async function one(kind, piece) {
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, serviceWorkers: "block" });
  let gate = null, waiting = 0, cut = false;
  await context.addInitScript(([t, b]) => { window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 }; localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); }, [token, base]);
  await context.addInitScript(LOG);
  await context.route((u) => u.href.startsWith(base), async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (cut && (path.startsWith("/api/") || path === "/desk/sheeets.zip")) return route.abort("internetdisconnected").catch(() => {});
    if (gate && /preview|view\/page/.test(path)) { const r = await route.fetch().catch(() => null); waiting++; await gate.open; return r ? route.fulfill({ response: r }).catch(() => {}) : route.abort().catch(() => {}); }
    if (path.startsWith("/api/")) return route.continue().catch(() => {});
    const at = join(web, path), file = existsSync(at) && extname(at) ? at : join(web, "index.html");
    return route.fulfill({ body: readFileSync(file), contentType: TYPES[extname(file)] ?? "application/octet-stream" }).catch(() => {});
  });
  const sum = { kind, kept: 0, lost: [], missed: 0 }; totals.push(sum);
  let p, cdp, came_now = () => {};
  const begin = async () => {
    p = await context.newPage(); cdp = await context.newCDPSession(p); p.setDefaultTimeout(20000);
    p.on("pageerror", (e) => console.log("BAD", `${kind}: page error`, e.message.slice(0, 200)));
    await p.exposeFunction("__came", () => came_now());
    await cdp.send("Emulation.setCPUThrottlingRate", { rate: CPU });
  };
  await begin();
  const current = async () => (await api(`/api/pieces/${piece}`)).current_version_id, live = async () => (await api(`/api/pieces/${piece}/annotations?version=${await current()}`)).added.map((m) => m.id);
  const pen = (type, x, y) => cdp.send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1, pointerType: "pen", force: 0.5 });
  const DRAWN = `!!document.querySelector(".piece .spot.seen .page:not([data-drawn='0'])")`, go = (h) => p.goto(`${base}/#/${h}`);
  const press = async (label) => { if (!(await p.evaluate((l) => { const b = document.querySelector(`[aria-label="${l}"]`); b?.click(); return !!b; }, label))) throw new Error(`no button ${label}`); };
  try {
    await go(`piece/${piece}/play`); await p.waitForFunction(DRAWN); await sleep(4000);
    const rounds = []; for (let d = 0; d <= TO; d += kind === "ink" ? STEP : 2 * STEP) rounds.push(d);
    const killed = kind === "killed", where = kind === "where", down = killed || where || kind.startsWith("down"), tool = killed || where ? "ink" : down ? kind.slice(4) || "ink" : kind; if (down) { rounds.length = 0; for (let d = 0; d <= 320; d += tool === "ink" && !killed && !where ? 13 : 20) rounds.push(d); }
    const off = kind === "ownoff", before = await live(); let made = 0;
    if (off) { await go(`piece/${piece}/edit`); await p.waitForFunction(`document.querySelector(".editor")?.dataset.busy==="false"`, null, { timeout: 60000 }); await sleep(24000); cut = true; await sleep(1500); }   // (its own editor is up)
    if (kind === "own" || off) for (let d = 0; d <= 960; d += 40) {
      const act = `own ${d} ms`, had = await live(), y = 480 + ((d / 40) % 8) * 70; await go(`piece/${piece}/edit`);
      await p.waitForFunction(`!!document.querySelector(".spot.desk-row .ink:not(.off) g.note .notehead")&&document.querySelector(".editor")?.dataset.busy==="false"`, null, { timeout: 60000 }); await sleep(800);
      await p.evaluate(() => { const b = document.querySelector('[data-mode="select"]'); if (b && b.getAttribute("aria-pressed") !== "true") b.click(); document.activeElement?.blur(); });
      const at = await p.evaluate((n) => { const q = [...document.querySelectorAll(".spot.desk-row .ink:not(.off) g.note .notehead")][n].getBoundingClientRect(); return [q.x + q.width / 2, q.y + q.height / 2]; }, 20 + d / 40);
      const was = await current(); await p.mouse.click(...at); await sleep(400); await p.keyboard.press(d % 80 ? "ArrowDown" : "ArrowUp"); await sleep(d % 120 ? 150 : 1500);
      const play = p.getByRole("button", { name: "Play", exact: true }).first(); await play.hover(); await p.evaluate(() => { window.__lift.length = 0; }); await p.mouse.down(); await p.mouse.up(); await sleep(d);
      await pen("mousePressed", 300, y); for (let j = 1; j <= 4; j++) { await pen("mouseMoved", 300 + j * 8, y + (j % 2) * 3); await sleep(12); } await pen("mouseReleased", 332, y);
      let fresh = []; for (let j = 0; j < 20 && !fresh.length && !off; j++) { fresh = (await live()).filter((i) => !had.includes(i)); if (!fresh.length) await sleep(400); }
      const log = await p.evaluate(() => window.__lift), inPlay = await p.evaluate(() => !!document.querySelector(".viewer.annotating")), saved = (await current()) !== was;
      if (off) { await sleep(900); if (inPlay) made++; else sum.missed++; await p.evaluate(() => { const b = [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Done"); b?.click(); }); await sleep(200); continue; }
      // A pen that came before Play was there to take it drew nothing: no ink, no loss.
      if (fresh.length) sum.kept++; else if (!inPlay) { sum.missed++; if (d > 600) await p.screenshot({ path: `${out}/early-own-${d}.png` }); } else { sum.lost.push(d); await p.screenshot({ path: `${out}/lost-own-${d}.png` }); }
      console.log(fresh.length ? "    kept" : inPlay ? "    LOST" : "    early", act, saved ? "" : "(the edit is not saved)", JSON.stringify(log));
      if (await p.evaluate(() => { const b = [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Done"); b?.click(); return !!b; })) await sleep(200);
    }
    else for (const [k, d] of rounds.entries()) {
      const then = [0, 60, 200][k % 3];
      await go("library"); await sleep(900);
      const v = await current(), had = await live();
      await api(`/api/versions/${v}/edits`, { ops: [{ op: k % 2 ? "delete-bar" : "insert-bar", part: "P1", measure: 6 }], previous: v, since: 0 });
      let let_through; waiting = 0; gate = { open: new Promise((r) => (let_through = r)) };
      await go(`piece/${piece}/play`); await p.waitForFunction(DRAWN);
      const x = 300, y = 480 + (k % 8) * 70, act = `${kind} ${d} ms`;
      if (tool !== "ink" || where) {
        if (!(await p.evaluate(() => !!document.querySelector('[aria-label="Write on the page"]')))) await p.mouse.click(400, 900);
        await sleep(300); await press("Write on the page"); await sleep(200);
        if (where) await sleep(600); else if (tool === "text") await press("Text"); else { await press("Stamps"); await sleep(200); await press("Stamps"); }
        await sleep(300);
      }
      for (let j = 0; j < 60 && !waiting; j++) await sleep(50);
      if (!waiting) { sum.missed++; console.log("   ", `${act}: the new drawing was not asked for`); let_through(); gate = null; continue; }
      const line = async (dy) => { await pen("mousePressed", x, y + dy); for (let j = 1; j <= 4; j++) { await pen("mouseMoved", x + j * 8, y + dy + (j % 2) * 3); await sleep(12); } await pen("mouseReleased", x + 32, y + dy); };
      const fetched = async (known) => { for (let j = 0; j < 25; j++) { const all = (await api(`/api/pieces/${piece}/annotations?version=${await current()}`)).added.filter((m) => !known.includes(m.id)); if (all.length) return all[0]; await sleep(300); } return null; };
      const known = [...had]; let one = null;
      if (where) { await line(0); one = await fetched(known); if (one) known.push(one.id); await sleep(500); }
      await p.evaluate(() => { window.__lift.length = 0; });
      if (where) {
        const were = await p.evaluate(() => Number(document.querySelector(".spot.seen .page")?.dataset.drawn)); let_through(); await sleep(d); await line(0); gate = null;
        const two = await fetched(known); if (two) known.push(two.id); await sleep(1500); await line(0); const three = await fetched(known), log = await p.evaluate(() => window.__lift), now = await current(), last = await api(`/api/pieces/${piece}/annotations?version=${now}`);
        // the bar of the newest version, by the server's own list of which bar became which
        const at = (m) => { const on = m && last.added.find((n) => n.id === m.id)?.anchor; return on && { ...on, measure: on.version === now ? on.measure : last.maps?.[on.version]?.[on.measure] }; };
        const [a, b, c] = [at(one), at(two), at(three)], began = log.find(([w]) => w === "pointerdown"), came = log.find(([w, n]) => w === "drawn" && Number(n) > were), before = !came || began[2] < came[2], want = before ? a : c, right = a?.measure != null && b?.measure != null && c?.measure != null && b.measure === want.measure;
        if (right) sum.kept++; else sum.lost.push(d);
        console.log(right ? "    kept" : "    LOST", act, `pen down ${came ? began[2] - came[2] : "?"} ms after the new drawing was shown; bars: before ${a?.measure}, at the moment ${b?.measure}, after ${c?.measure}`, right ? "" : JSON.stringify({ a, b, c }));
        await p.keyboard.press("Escape"); await p.evaluate(() => { const b = [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Done"); b?.click(); }); await sleep(200); continue;
      } else if (down) {
        let_through(); await sleep(d); await pen("mousePressed", x, y); for (let j = 1; j <= 4; j++) { await pen("mouseMoved", x + j * 8, y + (j % 2) * 3); await sleep(12); } await pen("mouseReleased", x + 32, y);
      } else {
      await pen("mousePressed", x, y);
      if (kind === "text") { await pen("mouseReleased", x, y); await p.waitForSelector("textarea.typing"); await p.keyboard.type("dolce"); }
      else for (let j = 1; j <= 5; j++) await pen("mouseMoved", x + j * 8, y + (j % 2) * 3);
      const shown = Promise.race([new Promise((r) => (came_now = () => r(true))), sleep(9000)]); let_through();
      if (!(await shown)) { sum.missed++; console.log("   ", `${act}: the new drawing did not come in 9 s`); }
      await sleep(d);
      if (kind === "text") await p.keyboard.press("Enter"); else await pen("mouseReleased", x + 40, y);
      }
      gate = null;
      if (killed) {
        if (then) await sleep(then);
        cdp.send("Page.crash").catch(() => {}); await sleep(700); await p.close().catch(() => {}); await begin(); await go(`piece/${piece}/play`); await p.waitForFunction(DRAWN);
        let fresh = []; for (let j = 0; j < 30 && !fresh.length; j++) { fresh = (await live()).filter((i) => !had.includes(i)); if (!fresh.length) await sleep(400); }
        if (fresh.length) sum.kept++; else { sum.lost.push(d); await p.screenshot({ path: `${out}/lost-killed-${d}.png` }); }
        console.log(fresh.length ? "    kept" : "    LOST", act, `killed ${then} ms after the lift`); continue;
      }
      let fresh = []; for (let j = 0; j < 14 && !fresh.length; j++) { fresh = (await live()).filter((i) => !had.includes(i)); if (!fresh.length) await sleep(400); }
      const log = await p.evaluate(() => window.__lift), end = log.filter(([w]) => w === (kind === "text" ? "enter" : "pointerup")).at(-1), began = log.find(([w]) => w === "pointerdown"), came = log.find(([w, n]) => w === "drawn" && Number(n) > 1) ?? (await p.evaluate(() => new Promise((r) => setTimeout(() => r(window.__lift.find(([w, n]) => w === "drawn" && Number(n) > 1)), 1200))));
      const note = down ? `pen down ${came && began ? `${began[2] - came[2]} ms after the new drawing was shown` : "and no new drawing seen"}` : `new drawing ${came && end ? `${came[2] - end[2]} ms after the ${kind === "text" ? "text was closed" : "pen was lifted"}` : "not seen"}`;
      if (fresh.length) sum.kept++; else { sum.lost.push(d); await p.screenshot({ path: `${out}/lost-${kind}-${d}.png` }); }
      console.log(fresh.length ? "    kept" : "    LOST", act, note, fresh.length ? "" : JSON.stringify(log));
      await p.keyboard.press("Escape");
      if (await p.evaluate(() => { const b = [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Done"); b?.click(); return !!b; })) await sleep(200);
    }
    if (off) {
      cut = false; await go("library"); await sleep(1000); await go(`piece/${piece}/play`); let n = 0;
      for (let j = 0; j < 60 && n < made; j++) { await sleep(1000); n = (await live()).filter((i) => !before.includes(i)).length; }
      sum.kept = n; for (let j = n; j < made; j++) sum.lost.push("?"); console.log(n === made ? "    kept" : "    LOST", `ownoff: ${made} strokes drawn without a network, ${n} on the server after`); await p.screenshot({ path: `${out}/ownoff-end.png` });
    }
  } catch (e) { cut = false; console.log("BAD", `${kind}: to the end`, e.message.split("\n")[0].slice(0, 250)); sum.lost.push("stopped"); await p.screenshot({ path: `${out}/${kind}-bad.png` }).catch(() => {}); }
  await context.close();
}
await Promise.all(asked.map((a) => one(...a.split("="))));
await browser.close();
for (const s of totals) console.log(s.lost.length || !s.kept ? "BAD" : "ok ", `${s.kind}: ${s.kept} kept, ${s.lost.length} lost (${s.lost.join(" ")}), ${s.missed} not tried`);
process.exit(totals.some((s) => s.lost.length || !s.kept) ? 1 : 0);
