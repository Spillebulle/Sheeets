// Score playback with the owner's own sounds: the list of parts on the stand
// with what each is played with (a variant, a brought-in instrument), and a
// piece sent over MIDI (a fake output, so no real port is opened).  Both
// themes, three widths.  Use an invented piece on a local server.
// node tools/listen-variants.mjs <base> <token-file> <piece-id> <out-dir>
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, piece, out] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge", args: ["--autoplay-policy=no-user-gesture-required"] });

const seed = ([token, midi]) => {
  localStorage.setItem("sheeets.token", token);
  localStorage.setItem("sheeets.variants", JSON.stringify({ list: [{ id: "v1", name: "Marimba, warm and far", base: "marimba", volume: -3, pan: -0.2, tune: 0, a4: 442, transpose: 0,
    curve: "soft", fixed: 100, attack: 0.04, decay: 0.3, sustain: 1, release: null, bright: 0.7, muted: [], room: 0.35 }], live: {}, score: { marimba: "v:v1" } }));
  if (midi) {
    localStorage.setItem("sheeets.midiout", JSON.stringify({ port: "loopMIDI Port", live: false, score: true, alsoHere: false, offset: 0, programs: true, channel: 1 }));
    const output = { id: "o1", name: "loopMIDI Port", manufacturer: "", state: "connected", connection: "open", type: "output", send: (d, at) => (window.__sent ??= []).push([d, Math.round(at ?? -1)]) };
    navigator.requestMIDIAccess = async () => ({ inputs: new Map(), outputs: new Map([["o1", output]]), onstatechange: null, sysexEnabled: true });
  }
  const start = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function (...a) { window.__started = (window.__started ?? 0) + 1; return start.apply(this, a); };
};

for (const midi of [false, true]) for (const scheme of ["dark", "light"]) for (const [name, width, height] of [["wide", 1440, 900], ["upright", 800, 1280], ["phone", 390, 844]]) {
  if (midi && (scheme === "light" || name !== "wide")) continue;
  const context = await browser.newContext({ viewport: { width, height }, colorScheme: scheme });
  await context.addInitScript(seed, [token, midi]);
  const page = await context.newPage();
  page.on("pageerror", (e) => console.log("pageerror", e.message));
  await page.goto(`${base}/#/piece/${piece}/play`);
  await page.waitForTimeout(3000);
  await page.mouse.click(width / 2, height / 2);
  await page.waitForTimeout(500);
  await page.click("[data-listen-start]");
  await page.waitForTimeout(1500);
  const more = page.locator('[aria-label="How fast, and the rest"]');
  if (await more.count()) { await more.click(); await page.waitForTimeout(300); }
  await page.click('[data-listen] [aria-label="Instruments"]');
  await page.waitForTimeout(1200);
  const tag = midi ? "midi" : "parts";
  await page.screenshot({ path: `${out}/listen-${tag}-${name}-${scheme}.png` });
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) console.log(`SIDEWAYS ${name} ${scheme}`);
  const chosen = await page.evaluate(() => [...document.querySelectorAll("[data-part-sound]")].map((s) => s.selectedOptions[0]?.textContent));
  console.log(tag, name, scheme, "chosen", JSON.stringify(chosen), "started", await page.evaluate(() => window.__started ?? 0));
  if (midi) {
    await page.waitForTimeout(2000);
    console.log("sent", JSON.stringify(await page.evaluate(() => (window.__sent ?? []).slice(0, 8))), "of", await page.evaluate(() => (window.__sent ?? []).length));
  }
  await context.close();
}
await browser.close();
