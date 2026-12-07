// A set list played with no network, in the app: three made-up pieces and a
// set list with its own setting (rest signs), the library kept, then the
// network cut and the app opened again on the set list.  Every piece's pages
// are to show, the card between pieces too, the setting is to hold with
// nothing reachable, and the pages are to show again when the device is
// turned the other way.  No score is ever used.
//
// Two devices, each new (nothing kept on it before):
//   new   keeps the library before any piece has been opened on it, then
//         goes offline: what a new tablet does first
//   used  opens a piece first, then keeps the library: a device in use
// node tools/setlist-offline-walk.mjs <base-url> <token-file> <out-dir> [new|used]
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, out, only] = process.argv.slice(2);
if (!base || !tokenFile || !out) { console.error("node tools/setlist-offline-walk.mjs <base-url> <token-file> <out-dir> [new|used]"); process.exit(2); }
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const auth = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: auth, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.status === 204 ? null : r.json();
};

const notes = (m) => [0, 1, 2, 3].map((k) => ({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}`, type: "quarter", dots: 0, step: "C", octave: 3 }));
async function piece(title, bars, rests) {
  const made = await call("POST", "/api/pieces/new", { title, instruments: [{ name: "Timpani", clefs: ["bass"] }], bars });
  const ops = [];
  for (let m = 0; m < bars; m++) if (!rests.some(([a, b]) => m >= a && m <= b)) ops.push(...notes(m));
  let v = (await call("POST", `/api/versions/${made.version}/edits`, { ops })).version;
  if (rests.length) v = (await call("POST", `/api/versions/${v}/edits`, { ops: rests.map(([a, b]) => ({ op: "multi-rest", measure: a, to_measure: b })) })).version;
  return made.piece;
}
const stamp = Date.now().toString(36);
const ids = [await piece(`Offline set ${stamp} one`, 14, [[1, 3], [5, 12]]), await piece(`Offline set ${stamp} two`, 60, []), await piece(`Offline set ${stamp} three`, 8, [[2, 3]])];
const list = (await call("POST", "/api/setlists", { name: `Offline set ${stamp}`, items: ids.map((id) => ({ piece_id: id })) })).id;
await call("PUT", `/api/viewer-settings/setlist/${list}`, { restStyle: "signs" });

let bad = 0;
const check = (what, ok, more = "") => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${what}${more !== "" ? ` (${more})` : ""}`); };
const browser = await chromium.launch({ channel: "msedge" });

// A page in sight with its drawing shown on it, not only its place.  (Not
// any page's staff: Edit's page and a neighbour's are drawn out of sight,
// and the first run of this walk passed on them with the page in sight blank.)
const SHOWN = ".piece .viewer .spot.seen .page:not([data-drawn='0'])";

async function device(name, openFirst) {
  console.log(`--- ${name}: ${openFirst ? "a piece opened, then the library kept" : "the library kept before anything was opened"}`);
  const context = await browser.newContext({ viewport: { width: 800, height: 1280 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  await context.addInitScript(([t, b]) => {
    window.__TAURI_INTERNALS__ = { invoke: async () => null, transformCallback: () => 0 };
    localStorage.setItem("sheeets.token", t);
    localStorage.setItem("sheeets.server", b);
  }, [token, base]);
  const page = await context.newPage();
  page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
  page.on("console", (m) => { if ((m.type() === "warning" || m.type() === "error") && !/^Failed to load resource/.test(m.text())) console.log(`   (${m.type()}) ${m.text().slice(0, 200)}`); });
  page.on("dialog", (d) => d.accept());
  const where = async () => (await page.locator(".viewer").getAttribute("data-where")) ?? "";
  const at = async (hash, what) => { await page.goto(`${base}/#/${hash}`); await page.reload(); await page.locator(what).first().waitFor({ state: "attached", timeout: 30000 }); };

  // ----------------------------------------------- the library kept, online
  if (openFirst) {
    // A device in use has seen its own screen: the prints are kept in its shape.
    await at(`piece/${ids[0]}/play`, SHOWN);
    await page.waitForTimeout(4000);
  }
  await at("settings", "text=Keep the whole library");
  let t0 = Date.now();
  await page.waitForTimeout(1500);
  await page.locator("text=Everything was here").waitFor({ timeout: 300000 });
  const kept = await page.evaluate(async () => {
    // (opening a store that is not there makes it, empty, and the app's own
    // opening would then find no pages in it: only one that is there is opened)
    const there = new Set((await indexedDB.databases()).map((d) => d.name));
    const count = (name, store) => !there.has(name) ? 0 : new Promise((done) => {
      const open = indexedDB.open(name);
      open.onsuccess = () => {
        const db = open.result;
        if (!db.objectStoreNames.contains(store)) { db.close(); done(0); return; }
        const tx = db.transaction(store, "readonly"), got = tx.objectStore(store).count();
        got.onsuccess = () => { db.close(); done(got.result); };
        got.onerror = () => done(-1);
      };
      open.onerror = () => done(-1);
    });
    return { drawings: await count("sheeets-drawings", "pages") };
  });
  const says = (await page.locator("text=Everything was here").textContent()).trim();
  check("the library is kept", true, `${((Date.now() - t0) / 1000).toFixed(1)} s; ${says.replace(/\s+/g, " ")}; ${kept.drawings} pages drawn and kept`);

  // ------------------------------------------------------------------ the cut
  let cut = true;
  const refuse = (route) => (cut ? route.abort("internetdisconnected") : route.continue());
  await context.route("**/api/**", refuse);
  await context.route("**/desk/sheeets.zip", refuse);

  t0 = Date.now();
  const opened = await at(`play/${list}`, SHOWN).then(() => true, () => false);
  check("the set list opens with no network", opened, `${Date.now() - t0} ms, ${await where()}`);
  // The bar is over the page as it opens, and the first piece is one line:
  // all of it is under the bar, and a picture of it looks blank (the first
  // run of this walk took that for a page not drawn).  A tap takes the bar away.
  const over = await page.evaluate(() => {
    const bar = document.querySelector(".viewer .top")?.getBoundingClientRect(), sheet = document.querySelector(".piece .viewer .spot.seen .page")?.getBoundingClientRect();
    return bar && sheet ? Math.max(0, Math.round(bar.bottom - sheet.top)) : 0;
  });
  console.log(`    the bar is over the top ${over} px of the page`);
  await page.screenshot({ path: `${out}/${name}-01-first-under-the-bar.png` });
  await page.mouse.click(400, 900);
  await page.locator(".viewer .top").waitFor({ state: "detached", timeout: 3000 }).catch(() => {});
  await page.screenshot({ path: `${out}/${name}-01-first.png` });
  await page.waitForFunction(() => document.querySelectorAll(".piece .viewer .spot g.multiRest").length >= 2, null, { timeout: 30000 }).catch(() => {});
  const signs = await page.evaluate(() => document.querySelectorAll('.piece .viewer .spot use[href^="#E4E2"], .piece .viewer .spot use[*|href^="#E4E2"]').length);
  check("the set list's rest signs hold offline", signs > 0, `${signs} signs`);

  const through = async (what) => {
    const seen = new Set(), cards = new Set();
    let last = "";
    for (let t = 0; t < 40; t++) {
      const w = await where();
      if (/^Next piece/.test(w)) cards.add(w);
      else {
        await page.locator(SHOWN).first().waitFor({ state: "attached", timeout: 20000 }).catch(() => {});
        const m = / (\d) of 3 in /.exec(w);
        if (m && await page.locator(SHOWN).count()) seen.add(m[1]);
      }
      if (w === last && t > 0) break;
      last = w;
      await page.keyboard.press("PageDown");
      await page.waitForFunction((was) => document.querySelector(".viewer")?.dataset.where !== was, w, { timeout: 8000 }).catch(() => {});
    }
    check(`every piece's pages show, turned through offline${what}`, seen.size === 3, [...seen].sort().join(", "));
    check(`the card before each next piece shows${what}`, cards.size >= 2, `${cards.size}`);
    check(`the set list ends on its last piece${what}`, / 3 of 3 in /.test(await where()), await where());
  };
  await through("");
  await page.screenshot({ path: `${out}/${name}-02-last.png` });

  // ------------------------------------------- turned the other way, offline
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.keyboard.press("Home");
  await page.waitForTimeout(1500);
  const lying = await page.locator(SHOWN).first().waitFor({ state: "attached", timeout: 30000 }).then(() => true, () => false);
  check("turned on its side offline, the first page shows", lying, await where());
  await page.screenshot({ path: `${out}/${name}-03-lying.png` });
  await through(", lying");
  await page.screenshot({ path: `${out}/${name}-04-lying-last.png` });

  // ---------------------------------------------------------- back online
  const before = bad;
  cut = false;
  await page.evaluate(() => dispatchEvent(new Event("online")));
  await page.waitForTimeout(3000);
  check("nothing went wrong coming back", bad === before);
  await context.close();
}

if (!only || only === "new") await device("new", false);
if (!only || only === "used") await device("used", true);

await browser.close();
for (const id of ids) await fetch(`${base}/api/pieces/${id}`, { method: "DELETE", headers: auth }).catch(() => {});
await fetch(`${base}/api/setlists/${list}`, { method: "DELETE", headers: auth }).catch(() => {});
console.log(bad ? `${bad} BAD` : "all right");
process.exit(bad ? 1 : 0);
