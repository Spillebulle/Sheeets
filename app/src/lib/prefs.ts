// How the viewer behaves, as settings in three levels.
//
// Common to the account, then one set list (while it is being played), then
// one piece: the most specific level that *sets* a thing decides it.  A level
// holds only what was set there; everything else it inherits.  So changing a
// common setting changes it everywhere it was not deliberately made
// different, and "use common again" is deleting one entry.
//
// Pure functions.  The server keeps each level as it is sent
// (`server/viewer.py`, `SETTINGS`, which lists the same settings and values:
// `tests/test_server_viewer.py` reads both files and compares them).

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
  profile: "page" | "large" | "wide";
  doubts: boolean;                          // mark the bars with open doubts
  card: boolean;                            // the card between two pieces of a set list
  keys: "all" | "pages" | "sideways" | "updown" | "space";   // which keys (a pedal's) turn
  keysSwap: boolean;                        // the pedal's two keys the other way round
  awake: boolean;                           // keep the screen on
  // What is printed round the music on the engraving, and where a movement starts.
  showTitle: boolean; showSubtitle: boolean; showComposer: boolean; showArranger: boolean;
  showPart: boolean;                        // the instrument's or part's name, top left
  showMovement: boolean;                    // movement titles
  movements: "source" | "page" | "run";     // a movement starts as the file says, on a new page, or runs on
};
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
  profile: ["page", "large", "wide"],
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
  movements: ["source", "page", "run"],
} as const;

/** What a setting is where no level sets it.  The viewer as it was before
 *  there were settings: no animation, because that is what was measured. */
export const BUILT_IN: Prefs = {
  turnBy: "both", zones: "edges", step: "page", part: 50, snap: true, animation: "none",
  surround: "theme", surroundColour: "#202124", paper: "white", margin: "none", surface: "last",
  two: true, fit: "page", profile: "page", doubts: true, card: true, keys: "all", keysSwap: false, awake: true,
  showTitle: true, showSubtitle: true, showComposer: true, showArranger: true, showPart: true, showMovement: true,
  movements: "source",
};

export const KEYS = Object.keys(CHOICES) as Key[];

function valid(key: Key, value: unknown): boolean {
  const allowed = CHOICES[key] as unknown;
  if (allowed === "bool") return typeof value === "boolean";
  if (allowed === "colour") return typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value);
  const list = allowed as readonly (string | number)[];
  if (typeof list[0] === "number") return typeof value === "number" && Number.isInteger(value) && value >= list[0] && value <= (list[1] as number);
  return typeof value === "string" && list.includes(value);
}

/** One level as it can be used: what is not a setting, or not a value its
 *  setting takes, is left out (and so inherited). */
export function clean(values: unknown): Overrides {
  const out: Record<string, unknown> = {};
  if (!values || typeof values !== "object") return out;
  for (const key of KEYS) {
    const value = (values as Record<string, unknown>)[key];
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

/**
 * What a row of the settings shows at one level: the value in force there,
 * whether this level sets it, and where it would come from otherwise.
 * `shadowed` is the more specific level that hides a value being edited at a
 * broader one (common edited while the piece on the stand has its own).
 */
export function rowAt(all: AllPrefs, scope: Scope, key: Key, context: { setlist?: string | null; piece?: string | null } = {}):
  { value: Prefs[Key]; here: boolean; otherwise: Level; shadowed: Level | null } {
  const setlist = scope.level === "setlist" ? scope.id : context.setlist ?? null;
  const piece = scope.level === "piece" ? scope.id : context.piece ?? null;
  const upTo = scope.level === "common" ? resolve(all.common)
    : scope.level === "setlist" ? resolve(all.common, all.setlists[scope.id])
    : resolve(all.common, setlist ? all.setlists[setlist] : null, all.pieces[scope.id]);
  const without = scope.level === "common" ? resolve(null)
    : scope.level === "setlist" ? resolve(all.common)
    : resolve(all.common, setlist ? all.setlists[setlist] : null);
  const full = inForce(all, setlist, piece);
  const order: Level[] = ["built-in", "common", "setlist", "piece"];
  const shadowed = order.indexOf(full.from[key]) > order.indexOf(scope.level) ? full.from[key] : null;
  return { value: upTo.values[key], here: upTo.from[key] === scope.level, otherwise: without.from[key], shadowed };
}

export const LEVEL_NAMES: Record<Level, string> = {
  "built-in": "the built-in setting", common: "common", setlist: "this set list", piece: "this piece",
};

/** The colour round the page, or null for the theme's own. */
export function surroundOf(prefs: Pick<Prefs, "surround" | "surroundColour" | "paper">): string | null {
  if (prefs.surround === "black") return "#000000";
  if (prefs.surround === "custom") return prefs.surroundColour;
  if (prefs.surround === "paper") return PAPERS[prefs.paper];
  return null;
}
/**
 * How the engraving is asked for: the page size, and what is left off it.
 * One string, used both as the name the pages are kept under on the device
 * and to build their addresses (`pages.scorePath`): the page size, then the
 * query.  Two pieces of settings that print alike share their pages.
 */
export function printOf(prefs: Pick<Prefs, "profile" | "showTitle" | "showSubtitle" | "showComposer" | "showArranger" | "showPart" | "showMovement" | "movements">): string {
  const hide = ([["title", prefs.showTitle], ["subtitle", prefs.showSubtitle], ["composer", prefs.showComposer],
    ["arranger", prefs.showArranger], ["part", prefs.showPart], ["movement", prefs.showMovement]] as const)
    .filter(([, shown]) => !shown).map(([name]) => name).sort();
  const query = [hide.length ? `hide=${hide.join(",")}` : "", prefs.movements !== "source" ? `movements=${prefs.movements}` : ""].filter(Boolean);
  return prefs.profile + (query.length ? `?${query.join("&")}` : "");
}

export const PAPERS: Record<Prefs["paper"], string> = { white: "#FFFFFF", warm: "#F4ECD8", night: "#0E0F12" };
export const MARGINS: Record<Prefs["margin"], number> = { none: 0, small: 12, large: 32 };

/** How long a turn's animation runs, in milliseconds. */
export const ANIMATION_MS: Record<Prefs["animation"], number> = { none: 0, slide: 180, fade: 140 };
