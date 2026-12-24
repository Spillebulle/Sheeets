// How the viewer behaves, as settings in three levels.
//
// Common to the account, then one set list (while it is being played), then
// one piece: the most specific level that *sets* a thing decides it.  A level
// holds only what was set there; everything else it inherits.  So changing a
// common setting changes it everywhere it was not deliberately made
// different, and inheriting again is deleting one entry.
//
// Pure functions.  The server keeps each level as it is sent
// (`server/viewer.py`, `SETTINGS`, which lists the same settings and values:
// `tests/test_server_viewer.py` reads both files and compares them).

import { tablet } from "./touch";
import { pageSize, PAPERS } from "./viewer";

export type Prefs = {
  turnBy: "both" | "tap" | "drag";          // what turns the page: a tap at a side, a drag across, or both
  zones: "edges" | "right" | "bottom";      // where a tap turns
  step: "page" | "part" | "one";            // a turn moves a screenful, part of a page, or one page of two
  part: number;                             // a part turn: how much of the next page it shows, in percent
  snap: boolean;                            // the cut of a part turn moves to a gap between staves
  animation: "none" | "slide" | "fade";
  surround: "theme" | "black" | "paper" | "custom";
  surroundColour: string;                   // "#rrggbb", for surround "custom"
  paper: "white" | "warm" | "night";
  margin: "none" | "small" | "large";
  surface: "last" | "score" | "scan";       // what a piece opens on
  two: boolean;                             // two pages side by side when the screen lies down
  fit: "page" | "width";
  profile: "screen" | "window" | "page" | "letter" | "3x4" | "10x16" | "9x16" | "wide";   // the paper's shape
  print: number;                            // the size of the print on the reading, in percent: 100 is the built-in size, in steps of 5
  doubts: boolean;                          // mark the bars with open doubts
  card: boolean;                            // the card between two pieces of a set list
  keys: "all" | "pages" | "sideways" | "updown" | "space";   // which keys (a pedal's) turn
  keysSwap: boolean;                        // the pedal's two keys the other way round
  awake: boolean;                           // keep the screen on
  // What is printed round the music on the engraving, and where a movement starts.
  showTitle: boolean; showSubtitle: boolean; showComposer: boolean; showArranger: boolean;
  showPart: boolean;                        // the instrument's or part's name, top left
  instruments: "lines" | "comma";           // a player's several instruments: one on each line, or on one line
  showMovement: boolean;                    // movement titles
  rests: "source" | "joined";               // empty bars in a row: as the file has them, or one rest with a number
  restStyle: "bar" | "signs";               // a multi-bar rest: a bar with its number, or rest signs for two to four bars
  movements: "source" | "page" | "run";     // a movement starts as the file says, on a new page, or runs on
  // The words over and under the staff.
  showTempo: boolean;                       // tempo words and metronome marks
  showExpression: boolean;                  // how to play
  showInstrument: boolean;                  // which instrument to change to
  texts: "printed" | "above" | "below";     // the words that are not tempos: as printed, or all on one side
} & HeadPrefs;
/** The texts of the head of the first page, and for each: its column, its
 *  line and its size.  "printed" is where the file (or Verovio) puts it. */
export const HEAD_KINDS = ["title", "subtitle", "composer", "arranger", "part", "movement"] as const;
export type HeadKind = (typeof HEAD_KINDS)[number];
export type HeadAt = "printed" | "left" | "centre" | "right";
export type HeadRow = "printed" | "1" | "2";
export type HeadSize = "small" | "normal" | "large";
type Cap = "Title" | "Subtitle" | "Composer" | "Arranger" | "Part" | "Movement";
type HeadPrefs = { [K in `at${Cap}`]: HeadAt } & { [K in `row${Cap}`]: HeadRow } & { [K in `size${Cap}`]: HeadSize };
const cap = (kind: HeadKind) => (kind[0].toUpperCase() + kind.slice(1)) as Cap;
export const headKeys = (kind: HeadKind) => ({ at: `at${cap(kind)}`, row: `row${cap(kind)}`, size: `size${cap(kind)}`, show: `show${cap(kind)}` }) as
  { at: `at${Cap}`; row: `row${Cap}`; size: `size${Cap}`; show: `show${Cap}` };
export type Key = keyof Prefs;
/** What one level sets.  A key that is absent is inherited. */
export type Overrides = Partial<Prefs>;

/** Every setting and the values it takes.  One line a setting: the server's
 *  list is compared with this file line by line. */
export const CHOICES = {
  turnBy: ["both", "tap", "drag"],
  zones: ["edges", "right", "bottom"],
  step: ["page", "part", "one"],
  part: [30, 70],
  snap: "bool",
  animation: ["none", "slide", "fade"],
  surround: ["theme", "black", "paper", "custom"],
  surroundColour: "colour",
  paper: ["white", "warm", "night"],
  margin: ["none", "small", "large"],
  surface: ["last", "score", "scan"],
  two: "bool",
  fit: ["page", "width"],
  profile: ["screen", "window", "page", "letter", "3x4", "10x16", "9x16", "wide"],
  print: [75, 200],
  doubts: "bool",
  card: "bool",
  keys: ["all", "pages", "sideways", "updown", "space"],
  keysSwap: "bool",
  awake: "bool",
  showTitle: "bool",
  showSubtitle: "bool",
  showComposer: "bool",
  showArranger: "bool",
  showPart: "bool",
  showMovement: "bool",
  instruments: ["lines", "comma"],
  movements: ["source", "page", "run"],
  rests: ["source", "joined"],
  restStyle: ["bar", "signs"],
  showTempo: "bool",
  showExpression: "bool",
  showInstrument: "bool",
  texts: ["printed", "above", "below"],
  atTitle: ["printed", "left", "centre", "right"],
  rowTitle: ["printed", "1", "2"],
  sizeTitle: ["small", "normal", "large"],
  atSubtitle: ["printed", "left", "centre", "right"],
  rowSubtitle: ["printed", "1", "2"],
  sizeSubtitle: ["small", "normal", "large"],
  atComposer: ["printed", "left", "centre", "right"],
  rowComposer: ["printed", "1", "2"],
  sizeComposer: ["small", "normal", "large"],
  atArranger: ["printed", "left", "centre", "right"],
  rowArranger: ["printed", "1", "2"],
  sizeArranger: ["small", "normal", "large"],
  atPart: ["printed", "left", "centre", "right"],
  rowPart: ["printed", "1", "2"],
  sizePart: ["small", "normal", "large"],
  atMovement: ["printed", "left", "centre", "right"],
  rowMovement: ["printed", "1", "2"],
  sizeMovement: ["small", "normal", "large"],
} as const;

/** The print size nothing sets, in percent: the page is drawn 2100 wide. */
export const PRINT_BUILT_IN = 100;

/** What a setting is where no level sets it.  The viewer as it was before
 *  there were settings: no animation, because that is what was measured. */
export const BUILT_IN: Prefs = {
  turnBy: "both", zones: "edges", step: "page", part: 50, snap: true, animation: "none",
  surround: "theme", surroundColour: "#202124", paper: "white", margin: "none", surface: "last",
  two: true, fit: "page", profile: "10x16", print: PRINT_BUILT_IN, doubts: true, card: true, keys: "all", keysSwap: false, awake: true,
  showTitle: true, showSubtitle: true, showComposer: true, showArranger: true, showPart: true, showMovement: true,
  instruments: "lines", movements: "source", rests: "source", restStyle: "bar", showTempo: true, showExpression: true, showInstrument: true, texts: "printed",
  atTitle: "printed", rowTitle: "printed", sizeTitle: "normal", atSubtitle: "printed", rowSubtitle: "printed", sizeSubtitle: "normal", atComposer: "printed", rowComposer: "printed", sizeComposer: "normal", atArranger: "printed", rowArranger: "printed", sizeArranger: "normal", atPart: "printed", rowPart: "printed", sizePart: "normal", atMovement: "printed", rowMovement: "printed", sizeMovement: "normal",
};

export const KEYS = Object.keys(CHOICES) as Key[];

/** The numbers that go in steps: the print is 75, 80 ... 200 per cent, and a
 *  step is one print kept on the device and on the server. */
const STEP: Partial<Record<Key, number>> = { print: 5 };

function valid(key: Key, value: unknown): boolean {
  const allowed = CHOICES[key] as unknown;
  if (allowed === "bool") return typeof value === "boolean";
  if (allowed === "colour") return typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value);
  const list = allowed as readonly (string | number)[];
  if (typeof list[0] === "number") {
    return typeof value === "number" && Number.isInteger(value) && value >= list[0] && value <= (list[1] as number) && value % (STEP[key] ?? 1) === 0;
  }
  return typeof value === "string" && list.includes(value);
}

const LARGE: Record<string, string | undefined> = { screenlarge: "screen", large: "page" };
/** Until 2026-12-07 the print was "normal" or "large". */
const PRINT_WORDS: Record<string, number | undefined> = { normal: 100, large: 140 };

/** One level as it can be used: what is not a setting, or not a value its
 *  setting takes, is left out (and so inherited). */
export function clean(values: unknown): Overrides {
  const out: Record<string, unknown> = {};
  if (!values || typeof values !== "object") return out;
  // Until 0.1.5 the paper's shape and the size of the print were one setting.
  const old = LARGE[(values as Record<string, unknown>).profile as string];
  if (old) values = { print: PRINT_WORDS.large, ...values, profile: old };
  for (const key of KEYS) {
    let value = (values as Record<string, unknown>)[key];
    if (key === "print" && typeof value === "string") value = PRINT_WORDS[value];
    if (value !== undefined && value !== null && valid(key, value)) out[key] = value;
  }
  return out as Overrides;
}

export type Level = "built-in" | "common" | "setlist" | "piece";

export type Resolved = { values: Prefs; from: Record<Key, Level> };

/** Every setting's value and the level it comes from.  The piece wins over
 *  the set list, the set list over common, common over the built-in value. */
export function resolve(common: Overrides | null | undefined, setlist?: Overrides | null, piece?: Overrides | null): Resolved {
  const values = { ...BUILT_IN } as Record<Key, unknown>;
  const from = {} as Record<Key, Level>;
  const levels: [Level, Overrides | null | undefined][] = [["common", common], ["setlist", setlist], ["piece", piece]];
  for (const key of KEYS) {
    from[key] = "built-in";
    for (const [level, set] of levels) {
      const value = set?.[key];
      if (value !== undefined && valid(key, value)) { values[key] = value; from[key] = level; }
    }
  }
  return { values: values as Prefs, from };
}

/** A level with several settings set, or (with `undefined`) inherited again.
 *  At common (`level`), the built-in value is no value: it is not kept, so
 *  the row says Built-in, not Chosen (owner, 2026-12-07, after choosing large
 *  print and then normal again).  Lower down it is kept: a piece set to the
 *  built-in value is a decision not to follow what is above it. */
export function withValues(set: Overrides, values: { [K in Key]?: Prefs[K] | undefined }, level?: Scope["level"]): Overrides {
  const out = { ...set } as Record<string, unknown>;
  for (const [key, value] of Object.entries(values)) {
    if (value === undefined || (level === "common" && value === BUILT_IN[key as Key])) delete out[key];
    else out[key] = value;
  }
  return out as Overrides;
}

/** A level with one setting set, or (with `undefined`) inherited again. */
export function withValue<K extends Key>(set: Overrides, key: K, value: Prefs[K] | undefined): Overrides {
  const out = { ...set };
  if (value === undefined) delete out[key];
  else out[key] = value;
  return out;
}

/** Everything the server keeps: common, and what each set list and each
 *  piece sets of its own. */
export type AllPrefs = { common: Overrides; setlists: Record<string, Overrides>; pieces: Record<string, Overrides> };

export const NOTHING: AllPrefs = { common: {}, setlists: {}, pieces: {} };

export type Scope = { level: "common" } | { level: "setlist"; id: string } | { level: "piece"; id: string };

export function levelOf(all: AllPrefs, scope: Scope): Overrides {
  if (scope.level === "common") return all.common;
  return (scope.level === "setlist" ? all.setlists : all.pieces)[scope.id] ?? {};
}

export function withLevel(all: AllPrefs, scope: Scope, set: Overrides): AllPrefs {
  if (scope.level === "common") return { ...all, common: set };
  const which = scope.level === "setlist" ? "setlists" : "pieces";
  const group = { ...all[which] };
  if (Object.keys(set).length) group[scope.id] = set;
  else delete group[scope.id];
  return { ...all, [which]: group };
}

/** What is in force for a piece, played in a set list or alone. */
export function inForce(all: AllPrefs, setlist: string | null | undefined, piece: string | null | undefined): Resolved {
  return resolve(all.common, setlist ? all.setlists[setlist] : null, piece ? all.pieces[piece] : null);
}

/** What a row of the settings shows at one level: the value in force there,
 *  whether this level sets it, and where it would come from otherwise.
 *  `shadowed` is the more specific level that hides a value being edited at a
 *  broader one (common edited while the piece on the stand has its own). */
export type RowAt = { value: Prefs[Key]; here: boolean; otherwise: Level; shadowed: Level | null };
export type Context = { setlist?: string | null; piece?: string | null };

const ORDER: Level[] = ["built-in", "common", "setlist", "piece"];

/** Every row at one level, from three resolutions in all: the settings sheet
 *  opens over the music, and one row at a time was three for each row. */
export function levelRows(all: AllPrefs, scope: Scope, context: Context = {}): Record<Key, RowAt> {
  const setlist = scope.level === "setlist" ? scope.id : context.setlist ?? null;
  const piece = scope.level === "piece" ? scope.id : context.piece ?? null;
  const upTo = scope.level === "common" ? resolve(all.common)
    : scope.level === "setlist" ? resolve(all.common, all.setlists[scope.id])
    : resolve(all.common, setlist ? all.setlists[setlist] : null, all.pieces[scope.id]);
  const without = scope.level === "common" ? resolve(null)
    : scope.level === "setlist" ? resolve(all.common)
    : resolve(all.common, setlist ? all.setlists[setlist] : null);
  const full = inForce(all, setlist, piece);
  const rows = {} as Record<Key, RowAt>;
  for (const key of KEYS) {
    const shadowed = ORDER.indexOf(full.from[key]) > ORDER.indexOf(scope.level) ? full.from[key] : null;
    // At common the built-in value is not chosen, even where an older app or
    // version stored it (`withValues`).
    const here = upTo.from[key] === scope.level && !(scope.level === "common" && upTo.values[key] === BUILT_IN[key]);
    rows[key] = { value: upTo.values[key], here, otherwise: without.from[key], shadowed };
  }
  return rows;
}

export function rowAt(all: AllPrefs, scope: Scope, key: Key, context: Context = {}): RowAt {
  return levelRows(all, scope, context)[key];
}

/** Where a level's settings come from when it does not set them, in words:
 *  a piece's from the set list it is played in, everything else's from
 *  common (whose own unset value is the built-in one). */
const fromWord = (otherwise: Level) => (otherwise === "setlist" ? "the set list" : "common");
const LEVEL_WORD: Record<Scope["level"], string> = { common: "common", setlist: "this set list", piece: "this piece" };

/**
 * What a row says about its value, and what its inherit button says.  At
 * common a value was chosen or is the built-in one, and nothing is above it
 * to inherit from; at a set list or a piece it is set there (and can be
 * inherited again from the level named) or comes from the level named.
 */
export function sourceOf(level: Scope["level"], row: Pick<RowAt, "here" | "otherwise">): { here: boolean; says: string; inherit: string | null } {
  if (level === "common") return { here: row.here, says: row.here ? "Chosen" : "Built-in", inherit: null };
  if (row.here) return { here: true, says: `Set for ${LEVEL_WORD[level]}`, inherit: `Inherit from ${fromWord(row.otherwise)}` };
  return { here: false, says: `From ${fromWord(row.otherwise)}`, inherit: null };
}

/** What a row says where a more specific level hides the value being set. */
export function shadowOf(shadowed: Level | null): string | null {
  if (shadowed !== "setlist" && shadowed !== "piece") return null;
  return `Not in force now: ${shadowed === "piece" ? "this piece" : "this set list"} has its own.`;
}

/** Everything a level sets, to be taken away at once (`withValues`). */
export function inheritAll(set: Overrides): { [K in Key]?: undefined } {
  return Object.fromEntries(Object.keys(set).map((key) => [key, undefined]));
}

/** What a set list's or a piece's level says about itself, and the button
 *  that inherits everything (offered from two settings up: one has its row's). */
export function ownWords(level: Scope["level"], rows: Record<Key, RowAt>): { count: number; says: string; inherit: string | null } {
  const here = KEYS.filter((key) => rows[key].here);
  const count = here.length;
  if (level === "common") return { count, says: "", inherit: null };
  const froms = (keys: Key[]) => [...new Set(keys.map((key) => fromWord(rows[key].otherwise)))].sort().reverse().join(" and ");
  if (!count) {
    const from = level === "piece" ? froms(KEYS).replace(" and ", " or ") : "common";
    return { count, says: `Nothing is set for ${LEVEL_WORD[level]}: every setting comes from ${from}.`, inherit: null };
  }
  return { count, says: `${count} setting${count === 1 ? "" : "s"} set for ${LEVEL_WORD[level]}.`, inherit: count > 1 ? `Inherit all from ${froms(here)}` : null };
}

/** The colour round the page, or null for the theme's own. */
export function surroundOf(prefs: Pick<Prefs, "surround" | "surroundColour" | "paper">): string | null {
  if (prefs.surround === "black") return "#000000";
  if (prefs.surround === "custom") return prefs.surroundColour;
  if (prefs.surround === "paper") return PAPERS[prefs.paper];
  return null;
}
/** The place one page has on a screen of this size, in pixels. */
export function placeOf(prefs: Prefs, width: number, height: number): { width: number; height: number } {
  const margin = MARGINS[prefs.margin];
  const two = prefs.two && width > height && prefs.fit === "page";
  return { width: two ? (width - 8) / 2 - margin : width - 2 * margin, height: height - 2 * margin };
}

type Size = { width: number; height: number };

/** The paper "this device's screen" is: the whole screen of a tablet held
 *  upright, whichever way it is held and whatever bars are on it, so a piece
 *  has the same pages always.  Null on a computer, whose screen is no paper. */
export function ownSheet(): Size | null {
  const { width = 0, height = 0 } = globalThis.screen ?? {};
  return tablet && width > 0 && height > 0 ? { width: Math.min(width, height), height: Math.max(width, height) } : null;
}

/** How wide a page is drawn where there are tools beside it: as wide as in the
 *  viewer, which has the whole screen, as far as there is room. */
export function paperWidth(prefs: Prefs, aspect: number, screen: Size, room: number): number {
  const own = tablet && screen.height >= screen.width ? ownSheet() : null;
  const height = own ? Math.max(screen.height, (screen.width * own.height) / own.width) : screen.height;
  const two = prefs.two && screen.width > screen.height && prefs.fit === "page";
  const margin = MARGINS[prefs.margin];
  const size = pageSize(aspect, two ? (screen.width - 8) / 2 + margin : screen.width, height, two ? "page" : prefs.fit, margin);
  return Math.min(size.width || room, Math.max(room, 320));
}

/** A page's size on the stand, whose room is `room`: `count` of them share its
 *  screen, two at most (`two`).  What is shown, and what is drawn ahead. */
export function standSize(prefs: Pick<Prefs, "margin" | "fit">, aspect: number, room: Size, two: boolean, count = two ? 2 : 1): Size {
  const margin = MARGINS[prefs.margin];
  return pageSize(aspect, count > 1 ? (room.width - 8) / 2 + margin : room.width, room.height, two ? "page" : prefs.fit, margin);
}

const SHEETS: Partial<Record<Prefs["profile"], Size>> = {
  letter: { width: 8.5, height: 11 }, "3x4": { width: 3, height: 4 }, "10x16": { width: 10, height: 16 }, "9x16": { width: 9, height: 16 },
  wide: { width: 16, height: 10 },
};

/** The page size the server is asked for.  Only "window" is laid out for the
 *  place there is just now (`place`).  The height goes in steps
 *  (`viewer.SCREEN_STEP`), the one below, so that a page of the screen's own
 *  shape is never too tall for it and narrower for that. */
function profileOf(prefs: Prefs, place?: Size, own: Size | null = ownSheet()): string {
  const width = printWidth(prefs.print);
  if (prefs.profile === "wide" && prefs.print === PRINT_BUILT_IN) return "wide";
  const sheet = prefs.profile === "screen" ? own : prefs.profile === "window" ? place : SHEETS[prefs.profile];
  if (!sheet || !(sheet.width > 0) || !(sheet.height > 0)) {
    // The names the first two sizes had before there were steps: pages kept under them are still the ones used.
    if (prefs.print === PRINT_BUILT_IN) return "page";
    if (prefs.print === 140) return "large";
    return `s${width}x${Math.floor((width * 2970) / 2100 / 50) * 50}`;
  }
  const height = Math.floor((width * sheet.height) / sheet.width / 50 + 1e-6) * 50;
  return `s${width}x${Math.max(600, Math.min(5000, height))}`;
}

/** How wide a page is drawn for a print size, in Verovio's units: a smaller
 *  page is the same staff larger on the screen.  Rounded to ten; the server
 *  has the same rule (`viewer.print_width`) and refuses any other width. */
export function printWidth(percent: number): number {
  return Math.floor((42000 + percent) / (2 * percent)) * 10;
}

/** A print size in words: "100%". */
export const printWords = (percent: number) => `${percent}%`;

/**
 * How the engraving is asked for: the page size, and what is left off it.
 * One string, used both as the name the pages are kept under on the device
 * and to build their addresses (`pages.scorePath`): the page size, then the
 * query.  Two pieces of settings that print alike share their pages.
 */
export function printOf(prefs: Prefs, place?: Size, own?: Size | null): string {
  const hide = ([["title", prefs.showTitle], ["subtitle", prefs.showSubtitle], ["composer", prefs.showComposer],
    ["arranger", prefs.showArranger], ["part", prefs.showPart], ["movement", prefs.showMovement],
    ["tempo", prefs.showTempo], ["expression", prefs.showExpression], ["instrument", prefs.showInstrument]] as const)
    .filter(([, shown]) => !shown).map(([name]) => name).sort();
  const head = HEAD_KINDS.map((kind) => {
    const k = headKeys(kind);
    const word = `${prefs[k.at][0]}.${prefs[k.row][0]}.${prefs[k.size][0]}`;
    return word === "p.p.n" ? "" : `${kind}.${word}`;
  }).filter(Boolean);
  const query = [hide.length ? `hide=${hide.join(",")}` : "", prefs.movements !== "source" ? `movements=${prefs.movements}` : "",
    head.length ? `head=${head.join(",")}` : "", prefs.texts !== "printed" ? `texts=${prefs.texts}` : "",
    // The default is the one that is said: pages kept from before there was a choice have the bare address.
    prefs.showPart && prefs.instruments === "lines" ? "instruments=lines" : "",
    prefs.rests === "joined" ? "rests=joined" : "", prefs.restStyle === "signs" ? "reststyle=signs" : ""].filter(Boolean);
  return profileOf(prefs, place, own) + (query.length ? `?${query.join("&")}` : "");
}

/** A print as the editor's preview is asked for it: the same page size and the
 *  same choices, by name (`viewer.Print.of`). */
export function viewOf(print: string): Record<string, string> {
  const [profile, query] = print.split("?");
  return { profile, ...Object.fromEntries((query ?? "").split("&").filter(Boolean).map((one) => one.split("=") as [string, string])) };
}

/** Where a text of the head goes when it is "as printed" and the file does
 *  not say: the same table as the server's (`viewer._HEAD_DEFAULT`). */
const HEAD_DEFAULT: Record<HeadKind, { at: Exclude<HeadAt, "printed">; row: 1 | 2; lines: number }> = {
  title: { at: "centre", row: 1, lines: 1.4 }, subtitle: { at: "centre", row: 2, lines: 1 },
  composer: { at: "right", row: 2, lines: 1 }, arranger: { at: "right", row: 2, lines: 1 },
  part: { at: "left", row: 2, lines: 1 }, movement: { at: "centre", row: 2, lines: 1 },
};
const HEAD_SCALE: Record<HeadSize, number> = { small: 0.75, normal: 1, large: 1.3 };
export type HeadItem = { kind: HeadKind; at: "left" | "centre" | "right"; lines: number };

/** Whether any text of the head is placed: with none, the head is drawn the
 *  file's own way and the preview is only the usual arrangement. */
export function headPlaced(prefs: Prefs): boolean {
  return HEAD_KINDS.some((kind) => { const k = headKeys(kind); return prefs[k.at] !== "printed" || prefs[k.row] !== "printed" || prefs[k.size] !== "normal"; });
}

/** The head as it will be laid out, for the preview: its lines from the top,
 *  each the texts on it (what shares a column of a line is stacked).  The
 *  server lays the real one out the same way (`viewer.head_rows`). */
export function headRows(prefs: Prefs): HeadItem[][] {
  const rows = new Map<number, HeadItem[]>();
  for (const kind of HEAD_KINDS) {
    const k = headKeys(kind);
    if (!prefs[k.show]) continue;
    const usual = HEAD_DEFAULT[kind];
    const row = prefs[k.row] === "printed" ? usual.row : Number(prefs[k.row]);
    const at = prefs[k.at] === "printed" ? usual.at : prefs[k.at];
    rows.set(row, [...(rows.get(row) ?? []), { kind, at: at as HeadItem["at"], lines: usual.lines * HEAD_SCALE[prefs[k.size]] }]);
  }
  return [...rows.keys()].sort().map((n) => rows.get(n)!);
}

/** Every kind of words beside the staff shown, or every kind left off. */
export const allWords = (shown: boolean): Overrides => ({ showTempo: shown, showExpression: shown, showInstrument: shown });

type HeadPlace = [HeadAt, HeadRow, HeadSize];
/** Arrangements to start from.  A preset sets every text's three settings at
 *  the level being changed; "printed" sets them to as printed (which, on a
 *  piece, wins over an arrangement that is common). */
export const HEAD_PRESETS: Record<"classic" | "compact" | "printed", { name: string; hint: string; places: Record<HeadKind, HeadPlace> }> = {
  classic: { name: "Classic", hint: "Title in the middle; under it the instrument on the left and the composer on the right.",
    places: { title: ["centre", "1", "normal"], subtitle: ["centre", "2", "normal"], composer: ["right", "2", "normal"],
      arranger: ["right", "2", "normal"], part: ["left", "2", "normal"], movement: ["centre", "2", "normal"] } },
  compact: { name: "Compact", hint: "Everything small on one line, to leave the height to the music.",
    places: { title: ["centre", "1", "small"], subtitle: ["centre", "1", "small"], composer: ["right", "1", "small"],
      arranger: ["right", "1", "small"], part: ["left", "1", "small"], movement: ["centre", "1", "small"] } },
  printed: { name: "As printed", hint: "Where the piece itself has them.",
    places: { title: ["printed", "printed", "normal"], subtitle: ["printed", "printed", "normal"], composer: ["printed", "printed", "normal"],
      arranger: ["printed", "printed", "normal"], part: ["printed", "printed", "normal"], movement: ["printed", "printed", "normal"] } },
};
export function presetValues(name: keyof typeof HEAD_PRESETS): Overrides {
  const out: Record<string, string> = {};
  for (const kind of HEAD_KINDS) {
    const k = headKeys(kind), [at, row, size] = HEAD_PRESETS[name].places[kind];
    out[k.at] = at; out[k.row] = row; out[k.size] = size;
  }
  return out as Overrides;
}

export { PAPERS };
export const MARGINS: Record<Prefs["margin"], number> = { none: 0, small: 12, large: 32 };

/** How long a turn's animation runs, in milliseconds. */
export const ANIMATION_MS: Record<Prefs["animation"], number> = { none: 0, slide: 180, fade: 140 };
