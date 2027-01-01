#!/usr/bin/env node
// Work nobody has sent, through the loss of the WebView's storage, on an Android emulator with root, whose WebView then lets
// itself be looked into and takes a made-up certificate, so that this is the released, signed APK:
// the way to the server is cut; an edit, a stroke and a set list with a piece in it are made; the app is killed right after the last;
// its IndexedDB (and with --both its localStorage) is deleted; it is started, still cut off, and all three have to be there; the way
// is given back, and each has to reach the server once.  Invented music only.
//
//   node tools/qa/android_loss.mjs <app.apk> <http://127.0.0.1:port> <token-file> <out> --seen https://127.0.0.1:port --last edit|stroke|list [--after 500] [--both | --keep] [--again 30] [--edits 12] [--lists 2] [--changes 0|1] [--settings] [--places in,undo,out,marked,in-off,out-off,over,over-off] [--refused]
//        [--from <older.apk>  everything made on that one, the new one put over it before the loss, and lost a second time --then 12000 ms after its first start]
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { client, differ } from "./music.mjs";

const args = process.argv.slice(2), option = (n, or) => { const k = args.indexOf(n); return k < 0 ? or : args.splice(k, 2)[1]; }, flag = (n) => { const k = args.indexOf(n); if (k >= 0) args.splice(k, 1); return k >= 0; };
const last = option("--last", "list"), after = +option("--after", 500), both = flag("--both"), keep = flag("--keep"), again = +option("--again", 0), edits = +option("--edits", 0), lists = +option("--lists", 0), changes = option("--changes", ""), settings = flag("--settings"), places = option("--places", ""), refused = flag("--refused"), from = option("--from", ""), then = +option("--then", 12000), seen = option("--seen", ""), [apk, base, tokenFile, out] = args;
const APP = "io.github.spillebulle.sheeets", HOME = `/data/data/${APP}`, port = new URL(seen || base).port, token = readFileSync(tokenFile, "utf8").trim(), server = client(base, token);
mkdirSync(out, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms)), log = (...x) => console.log(((Date.now() - began) / 1000).toFixed(1).padStart(6), ...x), began = Date.now();
let bad = 0; const check = (what, ok, more = "") => { if (!ok) bad++; log(ok ? "ok " : "BAD", what, more === "" ? "" : `(${more})`); };
const adb = (...a) => execFileSync("adb", a, { encoding: "utf8", timeout: 120000, maxBuffer: 1 << 26 });
const sh = (text) => { try { return adb("shell", text).trim(); } catch (e) { return String(e.stdout ?? "").trim(); } };
let shots = 0; const shot = (name) => { try { writeFileSync(`${out}/${String(++shots).padStart(2, "0")}-${name}.png`, execFileSync("adb", ["exec-out", "screencap", "-p"], { timeout: 60000, maxBuffer: 1 << 26 })); } catch (e) { log("no picture", e.message.slice(0, 80)); } };

let ws, id = 0; const waiting = new Map();
const send = (method, params = {}) => new Promise((ok, no) => { const me = ++id, late = setTimeout(() => { waiting.delete(me); no(new Error(method + ": no answer")); }, 60000), end = (f) => (v) => { clearTimeout(late); f(v); };
  waiting.set(me, [end(ok), end(no)]); if (ws?.readyState !== 1) { waiting.delete(me); return end(no)(new Error("no line to the page")); } ws.send(JSON.stringify({ id: me, method, params })); });
const ev = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text); return r.result.value; };
/** Why Android says the app ended, and how much memory there is. */
const why = (what) => { log(what + ":", sh(`dumpsys activity exit-info ${APP} | grep -E "timestamp|reason|description|importance|pss" | head -12`).replace(/\s*\n\s*/g, " | "), "|", sh("head -3 /proc/meminfo").replace(/\s*\n\s*/g, " | "));
  try { writeFileSync(`${out}/ended-${++shots}.txt`, sh(`dumpsys activity exit-info ${APP}`) + "\n\n" + sh("logcat -d -b crash,events,main,system -v time | tail -4000")); } catch { /* the lines above are enough */ } };
var killing;
async function attach() {
  for (let k = 0; k < 100; k++) {
    try {
      const pid = sh(`pidof ${APP}`); if (!pid) throw new Error("not up");
      adb("forward", "tcp:9229", `localabstract:webview_devtools_remote_${pid}`);
      const page = (await (await fetch("http://127.0.0.1:9229/json/list", { signal: AbortSignal.timeout(4000) })).json()).find((t) => t.type === "page"); if (!page) throw new Error("no page");
      ws = new WebSocket(page.webSocketDebuggerUrl); await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = () => no(new Error("refused")); });
      const mine = ws; ws.onclose = () => { if (ws === mine) { if (!killing) why("the app ended by itself"); for (const [, no] of waiting.values()) no(new Error("the line to the page was cut")); waiting.clear(); } };
      ws.onmessage = (e) => { const m = JSON.parse(e.data), w = waiting.get(m.id); if (w) { waiting.delete(m.id); m.error ? w[1](new Error(m.error.message)) : w[0](m.result); } };
      if (!(await ev(`location.hostname.endsWith("tauri.localhost")&&document.readyState==="complete"`))) { ws.onclose = null; ws.close(); for (const [, no] of waiting.values()) no(new Error("closed")); waiting.clear(); throw new Error("not the app's page yet"); }
      return;
    } catch { await sleep(250); }
  }
  shot("no-devtools"); why("the app was not there"); throw new Error("the app's page was not reached");
}
const start = async () => { killing = false; sh(`am start -n ${APP}/.MainActivity`); await attach(); };
const kill = () => { killing = true; return sh(`am force-stop ${APP}`); };
let stills = 0;
/** A window that draws no frames any more (seen as a piece goes to full screen on the emulator): said, and woken by Android's own shade. */
const wake = async (what) => { const [frame, seen, high] = await ev(`(async()=>[await Promise.race([new Promise(r=>requestAnimationFrame(()=>r(true))),new Promise(r=>setTimeout(()=>r(false),2000))]),document.visibilityState,innerHeight])()`);
  if (frame) return; stills++; log(`     no frame in 2 s while waiting for ${what} (${seen}, ${high} high): woken`); shot("still"); sh("cmd statusbar expand-notifications"); await sleep(1500); sh("cmd statusbar collapse"); };
const until = async (what, x, ms = 60000) => { const t = Date.now(); let v, why = "", woken = 0; while (Date.now() - t < ms) { if (Date.now() - t > 12000 * (woken + 1) && woken < 4) { woken++; await wake(what).catch(() => {}); } try { if ((v = await ev(x))) return v; } catch (e) { why = e.message; if (ws?.readyState !== 1) { log("the line to the page was cut: once more"); await attach(); } } await sleep(200); } shot("waited-for"); throw new Error(`waited ${ms / 1000} s for ${what} ${why}: ${await ev("location.hash+' '+document.body.innerText.slice(0,500)").catch(() => "")}`); };
const go = async (hash, what, x, ms) => { await ev(`location.hash=${JSON.stringify("#/" + hash)};1`); return until(what, x, ms); };
const touch = async ([x, y]) => { await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] }); await sleep(60); await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); };
const spot = (css, text = "") => ev(`(()=>{for(const b of document.querySelectorAll(${JSON.stringify(css)})){if(!(b.textContent+" "+(b.getAttribute("aria-label")??"")).includes(${JSON.stringify(text)})||b.disabled)continue;b.scrollIntoViewIfNeeded?.();const r=b.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2,h=document.elementFromPoint(x,y);if(h&&(b.contains(h)||h.contains(b)))return[x,y]}return null})()`);
const press = async (css, text) => { for (let k = 0; k < 40; k++) { const at = await spot(css, text); if (at) return touch(at); await sleep(250); } shot("not-to-press"); throw new Error(`not to be pressed: ${css} ${text ?? ""}`); };
const key = async (k, code, n) => { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: k, code, windowsVirtualKeyCode: n, ...(k === "Enter" && type === "keyDown" ? { text: "\r" } : {}) }); };
const HELD = `(async()=>{const P=q=>new Promise((a,b)=>{q.onsuccess=()=>a(q.result);q.onerror=()=>b(q.error)}),o={},have=new Set((await indexedDB.databases()).map(d=>d.name));
 for(const[n,ss]of[["sheeets",["answers","listed","marks","queue","pending"]],["sheeets-drawings",["pages","meta"]]]){if(!have.has(n))continue;const d=await P(indexedDB.open(n));for(const s of ss)if(d.objectStoreNames.contains(s))o[s]=await P(d.transaction(s).objectStore(s).count());d.close()}
 for(const s of["said","dear","local","copy","drawn"])o["file_"+s]=(await __TAURI_INTERNALS__.invoke("safe_names",{space:s}).catch(()=>[])).length;return o})()`;
const NOTES = `!!document.querySelector(".spot.desk-row .ink:not(.off) g.note .notehead")&&document.querySelector(".editor")?.dataset.busy==="false"`;
/** What may not be lost of localStorage: the sign-in, the edits not sent, a draft of an older app. */
const DEAR = `JSON.stringify(Object.keys(localStorage).filter(k=>/^sheeets\\.(token|server|unsent|draft|marks|viewerprefs\\.unsent)/.test(k)).sort().map(k=>[k,localStorage.getItem(k)]))`;
/** Two of those compared, without a value in the log. */
const same = (a, b) => { const A = new Map(JSON.parse(a)), B = new Map(JSON.parse(b)), sorted = (v) => { const o = (x) => Array.isArray(x) ? x.map(o) : x && typeof x === "object" ? Object.fromEntries(Object.keys(x).sort().map((k) => [k, o(x[k])])) : x; try { return JSON.stringify(o(JSON.parse(v))); } catch { return v; } }, off = [...new Set([...A.keys(), ...B.keys()])].filter((k) => A.get(k) !== B.get(k) && (A.get(k) === undefined || B.get(k) === undefined || sorted(A.get(k)) !== sorted(B.get(k)))), turned = [...A.keys()].filter((k) => !off.includes(k) && A.get(k) !== B.get(k)); return [!off.length && A.size > 0, `${B.size} of ${A.size} keys${off.length ? "; not as they were: " + off.map((k) => `${k} ${A.get(k)?.length ?? "-"}->${B.get(k)?.length ?? "-"} letters, ${A.get(k)} -> ${B.get(k)}`.replace(/("?sheeets\.token.*)/, "(the sign-in)")).join(", ") : ""}${turned.length ? "; the same content in another order: " + turned.join(", ") : ""}`]; };
const INLIST = `!!document.querySelector(".entries .entry")`, PIECE = "Invented loss study", LIST = "Made with no server", DRAWN = `!!document.querySelector(".piece .spot.seen .page:not([data-drawn='0'])")`;

// ---- an app that has everything, on both shelves
const piece = await server.bring(PIECE, 24), fillers = []; for (let k = 1; k <= 6; k++) fillers.push(await server.bring(`Invented filler ${k}`, 8));
const was = await server.music(piece), versions = (await server.json(`/api/pieces/${piece}`)).current_version_id;
adb("root"); await sleep(2500); adb("wait-for-device"); log("root:", sh("id -u"), "build:", sh("getprop ro.build.type"));
sh("echo '_ --ignore-certificate-errors' > /data/local/tmp/webview-command-line; chmod 644 /data/local/tmp/webview-command-line");
sh("settings put secure immersive_mode_confirmations confirmed");     // Android's own first-time notice would lie over the app and hold it still
// Google's Play services die now and then on a fresh emulator, and Android then ends every app that has asked them for a font (DEPENDENCY DIED): not this app's doing
log("Play services:", sh("pm disable-user --user 0 com.google.android.gms")); sh("settings put global heads_up_notifications_enabled 0");   // (and no word of it over the app)
 await sleep(5000);
const version = () => sh(`dumpsys package ${APP} | grep -E "versionName|versionCode"`).replace(/\s+/g, " ").trim();
log(adb("install", "-r", from || apk).trim().split("\n").at(-1), version()); adb("reverse", `tcp:${port}`, `tcp:${port}`);
await start(); log("WebView", await ev("navigator.userAgent.match(/Chrome\\/[\\d.]+/)[0]"));
await ev(`localStorage.setItem("sheeets.server",${JSON.stringify(seen || base)});localStorage.setItem("sheeets.token",${JSON.stringify(token)});setTimeout(()=>location.reload(),50);1`); await sleep(2500);
await until("the library", `document.querySelectorAll("[data-piece]").length===7`); shot("library");
await go(`piece/${piece}/play`, "the first page", DRAWN); await go(`piece/${piece}/edit`, "the editor", `!!document.querySelector(".spot.desk-row .ink:not(.off) g.note .notehead")&&document.querySelector(".editor")?.dataset.busy==="false"`, 120000); await sleep(3000);
await go("settings", "Settings", `/Paper shape|Appearance/i.test(document.body.innerText)`); await ev(`[...document.querySelectorAll("[role=tab],button")].find(b=>b.textContent.trim()==="This device")?.click();1`);
for (let k = 0; k < 6 && !(await until("the copy", `/Without a network/i.test(document.body.innerText)`, 6000).catch(() => 0)); k++) { check("the app has its offline copy", !!from, `start ${k + 1} without`); kill(); await sleep(500); await start(); await sleep(2000);
  await go("settings", "Settings", `/Paper shape|Appearance/i.test(document.body.innerText)`); await ev(`[...document.querySelectorAll("[role=tab],button")].find(b=>b.textContent.trim()==="This device")?.click();1`); }   // (0.9.2 and the betas start without it now and then)
await until("everything to be here", `/Everything was here|Some of it could not be fetched/.test(document.body.innerText)`, 240000)   /* (the recordings are not on a test server) */;
let held; for (let k = 0; k < (places && from ? 1 : 90); k++) { held = await ev(HELD); if (held.listed && held.file_copy >= held.listed + held.marks && held.meta && held.file_drawn >= held.meta) break; await sleep(2000); }
if (!places || !from) check("everything is there twice", held.file_copy >= held.listed + held.marks && held.file_drawn >= held.meta, JSON.stringify(held));

// ---- bars put in and taken out with markings behind them: on which bar each is shown, and stored, through a save, a loss, an update
if (places) {
  const BARS = 60, MARKED = [2, 9, 20, 33, 47], AT = 6; let runs = 0;
  const notes = async (p) => { const v = (await server.json(`/api/pieces/${p}`)).current_version_id; return [v, (await server.text(`/api/versions/${v}/files/score.musicxml`)).split("<measure ").slice(1).map((m) => [...m.matchAll(/<step>(\w)<\/step>[\s\S]*?<octave>(\d)/g)].map((x) => x[1] + x[2]).join(" "))]; };
  const stored = async (p) => { const v = (await server.json(`/api/pieces/${p}`)).current_version_id, k = await server.json(`/api/pieces/${p}/annotations?version=${v}`); return k.added.map((m) => ({ id: m.id, bar: m.anchor.version === v ? m.anchor.measure : k.maps?.[m.anchor.version]?.[m.anchor.measure] ?? null })); };
  const text = (l) => [...l].map((b) => b ?? "none").sort((a, b) => a - b).join(" ");
  const chord = async (k, code, n) => { for (const type of ["rawKeyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: k, code, windowsVirtualKeyCode: n, modifiers: 2 }); }, blur = () => ev("document.activeElement?.blur();1");
  // zoomed in, Play has the notation and the markings in the document
  const NEAR = `!!document.querySelector(".spot.seen .page g.measure")`;
  const near = async () => { await blur(); for (let k = 0; k < 6 && !(await ev(NEAR)); k++) { await chord("=", "Equal", 187); await sleep(900); } await until("the notation in Play", NEAR, 10000); await sleep(600); }, far = async () => { await blur(); await chord("0", "Digit0", 48); await sleep(900); };
  const SEEN = `JSON.stringify([...document.querySelectorAll(".spot.seen .page")].map((page,n)=>{const at=e=>{const r=e.getBoundingClientRect();return{x:r.x,y:r.y,w:r.width,h:r.height}},P=at(page);return{n,P,bars:[...page.querySelectorAll("g.measure")].map(g=>({d:+g.id.split("-")[2],...at(g),staff:at(g.querySelector(":scope > g.staff")??g)})).filter(b=>b.w),marks:[...page.querySelectorAll("svg.marks path")].map(at).filter(m=>m.w).map(m=>[m.x+m.w/2,m.y+m.h/2])}}).filter(o=>o.bars.length))`;
  const under = (o) => o.marks.map(([x, y]) => o.bars.filter((b) => b.x <= x && x <= b.x + b.w).sort((a, b) => Math.abs(a.staff.y + a.staff.h / 2 - y) - Math.abs(b.staff.y + b.staff.h / 2 - y))[0]?.d ?? null);
  const shown = async () => { const all = new Map(); await blur(); await key("Home", "Home", 36); await sleep(1300); for (let k = 0; k < 4; k++) { await near(); for (const o of JSON.parse(await ev(SEEN))) all.set(o.bars[0].d, under(o)); await far(); await key("PageDown", "PageDown", 34); await sleep(1300); } return [...all.values()].flat(); };
  const same3 = async (p, what, want, sent = true) => { const s = await shown(), a = text(s), w = text(want); check(`${what}: shown on their bars`, a === w, a === w ? a : `shown ${a}; should be ${w}`); if (a !== w) shot("wrong-places"); if (!sent) return; let b; for (const t = Date.now(); Date.now() - t < 40000 && (b = text((await stored(p)).map((m) => m.bar).filter((x) => x !== null))) !== w;) await sleep(700); check(`${what}: stored on them`, b === w, b === w ? "" : `stored ${b}; should be ${w}`); };
  const play = async (p) => { await go(`piece/${p}/play`, "the page", DRAWN); await sleep(2200); };
  // a stroke on a free bar of the first screen, well behind AT; answers the drawn bar
  const write = async (taken) => { await blur(); await key("Home", "Home", 36); await sleep(1300); await near(); const pages = JSON.parse(await ev(SEEN)), o = pages.at(-1), free = o.bars.filter((b) => b.d > AT + 2 && !taken.includes(b.d)), b = free[Math.floor(free.length / 2)], fx = (b.staff.x + b.staff.w / 2 - o.P.x) / o.P.w, fy = (b.staff.y + b.staff.h / 2 - o.P.y) / o.P.h; await far();
    for (let k = 0; k < 4 && !(await spot("button", "Write on the page")); k++) { await blur(); await touch([await ev("innerWidth/2"), await ev("innerHeight/2")]); await sleep(1200); } await press("button", "Write on the page"); await sleep(1200);
    const P = await ev(`(()=>{const r=document.querySelectorAll(".spot.seen .page")[${o.n}].getBoundingClientRect();return[r.x,r.y,r.width,r.height]})()`), x = P[0] + fx * P[2], y = P[1] + fy * P[3], pt = (k) => ({ x: x - 4 + k * 2, y: y + (k % 2) * 3 - 1 });
    await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [pt(0)] }); for (let k = 1; k < 5; k++) { await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [pt(k)] }); await sleep(16); } await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); await sleep(700); return b.d; };
  const done = async () => { await press("button", "Done").catch(() => {}); await sleep(900); };
  // in Edit: bar AT selected, and an empty one put in after it, or it is taken out
  const bar = async (p, at, how) => { await go(`piece/${p}/edit`, "the editor", NOTES, 120000); await sleep(2500); await ev(`(()=>{const b=document.querySelector('[data-mode="select"]');if(b&&b.getAttribute("aria-pressed")!=="true")b.click();return 1})()`); await sleep(400);
    await touch(await ev(`(()=>{const g=[...document.querySelectorAll(".desk-row.seen g#m-0-${at}")].at(-1);g.scrollIntoView({block:"center"});const r=(g.querySelector(":scope > g.staff")??g).getBoundingClientRect();return[r.x+r.width/2,r.y+r.height-2]})()`)); await sleep(800);
    if (!(await spot('[data-tool="bars"]'))) { await press('[data-tab="bars"]'); await sleep(600); } if (how === "in") { await press('[data-tool="bars"]'); await sleep(600); await press("button", "Put them in"); } else await press('[data-tool="bars-out"]'); await sleep(900); };
  const saved = async (p, was) => { let v; for (const t = Date.now(); Date.now() - t < 45000 && (v = (await server.json(`/api/pieces/${p}`)).current_version_id) === was;) await sleep(300); await sleep(1800); if (v === was) throw new Error("nothing was saved"); return v; };
  const cut = async () => { adb("reverse", "--remove", `tcp:${port}`); await until("Offline", `/Offline/.test(document.querySelector(".topbar")?.innerText??document.body.innerText)`, 60000).catch(() => {}); }, way = async () => { adb("reverse", `tcp:${port}`, `tcp:${port}`); };
  const lose = (both) => sh(`rm -rf ${HOME}/app_webview/Default/IndexedDB ${both ? `"${HOME}/app_webview/Default/Local Storage"` : ""}`);
  const IN = (l) => l.map((b) => (b > AT ? b + 1 : b)), OUT = (at) => (l) => l.filter((b) => b !== at).map((b) => (b > at ? b - 1 : b));
  const again = async (what) => { kill(); await sleep(500); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length>=7`, 40000); log(`     started again (${what})`); await sleep(1500); };
  const twice = async () => { let h; for (let k = 0; k < 60; k++) { h = await ev(HELD); if (h.file_copy >= h.listed + h.marks && h.file_drawn >= h.meta && !h.queue) break; await sleep(1500); } log("     held:", JSON.stringify(h)); };
  for (const name of places.split(",")) { const title = `Invented places ${name}`;
    try {
      await way(); await sleep(300); const p = await server.bring(title, BARS), [v0, before] = await notes(p);
      await server.post(`/api/pieces/${p}/annotations`, { version: v0, after: 0, history: 0, ops: MARKED.map((m, k) => ({ op: "add", annotation: { id: `qa-${name}-${k}`.padEnd(12, "x"), kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.1, anchor: { surface: "score", version: v0, measure: m, staff: 0, fx: 0.5, sy: 0.5 }, points: [-0.2, -0.15, 0.5, 0, 0.15, 0.5, 0.2, -0.15, 0.5] } })) });
      await again("a new piece"); await play(p); await same3(p, `${name}: before`, MARKED); let want;
      const extra = [], put = async (what, sent = true) => { const d = await write(want); extra.push(d); want = [...want, d]; await done(); await same3(p, `${name}: ${what}, a stroke drawn on bar ${d}`, want, sent); };
      if (name === "in" || name === "out") { const f = name === "in" ? IN : OUT(AT); await bar(p, AT, name); await saved(p, v0); const now = (await notes(p))[1]; check(`${name}: the bar is ${name === "in" ? "there, empty" : "gone"}`, name === "in" ? now.length === BARS + 1 && now[AT + 1] === "" : now.length === BARS - 1 && now[AT] === before[AT + 1]); want = f(MARKED);
        await play(p); await same3(p, `${name}: saved`, want); await put("just after the save"); await again("killed"); await play(p); await same3(p, `${name}: started again`, want); await put("after the start"); }
      else if (name === "undo") { await bar(p, AT, "in"); const v1 = await saved(p, v0); await play(p); want = IN(MARKED); await same3(p, "undo: saved", want); await put("before the undo"); await go(`piece/${p}/edit`, "the editor", NOTES, 60000); await sleep(1500); await blur(); await chord("z", "KeyZ", 90); await saved(p, v1); want = want.map((b) => (b > AT + 1 ? b - 1 : b)); check("undo: the music as it was", (await notes(p))[1].join() === before.join()); await play(p); await same3(p, "undo: undone", want); await put("after the undo"); }
      else if (name === "marked") { await bar(p, 9, "out"); const v1 = await saved(p, v0); want = OUT(9)(MARKED); await play(p); await same3(p, "marked: the marked bar taken out", want); await go(`piece/${p}/edit`, "the editor", NOTES, 60000); await sleep(1500); await blur(); await chord("z", "KeyZ", 90); await saved(p, v1); want = MARKED; await play(p); await same3(p, "marked: and back", want); }
      else if (name === "in-off" || name === "out-off") { const how = name.split("-")[0], f = how === "in" ? IN : OUT(AT); await go(`piece/${p}/edit`, "the editor", NOTES, 60000); await sleep(4000); await go("library", "rows", `document.querySelectorAll("[data-piece]").length`); await sleep(25000); await twice(); await cut(); await bar(p, AT, how); want = f(MARKED);
        await play(p); await same3(p, `${name}: not sent`, want, false); await put("not sent", false); await sleep(400); kill(); await sleep(500); lose(how === "in"); log("     lost:", how === "in" ? "both stores" : "the databases"); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length`, 40000); await sleep(2500);
        await play(p); await same3(p, `${name}: after the loss, no network`, want, false); await put("after the loss, no network", false); await way(); await saved(p, v0); await sleep(6000); await same3(p, `${name}: the network back`, want); await again("killed"); await play(p); await same3(p, `${name}: and started again`, want); await put("at the end"); }
      else if (name === "over" || name === "over-off" || name === "over-out") { const how = name === "over-out" ? "out" : "in"; await bar(p, AT, how); const v1 = await saved(p, v0); want = (how === "in" ? IN : OUT(AT))(MARKED); await play(p); log("     the old app shows them on", text(await shown()), "| right is", text(want));
        if (name === "over-off") { await sleep(6000); await cut(); await bar(p, AT, "in"); want = IN(want); await play(p); await sleep(3000); log("     the old app, one more put in and not sent, shows them on", text(await shown())); } else await cut();
        kill(); await sleep(500); const put2 = adb("install", "-r", apk).trim().split("\n").at(-1); check(`${name}: the new app goes over it`, /Success/.test(put2), version()); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length`, 40000); await sleep(2500);
        await play(p); await same3(p, `${name}: the new app, no network, nothing done`, want, false); await put("the new app, no network", false); await way(); if (name === "over-off") await saved(p, v1); await sleep(6000); await same3(p, `${name}: the network there`, want); await again("killed"); await play(p); await same3(p, `${name}: and started again`, want);
        if (places.split(",").length > 1) { kill(); adb("uninstall", APP); throw new Error("only one case with an older app"); } }
      runs++; shot(`${name}-end`);
    } catch (e) { check(`${name}: to the end`, false, e.message.slice(0, 300)); shot(`${name}-error`); } }
  check("the cases run to the end", runs === places.split(",").length, `${runs} of ${places.split(",").length}`); kill(); log(bad ? `${bad} BAD` : "all right"); process.exit(bad ? 1 : 0); }

// ---- an old app's draft, of a version since followed by another: taken in only when Edit opens that version, so it lies there for good
if (from) { const old = (await server.json(`/api/pieces/${fillers[0]}`)).current_version_id, op = { op: "move", part: "P1", measure: 1, notes: [1], steps: 1 };
  await server.post(`/api/versions/${old}/edits`, { ops: [op], previous: old }); await ev(`localStorage.setItem("sheeets.draft.${old}",${JSON.stringify(JSON.stringify([[op], [{ ...op, notes: [2] }]]))});1`); await sleep(6000); log("a draft of an older app lies there"); }

// ---- the cut, and what is said meanwhile
adb("reverse", "--remove", `tcp:${port}`);
kill(); await sleep(500); await start(); await until("Offline", `/Offline/.test(document.querySelector(".topbar")?.innerText??"")`, 60000);
check("started with no server, the library is there", (await until("rows", `document.querySelectorAll("[data-piece]").length`)) === 7);
const store = `${HOME}/app_webview/Default`;
if (last !== "none") {
const acts = {
  async edit() {
    await go(`piece/${piece}/edit`, "the editor with no server", `!!document.querySelector(".spot.desk-row .ink:not(.off) g.note .notehead")&&document.querySelector(".editor")?.dataset.busy==="false"`, 120000); await sleep(1500);
    await ev(`(()=>{const b=document.querySelector('[data-mode="select"]');if(b&&b.getAttribute("aria-pressed")!=="true")b.click();return 1})()`); await sleep(400);
    await touch(await ev(`(()=>{const r=document.querySelectorAll(".spot.desk-row .ink:not(.off) g.note .notehead")[5].getBoundingClientRect();return[r.x+r.width/2,r.y+r.height/2]})()`)); await sleep(900);
    await key("ArrowUp", "ArrowUp", 38); },
  async stroke() {
    await go(`piece/${piece}/play`, "the page", DRAWN); await sleep(1500);
    for (let k = 0; k < 4 && !(await spot("button", "Write on the page")); k++) { await ev(`document.activeElement?.blur();1`); await touch([await ev("innerWidth/2"), await ev("innerHeight/2")]); await sleep(1200); }
    await press("button", "Write on the page"); await sleep(1200);
    const [w, h] = await ev("[innerWidth,innerHeight]"), at = (k) => ({ x: w * (0.35 + k * 0.03), y: h * (0.4 + (k % 2) * 0.01) });
    await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [at(0)] }); for (let k = 1; k < 9; k++) { await send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [at(k)] }); await sleep(16); }
    await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); },
  async list() {
    await go("setlists", "the set lists", `!!document.querySelector('input[placeholder="Name of a new set list"]')`); await sleep(500);
    await ev(`document.querySelector('input[placeholder="Name of a new set list"]').focus();1`); await send("Input.insertText", { text: LIST }); await key("Enter", "Enter", 13);
    await until("the new set list", `/setlists\\/.+/.test(location.hash)`, 15000); await press("button", "Add pieces from the library"); await sleep(600);
    await press(".pick", PIECE); await until("the piece in the list", INLIST, 4000).catch(async () => { log("     a press on the piece did nothing: once more"); await press(".pick", PIECE); await until("the piece in the list", INLIST, 10000); }); } };
for (const name of ["edit", "stroke", "list"].filter((n) => n !== last)) { await acts[name](); await sleep(1500); shot(name); log("made:", name); }
log("     before the last, twice:", JSON.stringify(await ev(HELD)));
await acts[last](); const said = Date.now(); if (after) await sleep(after);
kill(); log(`made: ${last}, and killed; the app had ${Date.now() - said} ms at the most`);

// ---- the loss
await sleep(800);
log("before the loss:", sh(`du -s ${store}/IndexedDB "${store}/Local Storage"; find ${HOME} -path '*keep*' -type d`).replaceAll("\n", " | "));
let before = null;
if (from) {
  killing = false; await start(); await until("the old app again", `document.querySelectorAll("[data-piece]").length`); await sleep(9000);   // (the old app writes its second copy of these 4 s late)
  before = await ev(DEAR); log("lying there:", JSON.parse(before).map(([k, v]) => `${k} ${v.length}`).join(", "), "|", JSON.stringify(await ev(HELD))); check("with the old draft", before.includes("sheeets.draft.")); shot("old-app-last"); kill(); await sleep(800);
  const put = adb("install", "-r", apk).trim().split("\n").at(-1); check("the new app goes over the old one", /Success/.test(put), version()); }
if (!keep) sh(`rm -rf ${store}/IndexedDB ${both ? `"${store}/Local Storage"` : ""}`);
if (!keep) check("the storage is gone", sh(`ls -d ${store}/IndexedDB 2>/dev/null`) === "" && (!both || sh(`ls -d "${store}/Local Storage" 2>/dev/null`) === ""));
const t = Date.now(); await start();
const ROWS = `document.querySelectorAll("[data-piece]").length`, state = async (what) => log(`     ${what}: ${await ev(ROWS)} rows; databases: ${await ev("indexedDB.databases().then(d=>d.map(x=>x.name).join(' '))")}; it says: ${(await ev("document.body.innerText.slice(0,140)")).replaceAll("\n", " | ")}`);
let rows = 0; while (!rows && Date.now() - t < 30000) { rows = await ev(ROWS); await sleep(200); }
check("the library is back with no server", rows === 7, `${Date.now() - t} ms from the start of the app`);
if (!rows) { shot("nothing-after-the-loss"); await state("as it is"); await ev(`[...document.querySelectorAll("button")].find(b=>/Try again/.test(b.textContent))?.click();1`); await sleep(8000); await state("Try again pressed");
  kill(); await sleep(500); await start(); await sleep(9000); await state("started once more"); await until("rows at last", ROWS, 30000); }
await until("Offline after the loss", `/Offline/.test(document.querySelector(".topbar")?.innerText??"")`); await sleep(1500); shot("after-the-loss");
log("top bar:", await ev(`document.querySelector(".topbar .badge")?.getAttribute("aria-label")`), "lost:", await ev(`localStorage.getItem("sheeets.lost")`));
check("the set list is there with its piece", await go("setlists", "set lists", `document.body.innerText.includes(${JSON.stringify(LIST)})`, 15000).then(() => true, (e) => (log(e.message), false))); shot("list-after");
await go(`piece/${piece}/play`, "the page after the loss", DRAWN, 60000).catch((e) => check("the piece opens", false, e.message)); await sleep(2500);
check("the stroke is kept (and see the picture)", (await ev(`(async()=>{const d=await new Promise((a,b)=>{const q=indexedDB.open("sheeets");q.onsuccess=()=>a(q.result);q.onerror=()=>b(q.error)});const v=await new Promise(a=>{const q=d.transaction("pending").objectStore("pending").get(${JSON.stringify(piece)});q.onsuccess=()=>a(q.result)});d.close();return (v?.pending??[]).filter(o=>JSON.stringify(o).includes('"ink"')).length})()`)) >= 1); shot("stroke-after");
{ const t = Date.now(); log("     after the loss, twice:", JSON.stringify(await ev(HELD))); check("another piece opens as well", await go(`piece/${fillers[3]}/play`, "another piece", DRAWN, 60000).then(() => true, (e) => (log(e.message.slice(0, 300)), false)), `${Date.now() - t} ms`); }
const kept = await ev(`localStorage.getItem("sheeets.unsent.${piece}")`); check("the edit is kept", !!kept && JSON.parse(kept).history.done.flat().length === 1, kept?.slice(0, 160));
check("the server knows nothing of it yet", (await server.json(`/api/pieces/${piece}`)).current_version_id === versions && !(await server.ink(piece)).length);

if (from) {
  check("the sign-in, the edit and the old draft are as they were", ...same(before, await ev(DEAR)));
  await start_again(then); }
async function start_again(ms) {
  kill(); await sleep(400); await start(); await sleep(ms); const at = await ev(HELD), old = (await ev(`__TAURI_INTERNALS__.invoke("safe_heads",{space:"local"}).then(h=>JSON.stringify(h.map(x=>{try{return JSON.parse(x[1]).k}catch{return x[0]}})))`)), left = JSON.parse(old).filter((k) => /^sheeets\.(token|server|unsent|draft|marks)/.test(k));
  log(`${ms} ms after a start of the new app:`, JSON.stringify(at), "dear ones still among the settings:", left.join(", ") || "none"); if (ms >= 10000) check("what is dear has moved", at.file_dear >= JSON.parse(before).length && !left.length);
  kill(); await sleep(500); sh(`rm -rf ${store}/IndexedDB "${store}/Local Storage"`); const t = Date.now(); await start(); await until("rows after the second loss", `document.querySelectorAll("[data-piece]").length===7`, 30000).catch((e) => log(e.message.slice(0, 200)));
  check(`both lost ${ms} ms after that start: the library is there with no server`, (await ev(`document.querySelectorAll("[data-piece]").length`)) === 7, `${Date.now() - t} ms`); await sleep(1500);
  check("and the sign-in, the edit and the old draft", ...same(before, await ev(DEAR))); shot("after-the-second-loss"); }

// ---- the way back
adb("reverse", `tcp:${port}`, `tcp:${port}`); const back = Date.now(); let now;
const look = async () => { const lists = (await server.json("/api/setlists")).filter((l) => l.name === LIST), full = lists[0] ? await server.json(`/api/setlists/${lists[0].id}`) : null;
  return { lists: lists.length, items: full?.items?.length ?? 0, ink: (await server.ink(piece)).length, notes: differ(was, await server.music(piece)) }; };
const whole = (n) => n.lists === 1 && n.items === 1 && n.ink === 1 && JSON.stringify(n.notes) === "[1]";
while (Date.now() - back < 120000 && !whole((now = await look()))) await sleep(1000);
check("each reached the server", whole(now), `${((Date.now() - back) / 1000).toFixed(1)} s after the way was back: ${JSON.stringify(now)}`);
await sleep(15000); kill(); await start(); await sleep(20000); now = await look();
check("and once: the same 35 s and another start later", whole(now), JSON.stringify(now));
check("nothing waits and nothing was refused", await ev(`(async()=>{const h=await ${HELD};return h.queue===0&&!document.querySelector(".refused")&&!Object.keys(localStorage).some(k=>k.startsWith("sheeets.unsent."))})()`)); shot("end");
if (from) { const drafts = (x) => JSON.stringify(JSON.parse(x).filter(([k]) => /draft|token|server/.test(k))); check("the old draft and the sign-in are still there at the end", ...same(drafts(before), drafts(await ev(DEAR)))); }
}

// ---- one edit made with the server there, the app killed before it is sent (it waits 3 s), the storage lost or not; started with no server: is it there?
// Then the way back: it has to arrive once; and killed again as soon as the server has it: not a second time.
if (edits) {
  const KEY = `sheeets.unsent.${piece}`, lines = [], WAITS = [100, 200, 300, 400, 500, 600], WAYS = ["nothing", "the databases", "both stores"]; let lost = 0, made = 0, wrong = 0, left = 0;
  for (let k = 0; k < edits + 8 && made < edits; k++) {
    const wait = WAITS[k % 6], way = WAYS[(k + Math.floor(k / 6)) % 3], name = `${String(wait).padStart(3)} ms, ${way} deleted`;
    try {
      kill(); adb("reverse", `tcp:${port}`, `tcp:${port}`); await sleep(400); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length===7&&!/Offline/.test(document.querySelector(".topbar")?.innerText??"Offline")`, 30000);
      const then = await server.music(piece); await go(`piece/${piece}/edit`, "the editor", NOTES, 60000); await sleep(1500);
      await ev(`(()=>{const b=document.querySelector('[data-mode="select"]');if(b&&b.getAttribute("aria-pressed")!=="true")b.click();return 1})()`); await sleep(300);
      await touch(await ev(`(()=>{const r=document.querySelectorAll(".spot.desk-row .ink:not(.off) g.note .notehead")[${3 + (k % 9)}].getBoundingClientRect();return[r.x+r.width/2,r.y+r.height/2]})()`)); await sleep(900);
      const had = await ev(`localStorage.getItem(${JSON.stringify(KEY)})`); await key("ArrowUp", "ArrowUp", 38);
      let has = null; for (let i = 0; i < 60 && !has; i++) { has = await ev(`localStorage.getItem(${JSON.stringify(KEY)})`); if (!has) await sleep(10); }
      const at = Date.now(); if (had || !has) { log(`${name}: no edit made${had ? " (one lay there)" : ""}`); continue; }
      await sleep(wait); kill(); const real = Date.now() - at; adb("reverse", "--remove", `tcp:${port}`); made++;
      const early = differ(then, await server.music(piece)); await sleep(400);
      if (way !== "nothing") sh(`rm -rf ${store}/IndexedDB ${way === "both stores" ? `"${store}/Local Storage"` : ""}`);
      await start(); let back = null; for (const t = Date.now(); Date.now() - t < 12000 && !back;) { back = await ev(`localStorage.getItem(${JSON.stringify(KEY)})`).catch(() => null); if (ws?.readyState !== 1) await attach(); await sleep(150); }
      const rows = await until("rows with no server", `document.querySelectorAll("[data-piece]").length`, 20000).catch(() => 0), signed = await ev(`!!localStorage.getItem("sheeets.token")`), steps = (x) => x && JSON.stringify(JSON.parse(x).history.done);
      const kept = !!back && steps(back) === steps(has); if (!kept) { lost++; shot(`edit-${k}-lost`); }
      adb("reverse", `tcp:${port}`, `tcp:${port}`); const t = Date.now(); let now = [], quick = k % 2 === 1;
      while (Date.now() - t < 60000 && !(now = differ(then, await server.music(piece)))?.length) await sleep(quick ? 50 : 500);
      const came = Date.now() - t; if (!quick) await sleep(4000); kill(); await sleep(400); await start(); await sleep(12000); now = differ(then, await server.music(piece)); const after = await ev(`localStorage.getItem(${JSON.stringify(KEY)})`);
      const once = JSON.stringify(now) === "[1]"; if (kept && !once) { wrong++; shot(`edit-${k}-arrived`); } if (after) left++;
      const line = `${name}, killed ${real} ms after it was made: ${kept ? "kept" : "LOST"}, ${rows} rows, ${signed ? "signed in" : "SIGNED OUT"}${early?.length ? ", it had been sent already" : ""}; ${once ? "once" : "NOT ONCE " + JSON.stringify(now)} on the server after ${(came / 1000).toFixed(1)} s${quick ? " and killed at once" : ""}${after ? "; STILL WAITING" : ""}`;
      lines.push(line); log(line); if (!signed || rows !== 7) wrong++;
    } catch (e) { log(name, "NOT RUN TO THE END:", e.message.slice(0, 200)); shot(`edit-${k}-error`); }
  }
  check("rounds run to the end", lines.length >= edits, `${lines.length} of ${edits}, ${made} edits made`); check("no edit was lost", !lost, `${lost} of ${made}`); check("each reached the server once, signed in and with the library", !wrong, `${wrong} of ${lines.length}`); check("none waits still", !left, `${left}`);
  kill(); adb("reverse", "--remove", `tcp:${port}`); }

// ---- the storage made to fail: a folder in the databases' place that the app may neither read nor take away, then its own files too
if (refused) {
  const NO = async () => ({ rows: await ev(`document.querySelectorAll("[data-piece]").length`), bar: await ev(`document.querySelector(".topbar")?.innerText.replaceAll("\\n"," | ")`), says: (await ev(`document.body.innerText.slice(0,400)`)).replaceAll("\n", " | ") });
  const block = () => sh(`rm -rf ${store}/IndexedDB; mkdir -p ${store}/IndexedDB/x; chmod 000 ${store}/IndexedDB`), free = () => sh(`rm -rf ${store}/IndexedDB`), KEEPS = sh(`find ${HOME} -type d -name keep`).split("\n")[0], owner = sh(`stat -c '%a' ${KEEPS}`);
  log("the app's own files lie in", KEEPS, "mode", owner); const again = `[...document.querySelectorAll("button")].find(b=>/Try again/.test(b.textContent))`;
  kill(); await sleep(400); block(); const t0 = Date.now(); await start(); let n, was = ""; while (Date.now() - t0 < 90000) { n = await NO().catch(() => n); const now = `${n?.rows} rows, ${n?.says.slice(0, 160)}`; if (now !== was) log(`     ${Date.now() - t0} ms: ${was = now}`); if (n?.rows === 7) break; await sleep(300); }
  check("databases refused: the library from the files", n.rows === 7, `${Date.now() - t0} ms; ${n.bar}`); shot("databases-refused");
  await go("settings", "Settings", `/Paper shape|Appearance/i.test(document.body.innerText)`); await ev(`[...document.querySelectorAll("[role=tab],button")].find(b=>b.textContent.trim()==="This device")?.click();1`); await sleep(1500);
  const told = await ev(`[...document.querySelectorAll('[role="alert"]')].map(e=>e.innerText).join(" / ")`); check("and Settings says so", !!told, told); await ev(`document.querySelector('[role="alert"]')?.scrollIntoView({block:"center"});1`); await sleep(500); shot("databases-refused-settings");
  for (const mend of ["the files", "both"]) {
    kill(); await sleep(400); await ev("1").catch(() => {}); block(); sh(`chmod 000 ${KEEPS}`); await start(); const t1 = Date.now(); let once = ""; while (Date.now() - t1 < 45000) { n = await NO().catch(() => n); const now = n.says.slice(0, 200); if (now !== once) log(`     ${Date.now() - t1} ms: ${once = now}`); if (/could not be opened/.test(now)) break; await sleep(300); } log(`databases and files refused: ${JSON.stringify(n)}`); shot("both-refused");
    check("with neither, it says what is wrong", n.rows === 0 && /could not be opened/.test(n.says) && !!(await ev(`!!${again}`)), n.says.slice(0, 200));
    sh(`chmod ${owner} ${KEEPS}`); if (mend === "both") free(); await ev(`${again}?.click();1`).catch(() => {}); const t = Date.now(); let rows = 0; while (!rows && Date.now() - t < 30000) { rows = await ev(`document.querySelectorAll("[data-piece]").length`).catch(() => 0); await sleep(200); }
    check(`${mend} readable again, and Try again pressed: the library is there`, rows === 7, `${rows} rows after ${Date.now() - t} ms`); if (!rows) { await sleep(15000); await ev(`${again}?.click();1`); const t2 = Date.now(); while (!rows && Date.now() - t2 < 60000) { rows = await ev(`document.querySelectorAll("[data-piece]").length`).catch(() => 0); await sleep(200); } check("pressed once more", rows === 7, `${rows} rows after ${Date.now() - t2} ms more`); } shot("try-again"); }
  free(); sh(`chmod ${owner} ${KEEPS}`); }

// ---- a set list changed in each way, the app killed 0.05-0.6 s after the change is seen; with the server there or away, with the list changed on another device meanwhile or not, the storage lost or not:
// in the app at the next start, and on the server once, beside what the other device did
if (changes) {
  const [f1, f2, f3, f4, f5] = fillers, names = new Map(fillers.map((f, k) => [f, String(k + 1)])), WAITS = [0, 100, 200, 300, 400, 550], lines = []; let lost = 0, over = 0, k = 0;
  const SEEN = `JSON.stringify([document.querySelector("input.name")?.value,[...document.querySelectorAll(".entry .title")].map(e=>e.innerText.trim().slice(-1)).join("")])`;
  const HOW = { "put in": async () => { await press("button", "Add pieces from the library"); await sleep(500); return () => press(".pick", "Invented filler 4"); }, "taken out": async () => () => press(".entry button", "Take Invented filler 1"), "moved": async () => () => press(".entry button", "Move Invented filler 1 later"),
    "renamed": async () => { await ev(`(()=>{const i=document.querySelector("input.name");i.focus();i.select();return 1})()`); return () => send("Input.insertText", { text: `Renamed ${k}` }); } };
  const ALONE = { "put in": "1234", "taken out": "23", "moved": "213", "renamed": "123" }, BOTH = { "put in": ["12345", "12354"], "taken out": ["235"], "moved": ["2135"], "renamed": ["1235"] };
  for (const away of [false, true]) for (const other of [false, true]) for (const [what, how] of Object.entries(HOW)) {
    k++; const wait = WAITS[(k * 5 + +changes * 3) % 6], lose = (k + +changes) % 3 === 0, title = `Changed list ${k}`, name = `${what}, ${away ? "no server" : "server there"}${other ? ", changed on another device meanwhile" : ""}${lose ? ", both stores lost" : ""}`;
    try {
      kill(); adb("reverse", `tcp:${port}`, `tcp:${port}`); const list = await server.post("/api/setlists", { name: title, items: [f1, f2, f3].map((piece_id, i) => ({ id: `qa${k}entry${i}`, piece_id, note: "" })) }), path = `/api/setlists/${list.id}`; await sleep(300); await start();
      await until("rows", `document.querySelectorAll("[data-piece]").length===7&&!/Offline/.test(document.querySelector(".topbar")?.innerText??"Offline")`, 30000); await go(`setlists/${list.id}`, "the list", `document.querySelectorAll(".entry").length===3`, 20000); await sleep(2500);
      if (away) { adb("reverse", "--remove", `tcp:${port}`); await until("Offline", `/Offline/.test(document.querySelector(".topbar")?.innerText??"")`, 60000); }
      const r0 = (await server.json(path)).revision, was = await ev(SEEN), act = await how(); await act(); let seen = was; for (const t = Date.now(); Date.now() - t < 2500 && seen === was;) seen = await ev(SEEN); const at = Date.now(); if (seen === was) { log(`${name}: the press did nothing`); continue; }
      await sleep(wait); kill(); const real = Date.now() - at, sent = JSON.stringify((await server.json(path)).items.map((i) => names.get(i.piece_id)).join("")) + " revision +" + ((await server.json(path)).revision - r0);
      if (other) { const now = await server.json(path); await server.put(path, { name: now.name, items: [...now.items.map((i) => ({ id: i.id, piece_id: i.piece_id, note: i.piece_id === f2 ? "theirs" : i.note })), { id: `qa${k}theirs`, piece_id: f5, note: "" }] }); }
      await sleep(400); if (lose) sh(`rm -rf ${store}/IndexedDB "${store}/Local Storage"`); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length===7`, 30000);
      let there = "", want = JSON.parse(seen); if (away) { await until("Offline", `/Offline/.test(document.querySelector(".topbar")?.innerText??"")`, 60000).catch(() => {}); await sleep(1500); await go(`setlists/${list.id}`, "the list", `!!document.querySelector("input.name")`, 15000).catch(() => 0); await sleep(700); there = await ev(SEEN); if (JSON.stringify(JSON.parse(there)) !== JSON.stringify(want)) { lost++; shot(`change-${k}-lost`); } adb("reverse", `tcp:${port}`, `tcp:${port}`); }
      const fine = (l) => { const order = l.items.map((i) => names.get(i.piece_id)).join(""), note = l.items.find((i) => i.piece_id === f2)?.note; return (other ? BOTH[what].includes(order) && note === "theirs" : order === ALONE[what]) && l.name === (what === "renamed" ? `Renamed ${k}` : title); };
      const t = Date.now(); let l; while (Date.now() - t < 45000 && !fine((l = await server.json(path)))) await sleep(400); const took = Date.now() - t; await sleep(5000); kill(); await sleep(300); await start(); await sleep(9000); l = await server.json(path); const ok = fine(l), left = await ev(`localStorage.getItem("sheeets.unsentlist.${list.id}")`);
      if (!ok) { over++; shot(`change-${k}-server`); } const line = `${name}, killed ${real} ms after (server then ${sent}): ${away ? `in the app ${there} ` : ""}${ok ? "right" : "WRONG"} on the server after ${(took / 1000).toFixed(1)} s: "${l.name}" ${l.items.map((i) => names.get(i.piece_id)).join("")} note "${l.items.find((i) => i.piece_id === f2)?.note}", revision +${l.revision - r0}${left ? "; STILL WAITING" : ""}`; lines.push(line); log(line); if (left) over++;
      await server.del(path);
    } catch (e) { log(name, "NOT RUN TO THE END:", e.message.slice(0, 260)); shot(`change-${k}-error`); }
  }
  check("changes to set lists run to the end", lines.length >= 15, `${lines.length} of 16`); check("each there at the next start", !lost, `${lost} lost`); check("each on the server as it should be", !over, `${over} not`);
  kill(); try { adb("reverse", "--remove", `tcp:${port}`); } catch { /* cut already */ } }

// ---- a viewer setting chosen while the network leads nowhere, and the app killed before an answer: in the app and on the server after the next start
if (settings) {
  const VALUES = [["Tap", "tap"], ["Drag", "drag"]], BAR = (label) => `document.querySelectorAll('[aria-labelledby="pref-turnBy"] button')[${label}]`, TAB = () => until("the page of settings", `(()=>{const b=[...document.querySelectorAll("[role=tab]")].find(b=>b.textContent.trim().startsWith("Turning"));if(!b)return 0;b.click();return 1})()`, 8000); let lost = 0, run = 0;
  for (let k = 0; k < 8; k++) { const [label, value] = VALUES[k % 2], wait = [0, 100, 250, 500][k % 4], lose = k % 3 === 2, cut = k >= 4, name = `a setting, ${cut ? "no server" : "the server silent"}${lose ? ", both stores lost" : ""}`;
    try { kill(); rmSync("hold", { force: true }); adb("reverse", `tcp:${port}`, `tcp:${port}`); await sleep(400); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length===7&&!/Offline/.test(document.querySelector(".topbar")?.innerText??"Offline")`, 30000);
      await go("settings", "Settings", `/Saved as you change them/i.test(document.body.innerText)`); await ev(`[...document.querySelectorAll("[role=tab],button")].find(b=>b.textContent.trim()==="Viewer")?.click();1`); await TAB(); await until("the setting", `!!${BAR(0)}`, 10000); await sleep(1500); const had = (await server.json("/api/viewer-settings")).common.turnBy;
      if (cut) { adb("reverse", "--remove", `tcp:${port}`); await until("Offline", `/Offline/.test(document.querySelector(".topbar")?.innerText??"")`, 60000); } else writeFileSync("hold", "");
      await ev(`${BAR(k % 2 + 1)}.scrollIntoView({block:"center"});1`); await sleep(300); await touch(await ev(`(()=>{const r=${BAR(k % 2 + 1)}.getBoundingClientRect();return[r.x+r.width/2,r.y+r.height/2]})()`)); await until("the choice", `${BAR(k % 2 + 1)}.getAttribute("aria-pressed")==="true"||${BAR(k % 2 + 1)}.getAttribute("aria-checked")==="true"||${BAR(k % 2 + 1)}.classList.contains("on")`, 4000); const at = Date.now(); await sleep(wait); kill(); const real = Date.now() - at, then = (await server.json("/api/viewer-settings")).common.turnBy;
      if (lose) sh(`rm -rf ${store}/IndexedDB "${store}/Local Storage"`); rmSync("hold", { force: true }); adb("reverse", `tcp:${port}`, `tcp:${port}`); await sleep(500); await start(); const t = Date.now(); let now; while (Date.now() - t < 45000 && (now = (await server.json("/api/viewer-settings")).common.turnBy) !== value) await sleep(300); const took = Date.now() - t;
      await until("rows", `document.querySelectorAll("[data-piece]").length`, 20000); await go("settings", "Settings", `/Saved as you change them/i.test(document.body.innerText)`, 15000).catch(() => 0); await TAB(); await until("the setting", `!!${BAR(0)}`, 8000).catch(() => 0); await sleep(800); const shown = await ev(`[1,2].findIndex(i=>{const b=document.querySelectorAll('[aria-labelledby="pref-turnBy"] button')[i];return b&&(b.getAttribute("aria-pressed")==="true"||b.getAttribute("aria-checked")==="true"||b.classList.contains("on"))})`).catch(() => -1);
      run++; const ok = now === value; if (!ok) { lost++; shot(`setting-${k}-lost`); } log(`${name}, ${label} chosen (the server had ${had}), killed ${real} ms after, the server then ${then}: ${ok ? "there" : "LOST"}, ${now} on the server after ${(took / 1000).toFixed(1)} s, the app shows ${["Tap", "Drag"][shown] ?? "nothing"}`);
    } catch (e) { rmSync("hold", { force: true }); log(name, "NOT RUN TO THE END:", e.message.slice(0, 260)); shot(`setting-${k}-error`); } }
  check("settings run to the end", run >= 7, `${run} of 8`); check("no setting lost", !lost, `${lost} of ${run}`); kill(); try { adb("reverse", "--remove", `tcp:${port}`); } catch { /* cut already */ } }

// ---- a piece put into a set list, the app killed this long after it is seen in it, or sent home first as a person does; nothing deleted, no server: is it in the list?
if (lists) {
  const tally = {}; let k = 0, late = 0;
  for (let round = 0; round < lists; round++) for (const [wait, home] of [[0], [200], [400], [600], [800], [1000], [1500], [3000], [0, 1], [300, 1]]) {
    const name = home ? `home pressed ${wait} ms after, ended 5 s later` : `killed ${wait} ms after`, title = `Invented list ${++k}`;
    try {
      kill(); await sleep(400); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length`, 20000); await until("Offline", `/Offline/.test(document.querySelector(".topbar")?.innerText??"")`, 30000);
      await go("setlists", "the set lists", `!!document.querySelector('input[placeholder="Name of a new set list"]')`); await sleep(800);
      await ev(`document.querySelector('input[placeholder="Name of a new set list"]').focus();1`); await send("Input.insertText", { text: title }); await key("Enter", "Enter", 13);
      await until("the new set list", `/setlists\\/.+/.test(location.hash)`, 15000); await sleep(2500); await press("button", "Add pieces from the library"); await sleep(600);
      await press(".pick", PIECE); await until("the piece in the list", INLIST, 10000); const at = Date.now(); await sleep(wait);
      const says = wait ? await ev(`document.querySelector(".state")?.innerText`) : ""; if (home) { sh("input keyevent 3"); await sleep(5000); } kill(); const real = Date.now() - at;
      await sleep(500); await start(); await until("rows", `document.querySelectorAll("[data-piece]").length`, 20000);
      const said = await go("setlists", "the lists", `[...document.querySelectorAll(".row")].find(r=>r.innerText.includes(${JSON.stringify(title)}))?.innerText.replaceAll("\\n"," | ")`, 15000).catch(() => "no list"), lost = /Empty|no list/.test(said);
      if (lost && (home || real > 1000)) { late++; if (late < 3) shot(`list-${k}-lost`); } (tally[name] ??= []).push(`${lost ? "LOST" : "kept"} ${real}${says ? ` (${says})` : ""}`); log(name, tally[name].at(-1), "|", said);
    } catch (e) { (tally[name] ??= []).push("no answer"); log(name, e.message.slice(0, 200)); } }
  for (const [name, seen] of Object.entries(tally)) log(`a piece in a set list, ${name}: ${seen.join(", ")}`); }

// ---- the same loss many times over, with no server: is the library there each time?  (what a start does while the database is made anew is a race)
if (again) {
  try { adb("reverse", "--remove", `tcp:${port}`); } catch { /* cut already */ } const without = [], gone = [];
  for (let k = 1; k <= again; k++) {
    kill(); await sleep(400); sh(`rm -rf ${store}/IndexedDB`); const t = Date.now(); let rows = 0, says = "", bases = "", tried = false;
    try { await start(); while (Date.now() - t < 25000 && !rows) { rows = await ev(`document.querySelectorAll("[data-piece]").length`); says = await ev("document.body.innerText.slice(0,120)"); if (!rows && Date.now() - t > 12000 && !tried) { tried = true; bases = await ev("indexedDB.databases().then(d=>d.map(x=>x.name).join(' '))"); await ev(`[...document.querySelectorAll("button")].find(b=>/Try again/.test(b.textContent))?.click();1`); } await sleep(250); }
      if (tried) { without.push(k); log(`loss ${k}: nothing after 12 s; databases: ${bases}; ${says.replaceAll("\n", " | ")}; Try again gives ${rows} rows`); if (without.length < 3) shot(`loss-${k}-nothing-there`); continue; }
      bases = await ev("indexedDB.databases().then(d=>d.map(x=>x.name).join(' '))"); }
    catch (e) { gone.push(k); log(`loss ${k}: ${e.message}; the app is ${sh(`pidof ${APP}`) ? "running" : "gone"}`); why("     ended"); continue; }
    if (rows !== 7) { without.push(k); log(`loss ${k}: ${rows} rows after ${Date.now() - t} ms; databases: ${bases}; the app says: ${says.replaceAll("\n", " | ")}`); if (without.length < 3) shot(`loss-${k}-nothing-there`);
      if (without.length < 4) try { kill(); await sleep(400); await start(); await sleep(8000); log("     started once more, nothing deleted:", await ev(`document.querySelectorAll("[data-piece]").length`), "rows"); } catch (e) { log("     started once more:", e.message); } }
  }
  check("the library is there after every loss", !without.length, `${without.length} of ${again} without`); check("the app stays up through every start", !gone.length, `${gone.length} of ${again} gone`); }
if (stills) log(`the window stood still ${stills} times`);
log(bad ? `${bad} BAD` : "all right"); process.exit(bad ? 1 : 0);
