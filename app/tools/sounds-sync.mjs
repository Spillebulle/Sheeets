// Two devices of one account against a LOCAL server (never the owner's): the
// first brings sample libraries in and they are sent to the server; the
// second, with nothing kept, lists them, plays one (its recordings fetched
// then), and deletes one, which the first then loses too.
// node tools/sounds-sync.mjs <server url> <token file> <sfz set folder> <plain recordings folder> <out dir>
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, sfz, raw, out] = process.argv.slice(2);
if (!/^http:\/\/(127\.0\.0\.1|localhost):/.test(base)) throw new Error("A local server only.");
mkdirSync(out, { recursive: true });
const token = readFileSync(tokenFile, "utf8").trim();
const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });
const api = async (path, init = {}) => (await fetch(base + path, { ...init, headers: { Authorization: `Bearer ${token}`, ...init.headers } }));

// start clean: the account's sets on this local server deleted
for (const s of (await (await api("/api/sounds")).json()).sets) await api(`/api/sounds/sets/${s.id}`, { method: "DELETE" });

async function device(name) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 860 } });
  await context.addInitScript((t) => { localStorage.setItem("sheeets.token", t); navigator.requestMIDIAccess = async () => { throw Object.assign(new Error("off"), { name: "NotAllowedError" }); }; }, token);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", name, e.message));
  page.on("console", (m) => { if (m.type() === "error") console.log("console", name, m.text()); });
  const fetched = [];
  page.on("request", (r) => { if (r.url().includes("/api/sounds/")) fetched.push(`${r.method()} ${new URL(r.url()).pathname.slice(0, 40)}`); });
  await page.goto(`${base}/#/instruments`);
  await page.waitForSelector("[data-instrument]", { timeout: 20000 });
  await page.waitForTimeout(1500);
  return { page, context, fetched };
}

const brought = (page) => page.evaluate(() => [...document.querySelectorAll("[data-instrument]")].map((b) => b.getAttribute("data-instrument")).filter((k) => k.startsWith("imp:")));

// the first device brings both in
const a = await device("A");
await a.page.click("[data-bring]");
await a.page.setInputFiles("[data-bring-in] input[webkitdirectory]", sfz);
await a.page.waitForSelector("[data-bring-found]");
await a.page.click("[data-bring-found] .btn.primary");
await a.page.waitForSelector("[data-kept-set]");
await a.page.setInputFiles("[data-bring-in] input[webkitdirectory]", raw);
await a.page.waitForSelector("[data-raw-rows]");
await a.page.click("[data-bring-found] .btn.primary");
const t0 = Date.now();
await a.page.waitForFunction(() => document.querySelectorAll("[data-kept-set]").length === 2 && !document.body.textContent.includes("not on the server yet")
  && document.body.textContent.includes("on the server, of"), null, { timeout: 60000 }).catch(async (e) => { console.log(a.fetched, await a.page.evaluate(() => document.querySelector("[data-bring-in]").textContent)); throw e; });
console.log("A sent both in", Date.now() - t0, "ms;", a.fetched.filter((f) => f.startsWith("PUT /api/sounds/files")).length, "file pieces");
await a.page.screenshot({ path: `${out}/a-sent.png` });
const listed = (await (await api("/api/sounds")).json());
console.log("server lists", listed.sets.map((s) => `${s.name} ${s.bytes} B`), "account holds", listed.bytes, "of", listed.limit);

// the second device, nothing kept: lists them, plays one
const b = await device("B");
await b.page.waitForFunction(() => [...document.querySelectorAll("[data-instrument]")].some((x) => x.getAttribute("data-instrument").startsWith("imp:")), null, { timeout: 20000 });
const keys = await brought(b.page);
console.log("B lists", keys.length, "brought-in instruments; fetched so far:", b.fetched.filter((f) => f.startsWith("GET /api/sounds/files")).length, "files");
const t1 = Date.now();
await b.page.click(`[data-instrument="${keys[0]}"]`);
await b.page.waitForFunction(() => !document.body.textContent.includes("Loading"), null, { timeout: 30000 }).catch(() => {});
await b.page.waitForTimeout(500);
const lostText = await b.page.evaluate(() => document.querySelector('[role="alert"]')?.textContent ?? "");
console.log("B played", keys[0], "after", Date.now() - t1, "ms; files fetched", b.fetched.filter((f) => f.startsWith("GET /api/sounds/files")).length, "alert:", JSON.stringify(lostText));
await b.page.screenshot({ path: `${out}/b-played.png` });
// a second visit fetches nothing again
await b.page.reload();
await b.page.waitForSelector("[data-instrument]");
const before = b.fetched.length;
await b.page.waitForTimeout(1500);
await b.page.click(`[data-instrument="${keys[0]}"]`);
await b.page.waitForTimeout(1500);
console.log("B again: sound requests", b.fetched.slice(before));

// the second deletes the plain recordings; the first loses them at its next visit
await b.page.click("[data-bring]");
await b.page.waitForSelector("[data-kept-set]");
await b.page.click('[data-kept-set="Raw bells"] .btn');
await b.page.waitForFunction(() => document.querySelectorAll("[data-kept-set]").length === 1, null, { timeout: 10000 });
await a.page.reload();
await a.page.waitForSelector("[data-instrument]");
await a.page.waitForTimeout(3000);
console.log("A after B deleted:", await brought(a.page));
await browser.close();
