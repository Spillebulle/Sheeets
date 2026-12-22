// `sound-memory.mjs` on the owner's tablet: the same page, opened in the
// tablet's Chrome (a tab of its own, closed after; the installed app and its
// data are not touched), the sound files served from this PC through `adb
// reverse`, driven over Chrome's DevTools socket.  The renderer's memory is
// read with `dumpsys meminfo` (its total PSS).
// SHEEETS_TABLET=<ip>:<port> node tools/sound-memory-tablet.mjs <piece.sound.json ...> [--live pianogrand,...]
import { chromium } from "playwright-core";
import { createServer } from "vite";
import { existsSync, readFileSync } from "node:fs";
import { execSync } from "node:child_process";
import { basename, join } from "node:path";
import { soundFolder } from "./sound-files.mjs";

const device = process.env.SHEEETS_TABLET, adb = (c) => execSync(`adb ${device ? `-s ${device} ` : ""}${c}`).toString();
const args = process.argv.slice(2), at = args.indexOf("--live");
const pieces = (at < 0 ? args : args.slice(0, at)), lives = at < 0 ? [] : args[at + 1].split(",");
const PORT = 5197, MB = (n) => Math.round(n / 1e6);

// the files by sha256, as the server answers `/api/sounds/builtin/<sha>`
const files = new Map(), folder = soundFolder();
for (const [name, is] of Object.entries(JSON.parse(readFileSync("src/lib/sounds.json", "utf8")).sounds)) {
  (is.parts ?? []).forEach(([sha], n) => files.set(sha, join(folder, "parts", `${name}.${n}.flac`)));
  if (existsSync(join(folder, `${name}.flac`))) files.set(is.sum, join(folder, `${name}.flac`));
}
const server = await createServer({
  root: process.cwd(), logLevel: "error", server: { port: PORT, strictPort: true, host: "127.0.0.1" },
  plugins: [{ name: "sounds", configureServer(s) {
    s.middlewares.use((req, res, next) => {
      if (req.url === "/sound-memory.html") { res.setHeader("Content-Type", "text/html"); res.end('<!doctype html><script type="module" src="/tools/sound-memory.ts"></script>'); return; }
      const m = /^\/api\/sounds\/builtin\/([0-9a-f]{64})$/.exec(req.url ?? ""), file = m && files.get(m[1]);
      if (!m) return next();
      if (!file || !existsSync(file)) { res.statusCode = 404; res.end("{}"); return; }
      const body = readFileSync(file);
      res.setHeader("Content-Type", "audio/flac");
      res.setHeader("Content-Length", body.length);
      res.end(body);
    });
  } }],
});
await server.listen();
adb(`reverse tcp:${PORT} tcp:${PORT}`);
adb("forward tcp:9333 localabstract:chrome_devtools_remote");
console.log("battery saver", adb("shell settings get global low_power").trim(), "|", adb("shell dumpsys battery").match(/AC powered: \w+/)?.[0]);

/** The renderer that holds the page: Chrome's sandboxed process with the most memory, its total PSS in MB. */
function rendererMB() {
  const ps = adb("shell ps -A -o PID,NAME").split("\n").filter((l) => /com\.android\.chrome:sandboxed_process/.test(l)).map((l) => l.trim().split(/\s+/)[0]);
  const pss = ps.map((pid) => { const m = /TOTAL PSS:\s+(\d+)/.exec(adb(`shell dumpsys meminfo ${pid}`)) ?? /TOTAL\s+(\d+)/.exec(adb(`shell dumpsys meminfo ${pid}`)); return m ? Number(m[1]) * 1024 : 0; });
  return MB(Math.max(0, ...pss));
}

async function opened() {
  adb(`shell am start -a android.intent.action.VIEW -d http://localhost:${PORT}/sound-memory.html com.android.chrome`);
  await new Promise((r) => setTimeout(r, 3000));
  // Chrome's DevTools socket can refuse while Chrome is starting: a few tries
  let browser;
  for (let n = 0; !browser; n++) browser = await chromium.connectOverCDP("http://127.0.0.1:9333").catch((e) => { if (n > 5) throw e; return new Promise((r) => setTimeout(r, 3000)); });
  const page = browser.contexts().flatMap((c) => c.pages()).find((p) => p.url().includes(`:${PORT}/sound-memory`));
  if (!page) throw new Error("the page did not open on the tablet");
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.waitForFunction(() => document.title === "ready", null, { timeout: 180000 });
  const settle = async () => { await new Promise((r) => setTimeout(r, 4000)); return rendererMB(); };
  return { browser, page, settle };
}

async function closed(o) {
  // a fresh start each case: the tab closed, so its renderer goes, its IndexedDB of sounds left empty
  await o.page.evaluate(() => new Promise((done) => { const r = indexedDB.deleteDatabase("sheeets-builtin-sounds"); r.onsuccess = r.onerror = r.onblocked = () => done(null); }));
  await o.page.close();
  await o.browser.close();
  await new Promise((r) => setTimeout(r, 3000));
}

for (const file of pieces) {
  const sound = JSON.parse(readFileSync(file, "utf8")), name = basename(file);
  if (!process.env.SHEEETS_AFTER_ONLY) {
    // the way before may take the tab down: that is a measurement too
    const o = await opened(), empty = await o.settle();
    try {
      const got = await o.page.evaluate((s) => window.whole(s), sound);
      console.log(`TABLET ${name} whole sounds (before): ${got.sounds} sounds, ${MB(got.bytes)} MB decoded, ${got.all} ms; renderer ${empty} -> ${await o.settle()} MB`);
      await closed(o);
    } catch (e) {
      console.log(`TABLET ${name} whole sounds (before): failed, ${String(e).split("\n")[0]}`);
      await o.browser.close().catch(() => {});
      await new Promise((r) => setTimeout(r, 3000));
    }
  }
  {
    const o = await opened(), empty = await o.settle();
    const one = await o.page.evaluate((s) => window.piece(s), sound), r1 = await o.settle();
    const two = await o.page.evaluate((s) => window.piece(s), sound);
    const mid = await o.page.evaluate((s) => window.piece(s, s.seconds / 2), sound);
    console.log(`TABLET ${name} parts (after): ${two.held.parts} parts, ${MB(two.held.bytes)} MB decoded; ready to start after ${one.first} ms fetched / ${two.first} ms kept on the device; from the middle ${mid.first} ms; renderer ${empty} -> ${r1} MB`);
    await closed(o);
  }
}
for (const name of lives) {
  const o = await opened(), empty = await o.settle();
  const got = await o.page.evaluate((n) => window.live(n), name);
  console.log(`TABLET ${name} live: ${got.parts} parts, whole ${MB(got.whole)} MB; playable after ${got.ready} ms (${MB(got.atReady.bytes)} MB), ahead ${MB(got.ahead.bytes)} MB in ${got.aheadMs} ms,`
    + ` every key at every touch ${MB(got.played.bytes)} MB in ${got.played.parts} parts; a key not decoded waits ${got.wait ? `${got.wait.median} ms (worst ${got.wait.worst}, ${got.wait.n} keys)` : "-"}; renderer ${empty} -> ${await o.settle()} MB`);
  await closed(o);
}
adb(`reverse --remove tcp:${PORT}`);
adb("forward --remove tcp:9333");
await server.close();
