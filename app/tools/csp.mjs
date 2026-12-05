// What the built app's own policy lets a drawn page do: staff lines get their
// ink from a <style> inside Verovio's SVG, and a policy that stops it draws
// notes on no staves.  The browser's copy has no policy, so only the app shows it.
// node tools/csp.mjs <path to the built app>   (Windows: it has a debugging port)
import { chromium } from "playwright-core";
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const app = spawn(process.argv[2], [], { env: { ...process.env, WEBVIEW2_USER_DATA_FOLDER: mkdtempSync(join(tmpdir(), "sheeets-csp-")),
  WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: "--remote-debugging-port=9344" } });
let browser;
for (let i = 0; i < 40 && !browser; i++) {
  await new Promise((r) => setTimeout(r, 500));
  browser = await chromium.connectOverCDP("http://127.0.0.1:9344").catch(() => null);
}
const page = browser.contexts()[0].pages()[0];
await page.waitForSelector("#app *", { state: "attached" });
await page.waitForTimeout(500);
const found = await page.evaluate(async () => {
  const policy = (await fetch(location.href)).headers.get("content-security-policy") ?? document.querySelector("meta[http-equiv]")?.content ?? "";
  const box = document.createElement("div");
  box.innerHTML = '<svg id="t"><style>#t path {stroke:currentColor}</style><path d="M0 0 L9 0" stroke-width="13"/></svg>';
  document.body.append(box);
  const stroke = getComputedStyle(box.querySelector("path")).stroke;
  box.remove();
  // The editor's Python and its engraver are WebAssembly (`src/desk/`).
  const wasm = await WebAssembly.compile(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0])).then(() => true, () => false);
  return { wasm, style: policy.split(";").find((p) => p.includes("style-src")), stroke };
});
console.log(found);
await browser.close().catch(() => {});
app.kill();
process.exit(found.stroke === "none" || !found.wasm ? 1 : 0);
