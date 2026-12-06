// Made-up pieces for the walks, on the server they are pointed at (a local one):
// a piece of eighths written through the editor, and the same reading on a
// scan of drawn staves kept unread, so the piece has the original and the
// reading.  No score is ever used.
//
// As a module: `madePiece`, `scannedPiece`, `stavesPdf`.  As a program, makes
// what view-walk, offline-walk, listen-walk and head-look are given and prints
// it as JSON:
//
// node tools/walk-pieces.mjs <base-url> <token-file> <out-dir> [<worker-token-file>] [--bars N]
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

export function caller(base, token) {
  const auth = { Authorization: `Bearer ${token}` };
  return {
    json: async (method, path, body) => {
      const r = await fetch(base + path, { method, headers: { ...auth, "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
      if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`);
      return r.json();
    },
    form: async (path, form) => {
      const r = await fetch(base + path, { method: "POST", headers: auth, body: form });
      if (!r.ok) throw new Error(`POST ${path}: ${r.status} ${await r.text()}`);
      return r.json();
    },
    text: async (path) => {
      const r = await fetch(base + path, { headers: auth });
      if (!r.ok) throw new Error(`GET ${path}: ${r.status}`);
      return r.text();
    },
    drop: (path) => fetch(base + path, { method: "DELETE", headers: auth }).catch(() => {}),
  };
}

/** A piece of eighths on the timpani staff, as tools/touch-speed.mjs makes. */
export async function madePiece(call, title, bars) {
  const made = await call.json("POST", "/api/pieces/new", { title, instruments: [{ name: "Timpani", clefs: ["bass"] }], bars });
  const ops = [], steps = ["F", "C", "G", "D", "A"];
  for (let m = 0; m < bars; m++) for (let k = 0; k < 8; k++) ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: `${k}/2`, type: "eighth", dots: 0, step: steps[(m + k) % 5], octave: 2 + ((m + k) % 2) });
  const edited = await call.json("POST", `/api/versions/${made.version}/edits`, { ops });
  return { piece: made.piece, version: edited.version ?? made.version };
}

/** A PDF of `pages` A4 pages of ten empty five-line staves: a scan to keep. */
export function stavesPdf(pages) {
  const objects = [];
  const kids = [];
  for (let p = 0; p < pages; p++) {
    let draw = "1 w\n";
    for (let s = 0; s < 10; s++) for (let l = 0; l < 5; l++) { const y = 780 - s * 72 - l * 7; draw += `50 ${y} m 545 ${y} l S\n`; }
    for (let s = 0; s < 10; s++) for (const x of [50, 174, 298, 422, 545]) { const y = 780 - s * 72; draw += `${x} ${y} m ${x} ${y - 28} l S\n`; }
    const content = 3 + p * 2, page = content + 1;
    objects[content] = `<< /Length ${draw.length} >>\nstream\n${draw}endstream`;
    objects[page] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents ${content} 0 R >>`;
    kids.push(`${page} 0 R`);
  }
  objects[1] = "<< /Type /Catalog /Pages 2 0 R >>";
  objects[2] = `<< /Type /Pages /Kids [${kids.join(" ")}] /Count ${pages} >>`;
  let pdf = "%PDF-1.4\n";
  const offsets = [];
  for (let i = 1; i < objects.length; i++) { offsets[i] = pdf.length; pdf += `${i} 0 obj\n${objects[i]}\nendobj\n`; }
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length}\n0000000000 65535 f \n`;
  for (let i = 1; i < objects.length; i++) pdf += `${String(offsets[i]).padStart(10, "0")} 00000 n \n`;
  pdf += `trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(pdf, "latin1");
}

/** Where the bars of a made piece are on its drawn staves (`stavesPdf`: ten
 *  staves to a page, four bars to a staff), as `/api/versions/<id>/bars`
 *  gives them: a made-up reading keeps no view of the pages, so the server
 *  knows none.  `boxesWhereNone(page)` answers with these where it has none. */
export function drawnBoxes(bars, part = "P1") {
  const edges = [50, 174, 298, 422, 545], boxes = {};
  for (let m = 0; m < bars; m++) {
    const s = Math.floor(m / 4) % 10, top = 780 - s * 72;
    boxes[String(m)] = [Math.floor(m / 40) + 1, edges[m % 4] / 595, (842 - top - 14) / 842, edges[m % 4 + 1] / 595, (842 - top + 28 + 14) / 842];
  }
  return { [part]: boxes };
}
export async function boxesWhereNone(page, bars) {
  await page.route(/\/api\/versions\/[^/]+\/bars$/, async (r) => {
    const got = await r.fetch();
    const json = await got.json().catch(() => ({}));
    await r.fulfill({ response: got, json: Object.keys(json).length ? json : drawnBoxes(bars) });
  });
}

/** A piece with the original (a scan of drawn staves) and a reading (a made
 *  piece's MusicXML).  Given a worker token (`sheeets add-worker`), the scan
 *  is "read" as a worker would post it, with two doubts (bars 1 and 3: two
 *  programs read them differently); otherwise it is kept unread and the
 *  reading given as a version, the way a corrected file comes back.
 *  `doubts` (with a worker): the bars (from 0) to doubt instead, and
 *  `second`: the second program's reading posted beside it (every F an E),
 *  so that each doubt offers its bar to take; `extra`: more doubts, as a
 *  worker writes them. */
export async function scannedPiece(call, title, bars, pages = 3, base = "", worker = "", { doubts = [0, 2], second = false, extra = [] } = {}) {
  const source = await madePiece(call, `${title} (source)`, bars);
  const musicxml = await call.text(`/api/versions/${source.version}/files/score.musicxml`);
  const pdf = stavesPdf(pages);
  const up = new FormData();
  up.append("files", new Blob([pdf], { type: "application/pdf" }), "walk-scan.pdf");
  up.append("title", title);
  up.append("read", worker ? "1" : "0");
  const piece = (await call.form("/api/pieces", up)).piece.id;
  if (worker) {
    const auth = { Authorization: `Bearer ${worker}` };
    const job = (await (await fetch(`${base}/api/worker/claim`, { method: "POST", headers: auth })).json()).job.id;
    const doubt = (measure) => ({ kind: "engines-differ", detail: `the engines read bar ${measure + 1} differently`, page: 1, part: "P1", staff: 1,
      measure, number: String(measure + 1), suggestions: second ? ["the second program: E"] : [], resolved: "" });
    const result = new FormData();
    result.append("musicxml", new Blob([musicxml], { type: "application/xml" }), "score.musicxml");
    result.append("doubts", new Blob([JSON.stringify({ doubts: [...doubts.map(doubt), ...extra], measures: bars, pages: [{ page: 1, first_measure: 0, parts: 1, readings: 1, measures: bars }] })], { type: "application/json" }), "d.json");
    if (second) result.append("second", new Blob([musicxml.replaceAll("<step>F</step>", "<step>E</step>")], { type: "application/xml" }), "second.musicxml");
    result.append("provenance", new Blob(['{"engines": "made up for a walk"}'], { type: "application/json" }), "p.json");
    const posted = await fetch(`${base}/api/worker/jobs/${job}/result`, { method: "POST", headers: auth, body: result });
    if (!posted.ok) throw new Error(`the made-up reading: ${posted.status} ${await posted.text()}`);
    await call.drop(`/api/pieces/${source.piece}`);
    return { piece, version: (await call.json("GET", `/api/pieces/${piece}`)).current_version_id, musicxml, pdf };
  }
  const file = new FormData();
  file.append("file", new Blob([musicxml], { type: "application/vnd.recordare.musicxml+xml" }), "reading.musicxml");
  const version = await call.form(`/api/pieces/${piece}/versions/import`, file);
  await call.drop(`/api/pieces/${source.piece}`);
  return { piece, version: version.version ?? version.id, musicxml, pdf };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  const args = process.argv.slice(2);
  const at = args.indexOf("--bars");
  const bars = at >= 0 ? Number(args.splice(at, 2)[1]) : 160;
  const [base, tokenFile, out, workerFile] = args;
  if (!base || !tokenFile || !out) { console.error("node tools/walk-pieces.mjs <base-url> <token-file> <out-dir> [--bars N]"); process.exit(2); }
  mkdirSync(out, { recursive: true });
  const call = caller(base, readFileSync(tokenFile, "utf8").trim());
  const piece = await madePiece(call, "Walk piece", bars);
  const worker = workerFile ? readFileSync(workerFile, "utf8").trim() : "";
  const scanned = await scannedPiece(call, "Walk piece with a scan", bars, 3, base, worker);
  // The set list's first and last are pieces of their own: view-walk gives
  // the first piece settings of its own and draws on the last.
  const opener = await madePiece(call, "Walk set list opener", 40);
  const third = await madePiece(call, "Walk piece three", 40);
  const setlist = (await call.json("POST", "/api/setlists", { name: "Walk set list", items: [{ piece_id: opener.piece }, { piece_id: scanned.piece, note: "Straight on, no pause" }, { piece_id: third.piece }] })).id;
  // Given a worker: a piece read with five doubts offering the second
  // program's bar, one about a page and no bar, and two asking which instrument a text
  // means (doubts-walk, proof-walk, instrument-walk, press-latency).
  const asks = (measure) => ({ kind: "instrument", detail: "which instrument", page: 1, part: "P1", staff: 1, measure, number: String(measure + 1), text: "To Bells",
    written: false, instruments: ["glockenspiel", "chimes"], suggestions: [], resolved: "" });
  const checked = worker ? (await scannedPiece(call, "Walk piece with doubts", bars, 3, base, worker, { doubts: [0, 2, 4, 6, 8], second: true,
    extra: [asks(10), asks(14),
    { kind: "missing-bars", detail: "the page may hold bars the reading lacks", page: 2, part: null, measure: null, number: null, suggestions: [], resolved: "" }] })).piece : null;
  writeFileSync(`${out}/scan.pdf`, scanned.pdf);
  writeFileSync(`${out}/reading.musicxml`, scanned.musicxml);
  console.log(JSON.stringify({ piece: piece.piece, scanned: scanned.piece, checked, opener: opener.piece, third: third.piece, setlist, pdf: `${out}/scan.pdf`, musicxml: `${out}/reading.musicxml` }));
}
