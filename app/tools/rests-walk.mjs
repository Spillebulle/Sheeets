// Kept pages from another drawing code are let go, and multi-bar rests are a
// bar by default and signs when chosen.  Made-up piece only.
// node tools/rests-walk.mjs <base-url> <token-file> <browser-profile-dir>
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, profile] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const auth = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
const call = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: auth, body: body && JSON.stringify(body) });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.json();
};

// bar 1 notes, bars 2-4 a rest of three, bar 5 notes, bars 6-13 a rest of eight, bar 14 notes
const made = await call("POST", "/api/pieces/new", { title: "Rest walk", instruments: [{ name: "Timpani", clefs: ["bass"] }], bars: 14 });
const notes = (m) => [0, 1, 2, 3].map((k) => ({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}`, type: "quarter", dots: 0, step: "C", octave: 3 }));
let v = (await call("POST", `/api/versions/${made.version}/edits`, { ops: [...notes(0), ...notes(4), ...notes(13)] })).version;
v = (await call("POST", `/api/versions/${v}/edits`, { ops: [{ op: "multi-rest", measure: 1, to_measure: 3 }, { op: "multi-rest", measure: 5, to_measure: 12 }] })).version;
const piece = made.piece;

let failed = 0;
const check = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"} ${what}`); if (!ok) failed++; };
const signsOn = (page) => page.evaluate(() => document.querySelectorAll('use[href^="#E4E2"], use[*|href^="#E4E2"]').length);
const rests = (page) => page.evaluate(() => document.querySelectorAll("g.multiRest").length);
const stale = (page) => page.evaluate(() => document.querySelectorAll("[data-stale-walk]").length);

const context = await chromium.launchPersistentContext(profile, { channel: "msedge", viewport: { width: 1280, height: 800 } });
const page = context.pages()[0] ?? await context.newPage();
await context.addInitScript((t) => { localStorage.setItem("sheeets.token", t); }, token);
const open = async () => {
  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.reload();
  await page.waitForFunction(() => document.querySelectorAll("g.multiRest").length >= 2, null, { timeout: 60000 });
};

await open();
check(await signsOn(page) === 0 && await rests(page) >= 2, `default: both rests drawn as a bar (signs ${await signsOn(page)})`);
await page.waitForTimeout(3000);           // kept for next time

// What a device kept from the code before: its stamp is another, and its pages are marked.
const marked = await page.evaluate(async () => {
  localStorage.setItem("sheeets.drawn-by.2", "14.9");
  const db = await new Promise((ok, no) => { const r = indexedDB.open("sheeets-drawings", 1); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
  const tx = db.transaction("pages", "readwrite"), store = tx.objectStore("pages");
  const keys = await new Promise((ok) => { const r = store.getAllKeys(); r.onsuccess = () => ok(r.result); });
  for (const k of keys) {
    const p = await new Promise((ok) => { const r = store.get(k); r.onsuccess = () => ok(r.result); });
    p.svg = p.svg.replace("<svg", '<svg data-stale-walk="1"');
    store.put(p, k);
  }
  await new Promise((ok) => { tx.oncomplete = ok; });
  return keys.length;
});
check(marked > 0, `pages kept on the device: ${marked}`);

await page.reload();
await page.waitForFunction(() => document.querySelectorAll("g.multiRest").length >= 2, null, { timeout: 60000 });
const sawStale = await stale(page);
await page.waitForFunction(() => !document.querySelector("[data-stale-walk]"), null, { timeout: 60000 }).catch(() => {});
check(await stale(page) === 0, `pages from the code before drawn again (shown at first: ${sawStale})`);
check(await page.evaluate(() => localStorage.getItem("sheeets.drawn-by.2")) !== "14.9", "the device knows the code that draws now");

// The signs, chosen for every piece.
await call("PUT", "/api/viewer-settings/common", { restStyle: "signs" });
await open();
await page.waitForFunction(() => document.querySelectorAll('use[href^="#E4E2"], use[*|href^="#E4E2"]').length > 0, null, { timeout: 60000 }).catch(() => {});
check(await signsOn(page) > 0, `rest signs chosen: the rest of three drawn with signs (${await signsOn(page)})`);

await context.close();
console.log(failed ? `${failed} FAIL` : "all right");
process.exit(failed ? 1 : 0);
