// "Correct from reading N" walked on a duplicate of a piece, in Edge:
// the doubt selected before and after each press, what the server holds,
// and whether the offer comes back after an undo.  The duplicate is deleted
// at the end (pieces already on the server are never changed: CLAUDE.md).
//
//   node tools/fix-from-walk.mjs <base> <token-file> <piece> <doubt index> [--keep]
import { chromium } from "playwright-core";
import { readFileSync } from "node:fs";

const [base, tokenFile, source, doubtArg, ...rest] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
const doubt = Number(doubtArg);
const H = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
const api = async (method, path, body) => {
  const r = await fetch(base + path, { method, headers: H, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
  return r.status === 204 ? null : r.json();
};

const dup = await api("POST", `/api/pieces/${source}/duplicate`, {});
console.log("duplicate", dup.id, dup.title);
// AT=<version of the source>: the duplicate set back to its copy of that version (matched by when it was made)
if (process.env.AT) {
  const list = async (id) => { const v = await api("GET", `/api/pieces/${id}/versions`); return Array.isArray(v) ? v : v.versions; };
  const want = (await list(source)).find((v) => v.id === process.env.AT);
  const copy = want && (await list(dup.id)).find((v) => Math.abs(v.created - want.created) < 0.01);
  if (!copy) throw new Error("no copy of that version in the duplicate");
  await api("PUT", `/api/pieces/${dup.id}`, { current_version_id: copy.id, previous: dup.current_version_id });
  console.log("duplicate set back to", copy.id);
}
let shot = 0;
const browser = await chromium.launch({ channel: "msedge", headless: !process.env.HEADED });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  // LOCAL=<web dir>: the app from a local build (`npm run build`), the API still the server's
  if (process.env.LOCAL) {
    const { readFile } = await import("node:fs/promises");
    const types = { js: "text/javascript", css: "text/css", wasm: "application/wasm", svg: "image/svg+xml", png: "image/png", json: "application/json", html: "text/html", ttf: "font/ttf", woff2: "font/woff2", zip: "application/zip", whl: "application/zip", py: "text/plain", txt: "text/plain" };
    await page.route((url) => url.origin === new URL(base).origin && !url.pathname.startsWith("/api/"), async (route) => {
      const path = new URL(route.request().url()).pathname;
      const file = path === "/" ? "index.html" : path.slice(1);
      try { await route.fulfill({ body: await readFile(`${process.env.LOCAL}/${file}`), contentType: types[file.split(".").pop()] ?? "application/octet-stream" }); }
      catch { await route.continue(); }
    });
  }
  await page.addInitScript(([t, here]) => { localStorage.setItem("sheeets.token", t); if (here) localStorage.setItem("sheeets.pictures", "here"); }, [token, !!process.env.HERE]);
  page.on("crash", () => console.log("PAGE CRASHED"));
  page.on("console", (m) => { if (m.type() === "error") console.log("console:", m.text().slice(0, 200)); });
  const where = async (what) => {
    const s = await page.evaluate(() => ({
      selectedRow: document.querySelector("[data-doubt].selected")?.getAttribute("data-doubt") ?? null,
      shown: [...document.querySelectorAll("[data-bar-doubt]")].map((e) => e.getAttribute("data-bar-doubt")),
      fixFrom: [...document.querySelectorAll("[data-fix]")].map((e) => e.getAttribute("data-fix")),
      answers: [...document.querySelectorAll("[data-answer]")].map((e) => e.getAttribute("data-answer") + (e.getAttribute("aria-pressed") === "true" ? "*" : "")),
      editing: !!document.querySelector(".edit-strip"),
      hash: location.hash,
    }));
    const v = await api("GET", `/api/pieces/${dup.id}`);
    const row = await api("GET", `/api/versions/${v.current_version_id}`);
    const states = row.doubts.filter((d) => d.measure === row.doubts.find((x) => x.index === doubt)?.measure).map((d) => `${d.index}:${d.state}`);
    console.log(what.padEnd(28), JSON.stringify(s), "server", v.current_version_id, states.join(" "));
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${String(++shot).padStart(2, "0")}-${what.replace(/\W+/g, "-")}.png` });
  };
  await page.goto(`${base}/#/piece/${dup.id}/check/${doubt}`);
  await page.waitForSelector(`[data-bar-doubt="${doubt}"]`, { timeout: 60000 });
  await page.waitForTimeout(2500);
  await where("opened");
  await page.click(`[data-bar-doubt="${doubt}"] [data-answer="wrong"]`);
  await page.waitForTimeout(1500);
  await where("reading is wrong");
  const from = page.locator(`[data-fix]:not([data-fix="file"])`).first();
  const before = (await api("GET", `/api/pieces/${dup.id}`)).current_version_id;
  await from.click();
  const settled = async (test) => { for (let i = 0; i < 60; i++) { if (await test()) return; await page.waitForTimeout(500); } throw new Error("never settled"); };
  await settled(async () => (await api("GET", `/api/pieces/${dup.id}`)).current_version_id !== before && await page.locator(".edit-strip").count() > 0);
  await page.waitForTimeout(1500);
  await where("correct from reading N");
  if (rest.includes("--undo")) {
    // Check's own undo (the button in its strip), as the owner did: not the editor's
    await settled(async () => await page.locator("button", { hasText: /^\s*Undo\s*$/ }).first().isEnabled());
    await page.locator("button", { hasText: /^\s*Undo\s*$/ }).first().click();
    await settled(async () => (await api("GET", `/api/pieces/${dup.id}`)).current_version_id === before);
    await page.waitForTimeout(2000);
    await where("undo");
    // Stop correcting, as the owner would after an undo, then "Reading is wrong" again: is the offer back?
    await page.locator("button", { hasText: "Stop correcting" }).first().click();
    await page.waitForTimeout(2500);
    await where("stopped correcting");
    const wrong = page.locator(`[data-bar-doubt="${doubt}"] [data-answer="wrong"]`);
    if ((await wrong.getAttribute("aria-pressed")) !== "true") await wrong.click();
    await page.waitForTimeout(1500);
    await where("reading is wrong again");
    const fb = await api("GET", `/api/pieces/${dup.id}/feedback`);
    console.log("server's changes now:", JSON.stringify((fb.changes ?? []).map((c) => `${c.part}:${c.old}->${c.new}`)), "for", fb.version_id);
  }
} finally {
  await browser.close();
  if (!rest.includes("--keep")) { await api("DELETE", `/api/pieces/${dup.id}`); console.log("deleted", dup.id); }
}
