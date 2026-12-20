// The Record strip in Edit, both themes at four widths, with a fake MIDI
// keyboard (an M32 as Windows names it): never a real port.  With --keys, a
// few keys are played into Edit first (step entry), on the piece given, which
// they change: use a made-up piece imported for it.
// node tools/record-shots.mjs <base-url> <token-file> <out-dir> <piece> [--keys] [--none]
import { chromium } from "playwright-core";
import { readFileSync, mkdirSync } from "node:fs";

const [base, tokenFile, out, piece, ...flags] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });
const fakeMidi = () => {
  const input = { id: "in-0", name: "KOMPLETE KONTROL M32 MIDI", manufacturer: "Native Instruments", state: "connected", connection: "open", type: "input", onmidimessage: null, open: async () => {} };
  const output = { id: "out-0", name: "KOMPLETE KONTROL M32 MIDI", manufacturer: "Native Instruments", state: "connected", connection: "open", type: "output", send: () => {} };
  window.__midiIn = input;
  navigator.requestMIDIAccess = async () => ({ inputs: new Map([["in-0", input]]), outputs: new Map([["out-0", output]]), onstatechange: null, sysexEnabled: true });
  localStorage.setItem("sheeets.instruments", JSON.stringify({ midi: true }));
};
const sizes = [["wide", 1440, 900], ["lying", 1280, 800], ["upright", 800, 1280], ["phone", 390, 844]];
const keys = flags.includes("--keys"), none = flags.includes("--none");
for (const scheme of keys ? ["dark"] : ["dark", "light"]) for (const [name, width, height] of keys ? [sizes[1]] : sizes) {
  const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme });
  await context.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
  if (!none) await context.addInitScript(fakeMidi);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.goto(`${base}/#/piece/${piece}/edit`);
  await page.waitForTimeout(keys ? 6000 : 3000);   // Edit hears keys once it is drawn
  await page.evaluate(() => document.activeElement?.blur());
  if (keys) {
    const play = async (k, down = 250) => {
      await page.evaluate((k) => window.__midiIn.onmidimessage?.({ data: new Uint8Array([0x90, k, 90]), timeStamp: performance.now() }), k);
      await page.waitForTimeout(down);
      await page.evaluate((k) => window.__midiIn.onmidimessage?.({ data: new Uint8Array([0x80, k, 0]), timeStamp: performance.now() }), k);
      await page.waitForTimeout(900);
    };
    for (const k of [60, 62, 64, 66]) await play(k);
    // a chord: the second key down while the first is held
    await page.evaluate(() => window.__midiIn.onmidimessage?.({ data: new Uint8Array([0x90, 67, 90]), timeStamp: performance.now() }));
    await page.waitForTimeout(900);
    await page.evaluate(() => { for (const k of [71, 74]) window.__midiIn.onmidimessage?.({ data: new Uint8Array([0x90, k, 90]), timeStamp: performance.now() }); });
    await page.waitForTimeout(1500);
    await page.evaluate(() => { for (const k of [67, 71, 74]) window.__midiIn.onmidimessage?.({ data: new Uint8Array([0x80, k, 0]), timeStamp: performance.now() }); });
    await page.waitForTimeout(1500);
    console.log("hint:", await page.locator(".hint").first().textContent().catch(() => "?"));
  }
  await page.click("[data-record-button]");
  await page.waitForTimeout(1200);
  const file = `${out}/record${keys ? "-keys" : none ? "-none" : ""}-${name}-${scheme}.png`;
  await page.screenshot({ path: file });
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  console.log(file, wide > 0 ? `SCROLLS SIDEWAYS by ${wide}px` : "");
  await context.close();
}
await browser.close();
