// The settings in tabs: which tab holds which settings, which tabs hold
// something set at the level shown, and the tab this device was last on.
//
// Four tabs for the viewer's eight groups, because the same settings are a
// sheet about 380 px wide over the music, and house style 7.4 has five or
// fewer short tabs as one segmented line there: never scrolled sideways,
// never a tab hidden.  The groups stay, as headings inside their tab.
import { HEAD_KINDS, headKeys, type Key, type RowAt } from "./prefs";

export type PrefTab = "layout" | "turning" | "reading" | "stand";

/** The keys of each group, in the order the group shows them. */
export const GROUP_KEYS: Record<string, Key[]> = {
  "Layout": ["surface", "two", "fit", "profile", "print", "margin"],
  "Paper and colours": ["paper", "surround", "surroundColour"],
  "Turning the page": ["turnBy", "zones", "step", "part", "snap", "animation"],
  "Pedal and keys": ["keys", "keysSwap"],
  "Headings": [...HEAD_KINDS.flatMap((kind) => Object.values(headKeys(kind)) as Key[]), "instruments"],
  "Words beside the music": ["showTempo", "showExpression", "showInstrument", "texts"],
  "Rests and movements": ["rests", "restStyle", "movements"],
  "On the stand": ["doubts", "card", "awake"],
};

/** The tabs, most used first, and the groups each holds. */
export const PREF_TABS: { id: PrefTab; name: string; groups: string[] }[] = [
  { id: "layout", name: "Layout", groups: ["Layout", "Paper and colours"] },
  { id: "turning", name: "Turning", groups: ["Turning the page", "Pedal and keys"] },
  { id: "reading", name: "The reading", groups: ["Headings", "Words beside the music", "Rests and movements"] },
  { id: "stand", name: "On the stand", groups: ["On the stand"] },
];
export const PREF_TAB_IDS = PREF_TABS.map((t) => t.id);

export const TAB_KEYS = Object.fromEntries(PREF_TABS.map((t) => [t.id, t.groups.flatMap((g) => GROUP_KEYS[g])])) as Record<PrefTab, Key[]>;

/** The tab a setting is in. */
export const tabOf = (key: Key): PrefTab => PREF_TABS.find((t) => TAB_KEYS[t.id].includes(key))!.id;

/** The tabs that hold something set at the level the rows are for (at common:
 *  chosen there), in the tabs' order.  Each is marked, as a row set here is. */
export function tabsSetHere(rows: Record<Key, RowAt>): PrefTab[] {
  return PREF_TAB_IDS.filter((id) => TAB_KEYS[id].some((key) => rows[key]?.here));
}

/** The Settings page's own tabs. */
export type PageTab = "viewer" | "device" | "signed" | "about";
export const PAGE_TABS: { id: PageTab; name: string }[] = [
  { id: "viewer", name: "Viewer" }, { id: "device", name: "This device" }, { id: "signed", name: "Signed in" }, { id: "about", name: "About" },
];
export const PAGE_TAB_IDS = PAGE_TABS.map((t) => t.id);

/** The tab saved, where it is still one of `ids`; otherwise `fallback`.  Pure. */
export function pickTab<T extends string>(ids: readonly T[], saved: unknown, fallback: T): T {
  return typeof saved === "string" && (ids as readonly string[]).includes(saved) ? (saved as T) : fallback;
}

/** The tab this device was last on.  Storage that cannot be read (a private
 *  window, blocked site data) gives the first tab. */
export function loadTab<T extends string>(key: string, ids: readonly T[], fallback: T): T {
  let saved: string | null = null;
  try { saved = localStorage.getItem(key); } catch { /* the first tab */ }
  return pickTab(ids, saved, fallback);
}

export function saveTab(key: string, id: string): void {
  try { localStorage.setItem(key, id); } catch { /* this visit only */ }
}

/** Where the tabs are remembered: the viewer's for every place its settings
 *  are shown (Settings, a set list's or a piece's page, the sheet in Play). */
export const PREF_TAB_KEY = "sheeets.prefs.tab";
export const PAGE_TAB_KEY = "sheeets.settings.tab";
