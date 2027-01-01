// The app started again and again after the browser's databases were deleted, with no server: is the library there each
// time, out of the app's own files?  Builds are told apart by name and run side by side.
// node tools/loss-walk.mjs <base-url> <token-file> <losses> <name>=<web-dir> [...] [--cpu 4] [--shots <dir>]
// The app's files (`src-tauri/src/safe.rs`) are played by this script, so nothing of the installed app's is touched.
// After the losses, once each: a database that cannot be opened at all, one that fails the first time, and "Try again".
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";
import { extname, join } from "node:path";

const args = process.argv.slice(2), option = (n, d) => { const i = args.indexOf(n); return i < 0 ? d : args.splice(i, 2)[1]; };
const cpu = +option("--cpu", 4), shots = option("--shots", "");
const [base, tokenFile, losses, ...builds] = args, token = readFileSync(tokenFile, "utf8").trim();
if (!/localhost|127\.0\.0\.1/.test(base)) throw new Error("A local server only.");
if (shots) mkdirSync(shots, { recursive: true });
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".wasm": "application/wasm", ".ttf": "font/ttf" };
const many = (await (await fetch(`${base}/api/pieces`, { headers: { Authorization: `Bearer ${token}` } })).json()).length;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const browser = await chromium.launch({ channel: "msedge" });
let bad = 0;

/** The commands of `safe.rs`, on a map. */
function files() {
  const spaces = new Map(), of = (s) => spaces.get(s) ?? spaces.set(s, new Map()).get(s), coming = new Map();
  const doIt = (cmd, a = {}) => {
    const all = a.space ? of(a.space) : null;
    if (cmd === "safe_put") {
      const was = a.at ? coming.get(a.space + a.name) : { head: a.head, parts: [] };
      was.parts.push(Buffer.from(a.data, "base64")); coming.set(a.space + a.name, was);
      if (a.last) all.set(a.name, { head: was.head, body: Buffer.concat(was.parts) });
      return null;
    }
    if (cmd === "safe_get") { const r = all.get(a.name); if (!r) throw new Error("none"); const h = Buffer.from(r.head), n = Buffer.alloc(4); n.writeUInt32LE(h.length); return [...Buffer.concat([n, h, r.body])]; }
    if (cmd === "safe_names") return [...all.keys()].sort();
    if (cmd === "safe_heads") return [...all].sort(([x], [y]) => (x < y ? -1 : 1)).map(([n, r]) => [n, r.head]);
    if (cmd === "safe_drop") { for (const n of a.names) all.delete(n); return null; }
    if (cmd === "safe_clear") { all.clear(); return null; }
    if (cmd === "safe_room") return 1e11;
    return null;
  };
  return { of, doIt };
}

async function walk(name, web) {
  const say = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${name}: ${what}${more === "" ? "" : ` (${more})`}`); };
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, serviceWorkers: "block" }), safe = files();
  let cut = false;
  await context.exposeFunction("__safeDo", (cmd, a) => safe.doIt(cmd, a));
  await context.addInitScript(([t, b]) => {
    window.__TAURI_INTERNALS__ = { invoke: (cmd, a) => (cmd.startsWith("safe_") ? window.__safeDo(cmd, a) : Promise.resolve(null)), transformCallback: () => 0 };
    if (!localStorage.getItem("sheeets.here")) { localStorage.setItem("sheeets.token", t); localStorage.setItem("sheeets.server", b); }
    // (what is to go wrong this time: how many openings fail)
    let fail = +(sessionStorage.getItem("fail") ?? 0);
    const open = IDBFactory.prototype.open;
    IDBFactory.prototype.open = function (...a) { if (a[0] === "sheeets" && fail-- > 0) throw new DOMException("made to fail", "UnknownError"); return open.apply(this, a); };
  }, [token, base]);
  await context.route((u) => u.origin === new URL(base).origin, (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith("/api/") || path === "/desk/sheeets.zip") return cut ? route.abort("internetdisconnected") : route.continue();
    const file = path === "/" ? "/index.html" : path;
    try { return route.fulfill({ body: readFileSync(join(web, file)), contentType: TYPES[extname(file)] ?? "application/octet-stream" }); } catch { return route.fulfill({ status: 404, body: "" }); }
  });
  const page = await context.newPage(), cdp = await context.newCDPSession(page);
  const rows = () => page.locator("[data-piece]").count();
  const until = async (ms) => { const t = Date.now(); let n = 0; while (Date.now() - t < ms && !(n = await rows())) await sleep(40); return n; };
  const lose = async () => {
    await page.goto(`${base}/favicon.svg`);
    await page.evaluate(async () => { for (const { name } of await indexedDB.databases()) await new Promise((r) => { const q = indexedDB.deleteDatabase(name); q.onsuccess = q.onerror = q.onblocked = r; }); });
  };
  await page.goto(`${base}/#/library`);
  const kept = () => [...safe.of("copy").values()].filter((r) => /"\/api\/(pieces|setup)"/.test(r.head)).length;
  for (let t = Date.now(); kept() < 2 && Date.now() - t < 90000;) await sleep(250);
  if (kept() < 2) return say("the copy was made", false);
  cut = true;
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
  const without = [], took = [];
  let helped = 0;
  for (let k = 1; k <= +losses; k++) {
    await lose();
    const t = Date.now();
    await page.goto(`${base}/#/library`);
    if (await until(3000) === many) { took.push(Date.now() - t); continue; }
    without.push(k);
    const button = page.getByRole("button", { name: "Try again" });
    if (await button.count()) { await button.click(); if (await until(2500) === many) helped++; }
  }
  took.sort((a, b) => a - b);
  say(`the library after ${losses} losses`, !without.length, `${without.length} without${without.length ? `; "Try again" helped ${helped}` : ""}; rows after ${took[took.length >> 1]} ms, ${took.at(-1)} at the most`);
  for (const [what, fail, want] of [["the first opening fails", 2, ""], ["no opening ever succeeds", 1e6, "could not be opened"]]) {
    await lose();
    await page.evaluate((n) => sessionStorage.setItem("fail", String(n)), fail);
    await page.goto(`${base}/#/library`);
    const n = await until(4000);
    await page.goto(`${base}/#/settings`); await page.getByRole("button", { name: "This device" }).or(page.getByRole("tab", { name: "This device" })).first().click(); await sleep(800);
    const said = await page.evaluate(() => document.body.innerText);
    if (shots) await page.screenshot({ path: `${shots}/${name}-${fail}.png` });
    say(what, n === many && (!want || said.includes(want)), `${n} of ${many} rows${want ? `, ${said.includes(want) ? "" : "not "}said in Settings` : ""}`);
    await page.evaluate(() => sessionStorage.removeItem("fail"));
  }
  // The database is whole and will not open at first, and the files hold nothing: "Try again" is all there is.
  await page.goto(`${base}/#/library`); await page.reload(); await until(4000); await sleep(1500);
  const held = new Map(safe.of("copy"));
  safe.of("copy").clear();
  await page.goto(`${base}/favicon.svg`); await page.evaluate(() => sessionStorage.setItem("fail", "6"));
  await page.goto(`${base}/#/library`); await sleep(2500);
  const none = await rows(), says = await page.evaluate(() => document.body.innerText.replaceAll("\n", " | "));
  if (shots) await page.screenshot({ path: `${shots}/${name}-try-again.png` });
  await page.getByRole("button", { name: "Try again" }).click({ timeout: 2000 }).catch(() => {});
  const then = await until(4000);
  say('"Try again" brings the library', none === 0 && then === many, `${none} rows, then ${then}; it said: ${says.slice(0, 220)}`);
  for (const [k, v] of held) safe.of("copy").set(k, v);
  await page.evaluate(() => sessionStorage.removeItem("fail"));
  // An edit, and the app killed before localStorage was on the disk.
  await page.goto(`${base}/#/library`); await page.reload(); await until(4000); await sleep(1500);
  const disk = await page.evaluate(() => Object.fromEntries(Object.entries(localStorage)));
  const edit = JSON.stringify({ history: { done: [[{ op: "none", part: "P1", measure: 1 }]], undone: [] }, pieceId: "made-up", base: "v", previous: "v", sent: 0, at: 1, takes: [] });
  await page.evaluate((v) => localStorage.setItem("sheeets.unsent.made-up", v), edit);
  const t = Date.now(), there = () => ["dear", "local"].some((space) => [...safe.of(space).values()].some((r) => JSON.parse(r.head).v === edit));
  while (!there() && Date.now() - t < 3000) await sleep(5);
  const wrote = Date.now() - t;
  await page.goto(`${base}/favicon.svg`);
  await page.evaluate((d) => { localStorage.clear(); for (const [k, v] of Object.entries(d)) localStorage.setItem(k, v); }, disk);
  await page.goto(`${base}/#/library`); const again = await until(5000);
  const back = await page.evaluate(() => localStorage.getItem("sheeets.unsent.made-up"));
  say("an edit outlives a kill localStorage did not", back === edit && again === many, `in the files after ${wrote} ms; ${back === edit ? "back" : "LOST"} at the next start, ${again} rows`);
  await context.close();
}
await Promise.all(builds.map((b) => { const at = b.indexOf("="); return walk(b.slice(0, at), b.slice(at + 1)); }));
await browser.close();
process.exit(bad ? 1 : 0);
