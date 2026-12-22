// The app on the tablet started anew with other editor code (`npm run desk` makes public/desk/sheeets.zip) in place of its server's,
// for measuring a branch's Python with no APK and no deploy.  Holds as long as it runs: `node tools/tablet-desk-zip.mjs <zip> &`, then measure, then stop it.
// SHEEETS_TABLET and ADB as for tablet.mjs.
import { readFileSync } from "node:fs"; import { execFileSync } from "node:child_process";
const adb = (...a) => execFileSync(process.env.ADB, ["-s", process.env.SHEEETS_TABLET, ...a], { encoding: "utf8", timeout: 20000 });
const pid = adb("shell", "pidof", "io.github.spillebulle.sheeets").trim();
const sock = (adb("shell", "cat", "/proc/net/unix").match(/webview_devtools_remote_\d+/g) ?? []).find((x) => x.endsWith("_" + pid));
adb("forward", "tcp:9229", `localabstract:${sock}`);
const t = (await (await fetch("http://127.0.0.1:9229/json/list")).json()).find((t) => t.type === "page");
const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise((ok) => (ws.onopen = ok)); let id = 0;
const wait = new Map(); ws.onmessage = (e) => { const m = JSON.parse(e.data); wait.get(m.id)?.(m); };
const send = (method, params = {}) => new Promise((ok) => { wait.set(++id, ok); ws.send(JSON.stringify({ id, method, params })); });
const zip = process.argv[2] ? readFileSync(process.argv[2]).toString("base64") : "";
await send("Page.enable");
if (zip) await send("Page.addScriptToEvaluateOnNewDocument", { source: `(() => { const b = Uint8Array.from(atob("${zip}"), (c) => c.charCodeAt(0)); const real = Response.prototype.arrayBuffer; Response.prototype.arrayBuffer = async function () { const got = await real.call(this); if (got.byteLength > 150000 && got.byteLength < 600000 && new DataView(got).getUint16(0) === 0x504b) { window.__swapped = got.byteLength; return b.buffer.slice(0); } return got; }; })()` });
await send("Page.reload"); console.log("held"); setInterval(() => {}, 1e6);
