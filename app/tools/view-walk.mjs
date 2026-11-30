// The viewer from start to finish in a real browser, with a picture at each
// step and a line per check: for looking at, and for knowing nothing fell
// off.  It writes markings and saves an edit, so point it at a local server
// holding made-up pieces.
//
// node tools/view-walk.mjs <base-url> <token-file> <out-dir> <piece> <piece-with-scan> <setlist>
//
// <piece>: an imported piece of at least three pages.  <piece-with-scan>: one
// with a scan and a reading.  <setlist>: a set list of at least two pieces.
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, piece, scanned, setlist] = process.argv.slice(2);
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
  const count = (selector) => page.locator(`.screen.shown ${selector}`).count();
  const marks = () => count(".marks [data-id]");
  const paper = async (n = 0) => page.locator(".screen.shown .paper").nth(n).boundingBox();
  const open = async (hash) => {
    // the same address again is no navigation at all, so the page is loaded afresh
    if (page.url() === `${base}/#/${hash}`) await page.reload(); else await page.goto(`${base}/#/${hash}`);
    await page.waitForSelector(".screen.shown");
    await page.waitForFunction(() => {
      const c = document.querySelector(".screen.shown canvas");
      return !document.querySelector(".screen.shown .paper") || (c && c.width > 300 && !document.querySelector(".screen.shown .wait"));
    });
  };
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
    if (await page.locator(".bar").count()) return;
    const size = page.viewportSize();
    if (touch) await page.touchscreen.tap(size.width / 2, size.height / 2); else await page.mouse.click(size.width / 2, size.height / 2);
    await page.waitForSelector(".bar");
  };
  // the settings panel inside the viewer: one row a setting, one button a value
  const row = (key) => page.locator(`.sheet [data-setting="${key}"]`);
  const setting = async (key, label) => {
    await row(key).getByRole("button", { name: label, exact: true }).click();
    await page.waitForTimeout(300);
  };
  const level = async (name) => { await page.locator(".sheet .levels button", { hasText: name }).click(); await page.waitForTimeout(150); };
  const settings = async (touch = false) => { await bar(touch); await page.locator('[aria-label="View settings"]').click(); };
  const shut = () => page.locator('.sheet [aria-label="Close this panel"]').click();
  const data = (name) => viewer.getAttribute(`data-${name}`);
  return { viewer, shot, bar, at, where, count, marks, paper, open, tool, drag, settled, row, setting, level, settings, shut, data };
}

// ---------------------------------------------------------------- a desktop, with a mouse
{
  const { made, page } = await context({ viewport: { width: 1440, height: 900 }, colorScheme: "light" });
  const t = tools(page);
  await page.evaluate(() => 0);
  await t.open(`view/${piece}`);
  await page.evaluate(() => { for (const k of Object.keys(localStorage)) if (k.startsWith("sheeets.view")) localStorage.removeItem(k); });
  await t.open(`view/${piece}`);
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
  check("the bar hides after a turn", (await page.locator(".bar").count()) === 0);
  await page.mouse.click(720, 450);
  check("a tap in the middle shows the bar", (await page.locator(".bar").count()) === 1);

  // one page, so that what is drawn is easy to find again
  await page.locator('[aria-label="View settings"]').click();
  await t.shot("view-settings");
  await t.setting("two", "One page");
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
  const accent = await page.locator('.screen.shown .marks g.stamp[data-stamp="accent"]').boundingBox();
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
  const span = page.locator('.screen.shown .marks path.span[data-stamp="cresc"]');
  check("a crescendo is dragged from start to end", (await span.count()) === 1);
  let wide = (await span.boundingBox()).width;
  check("it is as long as the drag", Math.abs(wide - box.width * 0.2) < 6, `${wide.toFixed(0)} px for a drag of ${(box.width * 0.2).toFixed(0)}`);
  check("its two ends can be taken", (await t.count(".marks circle.handle")) === 2);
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
  const before = await page.locator('.screen.shown .marks g.stamp[data-stamp="accent"]').boundingBox();
  await t.drag(X(0.6), Y(0.27), X(0.65), Y(0.25));
  const moved = await page.locator('.screen.shown .marks g.stamp[data-stamp="accent"]').boundingBox();
  check("a stamp is moved", Math.abs(moved.x - before.x - box.width * 0.05) < 3, `${(moved.x - before.x).toFixed(0)} px`);
  await t.tool("Make it larger").click();
  const larger = await page.locator('.screen.shown .marks g.stamp[data-stamp="accent"]').boundingBox();
  check("a stamp is made larger", larger.width > moved.width * 1.15);
  const corner = await page.locator('.screen.shown .marks circle.handle[data-handle="size"]').boundingBox();
  await t.drag(corner.x + corner.width / 2, corner.y + corner.height / 2, corner.x + 30, corner.y + 30);
  const dragged = await page.locator('.screen.shown .marks g.stamp[data-stamp="accent"]').boundingBox();
  check("and resized by its corner", dragged.width > larger.width * 1.2, `${larger.width.toFixed(0)} to ${dragged.width.toFixed(0)} px`);

  // text
  await t.tool("Text").click();
  await page.mouse.click(X(0.3), Y(0.5));
  await page.keyboard.type("watch!");
  await page.keyboard.press("Enter");
  check("a text note is written", (await page.locator(".screen.shown .marks text.note").textContent())?.trim() === "watch!");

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
  await page.waitForSelector(".screen.shown canvas");
  await page.waitForTimeout(600);
  check("everything is still there after a reload", (await t.marks()) === drawn, `${await t.marks()} of ${drawn}`);
  check("and the viewer came back to the same page, one page at a time", (await t.count(".paper")) === 1 && /Page 1 /.test(await t.where()));

  // an edit in the editor: a bar put in before everything marked, then saved
  const old = (await api(`/api/pieces/${piece}`)).current_version_id;
  await page.goto(`${base}/#/edit/${piece}`);
  await page.waitForSelector(".sheet svg");
  await page.locator("#m-0-0 g.note .notehead").first().click();
  await page.locator(".pane.side .seg button", { hasText: "Bar" }).click();
  await page.locator("button", { hasText: "Empty bar after" }).click();
  await page.waitForTimeout(500);
  await page.locator("button", { hasText: "Save as new version" }).click();
  await page.waitForTimeout(1500);
  const fresh = (await api(`/api/pieces/${piece}`)).current_version_id;
  check("the editor saved a new version", fresh !== old);
  const held = await api(`/api/pieces/${piece}/annotations?version=${fresh}`);
  check("no marking was lost by the edit", held.added.length === drawn, `${held.added.length} of ${drawn}`);
  check("the bars after the new one moved by one", held.maps[old]?.[1] === 2 && held.maps[old]?.[10] === 11, JSON.stringify(held.maps[old]?.slice(0, 4)));
  await page.locator('a[title^="Open this piece in the viewer"]').click();
  await page.waitForSelector(".screen.shown canvas");
  await page.waitForTimeout(700);
  check("the editor opens the viewer, and the markings are on the new version", (await t.marks()) === drawn, `${await t.marks()} of ${drawn}`);
  await t.shot("after-an-edit");

  // the same markings at another print size
  await t.settings();
  await t.setting("profile", "Large");
  await page.waitForTimeout(900);
  check("large print keeps the markings with their bars", (await t.marks()) > 0, `${await t.marks()} on this page; ${await t.where()}`);
  await t.shot("large-print");
  await t.setting("profile", "Normal");
  await page.waitForTimeout(600);
  await t.setting("paper", "Night");
  await t.shot("night-paper");
  await t.setting("paper", "Warm");
  await t.shot("warm-paper");
  await t.setting("paper", "White");
  await t.setting("fit", "Page width");
  await page.waitForTimeout(400);
  await t.shot("page-width");
  const top = () => page.locator(".screen.shown").evaluate((el) => el.scrollTop);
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
  await t.setting("snap", "Exactly there");
  check("told to cut exactly there, it does", (await cutAt()) === 0.3, `at ${await cutAt()}`);
  await t.setting("snap", "Yes");
  await t.row("part").locator("input").fill("50");
  await page.waitForTimeout(300);
  await t.shut();
  await page.keyboard.press("PageDown");
  check("a half-page turn shows the top of the next page first", (await t.viewer.getAttribute("data-half")) === "true" && (await page.locator(".screen.over").count()) === 1);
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
  check("a marking drawn offline waits to be sent", (await t.viewer.getAttribute("data-waiting")) === "1");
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
  await t.open(`view/${piece}`);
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
  await t.open(`view/${piece}`);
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

  await t.open(`view/${scanned}`);
  await t.shot("tablet-engraved-doubts");
  check("upright shows one page", (await t.count(".paper")) === 1);
  check("doubtful bars are marked on the engraving", (await t.count(".marks rect.doubt")) === 2);
  check("the header says how many doubts are open", /2 open doubts/.test(await page.locator(".bar .doubts").textContent()));
  await page.locator(".bar .seg button", { hasText: "Scan" }).click();
  await page.waitForFunction(() => { const c = document.querySelector(".screen.shown canvas"); return c && c.width > 300 && !document.querySelector(".screen.shown .wait"); });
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
  const fills = await page.locator(".screen.shown .marks path.pen").evaluateAll((els) => els.map((el) => el.getAttribute("stroke")));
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
  await page.locator(".bar .seg button", { hasText: "Engraved" }).click();
  await page.waitForTimeout(500);
  check("markings on the scan are not drawn on the engraving", (await t.marks()) === 0);
  await page.locator(".bar .seg button", { hasText: "Scan" }).click();
  await page.waitForTimeout(500);
  check("and are on the scan again", (await t.marks()) === 2);

  // a set list from end to end
  await t.open(`play/${setlist}`);
  const list = await api(`/api/setlists/${setlist}`);
  check("a set list opens on its first piece", (await t.viewer.getAttribute("data-title")) === list.items[0].title, await t.where());
  await t.shot("setlist-first");
  let turns = 0;
  while ((await page.locator(".screen.shown .between").count()) === 0 && turns++ < 30) await page.keyboard.press("PageDown");
  check("the last page of a piece turns to a card for the next", (await page.locator(".screen.shown .between h2").textContent()) === list.items[1].title);
  check("the card carries the entry's note", (await page.locator(".screen.shown .between .say").textContent()) === list.items[1].note);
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

// ------------------------------------------------- pictures at a phone's and a lying tablet's size
for (const [name, options] of [
  ["phone-dark", { viewport: { width: 390, height: 844 }, hasTouch: true, colorScheme: "dark" }],
  ["phone-light", { viewport: { width: 390, height: 844 }, hasTouch: true, colorScheme: "light" }],
  ["tablet-lying-light", { viewport: { width: 1920, height: 1200 }, hasTouch: true, colorScheme: "light" }],
  ["tablet-lying-dark", { viewport: { width: 1920, height: 1200 }, hasTouch: true, colorScheme: "dark" }],
]) {
  const { made, page } = await context(options);
  const t = tools(page);
  await t.open(`view/${piece}`);
  await page.waitForTimeout(500);
  await t.shot(`${name}-viewer`);
  await page.locator('[aria-label="View settings"]').tap();
  await t.shot(`${name}-view-panel`);
  await page.locator('.sheet [aria-label="Close this panel"]').tap();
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
