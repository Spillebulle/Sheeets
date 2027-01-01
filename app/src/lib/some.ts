// Some of the instruments on one staff made a piece of their own: what there
// is to choose from, and what is chosen so far (`SplitSome.svelte`, in the
// dialog "Split into separate pieces").
//
// A row is an instrument where the page says which it is, and otherwise a
// place on the staff within one passage, with a guess.  Nothing is decided in
// silence: a guess that was not pressed is "not decided" and stays in the new
// piece with a doubt, and that is said before the piece is made.
import type { Api } from "./api";
import { newId } from "./marks";
import { markingsKept } from "./markstore";

export const HOW = "Make one new piece with only the instruments you choose, still on this staff, with rests where only the others play. This piece stays as it is.";

/** As `GET /api/pieces/<id>/split/instruments` says it. */
export type Row = {
  key: string; name: string;
  /** The page says so itself. */
  sure: boolean;
  /** There is a guess (else the name is its place). */
  known: boolean;
  where: string; under: string; staff: number; kit: boolean;
  /** Runs of bars, as places in the part from 0; `from` and `to` are the numbers printed there. */
  bars: [number, number][]; from: string; to: string; notes: number;
  missed: { bar: string; text: string }[];
  /** Of how many of its notes a doubt says that the original prints another notehead. */
  odd?: number;
};
export type Rows = { version: string; part: string; name: string; title: string; bars: number; rows: Row[] };
export type Made = { piece: string; name: string; kept: number; left: number; rests: number; markings: number; at_rests: number; asked: number };

/** What was pressed: the rows to play, and the guesses said to be someone else's. */
export type Choice = { play: ReadonlySet<string>; out: ReadonlySet<string> };
export const NOTHING: Choice = { play: new Set(), out: new Set() };
export type State = "play" | "out" | "open" | "";

const count = (n: number, one: string, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

/** What becomes of each row; "" while nothing is chosen yet.  An instrument the page names is left out once another is
 *  chosen, but never the same one in another place: "Snare drum" ticked, a "Snare drum?" elsewhere is to be decided, and so the other way round. */
export function statesOf(rows: Row[], c: Choice): Map<string, State> {
  const mine = new Set(rows.filter((r) => c.play.has(r.key) && r.known).map((r) => r.name));
  return new Map(rows.map((r) => [r.key, c.play.has(r.key) ? "play" : c.out.has(r.key) ? "out" : !c.play.size ? "" : r.sure && !mine.has(r.name) ? "out" : "open"]));
}

/** One name and its rows: a guess may be many places in many passages. */
export type Group = { name: string; sure: boolean; known: boolean; kit: boolean; rows: Row[] };

/** The rows by name, in the order they came; an instrument that is said and the same one guessed stay apart, one after the other. */
export function groups(rows: Row[]): Group[] {
  const found = new Map<string, Group>();
  for (const row of rows) {
    const key = `${row.sure}/${row.known}/${row.kit}/${row.known ? row.name : row.key}`;
    const held = found.get(key);
    if (held) held.rows.push(row);
    else found.set(key, { name: row.name, sure: row.sure, known: row.known, kit: row.kit, rows: [row] });
  }
  const all = [...found.values()], order = [...new Set(all.map((g) => g.name))];
  return order.flatMap((name) => all.filter((g) => g.name === name));
}

/** The pieces of a drum kit, where there are enough of them to take as one. */
export const kitOf = (all: Group[]): Row[] => { const kit = all.filter((g) => g.kit); return kit.length > 2 ? kit.flatMap((g) => g.rows) : []; };

/** "all", "some" or "none" of these rows are to be played. */
export function ticked(rows: Row[], c: Choice): "all" | "some" | "none" {
  const n = rows.filter((r) => c.play.has(r.key)).length;
  return !n ? "none" : n === rows.length ? "all" : "some";
}

/** A tick: all of these to play, or, where they are already, none of them. */
export function tick(rows: Row[], c: Choice): Choice {
  const on = ticked(rows, c) !== "all", play = new Set(c.play), out = new Set(c.out);
  for (const r of rows) { out.delete(r.key); if (on) play.add(r.key); else play.delete(r.key); }
  return { play, out };
}

/** "Leave out" pressed at guesses, or taken back. */
export function leaveOut(rows: Row[], c: Choice): Choice {
  const play = new Set(c.play), out = new Set(c.out), on = !rows.every((r) => out.has(r.key));
  for (const r of rows) { play.delete(r.key); if (on) out.add(r.key); else out.delete(r.key); }
  return { play, out };
}

const those = (rows: Row[], c: Choice, state: State): Row[] => { const at = statesOf(rows, c); return rows.filter((r) => at.get(r.key) === state); };
export const open = (rows: Row[], c: Choice): Row[] => those(rows, c, "open");
export const left = (rows: Row[], c: Choice): Row[] => those(rows, c, "out");
/** What "Leave out the others" leaves out: all that is not decided but what may be the very instrument that was ticked. */
export function others(rows: Row[], c: Choice): Row[] {
  const mine = new Set(those(rows, c, "play").map((r) => r.name));
  return open(rows, c).filter((r) => !r.known || !mine.has(r.name));
}

/** "bars 12 to 88 · 135 notes", of one row or of several together. */
export function lineOf(rows: Row[]): string {
  const first = rows.reduce((a, b) => (b.bars[0][0] < a.bars[0][0] ? b : a)), last = rows.reduce((a, b) => (b.bars.at(-1)![1] > a.bars.at(-1)![1] ? b : a));
  const notes = rows.reduce((n, r) => n + r.notes, 0);
  return `${first.from === last.to ? `bar ${first.from}` : `bars ${first.from} to ${last.to}`} · ${count(notes, "note")}`;
}

/** Where a guess stands: "third space, under “S.D. + B.D.”". */
export function placeOf(row: Row): string {
  return [row.known ? row.where : "", row.under && !row.sure ? `under “${row.under}”` : ""].filter(Boolean).join(", ");
}

/** What may make a row another instrument: a change that may have been missed within it, noteheads that may be others. */
export function missedOf(rows: Row[]): string {
  const all = rows.flatMap((r) => r.missed), one = all[0], odd = rows.reduce((sum, r) => sum + (r.odd ?? 0), 0);
  if (odd) return `${count(odd, "note")} may have another notehead on the original, and be another instrument. Look at that in Check first.`;
  if (!one) return "";
  const more = new Set(all.map((m) => `${m.bar}/${m.text}`)).size - 1;
  return `“${one.text}” at bar ${one.bar} may name another instrument${more ? `, and so may ${count(more, "more word")}` : ""}.`;
}

/** What is chosen, before it is made, by the names that are listed: "2 chosen, 1 left out. 2 not decided: they stay in, each with a doubt." */
export function summary(rows: Row[], c: Choice): string {
  if (!c.play.size) return "Tick what you play.";
  const at = statesOf(rows, c), all = groups(rows), many = (state: State) => all.filter((g) => g.rows.some((r) => at.get(r.key) === state)).length;
  const out = many("out"), undecided = many("open");
  const said = `${many("play")} chosen, ${out ? `${out} left out` : "nothing left out yet"}.`;
  return undecided ? `${said} ${undecided} not decided: ${undecided === 1 ? "it stays in, with a doubt" : "they stay in, each with a doubt"}.` : said;
}

/** Why it cannot be made yet, or "". */
export function whyNot(rows: Row[], c: Choice): string {
  if (!c.play.size) return "Tick what you play first.";
  return left(rows, c).length ? "" : "Nothing is left out yet, so the new piece would be the same as this one.";
}

/** What was made, for the person to check: a few plain sentences. */
export function madeSaid(m: Made): string[] {
  return [
    `${count(m.kept, "note")} ${m.kept === 1 ? "is" : "are"} in it and ${m.left} ${m.left === 1 ? "is" : "are"} left out. Together that is every note of this part.`,
    m.rests ? `${count(m.rests, "bar")} ${m.rests === 1 ? "is a rest" : "are rests"} now.` : "",
    m.at_rests ? `Your markings came along, ${m.at_rests} of them at ${m.at_rests === 1 ? "a bar that is a rest" : "bars that are rests"} now.` : m.markings ? "Your markings came along." : "",
    m.asked ? `${count(m.asked, "thing")} to look at ${m.asked === 1 ? "is" : "are"} among its doubts.` : "",
  ].filter(Boolean);
}

/** The staff of a piece that is one part, or of one of its printed parts; this device's markings are sent first. */
export async function rowsOf(api: Pick<Api, "get" | "post">, pieceId: string, part: string | null): Promise<Rows> {
  await markingsKept(api as Api, pieceId, null).catch(() => {});
  return api.get<Rows>(`/api/pieces/${pieceId}/split/instruments${part ? `?part=${encodeURIComponent(part)}` : ""}`);
}

/** `id` is kept by who asks: sent again after a lost answer it is the same piece. */
export function make(api: Pick<Api, "post">, pieceId: string, of: Rows, c: Choice, id = newId()): Promise<Made> {
  const keys = (rows: Row[]) => rows.map((r) => r.key);
  return api.post<Made>(`/api/pieces/${pieceId}/split`, { part: of.part, id, version: of.version, leave: keys(left(of.rows, c)), undecided: keys(open(of.rows, c)) });
}

const DRUMS = /perc|drum|cymb|snare|\bkit\b|timp|batt|schlag|slag|tromm|pauk|mallet|traps|tam|gong|triang|glock|xylo|vibra|marimba|bells|chimes/i;

/** Whether a piece that is one part may have more than one instrument on its staff, by what it is called: no reason to
 *  offer this for a clarinet.  A part nothing is said of may. */
export function mayChoose(piece: { title?: string; part?: string; instrument?: string }): boolean {
  const said = [piece.part, piece.instrument].filter(Boolean).join(" ");
  return !said || DRUMS.test(said) || /[,&+/]/.test(said);
}
