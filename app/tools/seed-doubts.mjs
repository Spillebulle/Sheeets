#!/usr/bin/env node
// Invented music on a local server, for every measurement of Check and the library: the server's stress part read
// with many doubts of every kind the reader makes (some handled, some answered, some about no bar, some words), and
// if asked a library of small pieces round it.  Nothing in it is a real piece.
//
//   node tools/seed-doubts.mjs <http://localhost:port> <token-file> <worker-token-file> [--doubts 320] [--pieces 165]
//
// Prints the id of the piece with the doubts.
import { readFileSync } from "node:fs";

const args = process.argv.slice(2);
const option = (name, or) => { const k = args.indexOf(name); return k < 0 ? or : Number(args.splice(k, 2)[1]); };
const count = option("--doubts", 320), pieces = option("--pieces", 165);
const [base, tokenFile, workerFile] = args;
if (!workerFile || !/localhost|127\.0\.0\.1/.test(base)) throw new Error("node tools/seed-doubts.mjs <http://localhost:port> <token-file> <worker-token-file>");
const auth = { Authorization: `Bearer ${readFileSync(tokenFile, "utf8").trim()}` }, worker = { Authorization: `Bearer ${readFileSync(workerFile, "utf8").trim()}` };
const ok = async (r) => { if (!r.ok) throw new Error(`${r.url}: ${r.status} ${await r.text()}`); return r; };

const music = await (await ok(await fetch(`${base}/api/measure/part.musicxml`, { headers: auth }))).text();
const up = new FormData();
up.append("files", await (await ok(await fetch(`${base}/api/measure/part.pdf`, { headers: auth }))).blob(), "invented.pdf");
up.append("title", "Invented stress part, many doubts");
up.append("read", "1");
const piece = (await (await ok(await fetch(`${base}/api/pieces`, { method: "POST", headers: auth, body: up }))).json()).piece.id;
const job = (await (await ok(await fetch(`${base}/api/worker/claim`, { method: "POST", headers: worker }))).json()).job.id;
const bars = (music.match(/<measure\b/g) ?? []).length, pages = 8;

const note = (k) => `${"ABCDEFG"[k % 7]}${3 + (k % 3)}@${(k % 4) * 0.25}+${[0.25, 0.125, 0.5][k % 3]}`;
const KINDS = [
  (k) => ({ kind: "engines-differ", detail: `the engines read this bar differently: the file has ${note(k)} ${note(k + 1)}, the other ${note(k + 2)} ${note(k + 1)}`, suggestions: [`the second program: ${note(k + 2)}`], confidence: (k % 97) / 100, reread_differs: k % 3 === 0 }),
  (k) => ({ kind: "engines-differ", detail: "the engines read this bar differently", suggestions: ["the second program: E"], checker_agrees: k % 2 }),
  () => ({ kind: "second-reading-differs", detail: "the first program read this bar another way the second time", suggestions: ["the second reading: G4@0+0.25"] }),
  () => ({ kind: "bar-length", detail: "the bar holds 5/4 and its time signature is 4/4", suggestions: ["a rest of 1/4 fewer"] }),
  () => ({ kind: "written-as-printed", detail: "the page prints a triplet here", resolved: "written as printed" }),
  () => ({ kind: "rhythm-as-printed", detail: "the heads and beams spell another rhythm", suggestions: ["C5@0+0.25 D5@0.25+0.75"] }),
  () => ({ kind: "rest-count-differs", detail: "the page prints 8 over this rest and the file has 6" }),
  () => ({ kind: "roll-not-written", detail: "strokes seen on a stem and not placed" }),
  () => ({ kind: "notehead-differs", detail: "a cross on the page and a plain head in the file" }),
  () => ({ kind: "instrument", detail: "which instrument", text: "To Bells", written: false, instruments: ["glockenspiel", "chimes"] }),
  () => ({ kind: "text", detail: "a word beside the staff: 'dampen'", text: "dampen" }),
  () => ({ kind: "metre", detail: "the time signature was 3/4 and its bars add up to 4/4", resolved: "set to 4/4" }),
  () => ({ kind: "not-checked", detail: "these bars were read by one program only" }),
  () => ({ kind: "missing-bars", detail: "the page may hold bars the reading lacks", bar: false }),
  () => ({ kind: "rehearsal-marks", detail: "rehearsal letters A, B and C were put in", bar: false }),
  () => ({ kind: "structural-repair", detail: "a slur with no end was taken out", bar: false, resolved: "taken out" }),
];
const doubts = Array.from({ length: count }, (_, k) => {
  const { bar = true, ...own } = KINDS[(k * 7) % KINDS.length](k);
  const measure = Math.floor((k * bars) / count);
  return { page: 1 + Math.floor((k * pages) / count), part: bar ? "P1" : null, staff: bar ? 1 : null, measure: bar ? measure : null, number: bar ? String(measure + 1) : null, suggestions: [], resolved: "", ...own };
});
const result = new FormData();
const file = (name, text, type = "application/json") => result.append(name === "score.musicxml" ? "musicxml" : name.split(".")[0], new Blob([text], { type }), name);
file("score.musicxml", music, "application/xml");
file("doubts.json", JSON.stringify({ doubts, measures: bars, warnings: ["one page was read a third time"], pages: [{ page: 1, first_measure: 0, parts: 1, readings: 1, measures: bars }] }));
file("second.musicxml", music.replaceAll("<display-step>F</display-step>", "<display-step>E</display-step>"), "application/xml");
file("provenance.json", '{"engines": "made up for a walk"}');
await ok(await fetch(`${base}/api/worker/jobs/${job}/result`, { method: "POST", headers: worker, body: result }));

const WORDS = ["March", "Hymn", "Overture", "Dance", "Study", "Fanfare", "Waltz", "Nocturne", "Prelude", "Suite"], BY = ["A. Maker", "B. Writer", "C. Scribe", ""];
const small = (title, by, n) => `<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><work><work-title>${title}</work-title></work><identification><creator type="composer">${by}</creator></identification><part-list><score-part id="P1"><part-name>Snare</part-name></score-part></part-list><part id="P1">${
  Array.from({ length: n }, (_, m) => `<measure number="${m + 1}">${m ? "" : "<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"}${"<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><type>quarter</type></note>".repeat(4)}</measure>`).join("")}</part></score-partwise>`;
for (let k = 0; k < pieces; k++) {
  const title = `Invented ${WORDS[k % WORDS.length]} no. ${k + 1}`, body = new FormData();
  body.append("file", new Blob([small(title, BY[k % BY.length], 8)], { type: "application/xml" }), `${title}.musicxml`);
  await ok(await fetch(`${base}/api/pieces/import`, { method: "POST", headers: auth, body }));
}
console.log(piece);
