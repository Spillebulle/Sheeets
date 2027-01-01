// Once, on the PC: the made-up parts put on the throwaway server with an original each (their own drawing as a PDF).   node prepare.mjs <app dir> <data folder> [base]
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
const [app, data, base = "http://127.0.0.1:8153"] = process.argv.slice(2);
if (!/^http:\/\/127\.0\.0\.1:/.test(base)) throw new Error("only the throwaway server on this PC");
const { chromium } = await import(pathToFileURL(join(app, "node_modules/playwright-core/index.mjs")));
const token = readFileSync(join(data, "token"), "utf8").trim(), H = { Authorization: `Bearer ${token}` }, W = { Authorization: `Bearer ${readFileSync(join(data, "w"), "utf8").trim()}` };
const api = async (path, method = "GET", body) => { const r = await fetch(base + path, { method, headers: H, body }); if (!r.ok) throw new Error(`${method} ${path}: ${r.status} ${await r.text()}`); return r.json(); };
const browser = await chromium.launch({ channel: process.env.CHANNEL ?? "msedge" }), where = {}, ids = {};
for (const [name, title] of [["many", "Invented kit book"], ["long", "Invented long kit book"]]) {
  const xml = readFileSync(join(data, `${name}.musicxml`)), up = new FormData(); up.append("file", new Blob([xml]), `${name}.musicxml`); up.append("title", `${title} (source)`);
  const source = (await api("/api/pieces/import", "POST", up)).piece, version = (await api(`/api/pieces/${source}`)).current_version_id;
  const index = await api(`/api/versions/${version}/view/page`), pages = index.pages?.length ?? index.pages, svgs = [];
  for (let n = 1; n <= pages; n++) svgs.push(await (await fetch(`${base}/api/versions/${version}/view/page/${n}.svg`, { headers: H })).text());
  const p = await browser.newPage({ viewport: { width: 840, height: 1340 } });
  await p.setContent(`<style>@page{size:840px 1340px;margin:0} body{margin:0} div{width:840px;height:1340px;overflow:hidden;break-after:page} svg{width:840px;height:auto;display:block}</style>${svgs.map((s) => `<div>${s}</div>`).join("")}`);
  const boxes = await p.evaluate(() => { const got = {}; let k = 0; document.querySelectorAll("div").forEach((page, n) => { const o = page.getBoundingClientRect(); page.querySelectorAll("g.measure").forEach((m) => { const s = (m.querySelector("g.staff") ?? m).getBoundingClientRect(); got[k++] = [n + 1, (s.left - o.left) / 840, (s.top - o.top - 26) / 1340, (s.right - o.left) / 840, (s.bottom - o.top + 18) / 1340]; }); }); return got; });
  const pdf = await p.pdf({ width: "840px", height: "1340px", printBackground: true }); await p.close(); await api(`/api/pieces/${source}`, "DELETE").catch(() => {});
  const scan = new FormData(); scan.append("files", new Blob([pdf], { type: "application/pdf" }), "invented.pdf"); scan.append("title", title); scan.append("read", "1");
  const id = (await api("/api/pieces", "POST", scan)).piece.id, job = (await (await fetch(`${base}/api/worker/claim`, { method: "POST", headers: W })).json()).job.id, out = new FormData(), bars = Object.keys(boxes).length;
  out.append("musicxml", new Blob([xml]), "score.musicxml");
  out.append("doubts", new Blob([JSON.stringify({ doubts: [2, 10].map((k) => ({ kind: "bar-length", detail: "short", page: 1, part: "P1", staff: 1, measure: k, number: String(k + 1), suggestions: [], resolved: "" })), measures: bars, warnings: [],
    pages: [...new Set(Object.values(boxes).map((b) => b[0]))].map((page) => { const on = Object.keys(boxes).map(Number).filter((k) => boxes[k][0] === page); return { page, first_measure: on[0], measures: on.length, parts: 1, readings: 1 }; }) })]), "doubts.json");
  out.append("provenance", new Blob([JSON.stringify({ engines: "made up" })]), "p.json");
  const done = await fetch(`${base}/api/worker/jobs/${job}/result`, { method: "POST", headers: W, body: out }); if (!done.ok) throw new Error(await done.text());
  ids[name] = id; where[(await api(`/api/pieces/${id}`)).current_version_id] = { P1: boxes }; console.log(`${name}: ${bars} bars on ${pages} pages`);
}
writeFileSync(join(data, "boxes.json"), JSON.stringify(where)); writeFileSync(join(data, "ids.json"), JSON.stringify(ids)); await browser.close();
