#!/usr/bin/env node
// Where the time of a press goes on the owner's tablet, by Android's own touches and keys and Chromium's own trace: from the
// lift of the finger (or the key) to the end of the first frame after it, the app's handlers, and that frame's parts.
//   ADB=<adb> SHEEETS_TABLET=<ip:port> node app/tools/press-trace.mjs <turn|library|modes|keys|fingers> <out.json> [rounds=4] [css for A/B]
//   node app/tools/press-trace.mjs report <out.json> [-v]
// HOLD=80 (ms a finger is down), GAP=1400 (ms between presses), PIECE=<id>, KEYS=up,delete,undo,...
// With `css` every second press (or round) is made with that style sheet on ("B") and the rest without ("A"): a cause is
// proved before it is written in.  `js:<on>|||<off>` runs scripts instead.
// A beta build started with tablet.mjs.  Only on a made-up piece; keys and fingers undo all they did.
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
const [what, out, third = "4", css = ""] = process.argv.slice(2);
if (what === "report") { report(JSON.parse(readFileSync(out, "utf8")).traceEvents, third === "-v"); process.exit(0); }
const PIECE = process.env.PIECE ?? "mxdwmiwf031og0v1", PKG = "io.github.spillebulle.sheeets", N = +third, HOLD = process.env.HOLD ?? 80, GAP = +(process.env.GAP ?? 1400);
const adb = (...a) => execFileSync(process.env.ADB, ["-s", process.env.SHEEETS_TABLET, ...a], { encoding: "utf8", timeout: 30000 });
const pid = adb("shell", "pidof", PKG).trim(), socket = adb("shell", "cat", "/proc/net/unix").match(/webview_devtools_remote_\d+/g).find((s) => s.endsWith("_" + pid));
adb("forward", "tcp:9229", "localabstract:" + socket);
const target = (await (await fetch("http://127.0.0.1:9229/json/list")).json()).find((t) => t.type === "page");
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((ok) => (ws.onopen = ok));
ws.onclose = () => { console.error("the app went away"); process.exit(2); };
let id = 0, ended; const waiting = new Map(), events = [], over = new Promise((ok) => (ended = ok));
ws.onmessage = (e) => {
  const m = JSON.parse(e.data);
  if (m.method === "Tracing.dataCollected") events.push(...m.params.value); else if (m.method === "Tracing.tracingComplete") ended();
  else { waiting.get(m.id)?.(m); waiting.delete(m.id); }
};
const send = (method, params = {}) => new Promise((ok, no) => { waiting.set(++id, (m) => (m.error ? no(new Error(m.error.message)) : ok(m.result))); ws.send(JSON.stringify({ id, method, params })); });
const run = async (expression) => { const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description?.slice(0, 400)); return r.result.value; };
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const until = async (x, ms = 30000) => { const end = Date.now() + ms; while (!(await run(x))) { if (Date.now() > end) throw new Error("timed out: " + x); await sleep(150); } };

const js = css.startsWith("js:") ? css.slice(3).split("|||") : null;
await run(`(() => { document.getElementById("abx")?.remove(); const s = document.createElement("style"); s.id = "abx"; s.textContent = ${JSON.stringify(js ? "" : css)}; document.head.append(s); s.disabled = true; return 1; })()`);
let count = 0, per = 1;                      // presses in a row with the same half of an A/B
async function mark(name) {
  const on = !!css && Math.floor(count++ / per) % 2 === 1;
  if (css) { await run(js ? `${on ? js[0] : js[1]};1` : `document.getElementById("abx").disabled = ${!on};1`); await sleep(700); }
  await run(`performance.mark("T ${on ? "B" : "A"} ${name}");1`);
}
const RATIO = await run("devicePixelRatio");
/** A finger at a point of the page; `off` is the status bar over it, device px. */
const finger = ([x, y], off = 0) => { const at = `${Math.round(x * RATIO)} ${Math.round(y * RATIO) + off}`; adb("shell", `input swipe ${at} ${at} ${HOLD}`); };
const spot = (css, name) => run(`(() => { const all = ${css ? `[...document.querySelectorAll(${JSON.stringify(css)})]` : `[...document.querySelectorAll("button,a")].filter((b) => b.textContent.trim() === ${JSON.stringify(name)})`};
  for (const b of all) { if (b.disabled) continue; const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, h = document.elementFromPoint(x, y); if (h && (b.contains(h) || h.contains(b))) return [x, y]; } return null; })()`);
const CODES = { ArrowUp: 19, ArrowDown: 20, Escape: 111, Delete: 112, ".": 56, "+": 81, "=": 70 }, code = (k) => CODES[k] ?? (/\d/.test(k) ? 7 + Number(k) : 29 + k.charCodeAt(0) - 97);
const key = (k, ctrl) => adb("shell", ctrl ? `input keycombination 113 ${code(k)}` : `input keyevent ${code(k)}`);
const trace = () => send("Tracing.start", { transferMode: "ReportEvents", traceConfig: { recordMode: "recordAsMuchAsPossible", includedCategories: (process.env.CATS ?? "devtools.timeline,blink.user_timing,cc,viz,gpu,input,benchmark,toplevel").split(",") } });
const go = async (hash, ms) => { if (!(await run("location.hash")).endsWith(hash)) { await run(`location.hash = "${hash}";1`); await sleep(ms); } };
const INK = ".spot.desk-row .ink:not(.off):not(.copy)", UNDO = '.editor button[aria-label="Undo"]';
const idle = () => until(`document.querySelector(".editor")?.dataset.busy === "false"`, 60000).then(() => sleep(1000));
async function editing() {
  await go(`#/piece/${PIECE}/edit`, 1000);
  await until(`!!document.querySelector("${INK} g.measure")`, 60000); await sleep(9000);
  await run(`(() => { const b = document.querySelector('[data-mode="select"]'); if (b?.getAttribute("aria-pressed") !== "true") b?.click(); return 1; })()`); await idle();
  await trace(); await mark("tap note"); count = 0;
  finger(await run(`(() => { const r = document.querySelectorAll("${INK} g.note .notehead")[14].getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; })()`)); await sleep(2500);
}

if (what === "turn") {
  await go(`#/piece/${PIECE}/play`, 9000); await trace(); per = 2;
  for (let i = 0; i < N * 2; i++) for (const [name, x] of [["next", 720], ["back", 80]]) { await mark(name); finger([x, 640]); await sleep(GAP); }
} else if (what === "library") {
  await go("#/", 4000); await trace(); per = 5;
  for (let i = 0; i < N; i++) for (const [name, css] of [1, 2, 3].map((n) => ["sort", `.seg button:nth-child(${n})`]).concat([["unfold", "[data-piece] .fold"], ["fold", "[data-piece] .fold"]])) {
    const p = await spot(css); await mark(name); finger(p, 60); await sleep(GAP);
  }
} else if (what === "modes") {
  await go(`#/piece/${PIECE}/play`, 9000); await trace(); per = 4;
  for (let i = 0; i < N; i++) for (const [name, to] of [["Play to Check", "Check"], ["Check to Play", "Play"], ["Play to Edit", "Edit"], ["Edit to Play", "Play"]]) {
    if (!(await spot(null, to))) { finger([400, 640]); await sleep(1200); }
    const p = await spot(null, to); await mark(name); finger(p); await sleep(to === "Edit" ? 3000 : 2000);
  }
} else if (what === "keys") {
  await editing();
  const list = (process.env.KEYS ?? "up,up,down,down,delete,delete,undo,undo,redo,redo,undo,undo,4,5,undo,undo").split(",");
  for (let i = 0; i < N; i++) for (const k of list) {
    await mark(k);
    if (k === "undo") key("z", true); else if (k === "redo") key("y", true); else key({ up: "ArrowUp", down: "ArrowDown", delete: "Delete" }[k] ?? k);
    await sleep(300); await idle();
  }
} else if (what === "fingers") {
  await editing();
  const press = async (name, css) => { const p = await spot(css); if (!p) { console.log("not to be pressed:", name); return; } await mark(name); finger(p); await sleep(300); await idle(); };
  const tools = (process.env.TOOLS ?? "eighth,up,down,tie,head-x").split(",");
  for (let i = 0; i < N; i++) { for (const t of tools) await press("tool " + t, `[data-tool="${t}"]`); for (const _ of tools) await press("undo", UNDO); }
  for (let i = 0; i < N * 2; i++) { const p = await run(`(() => { const all = [...document.querySelectorAll("${INK} g.note .notehead")].map((e) => e.getBoundingClientRect()).filter((r) => r.top > 200 && r.bottom < 900), r = all[(5 + 7 * ${i}) % all.length]; return [r.x + r.width / 2, r.y + r.height / 2]; })()`); await mark("choose a note"); finger(p); await sleep(300); await idle(); }
  await run(`document.querySelector('[data-mode="write"]')?.click();1`); await sleep(1500);
  for (let i = 0; i < N * 3; i++) {
    const at = await run(`(() => { const all = [...document.querySelectorAll("${INK} g.measure")].filter((m) => { const r = m.getBoundingClientRect(); return r.top > 200 && r.bottom < 900; }), r = all[(2 + ${i}) % all.length].querySelector("g.staff").getBoundingClientRect(); return [r.left + r.width * .55, r.top + r.height * .5]; })()`);
    await mark("write"); finger(at); await sleep(300); await idle();
  }
} else throw new Error("turn, library, modes, keys, fingers or report");
await send("Tracing.end"); await over;
writeFileSync(out, JSON.stringify({ traceEvents: events }));
await run(`document.getElementById("abx")?.remove();1`);
if (what === "keys" || what === "fingers") {
  const done = `!!document.querySelector('${UNDO}')?.disabled`;
  await run(`document.querySelector('[data-mode="select"]')?.click();1`);
  for (let i = 0; i < 200 && !(await run(done)); i++) { key("z", true); await sleep(300); await until(`document.querySelector(".editor")?.dataset.busy === "false"`, 60000); }
  console.log("all undone:", await run(done));
}
report(events, false);
process.exit(0);

function report(all, each) {
  const names = new Map(all.filter((e) => e.name === "thread_name").map((e) => [`${e.pid}.${e.tid}`, e.args.name]));
  const main = all.filter((e) => e.ph === "X" && names.get(`${e.pid}.${e.tid}`) === "CrRendererMain").sort((a, b) => a.ts - b.ts);
  const marks = all.filter((e) => /^T [AB] /.test(e.name)).sort((a, b) => a.ts - b.ts);
  const PARTS = { UpdateLayoutTree: "style", Layout: "layout", PrePaint: "prepaint", Paint: "paint", Layerize: "layerize", HitTest: "hit" }, seen = new Map();
  marks.forEach((m, i) => {
    const end = Math.min(marks[i + 1]?.ts ?? Infinity, m.ts + 3e6), here = main.filter((e) => e.ts >= m.ts && e.ts < end), type = (e) => e.args.data?.type;
    const told = here.filter((e) => e.name === "EventDispatch"), keys = told.filter((e) => type(e) === "keydown");
    const first = told.find((e) => type(e) === "pointerup") ?? keys[1] ?? keys[0];            // (Control comes first)
    if (!first) return;
    const press = told.filter((e) => e.ts >= first.ts && e.ts < first.ts + 60000 && ["pointerup", "click", "keydown", "mousedown", "mouseup"].includes(type(e))), last = press.at(-1);
    const frame = here.find((e) => e.name.endsWith("BeginMainFrame") && e.ts >= last.ts);
    if (!frame) return;
    const part = {}; let paintedTo = 0;
    for (const e of here) if (e.ts >= frame.ts && e.ts < frame.ts + frame.dur && PARTS[e.name] && !(e.name === "Paint" && e.ts < paintedTo)) { part[PARTS[e.name]] = (part[PARTS[e.name]] ?? 0) + e.dur / 1000; if (e.name === "Paint") paintedTo = e.ts + e.dur; }
    const one = { total: (frame.ts + frame.dur - first.ts) / 1000, hand: press.reduce((n, e) => n + e.dur, 0) / 1000, frame: frame.dur / 1000, part };
    if (each) console.log(m.name.slice(2).padEnd(18), one.total.toFixed(1).padStart(6), "handlers", one.hand.toFixed(1), "frame", one.frame.toFixed(1), Object.entries(part).map(([k, v]) => `${k} ${v.toFixed(1)}`).join(" "));
    seen.set(m.name.slice(2), [...(seen.get(m.name.slice(2)) ?? []), one]);
  });
  const mid = (l) => { const s = [...l].sort((a, b) => a - b); return (s[(s.length - 1) >> 1] + s[s.length >> 1]) / 2; }, f = (n) => n.toFixed(1).padStart(8);
  console.log("ms".padEnd(18), "tries", "  median", "   worst", "in 22 ms", "handlers", "   frame", ...["style", "layout", "prepaint", "paint", "layerize", "hit"].map((p) => p.padStart(8)));
  for (const [name, l] of [...seen].sort((a, b) => a[0].slice(2).localeCompare(b[0].slice(2)) || a[0].localeCompare(b[0])))
    console.log(name.padEnd(18), String(l.length).padStart(5), f(mid(l.map((x) => x.total))), f(Math.max(...l.map((x) => x.total))), `${l.filter((x) => x.total <= 22).length} of ${l.length}`.padStart(8), f(mid(l.map((x) => x.hand))), f(mid(l.map((x) => x.frame))),
      ...["style", "layout", "prepaint", "paint", "layerize", "hit"].map((p) => f(mid(l.map((x) => x.part[p] ?? 0)))));
}
