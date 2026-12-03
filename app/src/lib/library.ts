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

/** Every word typed is somewhere in the title, a name on the piece, its
 * instrument, a movement's heading, the title the page prints or a file's
 * name, accents and case aside. */
export function matches(piece: Piece, query: string): boolean {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = fold([
    piece.title, piece.subtitle, piece.composer, piece.arranger, piece.lyricist, piece.instrument,
    piece.read?.title, ...(piece.movements ?? []).map((m) => m.title),
    ...piece.uploads.map((u) => u.filename),
  ].filter(Boolean).join(" "));
  return words.every((word) => hay.includes(word));
}

export type Order = "recent" | "title" | "composer" | "instrument";

const alphabetical = (a: string, b: string) => a.localeCompare(b, "en-GB", { sensitivity: "base", numeric: true });

/** By a detail, pieces without it last; within the same, by title. */
function by(key: "composer" | "instrument") {
  return (a: Piece, b: Piece) => {
    const x = a[key] ?? "", y = b[key] ?? "";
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
/** What a piece is made of, in a few words. */
export function source(piece: Piece): string {
  const n = piece.versions.length;
  const versions = `${n} version${n === 1 ? "" : "s"}`;
  if (!piece.uploads.length) return `${origin(piece)} · ${versions}`;
  const scan = piece.uploads.length === 1 ? piece.uploads[0].filename : `${piece.uploads.length} images`;
  return n ? `${scan} · ${versions}` : scan;
}

/** A file name a download can carry on any system. */
export function fileName(title: string, extension: string): string {
  const safe = title.replace(/[\\/:*?"<>|\u0000-\u001f]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 80);
  return `${safe || "score"}${extension}`;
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
