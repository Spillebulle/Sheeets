// Every dropdown of the app opened and photographed, in both themes and at
// phone, tablet and desktop size, and its list measured: whole on the screen,
// over or under its box, as wide as it, and closed by a press beside it.
// Makes a piece and a set list of its own: point it at a local server.
// node tools/dropdown-look.mjs <base-url> <token-file> <out-dir>
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const post = async (path, body) => (await fetch(base + path, { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: JSON.stringify(body) })).json();
const { piece } = await post("/api/pieces/new", { title: "Dropdown look", instruments: [{ name: "Marimba", clefs: ["treble"] }, { name: "Vibraphone", clefs: ["treble"] }], bars: 8 });
await post("/api/setlists", { name: "An evening with a rather long name for a set list" });

const seed = ([token]) => {
  localStorage.setItem("sheeets.token", token);
  localStorage.setItem("sheeets.midiout", JSON.stringify({ port: "loopMIDI Port", live: false, score: true, alsoHere: false, offset: 0, programs: true, channel: 1 }));
  localStorage.setItem("sheeets.variants", JSON.stringify({ list: [{ id: "v1", name: "Marimba, warm and far", base: "marimba", volume: -3, pan: -0.2, tune: 0, a4: 442, transpose: 0,
    curve: "soft", fixed: 100, attack: 0.04, decay: 0.3, sustain: 1, release: null, bright: 0.7, muted: [], room: 0.35 }], live: {}, score: { marimba: "v:v1" } }));
  const output = { id: "o1", name: "loopMIDI Port", manufacturer: "", state: "connected", connection: "open", type: "output", send() {} };
  navigator.requestMIDIAccess = async () => ({ inputs: new Map(), outputs: new Map([["o1", output]]), onstatechange: null, sysexEnabled: true });
};
let wrong = 0, seen = 0;
const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });
for (const [size, width, height, touch] of [["wide", 1440, 900, false], ["tablet", 800, 1280, true], ["phone", 390, 844, true]]) for (const scheme of ["dark", "light"]) {
  const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme, hasTouch: touch, isMobile: touch });
  await context.addInitScript(seed, [token]);
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.on("pageerror", (e) => { wrong++; console.log("pageerror", e.message); });
  const press = (l) => (touch ? l.tap() : l.click());
  /** All that are in sight now. */
  async function each(where) {
    const written = () => page.evaluate(() => document.querySelectorAll(".spot.desk-row.seen .ink:not(.off) #m-0-4 g.note").length);          // (in the bar pressed: the tap that chose bar 2 wrote a note there, drawn when it is drawn)
    const all = page.locator(".dropdown:visible"), n = await all.count();
    if (!n) { wrong++; console.log("NONE", where, size, scheme); }
    for (let k = 0; k < n; k++) {
      const box = all.nth(k);
      if (await box.isDisabled()) continue;
      await box.scrollIntoViewIfNeeded();
      await press(box);
      await page.waitForSelector(".dropdown-sheet .panel");
      await page.waitForTimeout(250);
      const at = await page.evaluate(() => {
        const b = document.querySelector(".dropdown.open").getBoundingClientRect(), p = document.querySelector(".dropdown-sheet .panel").getBoundingClientRect();
        const cut = [...document.querySelectorAll(".dropdown-sheet .words")].filter((w) => w.scrollWidth > w.clientWidth + 1).length;
        return { box: b.toJSON(), list: p.toJSON(), cut, name: document.querySelector(".dropdown.open").textContent.trim(), choices: document.querySelectorAll(".dropdown-sheet [role=option]").length,
          sideways: document.documentElement.scrollWidth > innerWidth + 1, w: innerWidth, h: innerHeight };
      });
      const { box: b, list: l } = at, bad = [];
      if (l.left < 0 || l.top < 0 || l.right > at.w + 0.5 || l.bottom > at.h + 0.5) bad.push("off the screen");
      if (Math.min(Math.abs(l.top - b.bottom - 4), Math.abs(b.top - l.bottom - 4)) > 1) bad.push("not 4 px from its box");
      if (Math.min(Math.abs(l.left - b.left), Math.abs(l.right - b.right)) > 1) bad.push("not in line with its box");
      if (l.width < b.width - 1) bad.push("narrower than its box");
      if (at.cut) bad.push(`${at.cut} choices cut off`);
      if (at.sideways) bad.push("the page scrolls sideways");
      seen++;
      await page.screenshot({ path: `${out}/${where}-${k}-${size}-${scheme}.png` });
      // (beside it, over the music where there is any: in Edit that would write)
      const notes = await written(), bar = await page.evaluate(() => { const r = document.querySelector(".spot.desk-row.seen .ink:not(.off) #m-0-4 g.staff")?.getBoundingClientRect(); return r ? [r.x + r.width / 2, r.y + r.height / 2] : null; });
      const on = bar && !(bar[0] > l.left && bar[0] < l.right && bar[1] > l.top && bar[1] < l.bottom) ? bar : [2, 2];
      if (touch) await page.touchscreen.tap(...on); else await page.mouse.click(...on);
      await page.waitForTimeout(400);
      if ((await written()) !== notes) bad.push("the press reached the music");
      if (await page.locator(".dropdown-sheet").count()) bad.push("not closed by a press beside it");
      if (bad.length) { wrong++; console.log("WRONG", where, k, size, scheme, `"${at.name}"`, bad.join("; "), JSON.stringify([b.left, b.top, b.width, b.height, l.left, l.top, l.width, l.height].map(Math.round))); }
    }
  }
  const go = async (hash) => { await page.goto(`${base}/#/${hash}`); await page.waitForTimeout(1500); };
  const step = async (name, work) => { try { await work(); } catch (e) { wrong++; console.log("FAILED", name, size, scheme, String(e.message).split("\n")[0]); await page.screenshot({ path: `${out}/failed-${name}-${size}-${scheme}.png` }); } };
  await step("library", async () => { await go("library"); await press(page.locator(`[data-piece="${piece}"] .fold`)); await page.waitForTimeout(1200); await each("library"); });
  await step("new", async () => { await go("new"); await each("new"); });
  await step("settings", async () => {
    await go("settings");
    const ids = await page.locator("[role=tab]:visible").evaluateAll((all) => all.map((t) => t.id));
    for (let k = 0; k < ids.length; k++) {
      const tab = page.locator(`[id="${ids[k]}"]`);
      if (!(await tab.isVisible())) continue;
      await press(tab); await page.waitForTimeout(300); if (await page.locator(".dropdown:visible").count()) await each(`settings${k}`); }
  });
  await step("instruments", async () => {
    await go("instruments");
    for (const name of [/^edit$/i, /keyboard|midi/i]) { await press(page.getByRole("tab", { name }).first()); await page.waitForTimeout(600);
      const connect = page.getByRole("button", { name: /^connect.*midi/i }); if (await connect.count()) { await press(connect.first()); await page.waitForTimeout(500); }
      await each(`instruments-${name.source.replace(/\W/g, "").slice(0, 6)}`); }
  });
  await step("play", async () => {
    await go(`piece/${piece}/play`); await page.waitForTimeout(1500);
    await press(page.locator(".spot.seen .page").first());
    await page.waitForTimeout(500); await press(page.locator("[data-keys-open]:visible").first()); await page.waitForTimeout(1500); await each("play-keys");
  });
  if (size !== "wide") await step("listen", async () => {
    await go("library"); await go(`piece/${piece}/play`); await page.waitForTimeout(1500);
    await press(page.locator(".spot.seen .page").first());
    await page.waitForTimeout(500); await press(page.locator("[data-listen-start]:visible").first()); await page.waitForTimeout(1500);
    const more = page.locator('[aria-label="How fast, and the rest"]:visible'); if (await more.count()) { await press(more); await page.waitForTimeout(300); }
    await press(page.locator('[data-listen] [aria-label="Instruments"]')); await page.waitForTimeout(1000); await each("listen");
  });
  await step("edit", async () => {
    await go(`piece/${piece}/edit`);
    await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure"); await page.waitForTimeout(800);
    const b = await page.locator(".spot.desk-row .ink:not(.off) #m-0-2 g.staff").first().boundingBox();
    if (touch) await page.touchscreen.tap(b.x + b.width / 2, b.y + b.height / 2); else await page.mouse.click(b.x + b.width / 2, b.y + b.height / 2);
    if (!(await page.locator('.tab.on[data-tab="bars"]').count())) await press(page.locator('.tab[data-tab="bars"]'));
    await press(page.locator('[data-tool="clef"]')); await page.waitForSelector('.dropdown[data-ask="clef"]'); await each("edit-clef");
    await page.keyboard.press("Escape");
    if (size === "wide") {                     // (the panel beside the music: the words of the bar)
      await press(page.locator('[data-side-button="bar"]:visible').first()); await page.waitForTimeout(600); await each("edit-words"); await press(page.locator('[data-side-button="bar"]:visible').first());
    }
    await press(page.locator("[data-record-button]").first()); await page.waitForTimeout(800);
    if (size !== "phone") await each("edit-record");          // (folded away on a phone)
  });
  await context.close();
}
await browser.close();
console.log(`${seen} lists opened, ${wrong} faults`);
process.exit(wrong ? 1 : 0);
