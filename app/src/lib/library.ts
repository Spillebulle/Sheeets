// The library: finding a piece, and what to call the things it holds.
import type { Piece } from "./types";

export type VersionRow = {
  id: string; created: number; parent_id: string | null;
  kind: "reading" | "edit" | "choice" | "import"; what: string;
  doubts: number; doubts_open: number; current: boolean;
};

export type Format = {
  name: string; label: string; lossy: boolean; note: string; available: boolean;
  extension?: string; extensions?: string[];
};
export type Formats = { import: Format[]; export: Format[] };

const fold = (text: string) => text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

/** The pieces a person has: not those the measuring run made for itself. */
export const listed = (pieces: Piece[]) => pieces.filter((p) => !p.measuring);

/** Every word typed is somewhere in the title, a name on the piece, its part
 * or instruments, a movement's heading or the title the page prints, accents
 * and case aside.  Not the original's file name, which is not shown. */
export function matches(piece: Piece, query: string): boolean {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = fold([
    piece.title, piece.subtitle, piece.composer, piece.arranger, piece.lyricist, piece.part, piece.instrument,
    piece.read?.title, ...(piece.movements ?? []).map((m) => m.title),
  ].filter(Boolean).join(" "));
  return words.every((word) => hay.includes(word));
}

export type Order = "recent" | "title" | "composer" | "instrument";
export const ORDERS: Order[] = ["title", "recent", "composer", "instrument"];

/** The order this device chose last, or by title where none was chosen. */
export function pickOrder(saved: unknown): Order {
  return ORDERS.includes(saved as Order) ? (saved as Order) : "title";
}
const ORDER_KEY = "sheeets.library.order";
export function loadOrder(): Order {
  try { return pickOrder(localStorage.getItem(ORDER_KEY)); } catch { return "title"; }
}
export function saveOrder(order: Order): void {
  try { localStorage.setItem(ORDER_KEY, order); } catch { /* this visit only */ }
}

// One collator, not one a comparison: `localeCompare` with options makes its
// own each call, 121 ms of sorting the library's 171 pieces at 6x slowdown
// (2026-12-11).  The same order (`library.test.ts`).
const COLLATOR = new Intl.Collator("en-GB", { sensitivity: "base", numeric: true });
export const alphabetical = (a: string, b: string) => COLLATOR.compare(a, b);

/** By a detail, pieces without it last; within the same, by title.  A piece
 * whose heading names its part and no instruments ("Percussion 3") goes by
 * its part's name among the instruments. */
function by(key: "composer" | "instrument") {
  const of = (p: Piece) => (key === "instrument" ? p.instrument || p.part : p[key]) ?? "";
  return (a: Piece, b: Piece) => {
    const x = of(a), y = of(b);
    if (!x !== !y) return x ? -1 : 1;
    return alphabetical(x, y) || alphabetical(a.title, b.title);
  };
}

export function arrange(pieces: Piece[], query: string, order: Order): Piece[] {
  const found = pieces.filter((p) => matches(p, query));
  if (order === "title") return found.sort((a, b) => alphabetical(a.title, b.title));
  if (order === "composer" || order === "instrument") return found.sort(by(order));
  return found.sort((a, b) => b.created - a.created);
}

const ORIGINS = { written: "Written here", part: "Part of a score", import: "Imported file" };
/** Where a piece with no scan is from. */
export const origin = (piece: Piece) => ORIGINS[piece.origin ?? "import"];
/** What a piece is made of, in a few words.  The original's file name is not
 * said: the worker reads a title and a part's name from it, and that is all
 * it is for. */
export function source(piece: Piece): string {
  const n = piece.versions.length;
  const versions = `${n} version${n === 1 ? "" : "s"}`;
  if (!piece.uploads.length) return `${origin(piece)} · ${versions}`;
  const scan = piece.uploads.length === 1 ? "" : `${piece.uploads.length} images`;
  return [scan, n ? versions : ""].filter(Boolean).join(" · ");
}

/** A file name a download can carry on any system. */
export function fileName(title: string, extension: string): string {
  const safe = title.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 80);
  return `${safe || "score"}${extension}`;
}

/** Where the library was left: its search, how far it was scrolled and which
 *  row was unfolded.  Kept for this tab (`sessionStorage`), so a piece opened
 *  from a search and left again, or a reload, comes back to the same list. */
export type Place = { query: string; scroll: number; open: string | null };
const PLACE_KEY = "sheeets.library.place";
const NOWHERE: Place = { query: "", scroll: 0, open: null };

export function pickPlace(saved: unknown): Place {
  if (!saved || typeof saved !== "object") return NOWHERE;
  const s = saved as Partial<Place>;
  return {
    query: typeof s.query === "string" ? s.query : "",
    scroll: typeof s.scroll === "number" && Number.isFinite(s.scroll) && s.scroll > 0 ? s.scroll : 0,
    open: typeof s.open === "string" ? s.open : null,
  };
}
export function loadPlace(): Place {
  try { return pickPlace(JSON.parse(sessionStorage.getItem(PLACE_KEY) ?? "null")); } catch { return NOWHERE; }
}
export function savePlace(place: Place): void {
  try { sessionStorage.setItem(PLACE_KEY, JSON.stringify(place)); } catch { /* not kept */ }
}
/** How many rows to draw at once to show a list scrolled `scroll` px down in
 *  a window `height` tall: rows are at least 64 px, so this many reach it. */
export const rowsFor = (scroll: number, height: number) => Math.ceil((scroll + height) / 64) + 1;

/** What an unfolded row of the library asks: the current version alone, not
 *  every version with its doubts (4.3 s and 42 kB for a piece of 238
 *  versions, 2026-12-20).  Older versions are in the piece's History. */
export const latestPath = (pieceId: string) => `/api/pieces/${pieceId}/versions?limit=0`;

/** A page of versions (`?limit=`), as a server since 2026-12-20 answers. */
export type VersionPage = { versions: VersionRow[]; next: string | null; total: number; current: VersionRow | null };

/** The current version and how many there are, from a page or from the whole
 *  list a server before 2026-12-20 sends whatever is asked. */
export function latestOf(answer: VersionPage | VersionRow[]): { current: VersionRow | null; total: number } {
  if (Array.isArray(answer)) return { current: answer.find((v) => v.current) ?? null, total: answer.length };
  return { current: answer.current, total: answer.total };
}

export function doubtsLine(row: VersionRow): string {
  if (!row.doubts) return "No doubts listed";
  if (!row.doubts_open) return `${row.doubts} doubt${row.doubts === 1 ? "" : "s"}, all answered`;
  return `${row.doubts_open} of ${row.doubts} doubt${row.doubts === 1 ? "" : "s"} open`;
}

/** The file types the import control offers, from what the server can read. */
export function accepts(formats: Formats | null): string {
  return (formats?.import ?? []).filter((f) => f.available).flatMap((f) => f.extensions ?? []).join(",");
}
