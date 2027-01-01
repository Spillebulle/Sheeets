#!/usr/bin/env node
// A made-up piece of 99 bars with markings on some of them for each case of app/tools/save-places-walk.mjs; prints "<case>=<piece>".
//   node tools/qa/places_seed.mjs <http://127.0.0.1:port> <token-file> <case> ...
import { readFileSync } from "node:fs";
import { client } from "./music.mjs";
const [base, tokenFile, ...cases] = process.argv.slice(2), server = client(base, readFileSync(tokenFile, "utf8").trim()), out = [];
for (const name of cases) { const p = await server.bring(`Invented walk ${name}`, 99), version = (await server.json(`/api/pieces/${p}`)).current_version_id;
  await server.post(`/api/pieces/${p}/annotations`, { version, after: 0, history: 0, ops: [3, 9, 13, 22, 30, 41, 55, 70, 88].map((measure, k) => ({ op: "add", annotation: { id: `w${p.slice(0, 8)}${k}x`.replace(/[^\w-]/g, "x").padEnd(12, "x"), kind: "ink", layer: "mine", colour: "red", tool: "pen", width: 0.1, anchor: { surface: "score", version, measure, staff: 0, fx: 0.5, sy: 0.5 }, points: [-0.2, -0.15, 0.5, 0, 0.15, 0.5, 0.2, -0.15, 0.5] } })) }); out.push(`${name}=${p}`); }
console.log(out.join(" "));
