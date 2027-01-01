// The editor's logic with no screen in it: the list of edits and its undo,
// what a selection becomes as operations for the server (sheeets.edits),
// where a tap on a staff falls, and which key does what.  The file itself is
// only ever changed on the server; this decides what to ask for.
import type { Command } from "./tools";

export type Ev = {
  id: string; i: number; rest: boolean; chord: boolean; grace: boolean; whole_bar: boolean;
  voice: string; staff: number; position: number | null; spelled: string; unpitched: boolean;
  alter: number | null; accidental: string | null; type: string | null; dots: number;
  head: string; cue: boolean; tie_start: boolean; tie_stop: boolean; tuplet: [number, number] | null;
  tremolo: number; fermata: boolean; onset: string; length: string;
  /** The beam it is under ("<bar id>:<n>") and whether its tuplet is drawn with a bracket; absent from older answers. */
  beam?: string | null; bracket?: boolean | null;
  /** Which voice of its staff: 1 the upper, 2 the lower. */
  layer: number;
  marks: string[]; slur_start: boolean; slur_stop: boolean; gliss: boolean; sticking: string; lyrics: Record<string, string>;
};

/** Words beside the staff or a rehearsal mark, in one line (sheeets.texts).
 *  `i` is its place among the bar's texts, which is how an edit names it. */
export type TextKind = "tempo" | "expression" | "instrument" | "rehearsal";
export type Said = {
  i: number; kind: TextKind; text: string; placement: "above" | "below"; note: number | null; staff: number;
  instrument?: string | null;             // the one a person said it means (`lib/percussion.ts`)
};

/** A sign beside the staff that is no text: a dynamic, a hairpin, a chord.
 *  `i` is its place among the bar's signs, which is how an edit names it. */
export type Sign = { i: number; kind: string; text: string; at: string; placement: "above" | "below"; staff: number };
export type Barlines = { right: string; repeat_start: boolean; repeat_end: number; ending: string };

export type Bar = {
  id: string; part: string; p: number; measure: number; was: number | null; edited: boolean;
  number: string | null; time: [number, number] | null; keys: Record<string, number>;
  clefs: Record<string, [string, number, number]>; tops: Record<string, number>;
  lines: Record<string, number>; staves: number; expected: string; length: string;
  adds_up: boolean; voices: { voice: string; length: string }[]; events: Ev[];
  texts: Said[];
  signs: Sign[]; barlines: Barlines; multi_rest: number; pickup: boolean;
  /** A line or page a person chose to begin here, or the bar kept on the line before. */
  break?: "line" | "page" | "keep" | null;
  /** The dashed lines after texts ("poco accel. - - -") that begin or end in this bar:
   *  the text's bar and place among its texts, what it says, the bar the line ends in. */
  dashed?: Dashed[];
};
export type Dashed = { from: number; i: number; text: string; to: number | null };

export type Flag = {
  part: string; measure: number; number: string | null; expected: string; length: string;
  edited: boolean;
};

export type Preview = {
  /** Only the line pressed is drawn again on it: the page itself comes behind (`EditSession.lineSoon`). */
  lined?: boolean;
  pages: number; page: number; svg: string; bars: Bar[]; measures: number; parts: string[];
  numbers: (string | null)[]; origins: (number | null)[]; flags: Flag[]; said: string[];
  /** The version `origins` are counted from, and the saved version whose bars the page's are, one for one (`storedBars`). */
  of?: string; is?: string;
  /** The first bar after the page, and what the parts are called. */
  through: number; names: string[]; shorts: string[];
  /** The ids of each printed part, where the piece holds several (an editor or server from before says nothing). */
  printed?: string[][];
  /** The first bar of each page drawn this way, from 0 (`desk.Desk.preview`). */
  starts: number[];
  /** Of a piece of several printed parts one after another: which of them each page is of, and the
   *  bars of each (`piece/papers.ts`).  `origins`, `numbers`, `measures` and `scan_pages` are then the page's own part's. */
  whose?: number[]; sheets?: import("./piece/papers").Sheet[];
  /** How it was laid out, from an editor that can tell a page by its lines (`desk.Desk.settle`). */
  frame?: unknown;
  select: string[]; scan_pages: (number | null)[];
  // the piece's details and its movements as the edits leave them (lib/details.ts)
  front?: import("./details").Front;
};

export type Op = { op: string; part?: string; measure?: number; notes?: number[] } & Record<string, unknown>;

/** The edits that go through every part of a score. */
const WHOLE = new Set(["insert-bar", "duplicate-bar", "delete-bar", "delete-bars", "time", "key", "barline", "ending", "jump", "multi-rest", "pickup", "paste"]);

/** A press's edits in a piece of several printed parts (`Preview.printed`): each
 *  part is a paper of its own, so what would go through a whole score goes into
 *  the ones chosen (`alone`, `edits._in_one_printed_part`).  `ids` are the parts
 *  the selection is in.  Any other piece's edits come back as they are. */
export function inPrinted(step: Op[], printed: string[][] | undefined, ids: () => string[], apart = false): Op[] {
  // (`apart`: each on pages of its own, where a line or a page begins in one of them only)
  const whole = (o: Op) => WHOLE.has(o.op) || (apart && (o.op === "break" || o.op === "movement"));
  if (!printed?.length || !step.some(whole)) return step;
  return step.map((o) => {
    if (!whole(o) || (o.op === "key" && o.part)) return o;
    const chosen = o.part ? [o.part] : ids(), alone = printed.filter((p) => p.some((id) => chosen.includes(id))).flat();
    // (music of several staves laid over as many parts stays what it was)
    if (o.op === "paste" && (!o.new || ((o.passage as { staves?: unknown[] } | undefined)?.staves?.length ?? 1) > alone.length)) return o;
    return alone.length ? { ...o, alone } : o;
  });
}

// ------------------------------------------------------------- the history

/** Each step is what one press did: one operation, or one for each bar a
 *  selection reached into.  Undo takes a whole step back. */
export type History = { done: Op[][]; undone: Op[][] };

export const emptyHistory = (): History => ({ done: [], undone: [] });

export function push(history: History, step: Op[]): History {
  return step.length ? { done: [...history.done, step], undone: [] } : history;
}

export function undo(history: History): History {
  if (!history.done.length) return history;
  const last = history.done[history.done.length - 1];
  return { done: history.done.slice(0, -1), undone: [...history.undone, last] };
}

export function redo(history: History): History {
  if (!history.undone.length) return history;
  const next = history.undone[history.undone.length - 1];
  return { done: [...history.done, next], undone: history.undone.slice(0, -1) };
}

/** The operations to send: every step, in order. */
export const flat = (history: History): Op[] => history.done.flat();

/** Take back the step that holds operation `index` of the flat list (the
 *  server refused it) and every step after it. */
export function dropFrom(history: History, index: number): History {
  let seen = 0;
  for (let k = 0; k < history.done.length; k++) {
    seen += history.done[k].length;
    if (index < seen) return { done: history.done.slice(0, k), undone: [] };
  }
  return history;
}

export type Keeper = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const draftKey = (versionId: string) => `sheeets.draft.${versionId}`;

/** The steps the 0.6.2 editor kept on the device for a version
 *  (`sheeets.draft.<version>`), for autosave to take in as unsent edits.
 *  Kept for one release, so that a draft made before it is not lost.  Edits
 *  are kept by autosave now (`piece/autosave.svelte.ts`). */
export function loadLegacyDraft(storage: Keeper, versionId: string): Op[][] {
  try {
    const kept = JSON.parse(storage.getItem(draftKey(versionId)) ?? "[]");
    if (Array.isArray(kept) && kept.every((step) => Array.isArray(step))) return kept as Op[][];
  } catch { /* nothing usable kept */ }
  return [];
}

/** The old draft taken in: gone from the device. */
export function forgetLegacyDraft(storage: Keeper, versionId: string): void {
  try { storage.removeItem(draftKey(versionId)); } catch { /* storage blocked */ }
}

// ------------------------------------------------------------ the selection

export function parseId(id: string): { p: number; measure: number; note: number } | null {
  const m = /^n-(\d+)-(\d+)-(\d+)$/.exec(id);
  return m ? { p: Number(m[1]), measure: Number(m[2]), note: Number(m[3]) } : null;
}

export const barId = (p: number, measure: number) => `m-${p}-${measure}`;

/** What is selected after a press: what was, as far as it is still there; else what
 *  the press selected.  (The last note of a bar deleted: the one before it.  With
 *  nothing selected the next Delete did nothing, 2026-12-22.) */
export function stillSelected(ids: string[], instead: string[], bars: Bar[]): string[] {
  const left = ids.filter((id) => findEvent(bars, id));
  return left.length ? left : instead.filter((id) => findEvent(bars, id));
}
export function findEvent(bars: Bar[], id: string): { bar: Bar; ev: Ev } | null {
  for (const bar of bars) {
    const ev = bar.events.find((e) => e.id === id);
    if (ev) return { bar, ev };
  }
  return null;
}

/** The notes of one part on the page, in the order they are read. */
export function inOrder(bars: Bar[], p: number): Ev[] {
  return bars.filter((b) => b.p === p).sort((a, b) => a.measure - b.measure)
    .flatMap((b) => b.events);
}

/** The note before or after one, staying in its part; itself at either end. */
export function neighbour(bars: Bar[], id: string, by: 1 | -1): string {
  const at = parseId(id);
  if (!at) return id;
  const all = inOrder(bars, at.p);
  const k = all.findIndex((e) => e.id === id);
  return all[Math.min(Math.max(k + by, 0), all.length - 1)]?.id ?? id;
}

/** Every note from one to another, both included, in reading order. */
export function between(bars: Bar[], from: string, to: string): string[] {
  const a = parseId(from), b = parseId(to);
  if (!a || !b || a.p !== b.p) return [to];
  const all = inOrder(bars, a.p).map((e) => e.id);
  const i = all.indexOf(from), j = all.indexOf(to);
  if (i < 0 || j < 0) return [to];
  return all.slice(Math.min(i, j), Math.max(i, j) + 1);
}

/** One operation for each bar the selection reaches into. */
export function noteOps(bars: Bar[], ids: string[], op: string, fields: Record<string, unknown> = {}): Op[] {
  const byBar = new Map<string, { bar: Bar; notes: number[] }>();
  for (const id of ids) {
    const found = findEvent(bars, id);
    if (!found) continue;
    const held = byBar.get(found.bar.id) ?? { bar: found.bar, notes: [] };
    held.notes.push(found.ev.i);
    byBar.set(found.bar.id, held);
  }
  return [...byBar.values()].sort((a, b) => a.bar.measure - b.bar.measure)
    .map(({ bar, notes }) => ({ op, part: bar.part, measure: bar.measure,
      notes: notes.sort((x, y) => x - y), ...fields }));
}

/** What the selected notes share, for showing the palette pressed: a value
 *  where every note has it, undefined where they differ. */
export function shared<K extends keyof Ev>(events: Ev[], key: K): Ev[K] | undefined {
  if (!events.length) return undefined;
  const first = JSON.stringify(events[0][key]);
  return events.every((e) => JSON.stringify(e[key]) === first) ? events[0][key] : undefined;
}

// ------------------------------------------------------------- the staff

export const STEPS = "CDEFGAB";

export function pitchOf(position: number): { step: string; octave: number } {
  return { step: STEPS[((position % 7) + 7) % 7], octave: Math.floor(position / 7) };
}

export function positionOf(step: string, octave: number): number {
  return octave * 7 + STEPS.indexOf(step);
}

/**
 * The staff position (steps above C0) of a height on the page.  `lineYs` are
 * the staff's lines top to bottom, `top` the position of its top line.  A
 * staff of one line has no spacing of its own, so `space` (the distance
 * between two lines of an ordinary staff on this page) is given.
 */
export function positionAt(y: number, lineYs: number[], top: number, space?: number): number {
  const first = lineYs[0];
  const gap = lineYs.length > 1 ? (lineYs[lineYs.length - 1] - first) / (lineYs.length - 1) : space ?? 0;
  if (!gap) return top;
  return top - Math.round((y - first) / (gap / 2));
}

/** The octave that puts a letter nearest a place on the staff: typing "A"
 *  gives the A closest to the note before it, as notation programs do. */
export function nearest(step: string, near: number): { step: string; octave: number } {
  const base = Math.floor(near / 7);
  let best = base, gap = Infinity;
  for (const octave of [base - 1, base, base + 1]) {
    const d = Math.abs(positionOf(step, octave) - near);
    if (d < gap) { gap = d; best = octave; }
  }
  return { step, octave: best };
}

/** Where a tap at `x` falls among a bar's notes (each with the middle of its
 *  head): on one of them, or after the last one to its left (-1: before all). */
export function placeAt(x: number, heads: { i: number; x: number }[], reach: number):
  { on: number } | { after: number } {
  let hit: { i: number; x: number } | null = null;
  for (const head of heads) {
    if (Math.abs(head.x - x) <= reach && (!hit || Math.abs(head.x - x) < Math.abs(hit.x - x))) hit = head;
  }
  if (hit) return { on: hit.i };
  const left = heads.filter((h) => h.x < x).sort((a, b) => b.x - a.x)[0];
  return { after: left ? left.i : -1 };
}

/** The last note of the chord a note begins, so a new note goes after all of it. */
export function chordEnd(bar: Bar, i: number): number {
  let end = i;
  while (bar.events[end + 1]?.chord) end += 1;
  return end;
}

// ------------------------------------------------------------ the palette

export const LENGTHS = [
  { type: "whole", label: "1", name: "Whole note", key: "7" },
  { type: "half", label: "1/2", name: "Half note", key: "6" },
  { type: "quarter", label: "1/4", name: "Quarter note", key: "5" },
  { type: "eighth", label: "1/8", name: "Eighth note", key: "4" },
  { type: "16th", label: "1/16", name: "Sixteenth note", key: "3" },
  { type: "32nd", label: "1/32", name: "Thirty-second note", key: "2" },
  { type: "64th", label: "1/64", name: "Sixty-fourth note", key: "1" },
] as const;

export const HEADS = [
  { head: "normal", label: "Normal" }, { head: "x", label: "Cross (x)" },
  { head: "circle-x", label: "Circled cross" }, { head: "circled", label: "In a ring" }, { head: "triangle", label: "Triangle" },
  { head: "inverted triangle", label: "Triangle, point down" },
  { head: "diamond", label: "Diamond" }, { head: "slash", label: "Slash" },
  { head: "square", label: "Square" }, { head: "cross", label: "Plus" },
  { head: "none", label: "No head" },
] as const;

export const TEXT_KINDS: readonly { kind: TextKind; label: string; like: string }[] = [
  { kind: "tempo", label: "Tempo", like: "Allegro 1/4 = 120" },
  { kind: "expression", label: "How to play", like: "soft mallets" },
  { kind: "instrument", label: "Change of instrument", like: "To Tam-tam" },
  { kind: "rehearsal", label: "Rehearsal mark", like: "A" },
];

/** An edit of a bar's texts: a new one, or (with `index`) one that is there. */
export const textOp = (bar: Pick<Bar, "part" | "measure">, fields: Record<string, unknown>): Op =>
  ({ op: "text", part: bar.part, measure: bar.measure, ...fields });

export const CLEFS = [
  { sign: "percussion", label: "Percussion" }, { sign: "G", label: "Treble" },
  { sign: "F", label: "Bass" }, { sign: "C", label: "Alto (C)" },
] as const;

export function keyName(fifths: number): string {
  if (!fifths) return "No sharps or flats";
  const n = Math.abs(fifths);
  return `${n} ${fifths > 0 ? "sharp" : "flat"}${n === 1 ? "" : "s"}`;
}

/** A count of quarter notes ("7/2") in words a person reads: "3½". */
export function quarters(fraction: string): string {
  const [n, d = "1"] = fraction.split("/");
  const num = Number(n), den = Number(d);
  if (!Number.isFinite(num) || !Number.isFinite(den) || !den) return fraction;
  const whole = Math.floor(num / den), rest = num - whole * den;
  if (!rest) return String(whole);
  const part = ({ "1/2": "½", "1/4": "¼", "3/4": "¾", "1/3": "⅓", "2/3": "⅔", "1/8": "⅛", "3/8": "⅜", "5/8": "⅝", "7/8": "⅞" } as Record<string, string>)[`${rest}/${den}`]
    ?? ` ${rest}/${den}`;
  return `${whole || ""}${part}`.trim();
}

/** What the bar line says about a bar's length, and whether to warn. */
export function lengthLine(bar: Pick<Bar, "expected" | "length" | "adds_up" | "time">): { text: string; warn: boolean } {
  if (!bar.time) return { text: "No time signature is in force here", warn: false };
  const time = `${bar.time[0]}/${bar.time[1]}`;
  if (bar.adds_up) return { text: `${time} · adds up`, warn: false };
  return { text: `${time} · holds ${quarters(bar.length)} of ${quarters(bar.expected)} quarter notes`, warn: true };
}

export function flagLine(flag: Flag): string {
  return `Bar ${flag.number ?? flag.measure + 1} holds ${quarters(flag.length)} of ${quarters(flag.expected)} quarter notes`;
}

// --------------------------------------------------------------- the keys

type Pressed = { key: string; ctrlKey?: boolean; metaKey?: boolean; shiftKey?: boolean; altKey?: boolean };

/**
 * Which key does what.  The keys are the ones notation programs have taught
 * (MuseScore's: 1 to 7 for lengths, a full stop for a dot, 0 for a rest, N
 * for note entry, T for a tie, letters for pitches, shift and a letter to add
 * to a chord), with two differences forced by a browser: tuplets are Alt and
 * a number, because Ctrl and a number changes tab, and Delete takes a note
 * out where 0 makes it a rest.
 */
export function keyAction(e: Pressed): Command | null {
  const mod = !!(e.ctrlKey || e.metaKey);
  const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  // Where a line or page begins: Enter, as in MuseScore, with Ctrl a page.
  if (key === "Enter" && !e.altKey) return { do: "break", kind: mod ? "page" : e.shiftKey ? "keep" : "line" };
  if (mod) {
    if (key === "z") return e.shiftKey ? { do: "redo" } : { do: "undo" };
    if (key === "y") return { do: "redo" };
    if (key === "c") return { do: "copy" };
    if (key === "x") return { do: "cut" };
    if (key === "v") return e.shiftKey ? { do: "paste", new: "after" } : { do: "paste" };
    if (key === "a") return { do: "all" };
    if (key === "r") return { do: "repeat" };
    if (key === "m") return { do: "ask", what: "rehearsal" };
    if (key === "t") return { do: "ask", what: e.altKey ? "tempo" : "expression" };
    if (key === "l") return { do: "ask", what: "lyric" };
    if (key === "k") return { do: "ask", what: "chord" };
    if (key === "Delete" || key === "Backspace") return { do: "bars-out" };
    if (key === "s") return { do: "save" };
    if (key === "ArrowLeft") return { do: "bar", by: -1, extend: !!e.shiftKey };
    if (key === "ArrowRight") return { do: "bar", by: 1, extend: !!e.shiftKey };
    if (key === "ArrowUp") return { do: "move", steps: 7 };
    if (key === "ArrowDown") return { do: "move", steps: -7 };
    return null;
  }
  if (e.altKey) {
    return /^[2-9]$/.test(key) ? { do: "tuplet", actual: Number(key) } : key === "1" ? { do: "tuplet", actual: 0 } : null;
  }
  switch (key) {
    case "ArrowLeft": return { do: "select", by: -1, extend: !!e.shiftKey };
    case "ArrowRight": return { do: "select", by: 1, extend: !!e.shiftKey };
    case "PageUp": return { do: "page", by: -1 };
    case "PageDown": return { do: "page", by: 1 };
    case "ArrowUp": return { do: "move", steps: 1 };
    case "ArrowDown": return { do: "move", steps: -1 };
    case "Escape": return { do: "escape" };
    case " ": return { do: "play" };
    case "Delete": case "Backspace": return { do: "delete" };
    case ".": return { do: "dot" };
    case "0": return { do: "rest" };
    case "q": return { do: "cue" };
    case "n": return { do: "write" };
    case "w": return { do: "sign", by: e.shiftKey ? -1 : 1 };
    case "t": return { do: "tie" };
    case "j": return { do: "beam", on: !e.shiftKey };
    case "k": return { do: "bracket", on: !e.shiftKey };
    case "x": return { do: "head", head: "x" };
    case "r": return { do: "roll" };
    case "s": return { do: "curve", kind: "slur" };
    case "<": return { do: "line", kind: "crescendo" };
    case ">": return { do: "line", kind: "diminuendo" };
    case "+": return { do: "accidental", alter: 1 };
    case "-": return { do: "accidental", alter: -1 };
    case "=": return { do: "accidental", alter: 0 };
  }
  const length = LENGTHS.find((l) => l.key === key);
  if (length) return { do: "length", type: length.type };
  if (/^[a-g]$/.test(key)) return { do: "letter", step: key.toUpperCase(), chord: !!e.shiftKey };
  return null;
}

const counted = new Map<number, number[]>(), unknown = new Map<number, null[]>();
/** Where each drawn bar of a page is in a stored version; null for all of them where the page is not known to be counted
 *  from it.  A page drawn before a save is counted from the version before: taken for the new one's, a marking drawn then
 *  was stored on another bar, and every one after a bar put in was shown on one (2027-01-01).  (The same array for the same
 *  answer: what is placed by it is not placed again.) */
export function storedBars(p: Pick<Preview, "origins" | "of" | "is">, version: string | null | undefined): (number | null)[] {
  const n = p.origins.length;
  if (version && p.is === version) { let all = counted.get(n); if (!all) counted.set(n, (all = Array.from({ length: n }, (_, k) => k))); return all; }
  if (!p.of || p.of === version) return p.origins;
  let none = unknown.get(n);
  if (!none) unknown.set(n, (none = Array<null>(n).fill(null)));
  return none;
}

/** Which bar of the edited file a doubt is about: a doubt names its bar by
 *  where it was in the stored version, and bars may have gone in or out. */
export function draftIndex(origins: (number | null)[], stored: number | null): number | null {
  if (stored === null) return null;
  const at = origins.indexOf(stored);
  return at < 0 ? null : at;
}
