// The history of a piece, as the server keeps it (`server/events.py`): one
// row for each thing done, newest first, asked for a page at a time with a
// cursor (`next`, "<at>:<id>").  Pure: the panel (`HistoryPanel.svelte`)
// asks and shows.  Words follow the two names: what was uploaded is the
// original, what Sheeets read from it is the reading.

export type EventKind = "edit" | "doubt" | "proofread" | "drawing" | "reading" | "piece";

export type PieceEvent = {
  id: string; at: number; device: string | null; kind: EventKind; line: string; version_id: string | null;
  detail: { said?: string[] } & Record<string, unknown>; backfilled: boolean;
};

/** One page of the history, and the cursor of the page after it (null at the end). */
export type EventsPage = { events: PieceEvent[]; next: string | null };

/** What the history can be narrowed to.  "Reading the original", not
 *  "Reading": the reading is the music read, and this is the reading of it. */
export const FILTERS: { id: EventKind | "all"; label: string }[] = [
  { id: "all", label: "All" },
  { id: "edit", label: "Edits" },
  { id: "doubt", label: "Doubts" },
  { id: "proofread", label: "Proofreading" },
  { id: "drawing", label: "Drawings" },
  { id: "reading", label: "Reading the original" },
];

/** The address of a page of the history: the kind is asked of the server,
 *  `before` is the cursor the last page gave. */
export function eventsPath(pieceId: string, kind: EventKind | "all", before: string | null): string {
  const asked = [kind !== "all" ? `kind=${encodeURIComponent(kind)}` : "", before ? `before=${encodeURIComponent(before)}` : ""].filter(Boolean);
  return `/api/pieces/${encodeURIComponent(pieceId)}/events${asked.length ? `?${asked.join("&")}` : ""}`;
}

/** The server's order: newest first, and in one tick of the clock the larger id first. */
const newestFirst = (a: PieceEvent, b: PieceEvent): number => b.at - a.at || (a.id < b.id ? 1 : a.id > b.id ? -1 : 0);

/** A page of older rows put under the rows held, each row once. */
export function merged(held: PieceEvent[], page: PieceEvent[]): PieceEvent[] {
  const byId = new Map<string, PieceEvent>();
  for (const e of [...held, ...page]) if (!byId.has(e.id)) byId.set(e.id, e);
  return [...byId.values()].sort(newestFirst);
}

/** The edits made here and not sent yet: a line above the history, never one
 *  of its rows (the server has not seen them). */
export function unsentLine(changes: number): string | null {
  if (changes <= 0) return null;
  return `Not sent yet: ${changes} ${changes === 1 ? "change" : "changes"}`;
}

/** What the strip over an older version says. */
export function olderLine(created: number | null | undefined): string {
  if (!created) return "A version that is not the current one";
  const when = new Date(created * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  return `A version from ${when}, not the current one`;
}

/** A row opens the version it made: only a version that is not the current one. */
export const opens = (e: PieceEvent, current: string | null): boolean => !!e.version_id && e.version_id !== current;

/** The newest row held of the current version, which says so; null where none is held. */
export function currentRow(rows: PieceEvent[], current: string | null): string | null {
  return (current && rows.find((e) => e.version_id === current)?.id) || null;
}
