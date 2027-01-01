// Opening a piece, markings with their page, scrolling, Edit and memory in the TEST APP (io.github.spillebulle.sheeets.test), beside the user's own, which is never touched.
//   node measure.mjs seed <data folder>                                     made-up pieces on the throwaway server (once)
//   SHEEETS_TABLET=<serial or ip:port> node measure.mjs run <label> <apk> <data folder> <out.json> [--rounds 3] [--no-edit]
// The server: 127.0.0.1:8153 on this machine, reached through adb.  Battery saver is put on and put back, the app taken off at the end.  About 6 minutes.
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
const argv = process.argv.slice(2), opt = (n, d) => (argv.includes(n) ? +argv.splice(argv.indexOf(n), 2)[1] : d), flag = (n) => argv.includes(n) && !!argv.splice(argv.indexOf(n), 1);
const rounds = opt("--rounds", 3), noEdit = flag("--no-edit"), onlyDialog = flag("--only-dialog"), [what] = argv, PORT = 8153, CDP = 9243, base = `http://127.0.0.1:${PORT}`, PKG = "io.github.spillebulle.sheeets.test", HERE = dirname(fileURLToPath(import.meta.url));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms)), STEPS = "CDEFGAB", T0 = Date.now(), log = (...a) => console.log(`${String(Math.round((Date.now() - T0) / 1000)).padStart(4)} s `, ...a);
const invented = (title, bars) => `<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0"><work><work-title>${title}</work-title></work><part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list><part id="P1">${Array.from({ length: bars }, (_, m) => `<measure number="${m + 1}">${m ? "" : "<attributes><divisions>2</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"}${Array.from({ length: 8 }, (_, k) => { const n = (m * 3 + k * 2) % 10; return `<note><pitch><step>${STEPS[n % 7]}</step><octave>${4 + Math.floor(n / 7)}</octave></pitch><duration>1</duration><type>eighth</type></note>`; }).join("")}</measure>`).join("")}</part></score-partwise>`;
const api = (data) => { const H = { Authorization: `Bearer ${readFileSync(join(data, "token"), "utf8").trim()}` }, go = async (method, path, body) => { const form = body instanceof FormData, r = await fetch(base + path, { method, headers: form || !body ? H : { ...H, "content-type": "application/json" }, body: form ? body : body && JSON.stringify(body) }); if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${(await r.text()).slice(0, 200)}`); return r.json().catch(() => null); };
  return { go, async piece(title, bars, strokes = bars) { const f = new FormData(); f.append("file", new Blob([invented(title, bars)]), `${title}.musicxml`); const r = await go("POST", "/api/pieces/import", f), id = r.piece?.id ?? r.piece ?? r.id, version = (await go("GET", `/api/pieces/${id}`)).current_version_id;
    const ops = Array.from({ length: strokes }, (_, k) => ({ op: "add", annotation: { id: `t${id.slice(0, 5)}${String(k).padStart(6, "0")}`, kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.1, anchor: { surface: "score", version, measure: k, staff: 0, fx: 0.5, sy: 0.5 }, points: [-0.2, -0.15, 0.5, 0, 0.15, 0.5, 0.2, -0.15, 0.5] } }));
    for (let k = 0; k < ops.length; k += 200) await go("POST", `/api/pieces/${id}/annotations`, { version, after: 0, history: 0, ops: ops.slice(k, k + 200) }); return id; } }; };

if (what === "seed") {
  const s = api(argv[1]), ids = { four: await s.piece("Invented four pages", 280), forty: await s.piece("Invented forty pages", 2800), edit: await s.piece("Invented to edit", 120, 0), rows: [] };
  for (let k = 0; k < 60; k++) ids.rows.push((await s.go("POST", "/api/pieces/new", { title: `Invented row ${String(k + 1).padStart(2, "0")}`, instruments: [{ name: "Vibraphone", clefs: ["treble"] }], bars: 8 })).id ?? null);
  const list = await s.go("POST", "/api/setlists", { name: "Invented list" }); await s.go("PUT", `/api/setlists/${list.id}`, { name: "Invented list", items: [{ piece_id: ids.forty }, { piece_id: ids.four }] }); ids.list = list.id;
  writeFileSync(join(argv[1], "test-ids.json"), JSON.stringify(ids)); log("seeded", JSON.stringify({ ...ids, rows: ids.rows.length })); process.exit(0);
}

const [, label, apk, data, out] = argv, S = process.env.SHEEETS_TABLET, ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe", LOCK = process.env.LOCK ?? "D:/sheeets-scratch/qa/tablet/lock";
if (what !== "run" || !out || !S) throw new Error("SHEEETS_TABLET=<serial> node measure.mjs run <label> <apk> <data folder> <out.json>");
const adb = (...a) => execFileSync(ADB, ["-s", S, ...a], { encoding: "utf8", timeout: 120000, stdio: ["ignore", "pipe", "pipe"] }), sh = (c) => adb("shell", c).trim();
const server = api(data), ids = JSON.parse(readFileSync(join(data, "test-ids.json"), "utf8")), undo = [], all = { label, press: {}, turns: {}, rolls: [], memory: {}, edit: "" };
let ws, n = 0; const waiting = new Map(), said = new Set();
const send = (method, params = {}) => new Promise((ok, no) => { const k = ++n, t = setTimeout(() => { waiting.delete(k); no(new Error(`${method}: no answer`)); }, 60000); waiting.set(k, (m) => { clearTimeout(t); m.error ? no(new Error(m.error.message)) : ok(m.result); }); ws.send(JSON.stringify({ id: k, method, params })); });
const ev = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description ?? r.exceptionDetails.text).slice(0, 400)); return r.result.value; };
const until = async (x, ms = 30000) => { const end = Date.now() + ms; for (;;) { const v = await ev(x).catch(() => null); if (v) return v; if (Date.now() > end) throw new Error(`never came: ${x.slice(0, 120)}`); await sleep(150); } };
async function attach() {
  ws?.close();
  for (let k = 0; k < 120; k++) { try { const pid = sh(`pidof ${PKG}`); if (pid) { adb("forward", `tcp:${CDP}`, `localabstract:webview_devtools_remote_${pid}`); const t = (await (await fetch(`http://127.0.0.1:${CDP}/json/list`)).json()).find((x) => x.type === "page" && /^https?:/.test(x.url));
    if (t) { ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; }); { const mine = ws; mine.onclose = () => { if (mine === ws) for (const [k, w] of waiting) { waiting.delete(k); w({ error: { message: "the page went away" } }); } }; } ws.onmessage = (e) => { const m = JSON.parse(e.data), w = waiting.get(m.id); if (w) { waiting.delete(m.id); w(m); } else if (m.method === "Runtime.exceptionThrown") said.add(m.params.exceptionDetails.exception?.description?.slice(0, 160)); }; await send("Runtime.enable"); return; } } } catch { /* not yet */ } await sleep(250); }
  throw new Error("the test app did not come up");
}
// What is seen, frame by frame: the page (the cover's or the stand's), its markings, and the page a turn went to.
const WATCH = `(() => { if (window.__m) return 1; const m = window.__m = { log: [] }, at = () => performance.now();
  addEventListener("pointerdown", (e) => { m.log.push(["down", e.timeStamp]); if (m.on && m.down === undefined) m.down = e.timeStamp; else if (m.on && m.second === undefined) m.second = e.timeStamp; }, true); addEventListener("click", (e) => { if (m.on && m.click === undefined) { m.click = e.timeStamp; } }, true); addEventListener("keydown", (e) => { m.keys?.push(e.timeStamp); }, true);
  const seen = () => { const c = document.querySelector("[data-first-cover]"); if (c && c.dataset.firstCover !== "caught" && c.getBoundingClientRect().left < 1) return { cover: 1, page: 1, marks: !c.querySelector('[data-whole="0"]') && !!c.querySelector(".drawn") };
    const s = document.querySelector(".viewer .spot.seen[data-screen]"), q = s?.querySelector(".page, .paper"); if (!q) return null; const page = q.classList.contains("waiting") ? q.dataset.music === "whole" : q.dataset.drawn !== "0" && !q.hasAttribute("data-bare"), d = s.querySelector(".drawn");
    return { leaf: s.dataset.leaf, page, marks: page && (d ? d.dataset.whole === "1" && getComputedStyle(d).visibility !== "hidden" : !!s.querySelector(".marks path")) }; };
  let last = at(); const t = () => { const now = at(); m.gaps?.push(now - last); last = now; const s = m.on || m.leaves ? seen() : null;
    if (m.on && m.click !== undefined && s) { if (s.page && !m.page) { m.page = now; m.cover = s.cover; } if (s.marks && !m.marks) m.marks = now; if (s.leaf !== undefined && s.page && !m.stand) m.stand = now; if (s.leaf !== undefined) { m.at = s.leaf; if (m.first === undefined) m.first = "0"; } if (m.first !== undefined && s.leaf !== undefined && s.leaf !== m.first && s.page && !m.turned) m.turned = now; }
    if (m.leaves && s?.leaf !== undefined) { const l = (m.leaves[s.leaf] ??= { on: now }); if (s.page && !l.page) l.page = now; if (s.marks && !l.marks) l.marks = now; }
    requestAnimationFrame(t); }; requestAnimationFrame(t); return 1; })()`;
let ratio = 1, off = [0, 0];
async function calibrate() {
  await ev(`(() => { const d = document.createElement("div"); d.id = "__c"; d.style.cssText = "position:fixed;inset:0;z-index:9999"; for (const k of ["pointerdown","pointerup","click"]) d.addEventListener(k, (e) => { e.stopPropagation(); if (k === "pointerdown") window.__at = [e.clientX, e.clientY]; if (k === "click") d.remove(); }); document.body.append(d); window.__at = null; 1; })()`);
  ratio = await ev("devicePixelRatio"); sh("input tap 300 700"); const at = await until("window.__at", 8000); off = [300 / ratio - at[0], 700 / ratio - at[1]]; await sleep(300); await ev(`document.getElementById("__c")?.remove(); 1`);
}
const px = (x, y) => `${Math.round((x + off[0]) * ratio)} ${Math.round((y + off[1]) * ratio)}`;
async function start(rest) { sh(`am force-stop ${PKG}`); await sleep(600); sh(`am start -W -n ${PKG}/.MainActivity`); await attach(); await until(`document.querySelectorAll("[data-piece]").length`, 40000); await ev(WATCH); await sleep(rest); }
const home = (rest = 2500) => steady(() => goHome(rest));
const goHome = async (rest) => { await ev(`location.hash = "#/"; 1`); await until(`!document.querySelector(".viewer[data-leaf]") && document.querySelectorAll("[data-piece]").length`); await sleep(rest); };
const spot = async (sel) => { await until(`document.querySelector(${JSON.stringify(sel)})`, 20000); return ev(`(async () => { const e = document.querySelector(${JSON.stringify(sel)}); let b = e.getBoundingClientRect(); if (b.top < 80 || b.bottom > innerHeight - 40) { e.scrollIntoView({ block: "center" }); await new Promise((r) => setTimeout(r, 1500)); b = document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect(); } return [b.left + b.width / 2, b.top + b.height / 2]; })()`); };
const row = (id) => `[data-piece="${id}"] [data-act="open"]`;
/** One step; where Android ended the app under it, its reason is said, the app started again and the step made once more. */
async function steady(step) {
  try { return await step(); } catch (e) { if (ws.readyState === 1 && sh(`pidof ${PKG}; true`)) throw e; (all.gone ??= []).push(sh(`dumpsys activity exit-info ${PKG} | grep -m1 -A3 "reason="; true`).replace(/\s+/g, " ").slice(0, 300)); log(label, "THE APP WAS ENDED:", all.gone.at(-1)); await start(4000); return step(); }
}
/** A question of the app's own ("Delete ...?") stops its page: it is put away by Android's back key, and told. */
async function answers() {
  if (await Promise.race([ev("1").catch(() => 0), sleep(3000).then(() => 0)])) return true;
  (all.heard ??= []).push("library"); log(label, "THE LIBRARY HEARD THE TAP: a question is open"); sh("input keyevent 4"); await sleep(800); return false;
}
/** The finger on `sel`, 80 ms down; `turn`: a tap as soon as another finger can be sent, that far to the right (0.985: beside the library's rows, 0.93: where their bins are). */
const press = (name, sel, turn = 0) => steady(() => pressed(name, sel, turn));
async function pressed(name, sel, turn) {
  if (!sel.includes("play/") && (await ev("!!document.querySelector('.viewer[data-leaf]')"))) await home();
  const at = px(...(await spot(sel))), [w, h] = await ev("[innerWidth, innerHeight]"); await sleep(700);
  await ev(`Object.assign(__m, { on: true, down: undefined, second: undefined, click: undefined, page: 0, marks: 0, stand: 0, first: undefined, at: undefined, turned: 0, cover: 0 }); 1`);
  sh(`input swipe ${at} ${at} 80${turn ? `; input tap ${px(w * turn, h * 0.5)}` : ""}`);
  if (turn) { await sleep(700); if (!(await answers())) { (all.press[name] ??= []).push({ heard: "library" }); return; } }
  await until(turn ? "__m.turned" : "__m.page && __m.stand", turn ? 6000 : 25000).catch(() => {}); await sleep(1500);
  const g = await ev(`(() => { const m = __m, r = (t, from = m.click) => (t ? Math.round(t - from) : null); m.on = false; return { down: r(m.down), page: r(m.page), marks: r(m.marks), stand: r(m.stand), cover: !!m.cover, at: m.at, ...(m.turned ? { tap: r(m.second), turned: Math.round(m.turned - m.second) } : {}) }; })()`);
  (all.press[name] ??= []).push(g); log(label, name, JSON.stringify(g));
}
async function turns(name, command) {
  await ev(`Object.assign(__m, { leaves: {}, keys: [] }); 1`); sh(command); await sleep(1800);
  const g = await ev(`(() => { const m = __m, l = Object.values(m.leaves).map((x) => [x.page ? Math.round(x.page - x.on) : null, x.marks ? Math.round(x.marks - (x.page ?? x.on)) : null]), k = m.keys.map((t, i) => (i ? Math.round(t - m.keys[i - 1]) : 0)).slice(1); m.leaves = m.keys = null; return { gaps: k, leaves: l }; })()`);
  (all.turns[name] ??= []).push(g); log(label, name, "keys apart", g.gaps.join(" "), "| page after the turn", g.leaves.map((x) => x[0] ?? "never").join(" "), "| markings after their page", g.leaves.map((x) => x[1] ?? "never").join(" "));
}
function memory(name) {
  if (process.env.EMULATOR) return;     // (asked there, the app died of it each time: it runs the tablet's code translated)
  const kb = (who) => { try { const t = adb("shell", "dumpsys", "meminfo", who); return { pss: +(/TOTAL PSS:\s+(\d+)/.exec(t)?.[1] ?? 0), graphics: +(/Graphics:\s+(\d+)/.exec(t)?.[1] ?? 0) }; } catch { return { pss: 0, graphics: 0 }; } };
  // (the page itself lives in a process of the WebView's; the last one begun is ours where there are several)
  const own = kb(PKG), rest = sh("ps -A -o PID,NAME | grep sandboxed_process | sort -n | tail -1").split(/\s+/)[0], page = rest ? kb(rest) : { pss: 0, graphics: 0 }, mb = (k) => Math.round(k / 1024);
  (all.memory[name] ??= []).push({ app: mb(own.pss), graphics: mb(own.graphics), page: mb(page.pss) }); log(label, "memory,", name, JSON.stringify(all.memory[name].at(-1)), "MB");
}
async function roll() {
  const [w, h] = await ev("[innerWidth, innerHeight]"); await ev("__m.gaps = []; 1");
  sh(`for i in 1 2 3; do input swipe ${px(w / 2, h * 0.8)} ${px(w / 2, h * 0.2)} 90; sleep 0.25; done; for i in 1 2 3; do input swipe ${px(w / 2, h * 0.25)} ${px(w / 2, h * 0.85)} 90; sleep 0.25; done`); await sleep(1200);
  const g = await ev(`(() => { const a = __m.gaps.slice(2).sort((x, y) => x - y); __m.gaps = null; const q = (p) => Math.round(a[Math.floor((a.length - 1) * p)]); return { frames: a.length, middle: q(.5), p95: q(.95), longest: q(1), late: a.filter((x) => x > 34).length }; })()`);
  all.rolls.push(g); log(label, "the library flicked", JSON.stringify(g));
}

try {
  if (!process.env.EMULATOR) { mkdirSync(LOCK); undo.push(() => rmSync(LOCK, { recursive: true })); writeFileSync(join(LOCK, "who"), "app, the test app beside the user's, about 15 minutes");
    if (!/mWakefulness=Awake/.test(sh("dumpsys power")) || /mDreamingLockscreen=true/.test(sh("dumpsys window"))) throw new Error("the tablet is asleep or locked: ask for it to be unlocked"); }
  const was = sh("settings get global low_power"); if (was !== "1") { sh("settings put global low_power 1"); undo.push(() => sh(`settings put global low_power ${was === "null" ? 0 : was}`)); }
  if (process.env.EMULATOR) { sh("pm disable-user --user 0 com.google.android.gms; true"); sh("settings put global heads_up_notifications_enabled 0"); sh("settings put global hide_error_dialogs 1"); sh("wm size 1200x1920"); sh("wm density 240"); await sleep(3000); }   // (Play services die now and then there, and take every app with them that asked them for a font)
  const own = sh("pm list packages io.github.spillebulle.sheeets"); log("installed before:", own.replace(/\s+/g, " "));
  if (own.split(/\s+/).includes(`package:${PKG}`)) adb("uninstall", PKG);
  log(adb("install", apk).trim()); undo.push(() => adb("uninstall", PKG)); adb("reverse", `tcp:${PORT}`, `tcp:${PORT}`); undo.push(() => adb("reverse", "--remove", `tcp:${PORT}`));
  sh(`am start -W -n ${PKG}/.MainActivity`); await attach(); await until("/^http/.test(location.protocol) && document.readyState === 'complete' && localStorage.length >= 0");
  await ev(`localStorage.setItem("sheeets.server", ${JSON.stringify(base)}); localStorage.setItem("sheeets.token", ${JSON.stringify(readFileSync(join(data, "token"), "utf8").trim())}); 1`); await sleep(800);
  await start(1500); await calibrate(); all.version = await ev(`document.documentElement.outerHTML.length && fetch("/").then(() => navigator.userAgent)`); all.screen = await ev("[innerWidth, innerHeight, devicePixelRatio].join(' ')"); if (await ev("innerWidth > innerHeight")) throw new Error("the tablet lies on its side: it is to stand upright, as it is played from");
  all.rate = (sh("dumpsys display").match(/mActiveRenderFrameRate=([\d.]+)/) ?? [])[1] ?? "?"; log(label, "signed in,", all.screen, all.rate, "Hz, battery saver", sh("settings get global low_power"));
  // the copy of the library, pages and pictures: until nothing is added for 8 seconds
  const count = () => ev(`(async () => { const n = []; for (const d of await indexedDB.databases()) { if (!/^sheeets/.test(d.name)) continue; const db = await new Promise((ok, no) => { const q = indexedDB.open(d.name); q.onsuccess = () => ok(q.result); q.onerror = no; }); for (const s of db.objectStoreNames) n.push(s + " " + await new Promise((ok) => { const q = db.transaction(s).objectStore(s).count(); q.onsuccess = () => ok(q.result); })); db.close(); } return n.join(", "); })()`);
  let had = "", still = Date.now(), now; const began = Date.now(); while (Date.now() - began < 240000) { now = await count().catch(() => had); if ((Date.now() - began) % 20000 < 1100) sh("input keyevent 224"); if (now !== had) { had = now; still = Date.now(); } if (Date.now() - still > 8000 && Date.now() - began > 40000) break; await sleep(1000); } log(label, "on the device:", had); await home();

  if (!onlyDialog) {
  await press("on the device, never opened: 4 pages", row(ids.four)); await home(); await press("on the device, never opened: 40 pages", row(ids.forty)); memory("a piece of 40 pages open"); await home(6000); memory("the library, at rest");
  for (let k = 0; k < rounds; k++) {
    for (const [what, id] of [["4 pages", ids.four], ["40 pages", ids.forty]]) { await press(`opened before: ${what}`, row(id)); await home(); }
    for (const [what, id] of [["4 pages", ids.four], ["40 pages", ids.forty]]) { await start(2000); await press(`after a start of the app: ${what}`, row(id)); await home(1500); }
    await press("a turn pressed at once: 40 pages", row(ids.forty), 0.985); sh("input keyevent 122"); await sleep(900); await home();
  }
  await press("a tap at once where the bin was: 40 pages", row(ids.forty), 0.93); sh("input keyevent 122"); await sleep(900); await home();
  await start(0); await press("the moment the library is there: 40 pages", row(ids.forty)); await home();
  for (let k = 0; k < Math.min(2, rounds); k++) { const id = await server.piece(`Invented new ${label} ${k}`, 280); undo.push(() => server.go("DELETE", `/api/pieces/${id}`)); await ev(`location.hash = "#/settings"; 1`); await sleep(600); await ev(`location.hash = "#/"; 1`); await press("never on the device: 4 pages", row(id)); await home(); }
  await ev(`location.hash = "#/setlists/${ids.list}"; 1`); for (const [what, sel] of [["from its start", `a[href="#/play/${ids.list}"]`], ["from its second", `a[href="#/play/${ids.list}/1"]`]]) { await until(`document.querySelector(${JSON.stringify(sel)})`); await sleep(2500); await press(`a set list, ${what}`, sel); await ev(`location.hash = "#/"; 1`); await sleep(700); await ev(`location.hash = "#/setlists/${ids.list}"; 1`); }
  await home();

  await press("opened before: 40 pages", row(ids.forty)); await sleep(3000);
  for (let k = 0; k < Math.min(2, rounds); k++) for (const [name, pause] of [["slow", "1.1"], ["500 ms", "0.4"], ["220 ms", "0.12"]]) await turns(name, `for i in 1 2 3 4 5 6 7 8; do input keyevent 93; sleep ${pause}; done`);
  await turns("flick", "input keyevent 93 93 93 93 93 93 93 93"); await turns("flick back", "input keyevent 92 92 92 92 92 92 92 92"); await home(4000);
  for (let k = 0; k < rounds; k++) { await roll(); await sleep(1500); }
  memory("the library, flicked through");
  if (!noEdit) { ws.close(); try { all.edit = execFileSync(process.execPath, [join(HERE, "edit-time.mjs"), ids.edit, "4"], { encoding: "utf8", timeout: 240000, env: { ...process.env, SHEEETS_PKG: PKG, SHEEETS_TABLET: S, SHEEETS_TABLET_CDP: "9244", MSYS_NO_PATHCONV: "1" } }); } catch (e) { all.edit = `FAILED ${e.message.slice(0, 300)} ${String(e.stdout ?? "").slice(-1500)}`; } log(label, "Edit:\n" + all.edit); }
  }
  // the presses of "Only some of its instruments"; 0.9.3 has not got it: there More alone, the old button to compare with
  if (existsSync(join(data, "ids.json"))) { await attach(); try { all.dialog = execFileSync(process.execPath, [join(HERE, "dialog.mjs"), data, String(rounds), `${out}.dialog.json`, "--app", String(CDP)], { encoding: "utf8", timeout: 420000, env: { ...process.env, ...(label === "old" ? { ONLY: "More" } : {}) } }); } catch (e) { all.dialog = `FAILED ${e.message.slice(0, 300)} ${String(e.stdout ?? "").slice(-3000)}`; } log(label, "the dialog:\n" + all.dialog); }
} catch (e) { all.failed = e.message; log("FAILED", e.stack?.slice(0, 500)); process.exitCode = 1; try { writeFileSync(`${out}.png`, execFileSync(ADB, ["-s", S, "exec-out", "screencap", "-p"], { maxBuffer: 3e7 })); } catch { /* no picture */ } }
finally { all.said = [...said]; try { ws?.close(); } catch { /* gone */ } for (const u of undo.reverse()) try { await u(); } catch (e) { log("not put back:", e.message.slice(0, 200)); } writeFileSync(out, JSON.stringify(all, null, 1)); log("left installed:", sh("pm list packages io.github.spillebulle.sheeets").replace(/\s+/g, " "), "| battery saver", sh("settings get global low_power")); process.exit(); }
