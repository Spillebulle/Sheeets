// The pieces a measuring run measures (`measure.svelte.ts`), made through the
// API as a person would make them.
//
// "part": the server's made-up part for one percussionist
// (`src/sheeets/stress_part.py`: one staff, thirteen instruments in turn,
// dense bars, rests of 4 to 40 bars, about 15 pages at the default print).
// "score": the server's made-up score (`src/sheeets/stress.py`: eleven parts,
// every feature, about 38 pages).  Each is imported as the reading of an
// original whose pages are its own drawn pages, and then many markings are
// drawn on both: pen strokes shaped like written notes, every stamp, spans
// and words, on the reading's bars and on the original's pages, on all three
// layers.  The whole run measures the part and then the score.
// "small": the 0.6.2 baseline's piece, 160 bars of half notes for one marimba
// with one dynamic and an original of drawn staves, so that new figures can
// still be read against the baseline's.
import type { Api } from "./api";
import type { Ink, Marking, ScanAnchor, ScoreAnchor, Span, Stamp, Text } from "./marks";
import { SPANS, STAMPS } from "./stamps";
import { stavesPdf } from "./stavespdf";
import { LAYERS } from "./viewer";

export type PieceKind = "part" | "score" | "small";
export const PIECES: PieceKind[] = ["part", "score", "small"];
export const TITLE: Record<PieceKind, string> = { part: "Measuring run (part)", score: "Measuring run (score)", small: "Measuring run" };
/** As the results name them. */
export const NAME: Record<PieceKind, string> = {
  part: "the stress part (one percussionist)", score: "the stress score (eleven parts)", small: "the small piece (0.6.2 baseline)",
};

/** What was made: the piece to open, whether Check can be entered, and what it holds. */
export type Made = { piece: string; checkable: boolean; facts: Record<string, string>; others: string[] };

const COLOURS = ["red", "blue", "green", "black"];
const WORDS = ["watch!", "breathe", "slower here", "count 4 bars", "soft sticks", "dampen", "eyes up", "cue the bass"];

/** Pen points for a written note at (0, 0), in units: a head drawn round
 *  (an ellipse of 14 points) and a stem up from its side (6 points), with
 *  the pressure rising and falling as a pen's does.  `k` varies it. */
export function writtenNote(k: number): number[] {
  const out: number[] = [];
  const tilt = ((k % 5) - 2) * 0.05, w = 0.32 + (k % 3) * 0.03, h = 0.22;
  for (let i = 0; i <= 14; i++) {
    const a = (i / 14) * Math.PI * 2;
    const x = Math.cos(a) * w, y = Math.sin(a) * h;
    out.push(round(x * Math.cos(tilt) - y * Math.sin(tilt)), round(x * Math.sin(tilt) + y * Math.cos(tilt)), round(0.4 + 0.3 * Math.sin(a / 2)));
  }
  for (let i = 0; i <= 6; i++) out.push(round(w), round(-i * 0.5), round(0.6 - i * 0.05));
  return out;
}
const round = (v: number) => Math.round(v * 1000) / 1000;

let made = 0;
/** An id for a marking of the run's: unique, 6 to 40 of the allowed letters. */
const idOf = (what: string) => `run-${what}-${Date.now().toString(36)}-${(made++).toString(36)}`;

/** The run's markings on the bars `bars` (indexes into the reading, version
 *  `version`, `staves` staves to a system) and on an original of `pages`
 *  pages: on each bar three pen notes and three stamps, a span every second
 *  bar to the next, words every fourth; on each page six of each, a span and
 *  words. */
export function markingsFor(version: string, bars: number[], staves: number, pages: number): Marking[] {
  const out: Marking[] = [];
  const layer = (k: number) => LAYERS[k % LAYERS.length].id;
  const colour = (k: number) => COLOURS[k % COLOURS.length];
  const score = (measure: number, staff: number, fx: number, sy: number): ScoreAnchor =>
    ({ surface: "score", version, measure, staff, fx, sy });
  const scan = (page: number, x: number, y: number): ScanAnchor => ({ surface: "scan", page, x: round(x), y: round(y) });
  let k = 0;
  bars.forEach((m, i) => {
    for (let j = 0; j < 3; j++, k++) {
      const staff = (m * 3 + j * 4) % staves;
      out.push({ id: idOf("ink"), kind: "ink", layer: layer(k), colour: colour(k), tool: k % 7 === 0 ? "highlighter" : "pen",
        width: k % 7 === 0 ? 0.42 : 0.07, anchor: score(m, staff, round(0.2 + 0.3 * j), -0.6), points: writtenNote(k) } satisfies Ink);
      const stamp = STAMPS[k % STAMPS.length].id;
      out.push({ id: idOf("stamp"), kind: "stamp", layer: layer(k + 1), colour: colour(k + 1), stamp, size: 1,
        anchor: score(m, (staff + 2) % staves, round(0.1 + 0.3 * j), -1.2) } satisfies Stamp);
    }
    if (i % 2 === 0) {
      const to = bars[Math.min(bars.length - 1, i + 1)];
      out.push({ id: idOf("span"), kind: "span", layer: layer(i), colour: colour(i), stamp: SPANS[i % SPANS.length].id, size: 0.8,
        anchor: score(m, m % staves, 0.3, 1.6), to: score(to, m % staves, 0.7, 1.6), d: [4, 0] } satisfies Span);
    }
    if (i % 4 === 0) {
      out.push({ id: idOf("text"), kind: "text", layer: layer(i), colour: colour(i), text: WORDS[(i / 4) % WORDS.length], size: 0.8,
        anchor: score(m, (m + 5) % staves, 0.1, -1.8) } satisfies Text);
    }
  });
  for (let p = 1; p <= pages; p++) {
    for (let j = 0; j < 6; j++, k++) {
      const x = 0.15 + 0.13 * j, y = 0.1 + ((p * 7 + j * 13) % 80) / 100;
      out.push({ id: idOf("ink"), kind: "ink", layer: layer(k), colour: colour(k), tool: "pen", width: 0.07, anchor: scan(p, x, y), points: writtenNote(k) } satisfies Ink);
      out.push({ id: idOf("stamp"), kind: "stamp", layer: layer(k), colour: colour(k + 2), stamp: STAMPS[(k * 5) % STAMPS.length].id, size: 1,
        anchor: scan(p, x + 0.05, y + 0.04) } satisfies Stamp);
    }
    out.push({ id: idOf("span"), kind: "span", layer: layer(p), colour: colour(p), stamp: SPANS[p % SPANS.length].id, size: 0.8,
      anchor: scan(p, 0.2, 0.5), to: scan(p, 0.6, 0.52), d: [12, 0.6] } satisfies Span);
    out.push({ id: idOf("text"), kind: "text", layer: layer(p), colour: colour(p), text: WORDS[p % WORDS.length], size: 0.8, anchor: scan(p, 0.7, 0.08) } satisfies Text);
  }
  return out;
}

/** The bars of a reading that are drawn: a bar inside a multi-bar rest, after
 *  its first, is not.  `every` takes one drawn bar in so many. */
export function drawnBars(doc: Document, every = 1): number[] {
  const measures = doc.querySelector("part")?.querySelectorAll(":scope > measure") ?? [];
  const out: number[] = [];
  let hidden = 0, drawn = 0;
  measures.forEach((m, i) => {
    if (hidden > 0) { hidden--; return; }
    const rest = Number(m.querySelector("attributes multiple-rest")?.textContent ?? 0);
    if (rest > 1) hidden = rest - 1;
    if (drawn++ % every === 0) out.push(i);
  });
  return out;
}

/** Make the piece; `say` hears each step.  Throws where it cannot be made. */
export async function makePiece(api: Api, kind: PieceKind, say: (line: string) => Promise<void> | void): Promise<Made> {
  return kind === "small" ? makeSmall(api, say) : makeStress(api, kind, say);
}

async function original(api: Api, pdf: Blob, title: string): Promise<string> {
  const up = new FormData();
  up.append("files", pdf, "original.pdf");
  up.append("title", title);
  up.append("read", "0");
  up.append("measuring", "1");     // the run's own: the library leaves it out
  return (await api.post<{ piece: { id: string } }>("/api/pieces", up)).piece.id;
}

async function asReading(api: Api, piece: string, musicxml: string): Promise<{ scan_pages?: number; current_version_id?: string | null }> {
  const file = new FormData();
  file.append("file", new Blob([musicxml], { type: "application/vnd.recordare.musicxml+xml" }), "reading.musicxml");
  // The version the import made, from its own answer: a run started as the
  // app opened read the piece back with no current version, and every
  // marking was refused for naming none (beta.39 on the tablet).
  const made = await api.post<{ version?: string } | undefined>(`/api/pieces/${piece}/versions/import`, file);
  const row = await api.get<{ scan_pages?: number; current_version_id?: string | null }>(`/api/pieces/${piece}`);
  const version = made?.version || row.current_version_id;
  if (!version) throw new Error("The stress piece's reading was not stored; nothing was measured.");
  return { ...row, current_version_id: version };
}

async function makeStress(api: Api, kind: "part" | "score", say: (line: string) => Promise<void> | void): Promise<Made> {
  await say(`Fetching ${NAME[kind]} and its original.`);
  const [musicxml, pdf] = await Promise.all([
    api.text(`/api/measure/${kind}.musicxml`),
    api.request("GET", `/api/measure/${kind}.pdf`).then((r) => r.blob()),
  ]);
  await say("Uploading the original and the reading.");
  const piece = await original(api, new Blob([pdf], { type: "application/pdf" }), TITLE[kind]);
  try {
    const row = await asReading(api, piece, musicxml);
    const version = row.current_version_id ?? "";
    const pages = row.scan_pages ?? 0;
    const doc = new DOMParser().parseFromString(musicxml, "application/xml");
    const parts = doc.querySelectorAll("part");
    const bars = parts[0]?.querySelectorAll(":scope > measure").length ?? 0;
    let staves = 0;
    for (const part of parts) staves += Number(part.querySelector("attributes > staves")?.textContent ?? 1);
    // The score: every bar (13 staves to mark on).  The part: every second
    // bar drawn, its one staff holding as many as a score's system.
    const marked = drawnBars(doc, kind === "part" ? 2 : 1);
    const marks = markingsFor(version, marked, staves, pages);
    await say(`Drawing ${marks.length} markings on it.`);
    for (let i = 0; i < marks.length; i += 400) {
      await api.post(`/api/pieces/${piece}/annotations`, { ops: marks.slice(i, i + 400).map((annotation) => ({ op: "add", annotation })), after: 0 });
    }
    const counts = new Map<string, number>();
    for (const m of marks) counts.set(`${m.anchor.surface} ${m.kind}`, (counts.get(`${m.anchor.surface} ${m.kind}`) ?? 0) + 1);
    return {
      piece, checkable: pages > 0 && !!version, others: [],
      facts: {
        piece: `${kind}: ${parts.length} ${parts.length === 1 ? "part" : "parts"}, ${staves} ${staves === 1 ? "staff" : "staves"}, ${bars} bars `
          + `(${drawnBars(doc).length} drawn), ${Math.round(musicxml.length / 1024)} KB of MusicXML; an original of ${pages} pages`,
        markings: `${marks.length}: ${[...counts].map(([k, n]) => `${n} ${k}`).join(", ")}`,
      },
    };
  } catch (e) {
    await api.del(`/api/pieces/${piece}`).catch(() => {});
    throw e;
  }
}

async function makeSmall(api: Api, say: (line: string) => Promise<void> | void): Promise<Made> {
  await say("Making a piece to measure with.");
  const made = await api.post<{ piece: string; version: string }>("/api/pieces/new",
    { title: TITLE.small, instruments: [{ name: "Marimba", clefs: ["treble"] }], bars: 160, measuring: true });
  const ops: Record<string, unknown>[] = [];
  for (let m = 0; m < 160; m++) for (const [k, step] of [[0, "C"], [2, "E"]] as const)
    ops.push({ op: "write", part: "P1", measure: m, staff: 1, layer: 1, onset: String(k), type: "half", dots: 0, step, octave: 5 });
  ops.push({ op: "dynamic", part: "P1", measure: 1, note: 0, value: "ff" });
  const edited = await api.post<{ version?: string }>(`/api/versions/${made.version}/edits`, { ops });
  const facts = { piece: "small: the 0.6.2 baseline's, 160 bars of half notes for one marimba, one dynamic" };
  // An original for it, so that Check can be entered and timed: drawn
  // staves kept unread, and the reading given as a version, the way the
  // walks' `scannedPiece` makes one (review I2).
  try {
    await say("Giving it an original, so that Check can be timed.");
    const musicxml = await api.text(`/api/versions/${edited?.version ?? made.version}/files/score.musicxml`);
    const scanned = await original(api, new Blob([stavesPdf(4) as BlobPart], { type: "application/pdf" }), TITLE.small);
    try {
      const row = await asReading(api, scanned, musicxml);
      if ((row.scan_pages ?? 0) > 0 && row.current_version_id) {
        await api.del(`/api/pieces/${made.piece}`).catch(() => {});
        return { piece: scanned, checkable: true, facts, others: [] };
      }
    } catch { /* below */ }
    await api.del(`/api/pieces/${scanned}`).catch(() => {});
  } catch { /* no original: Check is not timed, and the results say so */ }
  return { piece: made.piece, checkable: false, facts, others: [] };
}
