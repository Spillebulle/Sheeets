// What a long session of edits holds in the editor's own runtime, and what an undo costs there, by how far back.
//   node tools/desk-undo.mjs <sheeets.zip> <case.json> <states kept> [presses=14]
// The case is desk-stages.mjs's.  Each press is `quick`, `preview` and `ready_for`; every fourth is saved.
import { readFileSync } from "node:fs";
import { loadPyodide } from "pyodide";
import createVerovioModule from "verovio/wasm";
import { enableLog, LOG_ERROR, VerovioToolkit } from "verovio/esm";

const [, , zip, from, keep, presses = "14"] = process.argv;
const given = JSON.parse(readFileSync(from, "utf8"));
const python = await loadPyodide(), engraver = await createVerovioModule(), made = new VerovioToolkit(engraver);
enableLog(LOG_ERROR, engraver);
python.unpackArchive(new Uint8Array(readFileSync(zip)), "zip");
const boot = python.pyimport("boot"), say = JSON.stringify;
boot.engraver({
  setOptions: (text) => made.setOptions(JSON.parse(text)), resetOptions: () => made.resetOptions(), loadData: (text) => made.loadData(text),
  getPageCount: () => made.getPageCount(), renderToSVG: (page) => made.renderToSVG(page), getMEI: () => made.getMEI({}),
  getPageWithElement: (id) => made.getPageWithElement(id), redoLayout: (text) => made.redoLayout(JSON.parse(text)),
});
if (+keep) python.runPython(`import boot; boot._desk.keep = ${+keep}`);
boot.put("v", given.music, given.title, say(given.spans));
boot.laid(say(given.view), say(given.index));
boot.warm(say({ ops: [], version: "v" }));
const [part, notes] = JSON.parse(python.runPython(`
import json, boot
_p = boot._shelf.source().getroot().find('part')
json.dumps([_p.get('id'), [[m, n] for m, me in enumerate(_p.findall('measure')) for n, note in enumerate(me.findall('note')) if note.find('rest') is None and note.find('chord') is None and note.find('grace') is None]])`));
const heap = () => (python._module.HEAPU8.length / 2 ** 20).toFixed(0), at = notes.length >> 1;
const press = (ops, version) => {
  const t = performance.now(); boot.quick(say({ ops, version })); const q = performance.now() - t;
  boot.preview(say({ ops, version, view: given.view })); boot.ready_for(say({ ops, version })); return q;
};
const op = (k) => { const [measure, n] = notes[at + (k % 3)]; return { op: "move", part, measure, notes: [n], steps: k % 2 ? -1 : 1 }; };
console.log(`warm: heap ${heap()} MB`);
const ops = [];
for (let k = 0; k < +presses; k++) { ops.push(op(k)); press(ops, "v"); }
console.log(`${presses} presses, none saved: heap ${heap()} MB`);
for (const back of [1, 2, 3, 5, 8, 12]) {
  if (back >= +presses) break;
  const t = performance.now(); boot.quick(say({ ops: ops.slice(0, -back), version: "v" })); console.log(`undo of ${back}: ${(performance.now() - t).toFixed(0)} ms`);
}
let version = "v", now = ops;
for (let s = 0; s < 6; s++) {
  boot.saved(say({ ops: now, from: version, version: `s${s}` })); version = `s${s}`; if (s >= 2) boot.drop(s === 2 ? "v" : `s${s - 3}`); now = [];
  for (let k = 0; k < 4; k++) { now = [...now, op(k)]; press(now, version); }
}
console.log(`6 saves of 4 presses more: heap ${heap()} MB, states ${python.runPython("len(boot._desk.held)")}`);
