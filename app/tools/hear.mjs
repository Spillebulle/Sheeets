// Plays a MusicXML file in the editor in a real browser and writes down what
// comes out of it as a WAV file, to be listened to or measured.  The piece is
// put on the server it is pointed at and deleted again, so point it at a local
// one.  --without: as if no recording could be had.
// node tools/hear.mjs <base-url> <token-file> <score.musicxml> <out.wav> [--without]
import { chromium } from "playwright-core";
import { basename } from "node:path";
import { readFileSync, writeFileSync } from "node:fs";

const [base, tokenFile, score, out, without] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim(), auth = { Authorization: `Bearer ${token}` };
const form = new FormData();
form.append("file", new Blob([readFileSync(score)]), basename(score));
const put = await fetch(`${base}/api/pieces/import`, { method: "POST", headers: auth, body: form });
if (!put.ok) throw new Error(await put.text());
const { piece } = await put.json();

const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
page.on("pageerror", (e) => console.log("pageerror", e.message));
if (without) await page.route("**/api/sounds/builtin/*", (r) => r.abort());
await page.addInitScript((t) => {
  localStorage.setItem("sheeets.token", t);
  const connect = AudioNode.prototype.connect;
  AudioNode.prototype.connect = function (to, ...more) {
    if (to instanceof AudioDestinationNode && this.context instanceof AudioContext && !window.heard) {
      const c = this.context, ear = c.createScriptProcessor(4096, 2, 2);
      window.heard = { rate: c.sampleRate, left: [], right: [] };
      ear.onaudioprocess = (e) => { window.heard.left.push(e.inputBuffer.getChannelData(0).slice()); window.heard.right.push(e.inputBuffer.getChannelData(1).slice()); };
      connect.call(this, ear);
      connect.call(ear, to);
    }
    return connect.call(this, to, ...more);
  };
}, token);
await page.goto(`${base}/#/piece/${piece}/edit`);
await page.waitForSelector(".spot.desk-row .ink:not(.off) g.measure");
await page.waitForTimeout(500);
await page.keyboard.press("Escape"); await page.keyboard.press("Escape");
const began = Date.now();
await page.click('.editor [data-play]');
await page.waitForSelector('[data-play="true"]');
console.log(`it sounds ${Date.now() - began} ms after the press`);
await page.waitForSelector('[data-play="false"]', { timeout: 600000 });
const heard = await page.evaluate(() => {
  const join = (list) => { const n = list.reduce((s, b) => s + b.length, 0), all = new Int16Array(n); let at = 0;
    for (const b of list) for (const v of b) all[at++] = Math.max(-1, Math.min(1, v)) * 32767; return all; };
  const l = join(window.heard.left), r = join(window.heard.right), both = new Int16Array(l.length * 2);
  for (let k = 0; k < l.length; k++) { both[2 * k] = l[k]; both[2 * k + 1] = r[k]; }
  const bytes = new Uint8Array(both.buffer); let text = "";
  for (let k = 0; k < bytes.length; k += 32768) text += String.fromCharCode(...bytes.subarray(k, k + 32768));
  return { rate: window.heard.rate, data: btoa(text) };
});
const data = Buffer.from(heard.data, "base64"), head = Buffer.alloc(44);
head.write("RIFF", 0); head.writeUInt32LE(36 + data.length, 4); head.write("WAVEfmt ", 8); head.writeUInt32LE(16, 16); head.writeUInt16LE(1, 20); head.writeUInt16LE(2, 22);
head.writeUInt32LE(heard.rate, 24); head.writeUInt32LE(heard.rate * 4, 28); head.writeUInt16LE(4, 32); head.writeUInt16LE(16, 34); head.write("data", 36); head.writeUInt32LE(data.length, 40);
writeFileSync(out, Buffer.concat([head, data]));
await browser.close();
await fetch(`${base}/api/pieces/${piece}`, { method: "DELETE", headers: auth });
