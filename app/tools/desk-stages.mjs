// Where the time of a page engraved again goes, in the editor's own runtime (Pyodide and Verovio in node).
//   node tools/desk-stages.mjs <sheeets.zip> <case.json> [presses=8] [bar=middle]
// The case is {music, title, spans, index, view}.  Each press is made after the one before, as the app makes them:
// `quick`, then `preview`, then `ready_for`.  Printed: the median of each stage, in ms.
import { readFileSync } from "node:fs";
import { loadPyodide } from "pyodide";
import createVerovioModule from "verovio/wasm";
import { enableLog, LOG_ERROR, VerovioToolkit } from "verovio/esm";

const [, , zip, from, presses = "8", bar = "-1"] = process.argv;
const given = JSON.parse(readFileSync(from, "utf8"));
const python = await loadPyodide(), engraver = await createVerovioModule(), made = new VerovioToolkit(engraver);
enableLog(LOG_ERROR, engraver);
python.unpackArchive(new Uint8Array(readFileSync(zip)), "zip");
const boot = python.pyimport("boot");
const spent = {}, add = (name, ms) => { (spent[name] ??= []).push(ms); };
const timed = (name, work) => (...args) => { const at = performance.now(); try { return work(...args); } finally { add(name, performance.now() - at); } };
boot.engraver({
  setOptions: timed("v setOptions", (text) => made.setOptions(JSON.parse(text))), resetOptions: timed("v resetOptions", () => made.resetOptions()),
  loadData: timed("v loadData", (text) => made.loadData(text)), getPageCount: () => made.getPageCount(),
  renderToSVG: timed("v renderToSVG", (page) => made.renderToSVG(page)), getMEI: () => made.getMEI({}),
  getPageWithElement: timed("v pageWith", (id) => made.getPageWithElement(id)),
  redoLayout: (text) => made.redoLayout(JSON.parse(text)),
});
python.globals.set("_add", add);
python.runPython(`
import time, functools
from sheeets import edits, breaks
from sheeets.server import desk, render, viewer, one_page
def wrap(owner, name, label=None):
    was = getattr(owner, name)
    static = isinstance(owner.__dict__.get(name), staticmethod) if isinstance(owner, type) else False
    @functools.wraps(was)
    def inner(*a, **k):
        t = time.perf_counter()
        try: return was(*a, **k)
        finally: _add(label or name, 1000 * (time.perf_counter() - t))
    setattr(owner, name, staticmethod(inner) if static else inner)
for o, n in [(desk.Desk, 'replay'), (desk.Desk, 'drawn'), (desk.Desk, 'laid_out'), (desk.Desk, 'whole'), (desk.Desk,'_still_read_so'),
             (one_page, 'window_tree'), (one_page, 'same'), (one_page,'unkept'), (one_page, 'draw'), (viewer.Print, '_dressed'), (viewer.Print, '_draw'), (viewer.Print,'_headed'),
             (viewer,'labelled'), (viewer,'page_breaks'), (viewer,'movement_starts'), (render, '_prepared'), (render, '_drawn'), (render, 'draw_pages'), (render, 'hairpins_after_dynamics'),
             (render, 'circled_heads_full_size'), (render, 'let_ring_to_bar_end'), (render, 'without_lines_undrawn'), (breaks, 'held_lines'),
             (render,'off_the_page'), (render,'with_cue_rolls'), (render,'with_odd_heads'), (render,'with_rests_on_every_staff'), (render, '_following'), (render, 'repeats_apart'), (render, 'for_verovio'), (render, 'five_for_one'), (render, 'cue_rolls'), (render, 'odd_heads'), (render, 'with_repeat_signs'), (breaks, 'signs_whole'), (render, '_repeats_apart'), (render, '_five_for_one'), (render, '_for_verovio'), (render, '_cue_rolls'), (render, '_odd_heads'),
             (edits, 'model'), (edits, 'apply'), (desk, 'copied'), (desk, 'flagged')]:
    if hasattr(o, n): wrap(o, n)
`);
const med = (l) => [...l].sort((a, b) => a - b)[l.length >> 1];
boot.put("v", given.music, given.title, JSON.stringify(given.spans));
boot.laid(JSON.stringify(given.view), JSON.stringify(given.index));
if (boot.warm) boot.warm(JSON.stringify({ ops: [], version: "v" })); else { boot.preview(JSON.stringify({ ops: [], page: 1, view: given.view })); boot.ready_for(JSON.stringify({ ops: [] })); }
const found = JSON.parse(python.runPython(`
import json
_t = boot._shelf.source() if hasattr(boot := __import__('boot'), '_shelf') else None
_p = _t.getroot().find('part'); _ms = _p.findall('measure')
json.dumps([_p.get('id'), [[m, n] for m, me in enumerate(_ms) for n, note in enumerate(me.findall('note')) if note.find('rest') is None and note.find('chord') is None and note.find('grace') is None]])`));
const [part, notes] = found, near = +bar < 0 ? notes[notes.length >> 1][0] : +bar, at = notes.findIndex(([m]) => m >= near);
const ops = [], all = { quick: [], preview: [], "answer kB": [], "parse": [] };
for (const key in spent) delete spent[key];
const each = [];
for (let k = 0; k < +presses; k++) {
  const [measure, n] = notes[at + (k % 3)];
  ops.push({ op: "move", part, measure, notes: [n], steps: k % 2 ? -1 : 1 });
  let t = performance.now(); boot.quick(JSON.stringify({ ops })); all.quick.push(performance.now() - t);
  const before = Object.fromEntries(Object.entries(spent).map(([a, b]) => [a, b.length]));
  t = performance.now(); const text = boot.preview(JSON.stringify({ ops, view: given.view })); all.preview.push(performance.now() - t);
  each.push(Object.fromEntries(Object.entries(spent).map(([a, b]) => [a, b.slice(before[a] ?? 0).reduce((x, y) => x + y, 0)])));
  t = performance.now(); const got = JSON.parse(text); all.parse.push(performance.now() - t); all["answer kB"].push(text.length / 1024);
  if (got.refused) console.log("refused", got.refused);
  if (!k) console.log(`page ${got.page}, ${got.bars.length} bars, svg ${got.svg.length >> 10} kB`);
  boot.ready_for(JSON.stringify({ ops }));
}
for (const [k, v] of Object.entries(all)) console.log(k.padEnd(28), med(v).toFixed(1).padStart(8), "  max", Math.max(...v).toFixed(1));
console.log("-- inside preview, sum a press, median");
for (const k of Object.keys(spent)) { const v = each.map((e) => e[k] ?? 0); if (med(v) >= 0.3) console.log("  " + k.padEnd(26), med(v).toFixed(1).padStart(8)); }
