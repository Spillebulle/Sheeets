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

/** A set list changed here while it was shown as this device had it, and the
 *  server's: what was done here (from `was` to `mine`), done to `theirs`.
 *  Entries they put in are kept, where they stand after the same neighbour;
 *  those either took out are out; the order, the notes and the name are this
 *  device's where it changed them, else theirs. */
export function merged(was: Setlist, mine: Setlist, theirs: Setlist): Setlist {
  const ids = (l: Setlist) => new Set(l.items.map((i) => i.id));
  const [before, there, here] = [ids(was), ids(theirs), ids(mine)];
  const old = new Map(was.items.map((i) => [i.id, i])), new_ = new Map(theirs.items.map((i) => [i.id, i]));
  // this device's own entries: those put in here, and those the others still have
  const kept = (i: Entry) => !before.has(i.id) || there.has(i.id);
  const order = (l: Setlist) => l.items.filter((i) => before.has(i.id) && there.has(i.id) && here.has(i.id)).map((i) => i.id).join();
  const moved = order(mine) !== order(was);
  const said = (i: Entry): Entry => {
    const mineNow = mine.items.find((x) => x.id === i.id), from = old.get(i.id), other = new_.get(i.id);
    return mineNow && from && mineNow.note !== from.note ? { ...(other ?? i), note: mineNow.note } : other ?? i;
  };
  // the list whose order stands, and what the other has besides, each after the entry it follows there
  const [base, more] = moved ? [mine, theirs] : [theirs, mine];
  const wanted = (i: Entry) => (here.has(i.id) || !before.has(i.id)) && (there.has(i.id) || kept(i));
  const out = base.items.filter(wanted);
  more.items.forEach((item, k) => {
    if (!wanted(item) || out.some((i) => i.id === item.id)) return;
    let at = -1;
    for (let b = k - 1; b >= 0 && at < 0; b--) at = out.findIndex((i) => i.id === more.items[b].id);
    out.splice(at + 1, 0, item);
  });
  return { ...theirs, name: mine.name !== was.name ? mine.name : theirs.name, items: out.map(said) };
}
