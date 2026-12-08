// Play, the piece screen's stand, from start to finish in a real browser, with a picture at each
// step and a line per check: for looking at, and for knowing nothing fell
// off.  It writes markings and saves an edit, so point it at a local server
// holding made-up pieces.
//
// node tools/view-walk.mjs <base-url> <token-file> <out-dir> <piece> <piece-with-scan> <setlist>
//                          [<worker-token-file> <scan.pdf> <reading.musicxml>]
//
// <piece>: an imported piece of at least three pages.  <piece-with-scan>: one
// with a scan and a reading.  <setlist>: a set list of three pieces, the
// second with a scan.  With the last three, a scan of three pages is uploaded
// and left unread, played from, and then given that reading as a worker would.
// The viewer's settings on the server are put back to the built-in ones.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, piece, scanned, setlist, workerFile, pdf, musicxml] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
let failed = 0, step = 0;
const check = (name, ok, more = "") => { if (!ok) failed++; console.log(`${ok ? "ok  " : "FAIL"} ${name}${more ? ` | ${more}` : ""}`); };
const api = async (path) => (await fetch(base + path, { headers: { Authorization: `Bearer ${token}` } })).json();
const put = (path, body) => fetch(base + path, { method: "PUT", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: JSON.stringify(body) });
// The viewer's settings are kept on the server: every run starts from the built-in ones.
async function plainSettings() {
  const held = await api("/api/viewer-settings");
  await put("/api/viewer-settings/common", {});
  for (const id of Object.keys(held.setlists)) await put(`/api/viewer-settings/setlist/${id}`, {});
  for (const id of Object.keys(held.pieces)) await put(`/api/viewer-settings/piece/${id}`, {});
}
await plainSettings();

// Start from clean pages: what an earlier run drew is taken off (it stays in the table, removed).
for (const id of [piece, scanned]) {
  const held = await api(`/api/pieces/${id}/annotations`);
  await fetch(`${base}/api/pieces/${id}/annotations`, { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ ops: held.added.map((m) => ({ op: "remove", id: m.id })) }) });
}

async function context(options) {
  const made = await browser.newContext(options);
  await made.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  const page = await made.newPage();
  page.on("pageerror", (e) => { failed++; console.log("FAIL pageerror", e.message); });
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|ERR_INTERNET_DISCONNECTED/.test(m.text())) console.log("console", m.text()); });
  return { made, page };
}

/** The settings' tab that holds a setting opened, where it is not open:
 *  each tab names its settings (`data-tab-keys`), and the tab last open is
 *  remembered on the device. */
async function reveal(page, key, within = "") {
  const tab = page.locator(`${within} [role=tab][data-tab-keys~="${key}"]`).first();
  if (!(await tab.count()) || (await tab.getAttribute("aria-selected")) === "true") return;
  await tab.click();
  await page.waitForTimeout(100);
}

/** One setting's row set to a value: a list's entry or a segment by its name,
 *  or a toggle to true or false (pressed only where it is not so already). */
async function choose(row, label) {
  const toggle = row.getByRole("switch");
  if (typeof label === "boolean") {
    if ((await toggle.getAttribute("aria-checked")) !== String(label)) await toggle.click();
    return;
  }
  const list = row.locator("select");
  if (await list.count()) await list.selectOption({ label });
  else await row.getByRole("button", { name: label, exact: true }).click();
}

function tools(page) {
  const viewer = page.locator(".viewer");
  const shot = async (name) => {
    await page.waitForTimeout(350);
    const path = `${out}/${String(++step).padStart(2, "0")}-${name}.png`;
    await page.screenshot({ path });
    console.log("     ", path);
  };
  const at = async () => Number(await viewer.getAttribute("data-leaf"));
  const where = () => viewer.getAttribute("data-where");
  const count = (selector) => page.locator(`.spot.seen ${selector}`).count();
  const marks = () => count(".marks [data-id]");
  const paper = async (n = 0) => page.locator(".spot.seen .paper").nth(n).boundingBox();
  const open = async (hash) => {
    // the same address again is no navigation at all, so the page is loaded afresh
    if (page.url() === `${base}/#/${hash}`) await page.reload(); else await page.goto(`${base}/#/${hash}`);
    await page.waitForSelector(".piece .spot.seen");
    await shown();
  };
  // Every page seen is drawn: the reading's (a .page with something drawn) or
  // the original's (a canvas with its picture).
  const shown = () => page.waitForFunction(() => {
    const seen = [...document.querySelectorAll(".spot.seen .paper")];
    return (seen.length > 0 || !!document.querySelector(".spot.seen .between")) && seen.every((p) => (p.matches(".page") && p.dataset.drawn !== "0") || (p.querySelector("canvas")?.width > 300 && !p.querySelector(".wait")))
      && !document.querySelector(".spot.seen .paper.waiting");
  }, null, { timeout: 30000 });
  const tool = (label) => page.locator(`.tray [aria-label="${label}"]`);
  const drag = async (x1, y1, x2, y2, steps = 12) => {
    await page.mouse.move(x1, y1); await page.mouse.down();
    await page.mouse.move(x2, y2, { steps }); await page.mouse.up();
  };
  const settled = async () => {
    await page.waitForFunction(() => document.querySelector(".viewer")?.getAttribute("data-waiting") === "0", null, { timeout: 8000 });
    await page.waitForTimeout(150);
  };
  const bar = async (touch = false) => {
    if (await page.locator(".viewer .bar").count()) return;
    const size = page.viewportSize();
    if (touch) await page.touchscreen.tap(size.width / 2, size.height / 2); else await page.mouse.click(size.width / 2, size.height / 2);
    await page.waitForSelector(".viewer .bar");
  };
  // the settings panel inside the viewer: one row a setting, one button a
  // value, or a toggle (given true or false) for a setting that is yes or no
  const row = (key) => page.locator(`.sheet [data-setting="${key}"]`);
  const setting = async (key, label) => {
    await reveal(page, key, ".sheet");
    await choose(row(key), label);
    await page.waitForTimeout(300);
  };
  const level = async (name) => { await page.locator(".sheet .levels button", { hasText: name }).click(); await page.waitForTimeout(150); };
  const settings = async (touch = false) => { await bar(touch); await page.locator('[aria-label="View settings"]').click(); await page.waitForSelector(".sheet [role=tab]"); await reveal(page, "paper", ".sheet"); };
  const shut = () => page.locator('.sheet [aria-label="Close this panel"]').click();
  const data = (name) => viewer.getAttribute(`data-${name}`);
  return { viewer, shot, bar, at, where, count, marks, paper, open, shown, tool, drag, settled, row, setting, level, settings, shut, data };
}

// ---------------------------------------------------------------- a desktop, with a mouse
{
  const { made, page } = await context({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
  const t = tools(page);
  await page.evaluate(() => 0);
  await t.open(`piece/${piece}/play`);
  await page.evaluate(() => { for (const k of Object.keys(localStorage)) if (k.startsWith("sheeets.view")) localStorage.removeItem(k); });
  await t.open(`piece/${piece}/play`);
  await t.shot("open-two-pages");
  check("landscape shows two pages side by side", (await t.count(".paper")) === 2, await t.where());

  // turning: a key, a tap at the right, a swipe, and back
  const first = await t.at();
  await page.keyboard.press("PageDown");
  check("PageDown turns", (await t.at()) > first, await t.where());
  await page.keyboard.press("PageUp");
  check("PageUp turns back", (await t.at()) === first);
  await page.mouse.click(1400, 450);
  check("a tap at the right edge turns", (await t.at()) > first);
  await page.mouse.click(40, 450);
  check("a tap at the left edge turns back", (await t.at()) === first);
  await t.drag(900, 450, 500, 460, 4);
  check("a swipe to the left turns", (await t.at()) > first);
  await page.keyboard.press("Home");
  check("Home goes to the start", (await t.at()) === 0);
  await page.keyboard.press("ArrowRight"); await page.keyboard.press("ArrowLeft"); await page.keyboard.press(" ");
  check("arrows and space turn too", (await t.at()) > 0);
  await page.keyboard.press("Home");
  check("the bar hides after a turn", (await page.locator(".viewer .bar").count()) === 0);
  await page.mouse.click(720, 450);
  check("a tap in the middle shows the bar", (await page.locator(".viewer .bar").count()) === 1);

  // one page, so that what is drawn is easy to find again
  await page.locator('[aria-label="View settings"]').click();
  await t.shot("view-settings");
  await t.setting("profile", "A4");     // the same page whatever the window: what is counted below is on it
  await t.setting("two", false);
  await page.waitForFunction(() => document.querySelector(".viewer").dataset.print.startsWith("page"), null, { timeout: 10000 });
  await page.waitForFunction(() => document.querySelectorAll(".paper").length === 1, null, { timeout: 10000 }).catch(() => {});
  await t.shut();
  check("one page at a time when asked", (await t.count(".paper")) === 1, await t.where());

  // go to a bar
  await page.keyboard.press("g");
  await page.locator(".goto input").nth(1).fill("100");
  await page.locator(".goto button[type=submit]").click();
  check("go to bar 100 lands on its page", /Page 2 /.test(await t.where()), await t.where());
  await page.keyboard.press("Home");

  // markings
  await t.bar();
  await page.locator('[aria-label="Write on the page"]').click();
  await page.waitForTimeout(400);              // the page makes room for the tools
  const box = await t.paper();
  const X = (f) => box.x + box.width * f, Y = (f) => box.y + box.width * f;
  await t.drag(X(0.2), Y(0.3), X(0.45), Y(0.33));
  check("a pen stroke is drawn", (await t.count(".marks path.pen")) === 1);

  await t.tool("Stamps").click();
  await page.locator(".picker .tabs button", { hasText: "Articulation" }).click();
  await t.shot("stamp-picker");
  await page.locator('.picker [data-stamp="accent"]').click();
  await page.mouse.click(X(0.6), Y(0.27));
  check("a stamp is placed", (await t.count('.marks g.stamp[data-stamp="accent"]')) === 1);
  check("the stamp is one tap away afterwards", (await page.locator('.tray [data-recent="accent"]').count()) === 1);
  const staff = (await api(`/api/versions/${(await api(`/api/pieces/${piece}`)).current_version_id}/view/page`)).unit * box.width;
  const accent = await page.locator('.spot.seen .marks g.stamp[data-stamp="accent"]').boundingBox();
  check("a stamp is sized to the staff it is put on", Math.abs(accent.width - 0.339 * staff) < 2, `accent ${accent.width.toFixed(1)} px, staff ${staff.toFixed(1)} px`);

  // a note stamped on a line
  await t.tool("Stamps").click();
  await page.locator(".picker .tabs button", { hasText: "Notes" }).click();
  await page.locator('.picker [data-stamp="note-quarter"]').click();
  await page.mouse.click(X(0.75), Y(0.3));
  check("a single note is stamped", (await t.count('.marks g.stamp[data-stamp="note-quarter"]')) === 1);

  // a hairpin dragged from its start to its end, then taken by its end
  await t.tool("Stamps").click();
  await page.locator(".picker .tabs button", { hasText: "Lines" }).click();
  await t.shot("stamp-lines");
  await page.locator('.picker [data-stamp="cresc"]').click();
  await t.drag(X(0.2), Y(0.36), X(0.4), Y(0.36));
  const span = page.locator('.spot.seen .marks path.span[data-stamp="cresc"]');
  check("a crescendo is dragged from start to end", (await span.count()) === 1);
  let wide = (await span.boundingBox()).width;
  check("it is as long as the drag", Math.abs(wide - box.width * 0.2) < 6, `${wide.toFixed(0)} px for a drag of ${(box.width * 0.2).toFixed(0)}`);
  check("its two ends can be taken", (await t.count(".marks [data-handle]")) === 2);
  await t.shot("hairpin");
  await t.drag(X(0.4), Y(0.36), X(0.52), Y(0.37));
  const longer = (await span.boundingBox()).width;
  check("its end is moved afterwards", Math.abs(longer - box.width * 0.32) < 6, `${longer.toFixed(0)} px`);
  await t.tool("Undo").click();
  check("undo puts the end back", Math.abs((await span.boundingBox()).width - wide) < 3);
  await t.tool("Undo").click();
  check("undo again takes the hairpin off", (await span.count()) === 0);
  await t.tool("Redo").click(); await t.tool("Redo").click();
  check("redo twice brings back the longer hairpin", (await span.count()) === 1 && Math.abs((await span.boundingBox()).width - longer) < 3);

  // select, move, resize
  await t.tool("Select and move").click();
  const before = await page.locator('.spot.seen .marks g.stamp[data-stamp="accent"]').boundingBox();
  await t.drag(X(0.6), Y(0.27), X(0.65), Y(0.25));
  const moved = await page.locator('.spot.seen .marks g.stamp[data-stamp="accent"]').boundingBox();
  check("a stamp is moved", Math.abs(moved.x - before.x - box.width * 0.05) < 3, `${(moved.x - before.x).toFixed(0)} px`);
  await t.tool("Make it larger").click();
  const larger = await page.locator('.spot.seen .marks g.stamp[data-stamp="accent"]').boundingBox();
  check("a stamp is made larger", larger.width > moved.width * 1.15);
  const corner = await page.locator('.spot.seen .marks [data-handle="size"]').boundingBox();
  await t.drag(corner.x + corner.width / 2, corner.y + corner.height / 2, corner.x + 30, corner.y + 30);
  const dragged = await page.locator('.spot.seen .marks g.stamp[data-stamp="accent"]').boundingBox();
  check("and resized by its corner", dragged.width > larger.width * 1.2, `${larger.width.toFixed(0)} to ${dragged.width.toFixed(0)} px`);

  // text
  await t.tool("Text").click();
  await page.mouse.click(X(0.3), Y(0.5));
  await page.keyboard.type("watch!");
  await page.keyboard.press("Enter");
  check("a text note is written", (await page.locator(".spot.seen .marks text.note").textContent())?.trim() === "watch!");

  // highlighter, eraser
  await t.tool("Highlighter").click();
  await t.drag(X(0.1), Y(0.6), X(0.5), Y(0.6));
  check("a highlight is drawn", (await t.count(".marks path.highlighter")) === 1);
  await t.shot("marked");
  await t.tool("Eraser").click();
  await t.drag(X(0.3), Y(0.56), X(0.3), Y(0.64));
  check("the eraser takes the stroke it crosses", (await t.count(".marks path.highlighter")) === 0);
  await t.tool("Undo").click();
  check("and undo brings it back", (await t.count(".marks path.highlighter")) === 1);

  // layers
  const drawn = await t.marks();
  await t.tool("Layers").click();
  await page.locator('.sheet [aria-label="Hide My markings"]').click();
  check("a hidden layer is not drawn", (await t.marks()) === 0);
  await t.shot("layers");
  await page.locator('.sheet [aria-label="Show My markings"]').click();
  check("and is drawn again when shown", (await t.marks()) === drawn, `${drawn} markings`);
  await page.locator('.sheet [aria-label="Close this panel"]').click();

  await page.locator(".tray button", { hasText: "Done" }).click();
  await t.settled();
  await page.reload();
  await t.shown();
  await page.waitForTimeout(600);
  check("everything is still there after a reload", (await t.marks()) === drawn, `${await t.marks()} of ${drawn}`);
  check("and the viewer came back to the same page, one page at a time", (await t.count(".paper")) === 1 && /Page 1 /.test(await t.where()));

  // an edit in Edit: a bar put in before everything marked, saved by itself
  const old = (await api(`/api/pieces/${piece}`)).current_version_id;
  await page.goto(`${base}/#/piece/${piece}/edit`);
  const desk = ".spot.desk-row .ink:not(.off)";
  await page.waitForSelector(`${desk} g.measure`);
  await page.locator(`${desk} #m-0-0 g.note .notehead`).first().click();
  await page.locator('[data-side-button="bar"]').click();
  await page.locator("button", { hasText: "Empty bar after" }).click();
  await page.waitForTimeout(500);
  await page.keyboard.press("Alt+Shift+Digit1");                 // a change of mode sends what is unsent
  await page.waitForSelector('.piece[data-unsent="0"][data-save-line="Saved"]', { timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(1500);
  const fresh = (await api(`/api/pieces/${piece}`)).current_version_id;
  check("the editor saved a new version", fresh !== old);
  const held = await api(`/api/pieces/${piece}/annotations?version=${fresh}`);
  check("no marking was lost by the edit", held.added.length === drawn, `${held.added.length} of ${drawn}`);
  check("the bars after the new one moved by one", held.maps[old]?.[1] === 2 && held.maps[old]?.[10] === 11, JSON.stringify(held.maps[old]?.slice(0, 4)));
  await page.keyboard.press("Alt+Shift+Digit1");                // (Edit's bar and the stand's both carry the mode buttons)
  await t.shown();
  await page.waitForTimeout(700);
  check("Play comes back, and the markings are on the new version", (await t.marks()) === drawn, `${await t.marks()} of ${drawn}`);
  await t.shot("after-an-edit");

  // the same markings at another print size
  await t.settings();
  await reveal(page, "print", ".sheet");
  await t.row("print").locator("input").fill("140");     // what was "Large"; the slider sends it 350 ms after the last key
  await page.waitForTimeout(900);
  check("large print keeps the markings with their bars", (await t.marks()) > 0, `${await t.marks()} on this page; ${await t.where()}`);
  await t.shot("large-print");
  await t.row("print").locator("input").fill("100");
  await page.waitForTimeout(600);
  await t.setting("paper", "Night");
  await t.shot("night-paper");
  await t.setting("paper", "Warm");
  await t.shot("warm-paper");
  await t.setting("paper", "White");
  await t.setting("fit", "Page width");
  await page.waitForTimeout(400);
  await t.shot("page-width");
  const top = () => page.locator("[data-scroll-box]").evaluate((el) => el.scrollTop);
  await page.locator('.sheet [aria-label="Close this panel"]').click();
  await page.keyboard.press("PageDown");
  check("a page as wide as the screen is read a screenful at a time", (await top()) > 100 && /Page 1 /.test(await t.where()), `scrolled ${await top()}`);
  await t.settings();
  await t.setting("fit", "Whole page");
  await page.keyboard.press("Home");
  await t.setting("step", "Part of a page");
  check("while the amount is being set, a line shows where the cut falls", (await page.locator(".fold.trying").count()) === 1);
  const cutAt = async () => Number(await t.data("fold"));
  const middle = await cutAt();
  check("half a page is cut near the middle, between two lines of music", Math.abs(middle - 0.5) <= 0.12, `at ${middle}`);
  await t.row("part").locator("input").fill("30");
  await page.waitForTimeout(300);
  const high = await cutAt();
  check("30% of the page is cut higher, still within reach of a gap", high < middle && Math.abs(high - 0.3) <= 0.12, `at ${high}`);
  await t.shot("part-turn-30");
  await t.setting("snap", false);
  check("told to cut exactly there, it does", (await cutAt()) === 0.3, `at ${await cutAt()}`);
  await t.setting("snap", true);
  await t.row("part").locator("input").fill("50");
  await page.waitForTimeout(300);
  await t.shut();
  await page.keyboard.press("PageDown");
  check("a half-page turn shows the top of the next page first", (await t.viewer.getAttribute("data-half")) === "true" && (await page.locator(".spot.over").count()) === 1);
  await t.shot("half-page-turn");
  await page.keyboard.press("PageDown");
  check("and the next turn shows all of it", (await t.viewer.getAttribute("data-half")) === "false" && /Page 2 /.test(await t.where()));
  await t.settings();
  await t.setting("step", "A screenful");
  await t.shut();

  // offline: pages already fetched turn, a marking waits and is sent later
  await page.keyboard.press("Home");
  await page.waitForTimeout(1500);                 // the rest of the piece is fetched in the background
  await made.setOffline(true);
  await page.keyboard.press("PageDown"); await page.keyboard.press("PageDown");
  await page.waitForTimeout(300);
  check("with no network, pages already fetched still turn", /Page 3 /.test(await t.where()) && (await t.count(".wait")) === 0, await t.where());
  await t.bar();
  await page.locator('[aria-label="Write on the page"]').click();
  await page.waitForTimeout(400);              // the page makes room for the tools
  const far = await t.paper();
  await t.drag(far.x + far.width * 0.3, far.y + far.width * 0.2, far.x + far.width * 0.5, far.y + far.width * 0.22);
  await page.waitForTimeout(1200);
  check("a marking drawn offline waits to be sent", Number(await t.viewer.getAttribute("data-waiting")) > 0);
  await t.shot("offline-waiting");
  await made.setOffline(false);
  await page.evaluate(() => dispatchEvent(new Event("online")));
  await t.settled();
  const after = await api(`/api/pieces/${piece}/annotations`);
  check("and is sent when the network is back", after.added.length === drawn + 1, `${after.added.length} on the server`);
  await page.locator(".tray button", { hasText: "Done" }).click();

  // a bar that carries a marking is taken out of the piece: the marking is kept, and said
  const json = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
  const now = (await api(`/api/pieces/${piece}`)).current_version_id;
  const kept = await api(`/api/pieces/${piece}/annotations?version=${now}`);
  const note = kept.added.find((m) => m.kind === "text");
  const bar = note.anchor.version === now ? note.anchor.measure : kept.maps[note.anchor.version][note.anchor.measure];
  const cut = await fetch(`${base}/api/versions/${now}/edits`, { method: "POST", headers: json,
    body: JSON.stringify({ ops: [{ op: "delete-bar", measure: bar }] }) });
  await page.keyboard.press("Home");
  await page.waitForTimeout(400);
  check("the note is on the page before its bar is deleted", (await t.count(".marks text.note")) === 1);
  check("a bar carrying a marking is deleted in an edit", cut.ok, `bar ${bar + 1}`);
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  await page.waitForTimeout(700);
  await t.bar();
  check("its marking is not drawn on the new version", (await t.count(".marks text.note")) === 0);
  check("and the viewer says a marking could not be placed", /1 marking could not be placed/.test((await page.locator("button.pill").textContent()) ?? ""));
  await page.locator("button.pill").click();
  check("and lists it", (await page.locator(".lost li").count()) === 1, (await page.locator(".lost li span").first().textContent())?.trim().replace(/\s+/g, " "));
  await t.shot("marking-with-no-bar");
  const still = await api(`/api/pieces/${piece}/annotations`);
  check("nothing was removed from the server", still.added.length === drawn + 1);
  await page.locator('.sheet [aria-label="Close this panel"]').click();
  await fetch(`${base}/api/pieces/${piece}`, { method: "PUT", headers: json, body: JSON.stringify({ current_version_id: now }) });
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  await page.waitForTimeout(700);
  check("made current again, the version before shows it where it was", (await t.count(".marks text.note")) === 1);
  await made.close();
}

// ------------------------------------------------- a tablet upright: pen, finger, scan, set list
{
  const { made, page } = await context({ viewport: { width: 1200, height: 1920 }, hasTouch: true, colorScheme: "dark" });
  const t = tools(page);
  const cdp = await made.newCDPSession(page);
  const pen = async (points) => {
    const send = (type, [x, y, force]) => cdp.send("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1, pointerType: "pen", force });
    await send("mousePressed", points[0]);
    for (const p of points.slice(1)) await send("mouseMoved", p);
    await send("mouseReleased", points[points.length - 1]);
  };

  await t.open(`piece/${scanned}/play`);
  await t.shot("tablet-engraved-doubts");
  check("upright shows one page", (await t.count(".paper")) === 1);
  check("doubtful bars are marked on the engraving", (await t.count(".marks rect.doubt-mark")) === 2, `${await t.count(".marks rect.doubt-mark")}`);
  check("the header says how many doubts are open", /2 open doubts/.test(await page.locator(".bar .doubts").textContent()));
  await page.locator(".bar .seg button", { hasText: "Original" }).click();
  await t.shown();
  check("the scan has its own pages", /of 3/.test(await t.where()), await t.where());
  await t.shot("tablet-scan");

  await page.locator('[aria-label="Write on the page"]').click();
  await page.waitForTimeout(400);              // the page makes room for the tools
  const box = await t.paper();
  const X = (f) => box.x + box.width * f, Y = (f) => box.y + box.width * f;
  // a finger draws until a pen is seen
  await page.touchscreen.tap(X(0.5), Y(0.5));
  check("before a pen is seen, a finger draws (a dot)", (await t.count(".marks path.pen")) === 1);
  await pen([[X(0.2), Y(0.4), 0.1], [X(0.3), Y(0.42), 0.5], [X(0.4), Y(0.4), 0.9], [X(0.5), Y(0.43), 0.3]]);
  const fills = await page.locator(".spot.seen .marks path.pen").evaluateAll((els) => els.map((el) => el.getAttribute("stroke")));
  check("a pen stroke is drawn, wider where it pressed", fills.length === 2 && fills[1] === "none", JSON.stringify(fills));
  const here = await t.at();
  await page.touchscreen.tap(box.x + box.width * 0.92, box.y + box.height * 0.5);
  check("once a pen is seen, a finger turns the page and does not draw", (await t.at()) === here + 1 && (await t.marks()) === 0, `${await t.where()}`);
  await page.touchscreen.tap(box.x + box.width * 0.08, box.y + box.height * 0.5);
  check("and a finger at the left turns back", (await t.at()) === here && (await t.marks()) === 2);
  await t.shot("tablet-annotating-scan");
  await page.locator(".tray button", { hasText: "Done" }).click();
  await t.settled();
  await t.bar(true);
  await page.locator(".bar .seg button", { hasText: "Reading" }).click();
  await page.waitForTimeout(500);
  check("markings on the scan are not drawn on the engraving", (await t.marks()) === 0);
  await page.locator(".bar .seg button", { hasText: "Original" }).click();
  await page.waitForTimeout(500);
  check("and are on the scan again", (await t.marks()) === 2);

  // a set list from end to end
  await t.open(`play/${setlist}`);
  const list = await api(`/api/setlists/${setlist}`);
  check("a set list opens on its first piece", (await t.viewer.getAttribute("data-title")) === list.items[0].title, await t.where());
  await t.shot("setlist-first");
  let turns = 0;
  while ((await page.locator(".spot.seen .between").count()) === 0 && turns++ < 30) await page.keyboard.press("PageDown");
  check("the last page of a piece turns to a card for the next", (await page.locator(".spot.seen .between h2").textContent()) === list.items[1].title);
  check("the card carries the entry's note", (await page.locator(".spot.seen .between .say").textContent()) === list.items[1].note);
  await t.shot("setlist-between");
  await page.keyboard.press("PageDown");
  check("and the next turn is the first page of the next piece", (await t.viewer.getAttribute("data-title")) === list.items[1].title && /Page 1 /.test(await t.where()), await t.where());
  await page.keyboard.press("PageUp"); await page.keyboard.press("PageUp");
  check("turning back goes through the card to the last page of the piece before", (await t.viewer.getAttribute("data-title")) === list.items[0].title);
  await t.bar(true);
  await page.locator('[aria-label="The set list"]').click();
  await t.shot("setlist-jump");
  await page.locator(".jump button").nth(2).click();
  check("the jump list goes straight to a piece", (await t.viewer.getAttribute("data-title")) === list.items[2].title && /Page 1 /.test(await t.where()), await t.where());
  await made.close();
}


// ------------------------------------------- the settings, level by level: common, a set list, a piece
{
  await plainSettings();
  const { made, page } = await context({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
  const t = tools(page);
  const list = await api(`/api/setlists/${setlist}`);
  const own = list.items[1].piece_id;                       // the piece that gets settings of its own
  const pick = async (key, label) => {
    await reveal(page, key);
    await choose(page.locator(`[data-setting="${key}"]`), label);
    await page.waitForTimeout(350);
  };

  // common, from Settings
  await page.goto(`${base}/#/settings`);
  await page.waitForSelector("#viewer [role=tab]");
  await reveal(page, "paper", "#viewer");
  await pick("paper", "Warm");
  await t.shot("settings-common");
  check("a common setting is kept by the server", (await api("/api/viewer-settings")).common.paper === "warm");
  await t.open(`piece/${piece}/play`);
  check("and is in force for any piece", (await t.data("paper")) === "warm");

  // a piece's own, from inside the viewer
  await t.settings();
  await t.level("This piece");
  check("at the piece's level a value says where it comes from", /From common/.test(await t.row("paper").locator(".src").textContent()));
  await t.setting("paper", "Night");
  check("a piece's own setting wins over common", (await t.data("paper")) === "night");
  check("and is said to be set for this piece", /Set for this piece/.test(await t.row("paper").locator(".src").textContent()));
  await t.shot("settings-this-piece");
  await t.level("Common");
  check("the common level says the piece has its own", /this piece has its own/.test(await t.row("paper").locator(".shadow").textContent()));
  await t.shut();
  check("the server holds the piece's one setting and no more", JSON.stringify((await api("/api/viewer-settings")).pieces[piece]) === '{"paper":"night"}');

  // a set list's, and a piece's inside it, from their own pages
  await page.goto(`${base}/#/setlists/${setlist}`);
  await page.locator("a", { hasText: "Viewer settings" }).click();
  await page.waitForSelector("[role=tab][data-tab-keys]");
  await reveal(page, "paper");
  // The second is chosen before a slow server has answered the first.
  await page.route("**/api/viewer-settings/**", async (route) => { await new Promise((r) => setTimeout(r, 600)); await route.continue(); });
  await pick("paper", "White");
  await pick("card", false);
  await page.waitForTimeout(1200);
  await page.unroute("**/api/viewer-settings/**");
  check("two settings chosen quickly are both kept", JSON.stringify((await api("/api/viewer-settings")).setlists[setlist]) === '{"paper":"white","card":false}', JSON.stringify((await api("/api/viewer-settings")).setlists[setlist]));
  await t.shot("settings-set-list");
  await page.goto(`${base}/#/library`);
  await page.locator(`a[href="#/settings/piece/${own}"]`).click();
  await page.waitForSelector("[role=tab][data-tab-keys]");
  await reveal(page, "paper");
  await pick("paper", "Night");
  await t.shot("settings-piece-page");
  check("the piece's page says how much is its own", (await page.locator("[data-own]").getAttribute("data-own")) === "1");

  await t.open(`play/${setlist}`);
  check("in the set list, the set list's setting wins over common", (await t.data("paper")) === "white", await t.data("paper"));
  let turns = 0, cards = 0;
  while ((await t.data("title")) !== list.items[1].title && turns++ < 40) {
    await page.keyboard.press("PageDown");
    cards += await page.locator(".spot.seen .between").count();
  }
  check("the set list asked for no card between pieces", cards === 0 && (await t.data("title")) === list.items[1].title, `${cards} cards`);
  check("and a piece's own setting still wins inside the set list", (await t.data("paper")) === "night", await t.data("paper"));
  await t.settings();
  await t.level("This piece");
  await t.row("paper").locator("[data-inherit]").click();
  await page.waitForTimeout(400);
  check("given back, the piece follows the set list again", (await t.data("paper")) === "white" && /From the set list/.test(await t.row("paper").locator(".src").textContent()));
  await t.shut();
  check("and the server holds nothing for that piece", !((await api("/api/viewer-settings")).pieces[own]));

  // how a page turns
  await plainSettings();
  await put("/api/viewer-settings/common", { zones: "bottom" });
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  let was = await t.at();
  await page.mouse.click(120, 860);
  check("with taps at the bottom, a tap at the bottom left goes on", (await t.at()) > was);
  await page.mouse.click(120, 300);
  check("and the left side above it goes back", (await t.at()) === was);
  await put("/api/viewer-settings/common", { turnBy: "drag" });
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  was = await t.at();
  await page.mouse.click(1400, 450);
  check("with drag only, a tap at the side does not turn", (await t.at()) === was);
  await t.drag(900, 450, 500, 460, 4);
  check("and a drag does", (await t.at()) > was);
  await put("/api/viewer-settings/common", { turnBy: "tap" });
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  await t.drag(900, 450, 500, 460, 4);
  check("with tap only, a drag does not turn", (await t.at()) === was);
  await put("/api/viewer-settings/common", { step: "one" });
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  check("two pages side by side", /Pages 1 and 2 /.test(await t.where()), await t.where());
  await page.keyboard.press("PageDown");
  check("one page a turn: the right page moves to the left", /Pages 2 and 3 /.test(await t.where()) && (await t.count(".paper")) === 2, await t.where());
  await t.shot("one-page-of-two");
  await put("/api/viewer-settings/common", { keys: "pages", keysSwap: true });
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  was = await t.at();
  await page.keyboard.press("ArrowRight");
  check("with Page Up and Down only, an arrow does nothing", (await t.at()) === was);
  await page.keyboard.press("PageUp");
  check("and swapped, Page Up goes on", (await t.at()) > was);

  // what is round the page
  await put("/api/viewer-settings/common", { surround: "black", margin: "large", paper: "warm" });
  await t.open(`piece/${piece}/play`);
  const round = await t.viewer.evaluate((el) => getComputedStyle(el).backgroundColor);
  const sheet = await t.paper();
  check("black round the page, and a margin", round === "rgb(0, 0, 0)" && sheet.y >= 30, `${round}, page ${sheet.y} px down`);
  await t.shot("black-surround-margin");

  // an animated turn: what is on the stand changes at once, and the pictures move after
  for (const kind of ["slide", "fade"]) {
    await put("/api/viewer-settings/common", { animation: kind, two: false });
    await t.open(`piece/${piece}/play`);
    await page.keyboard.press("Home");
    await page.waitForTimeout(500);
    was = await t.at();
    await page.keyboard.press("PageDown");
    const during = await page.evaluate(() => ({ leaf: Number(document.querySelector(".viewer").dataset.leaf), moving: document.getAnimations().length }));
    check(`${kind}: the page is turned at once and the picture is moving`, during.leaf === was + 1 && during.moving > 0, JSON.stringify(during));
    if (kind === "slide") { await page.waitForTimeout(70); await t.shot("slide-in-flight"); }
    await page.waitForTimeout(450);
    const rest = await page.evaluate(() => ({ moving: document.getAnimations().length,
      styled: [...document.querySelectorAll(".spot")].filter((el) => el.style.transform || el.style.visibility || el.style.zIndex || el.style.translate).length,
      // a page waiting stands transparent where it will be shown (PageStack;
      // moved aside where pages are taller than the stage); the desk's page
      // (Edit's, made ready) lies transparent under the stand and is not counted
      seen: [...document.querySelectorAll(".spot:not(.desk-row)")].filter((el) => { const c = getComputedStyle(el);
        return c.translate === "none" && c.visibility === "visible" && c.opacity !== "0"; }).length }));
    check(`${kind}: and then stands still, one page showing`, rest.moving === 0 && rest.styled === 0 && rest.seen === 1, JSON.stringify(rest));
    await page.keyboard.press("PageUp"); await page.keyboard.press("PageDown"); await page.keyboard.press("PageDown");
    await page.waitForTimeout(450);
    check(`${kind}: three turns quicker than one animation all count`, (await t.at()) === was + 2, `leaf ${await t.at()}`);
  }

  // the engraving's headings (the pieces here have a title and nothing else to hide)
  await plainSettings();
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  await t.settings();
  await t.level("This piece");
  await t.setting("showTitle", false);
  await page.waitForTimeout(900);
  await t.shut();
  await t.shot("title-hidden");
  // The stand draws the reading itself: how the headings are is read off
  // the first page as drawn, and off the print it was asked in.  (Play's
  // pages are pictures since Task 12: the same drawing laid out is the
  // desk's, which follows Play's page.)
  const heads = () => page.evaluate(() => [...document.querySelectorAll('.spot.desk-row .page[data-page="1"] [data-head]')]
    .map((el) => `${el.dataset.head}:${el.getAttribute("text-anchor") ?? ""}`));
  const titleShown = async () => (await page.locator('.spot.desk-row .page[data-page="1"]').first().textContent())?.includes((await api(`/api/pieces/${piece}`)).title);
  await t.open(`piece/${piece}/play`);
  await page.waitForTimeout(600);
  await page.keyboard.press("Home");
  check("a hidden heading is part of how the pages are drawn", (await t.data("print")).includes("hide=title") && !(await titleShown()), await t.data("print"));
  await plainSettings();

  // where the headings are put: a preset for everything, one text moved, and a piece left as printed
  await page.goto(`${base}/#/settings`);
  await page.waitForSelector("#viewer [role=tab]");
  await reveal(page, "atTitle", "#viewer");
  const head = page.locator("[data-head-preview]");
  await head.waitFor();
  check("the head is shown as it will be drawn, as printed to begin with", (await head.getAttribute("data-placed")) === "false" && (await head.getAttribute("data-lines")) === "2");
  await page.locator('[data-preset="compact"]').click();
  await page.waitForFunction(() => document.querySelector("[data-head-preview]")?.getAttribute("data-lines") === "1");
  check("Compact puts every heading on one line", (await head.getAttribute("data-placed")) === "true");
  await page.waitForTimeout(400);
  check("and the server holds it as eighteen settings of common", Object.keys((await api("/api/viewer-settings")).common).length === 18);
  await head.locator('[data-kind="title"]').click();
  await page.locator('[data-setting="atTitle"] .seg button', { hasText: "Left" }).click();
  await page.waitForFunction(() => document.querySelector('[data-head-preview] [data-kind="title"]')?.getAttribute("data-at") === "left");
  await page.locator('[data-setting="sizeTitle"] .seg button', { hasText: "Large" }).click();
  await page.waitForFunction(() => document.querySelector('[data-setting="sizeTitle"]')?.getAttribute("data-value") === "large");
  await page.locator("[data-head-preview]").scrollIntoViewIfNeeded();
  await t.shot("headings-placed-settings");
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  await page.waitForTimeout(600);
  check("where the headings are is part of how the pages are drawn", (await t.data("print")).includes("head=title.l.1.l"), await t.data("print"));
  check("the first page's title is written at the left", (await heads()).includes("title:start"), (await heads()).join(" "));
  await page.mouse.click(720, 450);              // the bar is over the head of the page: a tap takes it away
  await t.shot("headings-placed-page");
  await t.settings();
  await t.level("This piece");
  await page.locator('.panel [data-preset="printed"], [data-preset="printed"]').first().click();
  await page.waitForTimeout(900);
  await t.open(`piece/${piece}/play`);
  await page.waitForTimeout(600);
  check("a piece set to As printed is drawn the piece's own way though common places the headings", !(await t.data("print")).includes("head=") && (await heads()).length === 0, `${await t.data("print")}; ${(await heads()).join(" ")}`);
  await page.mouse.click(720, 450);              // the bar is over the head of the page: a tap takes it away
  await t.shot("headings-as-printed-on-the-piece");
  await plainSettings();
  await made.close();
}

// ------------------------------------------- a dragged page follows the finger (touch)
{
  await plainSettings();
  await put("/api/viewer-settings/common", { animation: "slide" });
  const { made, page } = await context({ viewport: { width: 1200, height: 1920 }, hasTouch: true, colorScheme: "light" });
  const t = tools(page);
  const cdp = await made.newCDPSession(page);
  const touch = (type, x, y) => cdp.send("Input.dispatchTouchEvent", { type, touchPoints: type === "touchEnd" ? [] : [{ x, y, id: 1 }] });
  await t.open(`piece/${piece}/play`);
  await page.keyboard.press("Home");
  await page.waitForTimeout(500);
  const was = await t.at();
  await touch("touchStart", 900, 900);
  for (const x of [880, 820, 760, 700]) { await touch("touchMove", x, 903); await page.waitForTimeout(30); }
  const held = await page.evaluate(() => {
    const shown = document.querySelector(".spot.seen"), next = document.querySelector(`.spot[data-screen="${Number(shown.dataset.screen) + 1}"]`);
    return { here: shown.style.transform, next: next?.style.transform ?? "", nextSeen: next && getComputedStyle(next).translate === "none" && getComputedStyle(next).opacity !== "0" ? "visible" : "aside" };
  });
  check("a dragged page follows the finger, with the next page beside it",
    /translateX\(-200px\)/.test(held.here) && /translateX\(101[0-9]px\)/.test(held.next) && held.nextSeen === "visible", JSON.stringify(held));
  await t.shot("dragged-page");
  await page.waitForTimeout(400);                 // held, not flicked
  await touch("touchEnd");
  await page.waitForTimeout(450);
  check("let go before a quarter of the way, it goes back", (await t.at()) === was);
  await touch("touchStart", 1000, 900);
  for (const x of [900, 700, 500]) { await touch("touchMove", x, 905); await page.waitForTimeout(30); }
  await page.waitForTimeout(350);
  await touch("touchEnd");
  check("let go past a quarter of the way, it turns at once", (await t.at()) === was + 1);
  await page.waitForTimeout(450);
  const rest = await page.evaluate(() => [...document.querySelectorAll(".spot")].filter((el) => el.style.transform || el.style.visibility || el.style.translate).length);
  check("and settles with nothing left moved", rest === 0);
  await plainSettings();
  await made.close();
}

// ------------------------------------------- the history: back to any row, kept over a reload
{
  await plainSettings();
  await put("/api/viewer-settings/common", { two: false, profile: "page" });
  const list = await api(`/api/setlists/${setlist}`);
  const quiet = list.items[2].piece_id;                     // a piece nothing else here draws on
  const held = await api(`/api/pieces/${quiet}/annotations`);
  await fetch(`${base}/api/pieces/${quiet}/annotations`, { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ ops: held.added.map((m) => ({ op: "remove", id: m.id })) }) });
  const { made, page } = await context({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
  page.on("dialog", (d) => d.accept());
  const t = tools(page);
  const write = async () => { await t.bar(); await page.locator('[aria-label="Write on the page"]').click(); await page.waitForTimeout(400); };
  const history = async () => { if (!(await page.locator(".past").count())) await t.tool("History").click(); await page.waitForTimeout(200); };
  const rows = () => page.locator(".past .was[data-state]");
  const grey = () => page.locator(".past .was.grey").count();
  await t.open(`piece/${quiet}/play`);
  await write();
  const box = await t.paper();
  for (let i = 0; i < 5; i++) await t.drag(box.x + box.width * 0.2, box.y + box.width * (0.25 + i * 0.1), box.x + box.width * 0.5, box.y + box.width * (0.26 + i * 0.1));
  check("five strokes are drawn", (await t.marks()) === 5);
  await history();
  const before = await rows().count();
  const last = await rows().evaluateAll((els) => els.slice(-5).map((el) => el.querySelector(".t").textContent.trim()));
  check("each is a row of the history, the newest last", before >= 5 && last.every((l) => l === "Pen stroke"), last.join(", "));
  await t.shot("history");
  await rows().nth(before - 4).click();
  await page.waitForTimeout(300);
  check("tapping a row three back takes the page back to it", (await t.marks()) === 2, `${await t.marks()} markings`);
  check("and the three rows after it are greyed, not gone", (await grey()) === 3 && (await rows().count()) === before);
  await t.shot("history-three-back");
  await t.settled();
  await t.open(`piece/${quiet}/play`);
  check("after a reload the page is still three rows back", (await t.marks()) === 2);
  await write();
  await history();
  check("and so is the history", (await grey()) === 3 && (await rows().count()) === before);
  await t.tool("Redo").click();
  await page.waitForTimeout(200);
  check("redo does the next greyed row again", (await t.marks()) === 3 && (await grey()) === 2);
  await t.tool("Pen").click();
  await t.drag(box.x + box.width * 0.6, box.y + box.width * 0.3, box.x + box.width * 0.8, box.y + box.width * 0.32);
  await history();
  check("something new drops the rows that were still greyed", (await t.marks()) === 4 && (await grey()) === 0 && (await rows().count()) === before - 2 + 1,
    `${await rows().count()} rows, ${before} before`);
  await t.tool("Layers").click();
  await page.locator(".sheet button", { hasText: "Clear this page" }).click();
  await page.waitForTimeout(300);
  await history();
  const cleared = (await rows().last().locator(".t").textContent()).trim();
  check("clearing the page is a row like any other", (await t.marks()) === 0 && cleared === "Cleared page 1", cleared);
  await t.tool("Undo").click();
  await page.waitForTimeout(200);
  check("and undo brings the four back", (await t.marks()) === 4);
  await t.settled();
  const kept = await api(`/api/pieces/${quiet}/annotations?history=0`);
  check("the server holds the same four markings and the rows", kept.added.length === 4 && kept.history.actions.at(-1).label === "Cleared page 1" && kept.history.actions.at(-1).state === "undone",
    `${kept.added.length} markings, last row ${kept.history.actions.at(-1).label}: ${kept.history.actions.at(-1).state}`);
  await plainSettings();
  await made.close();
}

// ------------------------------------------- a piece uploaded and not read yet: the scan is enough to play from
if (workerFile && pdf && musicxml) {
  const auth = { Authorization: `Bearer ${token}` };
  const form = new FormData();
  form.append("files", new Blob([readFileSync(pdf)], { type: "application/pdf" }), "unread.pdf");
  form.append("title", "Unread Study");
  const sent = await (await fetch(`${base}/api/pieces`, { method: "POST", headers: auth, body: form })).json();
  const unread = sent.piece.id;
  check("a scan is uploaded and waits to be read", !sent.piece.current_version_id, unread);
  const gig = await (await fetch(`${base}/api/setlists`, { method: "POST", headers: { ...auth, "Content-Type": "application/json" },
    body: JSON.stringify({ name: "Crisis", items: [{ piece_id: piece, note: "" }, { piece_id: unread, note: "from the scan" }] }) })).json();
  const { made, page } = await context({ viewport: { width: 1200, height: 1920 }, hasTouch: true, colorScheme: "light" });
  const t = tools(page);
  await page.goto(`${base}/#/library`);
  await page.waitForSelector(`a[href="#/piece/${unread}/play"]`);
  check("it is in the Library with Open", /Open/.test(await page.locator(`a[href="#/piece/${unread}/play"]`).textContent()));
  await t.shot("unread-in-library");
  await page.locator(`a[href="#/piece/${unread}/play"]`).click();
  await t.shown();
  const engraved = page.locator(".bar .seg button", { hasText: "Reading" });
  check("it opens on its scan, and the engraving cannot be chosen", /Page 1 of 3/.test(await t.where()) && (await engraved.isDisabled()), await t.where());
  await page.locator('[aria-label="Write on the page"]').click();
  await page.waitForTimeout(400);
  const box = await t.paper();
  await t.drag(box.x + box.width * 0.3, box.y + box.width * 0.4, box.x + box.width * 0.6, box.y + box.width * 0.42);
  check("it takes a marking", (await t.marks()) === 1);
  await t.shot("unread-marked");
  await page.locator(".tray button", { hasText: "Done" }).click();
  await t.settled();
  check("and the server keeps it", (await api(`/api/pieces/${unread}/annotations`)).added.length === 1);

  await t.open(`play/${gig.id}/1`);
  check("it plays inside a set list", (await t.data("title")) === "Unread Study" && /Page 1 of 3/.test(await t.where()) && (await t.marks()) === 1, await t.where());

  // the reading finishes while the piece is open
  await t.open(`piece/${unread}/play`);
  const worker = { Authorization: `Bearer ${readFileSync(workerFile, "utf8").trim()}` };
  const job = (await (await fetch(`${base}/api/worker/claim`, { method: "POST", headers: worker })).json()).job.id;
  const result = new FormData();
  result.append("musicxml", new Blob([readFileSync(musicxml)], { type: "application/xml" }), "score.musicxml");
  result.append("doubts", new Blob([JSON.stringify({ doubts: [], measures: 40, pages: [{ page: 1, first_measure: 0, parts: 1, readings: 1, measures: 40 }] })], { type: "application/json" }), "d.json");
  result.append("provenance", new Blob(['{"engines": "made up"}'], { type: "application/json" }), "p.json");
  const posted = await fetch(`${base}/api/worker/jobs/${job}/result`, { method: "POST", headers: worker, body: result });
  check("a reading is posted for it", posted.ok);
  check("the engraving still cannot be chosen until the bar is looked at", await engraved.isDisabled());
  await page.touchscreen.tap(600, 960); await page.waitForTimeout(200);     // hide the bar
  await page.touchscreen.tap(600, 960);                                      // and show it: this is when it asks
  await page.waitForFunction(() => { const b = [...document.querySelectorAll(".bar .seg button")].find((x) => x.textContent.trim() === "Reading"); return b && !b.disabled; }, null, { timeout: 15000 });
  check("with the bar shown again the engraving can be chosen, without reopening", /Page 1 of 3/.test(await t.where()) && (await t.marks()) === 1, await t.where());
  await engraved.click();
  await t.shown();
  check("and shows the reading", /Page 1 of \d/.test(await t.where()) && (await t.marks()) === 0, await t.where());
  await t.shot("unread-now-engraved");
  await made.close();
  await fetch(`${base}/api/setlists/${gig.id}`, { method: "DELETE", headers: auth });
  await fetch(`${base}/api/pieces/${unread}`, { method: "DELETE", headers: auth });
} else console.log("     (no worker token, scan and reading given: the unread piece was not walked)");

// ------------------------------------------------- pictures at a phone's and a lying tablet's size
for (const [name, options] of [
  ["phone-dark", { viewport: { width: 390, height: 844 }, hasTouch: true, colorScheme: "dark" }],
  ["phone-light", { viewport: { width: 390, height: 844 }, hasTouch: true, colorScheme: "light" }],
  ["tablet-lying-light", { viewport: { width: 1920, height: 1200 }, hasTouch: true, colorScheme: "light" }],
  ["tablet-lying-dark", { viewport: { width: 1920, height: 1200 }, hasTouch: true, colorScheme: "dark" }],
]) {
  const { made, page } = await context(options);
  const t = tools(page);
  await t.open(`piece/${piece}/play`);
  await page.waitForTimeout(500);
  await t.shot(`${name}-viewer`);
  await page.locator('[aria-label="View settings"]').tap();
  await t.shot(`${name}-view-panel`);
  await page.locator('.sheet [aria-label="Close this panel"]').tap();
  if (name.startsWith("phone")) {
    await page.goto(`${base}/#/settings`);
    await page.waitForSelector("#viewer [role=tab]");
    await reveal(page, "paper", "#viewer");
    await page.locator("#viewer").scrollIntoViewIfNeeded();
    await t.shot(`${name}-settings-viewer`);
    const small = await page.locator("#viewer .seg button, #viewer .back, #viewer input").evaluateAll((els) => Math.min(...els.map((el) => el.getBoundingClientRect().height).filter((v) => v > 0)));
    // house style 6.4: on a touch screen every control is at least --h-nav (38) tall
    check(`${name}: every control of the viewer's settings is at least 38 px high`, small >= 38, `smallest ${small.toFixed(0)} px`);
    await t.open(`piece/${piece}/play`);
    await page.waitForTimeout(400);
  }
  await page.locator('[aria-label="Write on the page"]').tap();
  await page.waitForTimeout(400);
  await t.tool("Stamps").tap();
  await t.shot(`${name}-stamps`);
  const sizes = await page.locator(".tray .vbtn, .tray .swatch, .picker .stamp, .picker .tabs button")
    .evaluateAll((els) => els.map((el) => { const r = el.getBoundingClientRect(); return Math.min(r.width, r.height); }).filter((v) => v > 0));
  check(`${name}: every control in the tray is at least 40 px`, Math.min(...sizes) >= 40, `smallest ${Math.min(...sizes).toFixed(0)} px of ${sizes.length}`);
  for (const hash of ["library", "setlists", `setlists/${setlist}`]) {
    await page.goto(`${base}/#/${hash}`);
    await page.waitForTimeout(900);
    await t.shot(`${name}-${hash.split("/")[0]}${hash.includes("/") ? "-one" : ""}`);
  }
  await made.close();
}

await browser.close();
console.log(failed ?`${failed} check(s) FAILED` : "every check passed");
process.exit(failed ? 1 : 0);
