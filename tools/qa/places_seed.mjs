#!/usr/bin/env node
// A made-up piece with markings on some of its bars for each case of app/tools/save-places-walk.mjs; prints "<case>=<piece>".
// 97 bars of eighth notes, as the walk counts on: more than one page, and music enough on the last one. "check" is read by a worker, with doubts: Check says nothing of a piece without.
//   node tools/qa/places_seed.mjs <http://127.0.0.1:port> <token-file> <worker-token-file> <case> ...
import { readFileSync } from "node:fs";
import { client, invented } from "./music.mjs";
const [base, tokenFile, workerFile, ...cases] = process.argv.slice(2), token = readFileSync(tokenFile, "utf8").trim(), server = client(base, token), out = [], BARS = 97;
const eighths = (title) => invented(title, BARS).replaceAll("<divisions>1<", "<divisions>2<").replace(/<note>.*?<\/note>/g, (n) => { const e = n.replace("<type>quarter<", "<type>eighth<"); return e + e; });
async function read(title) {
  const form = new FormData(); form.append("title", title); form.append("read", "1"); form.append("files", await (await fetch(`${base}/api/measure/part.pdf`, { headers: { Authorization: `Bearer ${token}` } })).blob(), "invented.pdf");
  const made = (await server.post("/api/pieces", form)).piece.id, worker = client(base, readFileSync(workerFile, "utf8").trim()), job = (await worker.post("/api/worker/claim")).job.id, result = new FormData(), file = (field, name, text) => result.append(field, new Blob([text]), name);
  const doubts = Array.from({ length: 10 }, (_, k) => ({ kind: "engines-differ", detail: "the engines read this bar differently", suggestions: ["the second program: E"], confidence: 0.4, page: 1, part: "P1", staff: 1, measure: 4 + k * 9, number: String(5 + k * 9), resolved: "" }));
  file("musicxml", "score.musicxml", eighths(title)); file("provenance", "provenance.json", '{"engines": "made up for a walk"}'); file("doubts", "doubts.json", JSON.stringify({ doubts, measures: BARS, warnings: [], pages: [{ page: 1, first_measure: 0, parts: 1, readings: 1, measures: BARS }] }));
  await worker.post(`/api/worker/jobs/${job}/result`, result); return made;
}
for (const name of cases) {
  const title = `Invented walk ${name}`, p = name === "check" ? await read(title) : await (async () => { const f = new FormData(); f.append("file", new Blob([eighths(title)], { type: "application/xml" }), `${title}.musicxml`); const r = await server.post("/api/pieces/import", f); return r.piece?.id ?? r.piece ?? r.id; })();
  const version = (await server.json(`/api/pieces/${p}`)).current_version_id;
  await server.post(`/api/pieces/${p}/annotations`, { version, after: 0, history: 0, ops: [3, 9, 13, 22, 30, 41, 55, 70, 88].map((measure, k) => ({ op: "add", annotation: { id: `w${p.slice(0, 8)}${k}x`.replace(/[^\w-]/g, "x").padEnd(12, "x"), kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.1, anchor: { surface: "score", version, measure, staff: 0, fx: 0.5, sy: 0.5 }, points: [-0.2, -0.15, 0.5, 0, 0.15, 0.5, 0.2, -0.15, 0.5] } })) });
  out.push(`${name}=${p}`);
}
console.log(out.join(" "));
