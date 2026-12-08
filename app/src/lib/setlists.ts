// Set lists: an ordered list of pieces with a note on each.
import { alphabetical } from "./library";
import type { Piece } from "./types";

export type Entry = {
  id: string; piece_id: string; note: string;
  title?: string | null; current_version_id?: string | null; missing?: boolean;
};
export type Setlist = { id: string; name: string; created: number; updated: number; revision: number; items: Entry[] };

/** The entry at `from` moved to stand at `to`. */
export function moved<T>(items: T[], from: number, to: number): T[] {
  if (from < 0 || from >= items.length) return items.slice();
  const out = items.slice();
  const [item] = out.splice(from, 1);
  out.splice(Math.max(0, Math.min(to, out.length)), 0, item);
  return out;
}

/** What the server keeps of an entry: its id, its piece, its note. */
export function bare(items: Entry[]): { id: string; piece_id: string; note: string }[] {
  return items.map(({ id, piece_id, note }) => ({ id, piece_id, note }));
}

let made = 0;
/** An entry for a piece just added; the server keeps this id. */
export function entryFor(piece: Pick<Piece, "id" | "title" | "current_version_id">): Entry {
  const id = `e${Date.now().toString(36)}${(made++).toString(36)}${Math.floor(Math.random() * 1e6).toString(36)}`.padEnd(8, "0");
  return { id, piece_id: piece.id, note: "", title: piece.title, current_version_id: piece.current_version_id, missing: false };
}

/** Every set list by its name, numbers in counting order; not in place. */
export function byName(lists: Setlist[]): Setlist[] {
  return [...lists].sort((a, b) => alphabetical(a.name, b.name) || b.updated - a.updated);
}

export function summary(list: Setlist): string {
  const n = list.items.length;
  if (!n) return "Empty";
  const gone = list.items.filter((i) => i.missing).length;
  return `${n} piece${n === 1 ? "" : "s"}${gone ? `, ${gone} no longer in the library` : ""}`;
}

/** Where in a list a row dragged to height `y` goes, from the rows' tops and
 *  heights: before the first row whose middle is below the pointer. */
export function dropIndex(rows: { top: number; height: number }[], y: number): number {
  for (let i = 0; i < rows.length; i++) if (y < rows[i].top + rows[i].height / 2) return i;
  return rows.length;
}
