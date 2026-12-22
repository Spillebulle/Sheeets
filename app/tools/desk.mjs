// The editor's desk as the app runs it, in node: answers what a file asks and
// says how long each took.  `tools/desk_check.py` holds the answers against
// the server's own.
//   node tools/desk.mjs case.json answers.json
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { loadPyodide } from "pyodide";
import createVerovioModule from "verovio/wasm";
import { enableLog, LOG_ERROR, VerovioToolkit } from "verovio/esm";

const [, , from, to] = process.argv;
const given = JSON.parse(readFileSync(from, "utf8"));
const began = performance.now();
const python = await loadPyodide();
const engraver = await createVerovioModule();
const made = new VerovioToolkit(engraver);
enableLog(LOG_ERROR, engraver);
python.unpackArchive(new Uint8Array(readFileSync(fileURLToPath(new URL("../public/desk/sheeets.zip", import.meta.url)))), "zip");
const boot = python.pyimport("boot");
boot.engraver({
  setOptions: (text) => made.setOptions(JSON.parse(text)), resetOptions: () => made.resetOptions(),
  loadData: (text) => made.loadData(text), getPageCount: () => made.getPageCount(),
  renderToSVG: (page) => made.renderToSVG(page), getMEI: () => made.getMEI(),
  getPageWithElement: (id) => made.getPageWithElement(id),
  redoLayout: (text) => made.redoLayout(JSON.parse(text)),
});
const started = performance.now() - began;
boot.put("v", given.music, given.title, JSON.stringify(given.spans));
boot.laid("{}", JSON.stringify(given.index));
const answers = [], took = [], quick = [], quickTook = [];
for (const ask of given.asks) {
  const began = performance.now();
  quick.push(ask.ops.length ? JSON.parse(boot.quick(JSON.stringify(ask))) : null);
  quickTook.push(performance.now() - began);
  const at = performance.now();
  answers.push(JSON.parse(boot.preview(JSON.stringify(ask))));
  took.push(performance.now() - at);
  boot.ready_for(JSON.stringify(ask));
}
const at = performance.now();
const sound = JSON.parse(boot.sound(JSON.stringify(given.asks.at(-1))));
writeFileSync(to, JSON.stringify({ started, took, answers, quick, quickTook, sound, sounded: performance.now() - at }));
