// Several files chosen at once: what is asked before they are sent, and what
// is kept without being read.
// node tools/upload-walk.mjs <base-url> <token-file> <out-dir> <a.pdf>
import { chromium } from "playwright-core";
import { mkdirSync, readFileSync } from "node:fs";

const [base, tokenFile, out, pdf] = process.argv.slice(2);
const token = readFileSync(tokenFile, "utf8").trim();
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 800, height: 1280 } });
let bad = 0;
const check = (what, ok) => { if (!ok) bad++; console.log(`${ok ? "ok " : "BAD"} ${what}`); };
page.on("pageerror", (e) => { bad++; console.log("pageerror", e.message); });
await page.addInitScript((t) => localStorage.setItem("sheeets.token", t), token);
await page.goto(`${base}/#/upload`);

const buffer = readFileSync(pdf);
const files = (n) => Array.from({ length: n }, (_, k) => ({ name: `part ${k + 1}.pdf`, mimeType: "application/pdf", buffer }));
await page.locator("input[type=file]").setInputFiles(files(3));
check("three files are three pieces", (await page.locator(".chosen .item").count()) === 3);
check("and nothing is said of time", (await page.locator(".slow").count()) === 0);
await page.locator("input[type=file]").setInputFiles([{ name: "part 4.pdf", mimeType: "application/pdf", buffer }, { name: "bad.pdf", mimeType: "application/pdf", buffer: Buffer.from("no") }]);
check("with more it is said", (await page.locator(".slow").textContent()).includes("5 pieces"));
await page.screenshot({ path: `${out}/chosen.png` });
await page.getByRole("button", { name: "Keep the original only" }).click();
check("and not where nothing is to be read", (await page.locator(".slow").count()) === 0);
await page.getByLabel("Title of part 1.pdf").fill("The named one");
await page.getByRole("button", { name: "Upload 5 pieces" }).click();
await page.locator(".chosen .error").waitFor();
await page.getByRole("button", { name: "Upload 1 piece" }).waitFor();
check("the one that is not a PDF stays, with why", (await page.locator(".chosen .item").count()) === 1);
check("the others are in the list, not read", (await page.getByText("Original only, not read").count()) >= 4);
check("under the title it was given", (await page.locator(".row .title", { hasText: "The named one" }).count()) >= 1);
await page.screenshot({ path: `${out}/kept.png` });
await page.goto(`${base}/#/library`);
await page.locator(".piece", { hasText: "The named one" }).first().getByRole("link", { name: "Open" }).click();
await page.locator(".piece[data-piece-mode=play] .spot.seen").first().waitFor();
check("and one opens on the stand", true);
await page.screenshot({ path: `${out}/open.png` });
await browser.close();
process.exit(bad ? 1 : 0);
