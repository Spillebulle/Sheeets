// A piece's details: its title, the names on it, the instrument, its movements.
// The server keeps them (server/details.py) and the file carries them
// (sheeets.front_matter); this is what the library and the editor show.
import type { Op } from "./editor";
import type { Piece } from "./types";

export type Movement = { measure: number; number: string; title: string };

/** What a version's sidecar says was read off the page for one field. */
export type ReadField = {
  text: string; name?: string; page: number; confidence: number; source: string;
  written: boolean; why?: string;
};
export type FrontMatter = {
  fields: Record<string, ReadField>;
  others: { text: string; why?: string; page: number }[];
  movements: { measure: number | null; page: number; system: number; title: string; written: boolean; first: boolean }[];
  warnings: string[];
};

/** What the editor's preview says the file states, edits applied. */
export type Front = { fields: Record<string, string>; printed: Record<string, string>; movements: Movement[] };

/** The details a person can set. `api` is the name the pieces route uses,
 * `role` the name the file and an edit use.  The part's name ("Percussion 2")
 * and the player's instruments ("Tubular Bells, Tam-tam") are two details;
 * the instruments are the library's alone (`inFile: false`). */
export const FIELDS = [
  { api: "title", role: "title", label: "Title", inFile: true },
  { api: "subtitle", role: "subtitle", label: "Subtitle", inFile: true },
  { api: "composer", role: "composer", label: "Composer", inFile: true },
  { api: "arranger", role: "arranger", label: "Arranger", inFile: true },
  { api: "lyricist", role: "lyricist", label: "Words by", inFile: true },
  { api: "part", role: "part", label: "Part name", inFile: true },
  { api: "instrument", role: "instrument", label: "Instruments", inFile: false },
] as const;

/** Those the file keeps, and the two only the file keeps. */
export const FILE_FIELDS = [
  ...FIELDS.filter((f) => f.inFile).map(({ role, label }) => ({ role: role as string, label: label as string })),
  { role: "rights", label: "Copyright line" },
  { role: "dedication", label: "Dedication" },
];

export type Draft = Record<(typeof FIELDS)[number]["api"], string>;

const tidy = (text: string) => text.replace(/\s+/g, " ").trim();

export function draftOf(piece: Piece): Draft {
  return {
    title: piece.title, subtitle: piece.subtitle ?? "", composer: piece.composer ?? "",
    arranger: piece.arranger ?? "", lyricist: piece.lyricist ?? "", part: piece.part ?? "",
    instrument: piece.instrument ?? "",
  };
}

/** Who and what, under a title, wherever a piece is listed (the library, a
 * set list, the pieces to add to one): "Edvard Solheim · arr. J. P.
 * Whitcombe · Percussion 2 · Marimba, Tam-tam".  Instruments that only say
 * the part's name again ("Timpani") are said once. */
export function byline(piece: Pick<Piece, "composer" | "arranger" | "part" | "instrument">): string {
  const part = piece.part ?? "", instrument = piece.instrument ?? "";
  const same = !!part && tidy(part).toLowerCase() === tidy(instrument).toLowerCase();
  const bits = [piece.composer, piece.arranger ? `arr. ${piece.arranger}` : "", part, same ? "" : instrument];
  return bits.filter(Boolean).join(" · ");
}

/** The body of the request that makes a piece say what the draft says:
 * only what differs, and never an empty title. */
export function changes(piece: Piece, draft: Draft): Partial<Draft> {
  const now = draftOf(piece);
  const out: Partial<Draft> = {};
  for (const { api } of FIELDS) {
    const wanted = tidy(draft[api]);
    if (wanted !== now[api] && (api !== "title" || wanted)) out[api] = wanted;
  }
  return out;
}

/** What the page was read as saying where the piece says something else,
 * or nothing: each can be taken with one press. */
export function offers(piece: Piece): { api: keyof Draft; label: string; text: string }[] {
  const read = piece.read ?? {};
  const now = draftOf(piece);
  return FIELDS.filter(({ api, role }) => read[role] && tidy(read[role]) !== now[api])
    .map(({ api, role, label }) => ({ api, label, text: tidy(read[role]) }));
}

/** The title the page prints, where the piece goes by another and nobody chose that one. */
export function offeredTitle(piece: Piece): string | null {
  const read = tidy(piece.read?.title ?? "");
  if (!read || read === piece.title || (piece.edited ?? []).includes("title")) return null;
  return read;
}

/** The edit that states one detail in the file; null where it says that already. */
export function frontOp(front: Front | null | undefined, role: string, text: string): Op | null {
  const wanted = tidy(text);
  if ((front?.fields[role] ?? "") === wanted) return null;
  return { op: "front", field: role, text: wanted };
}

/** The movement that bar `measure` is in: the last that starts at or before it. */
export function movementAt(movements: Movement[], measure: number): Movement | null {
  let found: Movement | null = null;
  for (const m of movements) if (m.measure <= measure) found = m;
  return found;
}

export const startsAt = (movements: Movement[], measure: number) =>
  movements.find((m) => m.measure === measure) ?? null;

/** What to call a movement in a list. */
export function movementName(m: Movement, index: number): string {
  return m.title || (m.number ? `Movement ${m.number}` : `Movement ${index + 1}`);
}

/** How surely a field was read, in a few words. */
export function howRead(field: ReadField): string {
  if (field.source === "pdf-text") return "from the original's own text";
  return `read from the image, ${Math.round(field.confidence * 100)} % sure`;
}
