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
 *  skipped. */
export function leaves(pageCounts: number[]): Leaf[] {
  const out: Leaf[] = [];
  pageCounts.forEach((count, entry) => {
    if (entry > 0 || count === 0) out.push({ kind: "card", entry });
    for (let page = 1; page <= count; page++) out.push({ kind: "page", entry, page });
  });
  return out;
}

/** The leaves as screenfuls.  One to a screen; or, side by side, the pages
 *  of a piece in pairs (1 and 2, 3 and 4, an odd last page alone) with every
 *  card on a screen of its own. */
export function screens(all: Leaf[], two: boolean): number[][] {
  const out: number[][] = [];
  for (let i = 0; i < all.length; i++) {
    const a = all[i], b = all[i + 1];
    if (two && a.kind === "page" && b?.kind === "page" && b.entry === a.entry && a.page % 2 === 1) {
      out.push([i, i + 1]);
      i++;
    } else out.push([i]);
  }
  return out;
}

export function screenOf(list: number[][], leaf: number): number {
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

/**
 * What a key does.  A foot pedal is a Bluetooth keyboard: depending on its
 * mode it sends PageDown / PageUp, the arrows (either pair), Space or Enter.
 * All of them turn.
 */
export function keyAction(key: string, shift = false): Action {
  switch (key) {
    case "PageDown": case "ArrowRight": case "ArrowDown": case "Enter": return "next";
    case " ": case "Spacebar": return shift ? "previous" : "next";
    case "PageUp": case "ArrowLeft": case "ArrowUp": case "Backspace": return "previous";
    case "Home": return "first";
    case "End": return "last";
    case "Escape": return "close";
    case "g": case "G": return "goto";
    default: return null;
  }
}

export type Zone = "previous" | "next" | "middle";

/** Which part of the screen a tap is in: the left third turns back, the
 *  right third forward, the middle shows or hides the bar. */
export function zoneAt(x: number, width: number): Zone {
  if (width <= 0) return "middle";
  const f = x / width;
  return f < 0.3 ? "previous" : f > 0.7 ? "next" : "middle";
}

export type Gesture = "tap" | "next" | "previous" | null;

/** What a finger (or a pen with no tool) did between going down and coming
 *  up: a tap, a swipe to the left (next) or to the right (previous), or
 *  nothing meant. */
export function gesture(dx: number, dy: number, ms: number): Gesture {
  const far = Math.hypot(dx, dy);
  if (far < 12 && ms < 600) return "tap";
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

export type Fit = "page" | "width";
export type Paper = "white" | "warm" | "night";
export type Profile = "page" | "large" | "wide";

export type Settings = {
  two: boolean;            // two pages side by side when the screen lies down
  fit: Fit;
  halves: boolean;         // half-page turns
  paper: Paper;
  profile: Profile;
  doubts: boolean;         // mark the bars with open doubts
  finger: boolean;         // a finger may draw (until a pen is seen)
  colour: string; width: number; highlight: string;
  stampSize: number;
  recent: string[];        // stamps last used, newest first
  layer: string;           // the layer new markings go on
  stamp: string;           // the stamp in hand
};

export const DEFAULTS: Settings = {
  two: true, fit: "page", halves: false, paper: "white", profile: "page", doubts: true, finger: true,
  colour: "red", width: 2, highlight: "yellow", stampSize: 1, recent: [], layer: "mine", stamp: "accent",
};

const SETTINGS = "sheeets.viewer";

export function loadSettings(): Settings {
  try {
    const found = JSON.parse(localStorage.getItem(SETTINGS) ?? "null");
    if (found && typeof found === "object") {
      const out = { ...DEFAULTS, ...found };
      if (!Array.isArray(out.recent)) out.recent = [];
      return out;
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
export type Bookmark = { surface: "score" | "scan"; page: number; bar: number | null; hidden: string[] };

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

export function saveBookmark(piece: string, bookmark: Bookmark): void {
  try { localStorage.setItem(BOOKMARK + piece, JSON.stringify(bookmark)); } catch { /* this visit only */ }
}

/** The size a page is shown at: as large as fits its place, or as wide as
 *  its place (and then it scrolls).  `aspect` is height over width. */
export function pageSize(aspect: number, slotWidth: number, slotHeight: number, fit: Fit): { width: number; height: number } {
  if (!(aspect > 0) || slotWidth <= 0 || slotHeight <= 0) return { width: 0, height: 0 };
  const width = fit === "width" ? slotWidth : Math.min(slotWidth, slotHeight / aspect);
  const whole = Math.floor(width);
  return { width: whole, height: Math.round(whole * aspect) };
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

export function inkColour(name: string, night: boolean, highlighter = false): string {
  const found = (highlighter ? HIGHLIGHTS[name] : INKS[name]) ?? INKS[name] ?? HIGHLIGHTS[name] ?? INKS.red;
  return night ? found.night : found.day;
}

/** The layers a marking can be on.  Fixed, so every device shows the same
 *  three; each can be hidden. */
export const LAYERS = [
  { id: "mine", label: "My markings" },
  { id: "conductor", label: "From the conductor" },
  { id: "practice", label: "Practice" },
] as const;
