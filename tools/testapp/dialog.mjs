// Every press of "Only some of its instruments", timed on the tablet in a tab of its own browser, on made-up pieces of the throwaway server (serve.py).
//   SHEEETS_TABLET=<ip:port> node presses.mjs <data folder> [rounds=5] [out.json]        the tablet (about 4 minutes)
//   node presses.mjs <data folder> 1 out.json --pc <msedge.exe>                          the same in a headless Edge here, to try the script
//   node dialog.mjs <data folder> [rounds] out.json --app <port>                           inside the test app: its page is already forwarded to <port> (measure.mjs does it); ONLY=More: that press alone
//   CPU=6 with --pc slows the page; WEB=<folder> there serves that build
// It touches no other tab and not the Sheeets app: it opens one tab, and closes it and clears that address's storage at the end.
// For each press: `handler` is what the page's listeners took (the browser's event timing), `frame` the first frame after it, `work` both; the wait between them is not in it.
// (Before 2027-01-01 evening the handler was timed by a message posted from it: the browser holds such a message back until after the frame, so the frame was counted twice and the wait too.)
// `frames` is how many frames after the lift the result stood on the page (1 is the aim); `down` the same for the pressed look when the finger lands.
import { execFileSync, spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const args = process.argv.slice(2), pcAt = args.indexOf("--pc"), EDGE = pcAt >= 0 ? args.splice(pcAt, 2)[1] : "", appAt = args.indexOf("--app"), APP = appAt >= 0 ? +args.splice(appAt, 2)[1] : 0, ONLY = process.env.ONLY, WEB = process.env.WEB;
const [data, rounds = "5", out = "presses.json"] = args, PORT = 8153, CDP = APP || (EDGE ? 9341 : 9241), base = `http://127.0.0.1:${PORT}`, S = process.env.SHEEETS_TABLET, LOCK = "D:/sheeets-scratch/qa/tablet/lock";
if (!data || (!S && !EDGE)) throw new Error("SHEEETS_TABLET=<ip:port> node presses.mjs <data folder> [rounds] [out.json]");
const ADB = process.env.ADB ?? "C:/Program Files/platform-tools/adb.exe", BROWSER = process.env.BROWSER ?? "com.android.chrome", HOLD = 70;
const adb = (...a) => execFileSync(ADB, ["-s", S, ...a], { encoding: "utf8", timeout: 30000, stdio: ["ignore", "pipe", "pipe"] }), sh = (c) => adb("shell", c).trim();
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms)), token = readFileSync(join(data, "token"), "utf8").trim(), ids = JSON.parse(readFileSync(join(data, "ids.json"), "utf8"));
const H = { Authorization: `Bearer ${token}` }, pieces = async () => { const got = await (await fetch(`${base}/api/pieces`, { headers: H })).json(); return (got.pieces ?? got).map((p) => p.id); };
// TOUCH=page: the finger through DevTools, straight to the page, where something of the browser's own lies over it (a question only the user answers)
const DIRECT = !!EDGE || process.env.TOUCH === "page";
const before = await pieces(), undo = []; let ws, rate = "", bad = 0;
async function main() {
  let socket;
  const mark = `some-${Date.now()}`, start = `${base}/?${mark}#/`;
  if (EDGE) {
    const profile = mkdtempSync(join(tmpdir(), "presses-")), edge = spawn(EDGE, ["--headless=new", `--remote-debugging-port=${CDP}`, `--user-data-dir=${profile}`, "--window-size=800,1280", "--touch-events=enabled", "--no-first-run", start], { stdio: "ignore" });
    undo.push(async () => { edge.kill(); await sleep(1500); try { rmSync(profile, { recursive: true, force: true }); } catch {} });
  } else if (!APP) {
    mkdirSync(LOCK); undo.push(() => rmSync(LOCK, { recursive: true })); writeFileSync(join(LOCK, "who"), "app, the presses of the splitting dialog, about 5 minutes");      // (fails where another has the tablet)
    if (!/mWakefulness=Awake/.test(sh("dumpsys power")) || /mDreamingLockscreen=true/.test(sh("dumpsys window"))) throw new Error("the tablet is asleep or locked: ask for it to be unlocked");
    const was = sh("settings get global low_power"); if (was !== "1") { sh("settings put global low_power 1"); undo.push(() => sh(`settings put global low_power ${was === "null" ? 0 : was}`)); await sleep(1500); }
    adb("reverse", `tcp:${PORT}`, `tcp:${PORT}`); undo.push(() => adb("reverse", "--remove", `tcp:${PORT}`));
    sh(`am start -a android.intent.action.VIEW -d '${start}' ${BROWSER}`); undo.push(() => sh("input keyevent 3")); await sleep(2500);
    adb("forward", `tcp:${CDP}`, "localabstract:chrome_devtools_remote"); undo.push(() => adb("forward", "--remove", `tcp:${CDP}`));
    rate = (sh("dumpsys display").match(/mActiveRenderFrameRate=([\d.]+)/) ?? [])[1] ?? "?";
  }
  for (let k = 0; k < 40 && !socket; k++) { try { socket = (await (await fetch(`http://127.0.0.1:${CDP}/json/list`)).json()).find((t) => t.type === "page" && (APP ? !t.url.startsWith("about:") : t.url.includes(mark))); } catch {} if (!socket) await sleep(500); }
  if (!socket) throw new Error("the tab did not open (the browser may be asking its first questions: look at the tablet)");
  if (!APP) undo.push(() => fetch(`http://127.0.0.1:${CDP}/json/close/${socket.id}`));
  ws = new WebSocket(socket.webSocketDebuggerUrl); await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
  let n = 0; const waiting = new Map();
  ws.onmessage = (e) => { const m = JSON.parse(e.data), w = waiting.get(m.id); if (m.method === "Runtime.exceptionThrown" && !/runCallback/.test(m.params.exceptionDetails.exception?.description ?? "")) { bad++; console.log("PAGE ERROR", m.params.exceptionDetails.exception?.description?.slice(0, 200)); } if (w) { waiting.delete(m.id); m.error ? w[1](new Error(m.error.message)) : w[0](m.result); } };
  const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++n, [ok, no]); ws.send(JSON.stringify({ id: n, method, params })); });
  const run = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description?.slice(0, 300) ?? r.exceptionDetails.text); return r.result.value; };
  const until = async (x, ms = 30000) => { const end = Date.now() + ms; while (!(await run(`!!(${x})`).catch(() => false))) { if (Date.now() > end) throw new Error("never came: " + x); await sleep(80); } };
  if (!APP) undo.push(async () => { await send("Storage.clearDataForOrigin", { origin: base, storageTypes: "all" }); });
  await send("Runtime.enable");
  if (EDGE && WEB) { const kinds = { html: "text/html", js: "text/javascript", css: "text/css", svg: "image/svg+xml", json: "application/json", wasm: "application/wasm" }; const old = ws.onmessage; ws.onmessage = (e) => { const m = JSON.parse(e.data); if (m.method !== "Fetch.requestPaused") return old(e); const path = new URL(m.params.request.url).pathname; if (path.startsWith("/api/")) { send("Fetch.continueRequest", { requestId: m.params.requestId }).catch(() => {}); return; }
      let f = join(WEB, path); if (path === "/" || !existsSync(f)) f = join(WEB, "index.html"); send("Fetch.fulfillRequest", { requestId: m.params.requestId, responseCode: 200, responseHeaders: [{ name: "content-type", value: kinds[f.split(".").pop()] ?? "application/octet-stream" }], body: readFileSync(f).toString("base64") }).catch(() => {}); }; await send("Fetch.enable", { patterns: [{ urlPattern: `${base}/*` }] }); await send("Page.reload").catch(() => {}); await sleep(1500); }
  if (EDGE) { await send("Emulation.setDeviceMetricsOverride", { width: 800, height: 1180, deviceScaleFactor: 1.5, mobile: true }); await send("Emulation.setTouchEmulationEnabled", { enabled: true }); if (process.env.CPU) await send("Emulation.setCPUThrottlingRate", { rate: +process.env.CPU }); }
  if (!APP) await until(`location.origin === ${JSON.stringify(base)} && document.readyState === "complete"`); if (!APP) await run(`localStorage.setItem("sheeets.token", ${JSON.stringify(token)}); 1`);

  let ratio = 1, off = [0, 0];
  const finger = async ([x, y]) => {
    if (DIRECT) { await send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x, y }] }); await sleep(HOLD); await send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] }); return; }
    const at = `${Math.round((x + off[0]) * ratio)} ${Math.round((y + off[1]) * ratio)}`; sh(`input swipe ${at} ${at} ${HOLD}`);
  };
  const WATCH = `(() => { if (window.__w) return 1; const W = window.__w = { on: false }, r = (v) => Math.round(v * 10) / 10;
    const end = (then) => { const c = new MessageChannel(); c.port1.onmessage = then; c.port2.postMessage(0); };
    // the handlers: from the first listener of all to the last; the frame: from its first callback to what is posted after its painting
    const timed = (type, key, shows) => { addEventListener(type, (e) => { if (!W.on || W[key]) return; const o = W[key] = { at: e.timeStamp, from: performance.now(), frames: 0 }, beg = o.from;
      const frame = () => { const f = performance.now(); o.frames++; const first = o.frames === 1; end(() => { const now = performance.now(); if (first) { o.frame = r(now - f); o.until = r(f - beg); }
        let ok = false; try { ok = shows(); } catch {} if (ok) { o.shown = r(now - o.at); o.after = o.frames; } else if (W.on && o.frames < 200) requestAnimationFrame(frame); }); }; requestAnimationFrame(frame); }, true); };
    timed("pointerdown", "down", () => !!document.querySelector(".pressed")); timed("click", "up", () => !!W.shows());
    try { new PerformanceObserver((l) => { for (const e of l.getEntries()) if (W.on) W.took.push([e.name, e.startTime, e.processingStart, e.processingEnd]); }).observe({ type: "event", durationThreshold: 16 }); } catch {}
    W.long = []; try { new PerformanceObserver((l) => { for (const e of l.getEntries()) if (W.on) W.long.push(Math.round(e.duration)); }).observe({ type: "long-animation-frame" }); } catch {}
    return 1; })()`;
  const spot = (pick) => run(`(async () => { const e = (() => { ${pick.includes("return") ? pick : `return document.querySelector(${JSON.stringify(pick)})`} })(); if (!e) return null; let b = e.getBoundingClientRect(); if (b.top < 60 || b.bottom > innerHeight - 20 || e.closest("[data-some-rows]")) { e.scrollIntoView({ block: "center" }); await new Promise((ok) => setTimeout(ok, 350)); b = e.getBoundingClientRect(); }
    const x = b.left + b.width / 2, y = b.top + b.height / 2, h = document.elementFromPoint(x, y); return h && (e.contains(h) || h.contains(e)) ? [x, y] : null; })()`);
  const all = {};
  async function press(tag, name, pick, shows, then) {
    if (ONLY && name !== ONLY) return;
    const at = await spot(pick); if (!at) { (all[tag + name] ??= []).push({ failed: "not in sight" }); bad++; return; }
    await sleep(500); await run(`Object.assign(__w, { on: true, down: null, up: null, took: [], long: [], shows: () => (${shows}) }); 1`); const prof = process.env.PROFILE?.split(",").includes(name); if (prof) { await send("Profiler.enable"); await send("Profiler.setSamplingInterval", { interval: 200 }); await send("Profiler.start"); } await finger(at);
    await sleep(600); if (prof) { const { profile } = await send("Profiler.stop"), by = new Map(), kids = new Map(profile.nodes.map((n) => [n.id, n])), up = new Map(); for (const n of profile.nodes) for (const c of n.children ?? []) up.set(c, n.id);
      const label = (n) => `${n.callFrame.functionName || "(anonymous)"}:${n.callFrame.lineNumber + 1}`, tot = new Map(); profile.samples.forEach((id, i) => { const ms = (profile.timeDeltas[i + 1] ?? 0) / 1000, n = kids.get(id); by.set(label(n), (by.get(label(n)) ?? 0) + ms); const seen = new Set(); for (let k = id; k; k = up.get(k)) { const l = label(kids.get(k)); if (!seen.has(l)) { seen.add(l); tot.set(l, (tot.get(l) ?? 0) + ms); } } });
      const show = (m, k) => [...m].filter(([l]) => !/^\((idle|root|program)/.test(l)).sort((x, y) => y[1] - x[1]).slice(0, k).map(([l, v]) => `${l} ${v.toFixed(1)}`).join("\n   "); console.log(`PROFILE ${name}\n self:\n   ${show(by, 22)}\n with what it calls:\n   ${show(tot, 40)}`); } try { if (then) await until(then); } catch (e) { console.log(tag + name, "NOT:", await run(`JSON.stringify({ seen: document.querySelector("[data-seen]")?.outerHTML.slice(0, 600), error: document.querySelector("[data-split-dialog] [role=alert]")?.textContent, where: location.hash })`)); (all[tag + name] ??= []).push({ failed: String(e.message) }); bad++; return; }
    const got = await run(`(() => { __w.on = false; const t = (o, names) => { if (!o) return; const seen = new Set(); let ms = 0; for (const [n, at, a, b] of __w.took) if (names.includes(n) && Math.abs(a - o.from) < 60 && !seen.has(n)) { seen.add(n); ms += b - a; } o.hands = seen.size ? Math.round(ms * 10) / 10 : null; }; t(__w.down, ["pointerdown", "touchstart", "pointerenter", "pointerover"]); t(__w.up, ["pointerup", "touchend", "mousedown", "mouseup", "click"]); return { down: __w.down, up: __w.up, long: __w.long, took: __w.took.map((x) => x.map((v) => (typeof v === "number" ? Math.round(v * 10) / 10 : v))) }; })()`); (all[tag + name] ??= []).push(got.up ? got : { failed: "the press did not arrive" }); if (!got.up) bad++;
  }
  const VISIBLE = (css) => `return [...document.querySelectorAll(${JSON.stringify(css)})].find((b) => { const q = b.getBoundingClientRect(); return q.width && b.contains(document.elementFromPoint(q.x + q.width / 2, q.y + q.height / 2)); });`;
  const D = "document.querySelector('[data-split-dialog]')", BOX = (k) => `document.querySelectorAll('[data-some-rows] > .row:not([hidden]) input')[${k}]`;
  for (const [name, id] of Object.entries(ids).filter(([n]) => !process.env.PIECE || n === process.env.PIECE)) {
    const tag = `${name}: `; await run(APP ? `location.hash = ${JSON.stringify(`#/piece/${id}/check`)}; 1` : `location.href = ${JSON.stringify(`${base}/?${mark}#/piece/${id}/check`)}; 1`); await sleep(300); await run("location.reload(); 1"); await sleep(2000);
    await until("document.querySelector('.page svg, .page canvas')", 60000); await sleep(4000); await run(WATCH);
    if (!DIRECT) {       // where the page lies on the glass: one touch on a sheet laid over everything, which the app does not hear
      ratio = await run("devicePixelRatio"); const want = [ratio * 300, ratio * 600].map(Math.round);
      await run(`(() => { const d = document.createElement("div"); d.id = "cal"; d.style = "position:fixed;inset:0;z-index:2147483647;touch-action:none"; document.documentElement.append(d); window.__at = null; for (const t of ["pointerdown", "pointerup", "click", "touchstart", "touchend"]) addEventListener(t, (e) => { if (!document.getElementById("cal")) return; e.stopImmediatePropagation(); e.preventDefault(); if (t === "pointerdown") window.__at = [e.clientX, e.clientY]; }, { capture: true, passive: false }); return 1; })()`);
      sh(`input swipe ${want[0]} ${want[1]} ${want[0]} ${want[1]} ${HOLD}`); await until("window.__at", 5000); await sleep(400); const at = await run("window.__at"); await run("document.getElementById('cal').remove(); 1"); off = [want[0] / ratio - at[0], want[1] / ratio - at[1]];
    }
    for (let k = 0; k < +rounds; k++) {
      await press(tag, "More", VISIBLE("[data-more]"), "document.querySelector('[data-more][aria-expanded=true]') && document.querySelector('[data-more-menu], .menu')");
      await press(tag, "Only some of its instruments", VISIBLE("[data-some-of]"), D, "document.querySelector('[data-some-rows] .row input')");
      await press(tag, "tick an instrument", `return ${BOX(1)}`, `${BOX(1)}.checked`);
      await press(tag, "tick another", `return ${BOX(4)}`, `${BOX(4)}.checked`);
      await press(tag, "untick it", `return ${BOX(4)}`, `!${BOX(4)}.checked`);
      await press(tag, "Leave out", "return [...document.querySelectorAll('[data-some-rows] .row:not([hidden]) > .out:not([hidden])[aria-pressed=false]')][0]", "document.querySelector('[data-some-rows] .row:not([hidden]) > .out:not([hidden])[aria-pressed=true]')");
      await press(tag, "show each place", "return document.querySelector('[data-some-rows] [aria-expanded=false]')", "document.querySelector('[data-some-rows] [aria-expanded=true]')");
      await press(tag, "close the places", "return document.querySelector('[data-some-rows] [aria-expanded=true]')", "!document.querySelector('[data-some-rows] [aria-expanded=true]')");
      await press(tag, "look at the original", "return [...document.querySelectorAll('[data-some-rows] .row:not([hidden]) > .eye[aria-pressed=false]')].at(-1)", "document.querySelector('[data-seen]')", "document.querySelector('[data-seen] img')?.complete");
      await press(tag, "close the original", "return document.querySelector('.eye[aria-pressed=true]')", "!document.querySelector('[data-seen]')");
      await press(tag, "Leave out the others", "[data-others]:not(.gone)", "!document.querySelector('[data-others]:not(.gone)')");
      if (ONLY) { await run("document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); 1"); await sleep(300); if (await run("!!document.querySelector('[data-some-of]')")) { const e = await spot(VISIBLE("[data-more]")); if (e) await finger(e); } await sleep(500); continue; }
      // what may be a chosen one's is not left out by that press: each is, one by one, before the piece can be made
      for (let m = 0; m < 12 && await run("document.querySelector('[data-some-make]').disabled"); m++) { const e = await spot("return [...document.querySelectorAll('[data-some-rows] .row:not([hidden]) > .out:not([hidden])[aria-pressed=false]')][0]"); if (!e) break; await finger(e); await sleep(350); }
      await press(tag, "Make 1 piece", "[data-some-make]", "/Making/.test(document.querySelector('[data-sum]')?.textContent) || document.querySelector('[data-made]')", "document.querySelector('[data-made]')");
      await press(tag, "Done", "return [...document.querySelectorAll('[data-split-dialog] .ft button')].find((b) => b.textContent.trim() === 'Done')", `!${D}`, `!${D}`); await sleep(600);
    }
  }
  const mid = (v) => { const s = v.filter(Number.isFinite).sort((a, b) => a - b); return s.length ? s[s.length >> 1] : NaN; }, top = (v) => Math.max(...v.filter(Number.isFinite)), pad = (v, w) => String(Number.isFinite(v) ? Math.round(v) : v).padStart(w);
  console.log(`${EDGE ? "headless Edge on the PC: shows that the script works, no figures for the tablet" : `the tablet, battery saver on, ${APP ? "in the test app" : `${rate} frames a second`}`}; ms`);
  console.log(`${"press".padEnd(40)}${["landing", "worst", "frames", "work", "worst", "handler", "frame", "frames", "worst", "shown", "longest"].map((h) => h.padStart(8)).join("")}`);
  for (const [name, got] of Object.entries(all)) {
    const ok = got.filter((g) => !g.failed), work = ok.map((g) => (g.up.hands ?? NaN) + g.up.frame); if (!ok.length) { console.log(name.padEnd(40), got[0].failed); continue; }
    console.log(name.padEnd(40) + [mid(ok.map((g) => (g.down?.hands ?? NaN) + g.down?.frame)), top(ok.map((g) => (g.down?.hands ?? NaN) + g.down?.frame)), top(ok.map((g) => g.down?.after ?? 99)), mid(work), top(work), mid(ok.map((g) => g.up.hands)), mid(ok.map((g) => g.up.frame)), mid(ok.map((g) => g.up.after ?? 99)), top(ok.map((g) => g.up.after ?? 99)), mid(ok.map((g) => g.up.shown)), Math.max(0, ...ok.flatMap((g) => g.long))].map((v) => pad(v, 8)).join("") + (ok.length < got.length ? `  (${got.length - ok.length} failed: ${got.find((g) => g.failed).failed})` : ""));
  }
  writeFileSync(out, JSON.stringify({ rate, pc: !!EDGE, all }, null, 1));
}
const t0 = Date.now(); let failed;
try { await main(); } catch (e) { failed = e; if (!EDGE && !APP) try { console.log(sh("dumpsys window | grep -m1 mCurrentFocus")); writeFileSync("stopped.png", execFileSync(ADB, ["-s", S, "exec-out", "screencap", "-p"], { maxBuffer: 1e8 })); } catch {} }
for (const back of undo.reverse()) try { await back(); } catch (e) { console.log("not put back:", String(e.message).slice(0, 160)); }
for (const id of (await pieces()).filter((p) => !before.includes(p))) await fetch(`${base}/api/pieces/${id}`, { method: "DELETE", headers: H });
console.log(failed ? `STOPPED: ${failed.message}` : bad ? `${bad} BAD` : "all presses made", `${Math.round((Date.now() - t0) / 1000)} s`); process.exit(failed || bad ? 1 : 0);
