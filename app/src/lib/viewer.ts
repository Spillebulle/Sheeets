// The viewer's logic with no screen in it: what there is to turn through,
// what one turn does, which key and which part of the screen turns, and what
// the device remembers.  Pure functions, apart from the two that read and
// write the browser's storage.

/** One thing that fills a page's place on the screen. */
export type Leaf =
  | { kind: "page"; entry: number; page: number }      // a page (1-based) of the entry-th piece being played
  | { kind: "card"; entry: number };                    // "next: ..." before the entry-th piece

/** Everything a set list (or one piece) turns through, in order: each
 *  piece's pages, with a card between two pieces.  A piece with no pages
 *  still gets its card, so a piece that cannot be shown is seen, not
 *  skipped.  `cards[entry]` false leaves out the card before a piece that
 *  has pages (a setting, per set list or per piece). */
export function leaves(pageCounts: number[], cards: boolean[] = []): Leaf[] {
  const out: Leaf[] = [];
  pageCounts.forEach((count, entry) => {
    if ((entry > 0 && cards[entry] !== false) || count === 0) out.push({ kind: "card", entry });
    for (let page = 1; page <= count; page++) out.push({ kind: "page", entry, page });
  });
  return out;
}

/** The leaves as screenfuls.  One to a screen; or, side by side, the pages
 *  of a piece in pairs (1 and 2, 3 and 4, an odd last page alone) with every
 *  card on a screen of its own.  With `byOne`, side by side but a turn moves
 *  one page: 1 and 2, then 2 and 3, so the page being read moves to the left
 *  and the next is already beside it. */
export function screens(all: Leaf[], two: boolean, byOne = false): number[][] {
  const out: number[][] = [];
  for (let i = 0; i < all.length; i++) {
    const a = all[i], b = all[i + 1];
    const pair = two && a.kind === "page" && b?.kind === "page" && b.entry === a.entry;
    if (pair && byOne) {
      out.push([i, i + 1]);
      // the last page of a piece is already on show beside the one before it
      const after = all[i + 2];
      if (!(after?.kind === "page" && after.entry === a.entry)) i++;
    } else if (pair && a.page % 2 === 1) {
      out.push([i, i + 1]);
      i++;
    } else out.push([i]);
  }
  return out;
}

/** The screen a leaf is on: the one it is first on, where there are two. */
export function screenOf(list: number[][], leaf: number): number {
  const first = list.findIndex((s) => s[0] === leaf);
  if (first >= 0) return first;
  const at = list.findIndex((s) => s.includes(leaf));
  return at < 0 ? 0 : at;
}

export function leafOf(all: Leaf[], entry: number, page: number): number {
  const exact = all.findIndex((l) => l.kind === "page" && l.entry === entry && l.page === page);
  if (exact >= 0) return exact;
  const any = all.findIndex((l) => l.entry === entry);
  return any < 0 ? 0 : any;
}

export type Place = { screen: number; half: boolean };

/**
 * One turn.  With half-page turns (one page to a screen, both screens
 * pages) a turn forward first lays the top half of the next page over the
 * top of this one, so the eye can go on reading the bottom half; the next
 * turn shows the whole next page.  A turn back undoes exactly one turn
 * forward.  At either end nothing moves.
 */
export function turn(place: Place, direction: 1 | -1, list: number[][], all: Leaf[], halves: boolean): Place {
  const pageAlone = (s: number) => list[s]?.length === 1 && all[list[s][0]]?.kind === "page";
  const canHalve = (s: number) => halves && pageAlone(s) && pageAlone(s + 1);
  if (direction === 1) {
    if (place.half) return { screen: Math.min(place.screen + 1, list.length - 1), half: false };
    if (place.screen >= list.length - 1) return place;
    return canHalve(place.screen) ? { screen: place.screen, half: true } : { screen: place.screen + 1, half: false };
  }
  if (place.half) return { screen: place.screen, half: false };
  if (place.screen <= 0) return place;
  return canHalve(place.screen - 1) ? { screen: place.screen - 1, half: true } : { screen: place.screen - 1, half: false };
}

export type Action = "next" | "previous" | "first" | "last" | "close" | "goto" | null;

export type KeySet = "all" | "pages" | "sideways" | "updown" | "space";

/** The two keys of each set that turn: forward, then back. */
const TURNING: Record<Exclude<KeySet, "all">, [string[], string[]]> = {
  pages: [["PageDown"], ["PageUp"]],
  sideways: [["ArrowRight"], ["ArrowLeft"]],
  updown: [["ArrowDown"], ["ArrowUp"]],
  space: [[" ", "Spacebar", "Enter"], ["Backspace"]],
};

/**
 * What a key does.  A foot pedal is a Bluetooth keyboard: depending on its
 * mode it sends PageDown / PageUp, the arrows (either pair), Space or Enter.
 * With `keys` "all" every one of them turns; otherwise only the pair named,
 * so that the other keys of a keyboard on the stand do nothing.  `swap`
 * turns the pair round, for a pedal that stands the other way.  Home, End,
 * Escape and G are not a pedal's and always work.
 */
export function keyAction(key: string, shift = false, keys: KeySet = "all", swap = false): Action {
  const turned = (way: "next" | "previous"): Action => (swap ? (way === "next" ? "previous" : "next") : way);
  if (keys !== "all") {
    const [forward, back] = TURNING[keys];
    if (forward.includes(key)) return turned(shift && keys === "space" && key !== "Enter" ? "previous" : "next");
    if (back.includes(key)) return turned("previous");
  } else {
    switch (key) {
      case "PageDown": case "ArrowRight": case "ArrowDown": case "Enter": return turned("next");
      case " ": case "Spacebar": return turned(shift ? "previous" : "next");
      case "PageUp": case "ArrowLeft": case "ArrowUp": case "Backspace": return turned("previous");
    }
  }
  switch (key) {
    case "Home": return "first";
    case "End": return "last";
    case "Escape": return "close";
    case "g": case "G": return "goto";
    default: return null;
  }
}

export type Zone = "previous" | "next" | "middle";
export type Zones = "edges" | "right" | "bottom";

/**
 * Which part of the screen a tap is in.  The middle shows or hides the bar.
 *   edges   the left 30% turns back, the right 30% forward.
 *   right   the whole right half turns forward, the left 20% back: for a
 *           hand that reaches in from the right.
 *   bottom  the bottom 35% turns forward, and above it the left 30% back:
 *           for a tablet low on a stand, tapped from below.
 */
export function zoneAt(x: number, y: number, width: number, height: number, zones: Zones = "edges"): Zone {
  if (width <= 0 || height <= 0) return "middle";
  const f = x / width, g = y / height;
  if (zones === "right") return f > 0.5 ? "next" : f < 0.2 ? "previous" : "middle";
  if (zones === "bottom") return g > 0.65 ? "next" : f < 0.3 ? "previous" : "middle";
  return f < 0.3 ? "previous" : f > 0.7 ? "next" : "middle";
}

/** Whether a finger dragged across has gone far enough to turn when it is
 *  let go: a quarter of the screen, or a quick flick. */
export function dragTurns(dx: number, width: number, ms: number): -1 | 0 | 1 {
  if (width <= 0) return 0;
  const far = Math.abs(dx) >= width * 0.25, flick = Math.abs(dx) >= 48 && ms < 300;
  return far || flick ? (dx < 0 ? 1 : -1) : 0;
}

/** A tap goes no further than this, in px, and is up before this, in ms. */
export const TAP_FAR = 12, TAP_MS = 600;

export type Gesture = "tap" | "next" | "previous" | null;

/** What a finger (or a pen with no tool) did between going down and coming
 *  up: a tap, a swipe to the left (next) or to the right (previous), or
 *  nothing meant. */
export function gesture(dx: number, dy: number, ms: number): Gesture {
  const far = Math.hypot(dx, dy);
  if (far < TAP_FAR && ms < TAP_MS) return "tap";
  if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy) * 1.5 && ms < 1200) return dx < 0 ? "next" : "previous";
  return null;
}

/**
 * Whether this pointer draws while a drawing tool is chosen.  A pen and a
 * mouse always do.  A finger draws only until a pen has been seen (after
 * that the hand resting on the glass must not), unless the player turned
 * finger drawing off, and never while the pen is on the glass.
 */
export function draws(pointerType: string, penSeen: boolean, penDown: boolean, fingerDraws: boolean): boolean {
  if (pointerType === "pen" || pointerType === "mouse") return true;
  return fingerDraws && !penSeen && !penDown;
}

/**
 * Whether a press in Play picks up the pen by itself: a pen (a stylus) put on
 * the page while no tool is in the hand and the page can be drawn on.  The
 * press then draws from its first point with the pen as it was last set; a
 * finger and a mouse still turn, scroll and pinch.  (The owner on beta.5:
 * "if I take out my stylus and start drawing on the page, it should
 * immediately switch to the drawing mode automatically and start drawing.")
 */
export function penPicksUp(pointerType: string, tool: string, canDraw: boolean): boolean {
  return pointerType === "pen" && tool === "none" && canDraw;
}

export type Fit = "page" | "width";
export type Paper = "white" | "warm" | "night";
/** Each paper's colour: the page behind the engraving, and a covering ink. */
export const PAPERS: Record<Paper, string> = { white: "#FFFFFF", warm: "#F4ECD8", night: "#0E0F12" };

/** What this device remembers by itself: the pen in the hand.  How the
 *  viewer behaves is in `prefs.ts`, kept on the server and shared. */
export type Settings = {
  finger: boolean;         // a finger may draw (until a pen is seen)
  full: boolean;           // a piece opens with the whole screen to itself
  colour: string; width: number; highlight: string;
  stampSize: number;
  recent: string[];        // stamps last used, newest first
  layer: string;           // the layer new markings go on
  stamp: string;           // the stamp in hand
};

export const DEFAULTS: Settings = {
  finger: true,
  // A tablet is a music stand; on a computer there is something else on the screen too.
  full: typeof navigator !== "undefined" && /Android|iPad/.test(navigator.userAgent),
  colour: "red", width: 2, highlight: "yellow", stampSize: 1, recent: [], layer: "mine", stamp: "accent",
};

const SETTINGS = "sheeets.viewer";

export function loadSettings(): Settings {
  try {
    const found = JSON.parse(localStorage.getItem(SETTINGS) ?? "null");
    if (found && typeof found === "object") {
      // only what is still a device's own: the rest moved to the server
      const out = { ...DEFAULTS } as Record<string, unknown>;
      for (const key of Object.keys(DEFAULTS)) if (typeof found[key] === typeof out[key]) out[key] = found[key];
      if (!Array.isArray(out.recent)) out.recent = [];
      return out as Settings;
    }
  } catch { /* the defaults */ }
  return { ...DEFAULTS };
}

export function saveSettings(settings: Settings): void {
  try { localStorage.setItem(SETTINGS, JSON.stringify(settings)); } catch { /* this visit only */ }
}

/** A stamp just used goes to the front of the ones one tap away. */
export function used(recent: string[], id: string, keep = 8): string[] {
  return [id, ...recent.filter((r) => r !== id)].slice(0, keep);
}

/** Where the player was in a piece, on this device. */
export type Bookmark = { surface: "score" | "scan"; page: number; bar: number | null; hidden: string[];
  /** Of a piece of several printed parts, which of them the bar is in. */
  paper?: number };

const BOOKMARK = "sheeets.view.";

export function loadBookmark(piece: string): Bookmark | null {
  try {
    const found = JSON.parse(localStorage.getItem(BOOKMARK + piece) ?? "null");
    if (found && (found.surface === "score" || found.surface === "scan") && Number.isInteger(found.page)) {
      return { surface: found.surface, page: found.page, bar: Number.isInteger(found.bar) ? found.bar : null,
               hidden: Array.isArray(found.hidden) ? found.hidden : [] };
    }
  } catch { /* nowhere yet */ }
  return null;
}

/** The same as it is written down. */
export function bookmarkText(piece: string): string | null { try { return localStorage.getItem(BOOKMARK + piece); } catch { return null; } }

export function saveBookmark(piece: string, bookmark: Bookmark): void {
  try { localStorage.setItem(BOOKMARK + piece, JSON.stringify(bookmark)); } catch { /* this visit only */ }
}

/** The size a page is shown at: as large as fits its place, or as wide as
 *  its place (and then it scrolls).  `aspect` is height over width. */
export function pageSize(aspect: number, slotWidth: number, slotHeight: number, fit: Fit, margin = 0): { width: number; height: number } {
  slotWidth -= 2 * margin;
  if (fit !== "width") slotHeight -= 2 * margin;
  if (!(aspect > 0) || slotWidth <= 0 || slotHeight <= 0) return { width: 0, height: 0 };
  const width = fit === "width" ? slotWidth : Math.min(slotWidth, slotHeight / aspect);
  const whole = Math.floor(width);
  return { width: whole, height: Math.round(whole * aspect) };
}

/** A page held closer: how many times larger, and how far it is moved. */
export type Zoom = { z: number; x: number; y: number };
export const WHOLE: Zoom = { z: 1, x: 0, y: 0 };
export const MOST_ZOOM = 6;

/** `box` is the stage's size, how tall what is on it is, and how far that is
 *  scrolled.  No edge of the page comes further in than the stage's own. */
function held(zoom: Zoom, box: { width: number; height: number; tall: number; scroll: number }): Zoom {
  const between = (v: number, low: number, high: number) => Math.min(high, Math.max(low, v));
  return { z: zoom.z, x: between(zoom.x, box.width * (1 - zoom.z), 0),
           y: between(zoom.y, Math.min(box.height + box.scroll - zoom.z * box.tall, box.scroll), box.scroll) };
}

/** Two fingers that were round `from` are round `to` and `times` as far
 *  apart: the same music is still between them. */
export function zoomed(was: Zoom, from: { x: number; y: number }, to: { x: number; y: number }, times: number,
  box: { width: number; height: number; tall: number; scroll: number }): Zoom {
  const z = Math.min(MOST_ZOOM, Math.max(1, was.z * times));
  const x = (from.x - was.x) / was.z, y = (from.y + box.scroll - was.y) / was.z;
  return held({ z, x: to.x - z * x, y: to.y + box.scroll - z * y }, box);
}

/** The pens.  A colour is named, not stored as a value, so a marking drawn
 *  in the light theme is still readable on a night page. */
export const INKS: Record<string, { label: string; day: string; night: string }> = {
  red: { label: "Red", day: "#C8102E", night: "#FF6B7F" },
  blue: { label: "Blue", day: "#1B4FBF", night: "#7FA8FF" },
  green: { label: "Green", day: "#0F7B3A", night: "#5FD08A" },
  black: { label: "Pencil", day: "#2A2A2E", night: "#E8E8EC" },
  orange: { label: "Orange", day: "#C85A00", night: "#FFA24D" },
};
export const HIGHLIGHTS: Record<string, { label: string; day: string; night: string }> = {
  yellow: { label: "Yellow", day: "#FFD400", night: "#FFE45C" },
  pink: { label: "Pink", day: "#FF5FA2", night: "#FF8FBF" },
  cyan: { label: "Blue", day: "#3CC3F0", night: "#7AD8F7" },
  lime: { label: "Green", day: "#7DDB3C", night: "#A6EA78" },
};
/** Pen widths, in hundredths of a staff height. */
export const WIDTHS = [1, 2, 4] as const;
export const WIDTH_UNIT = 0.035;
export const HIGHLIGHT_WIDTH = 0.42;

/** Inks a marking can name that are not offered as pens: white, which covers
 *  the print (another app's correction pen, brought in by an import).  It is
 *  the paper's own colour, warm or night, so it still covers. */
export const COVERS: Record<string, { label: string; day: string; night: string }> = {
  white: { label: "White", day: PAPERS.white, night: PAPERS.night },
};

/** `paper`, where known, is the page the ink lies on: a covering ink takes its colour. */
export function inkColour(name: string, night: boolean, highlighter = false, paper?: Paper): string {
  if (COVERS[name] && paper) return PAPERS[paper];
  const found = (highlighter ? HIGHLIGHTS[name] : INKS[name]) ?? INKS[name] ?? HIGHLIGHTS[name] ?? COVERS[name] ?? INKS.red;
  return night ? found.night : found.day;
}

/** The layers a marking can be on.  Fixed, so every device shows the same
 *  three; each can be hidden. */
export const LAYERS = [
  { id: "mine", label: "My markings" },
  { id: "conductor", label: "From the conductor" },
  { id: "practice", label: "Practice" },
] as const;
