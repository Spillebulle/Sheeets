// Duplicating a piece, from the library and from the piece screen's More.
//
// The server makes the copy (`POST /api/pieces/<id>/duplicate`): it gives
// every version of the reading a new id, which no device can do, so like
// reading the original again it needs the server and is not queued offline.
// Where the piece has markings, a small dialog asks whether they go too.
import { mount, unmount } from "svelte";
import type { Api } from "./api";
import { markingsKept } from "./markstore";
import type { Piece } from "./types";
import DuplicateDialog from "../components/DuplicateDialog.svelte";

export const OFFLINE = "Duplicating needs the server, and this device is offline.";
export const UNSENT = "This piece is on this device only. It can be duplicated once it has been sent.";
export const HOW = "Make another of this piece, with its original, its reading and its doubts. It is in no set list.";

/** Why the piece cannot be duplicated now, or "" where it can. */
export function whyNot(piece: Pick<Piece, "unsent">, online: boolean): string {
  if (piece.unsent) return UNSENT;
  return online ? "" : OFFLINE;
}

/** What the dialog says under its question. */
export function markingsLine(title: string, count: number): string {
  return `“${title}” has ${count === 1 ? "one marking" : `${count} markings`} drawn on it: pen, stamps or text.`;
}

/** The markings on the piece now, those drawn on this device and not sent yet included (they are sent first). */
export async function markingsOn(api: Pick<Api, "get" | "post">, piece: Piece): Promise<number> {
  await markingsKept(api, piece.id, null).catch(() => {});
  try { return (await api.get<Piece>(`/api/pieces/${piece.id}`)).markings ?? 0; }
  catch { return piece.markings ?? 0; }
}

/** Ask whether the markings go too: true, false, or null for no copy. */
export function askMarkings(title: string, count: number, target: HTMLElement = document.body): Promise<boolean | null> {
  return new Promise((resolve) => {
    const shown = mount(DuplicateDialog, {
      target,
      props: { title, count, onchoose: (markings: boolean | null) => { queueMicrotask(() => unmount(shown)); resolve(markings); } },
    });
  });
}

/** Duplicate the piece, asking first where it has markings.  The copy, or null where the person closed the question. */
export async function duplicatePiece(api: Pick<Api, "get" | "post">, piece: Piece,
  ask: (title: string, count: number) => Promise<boolean | null> = askMarkings): Promise<Piece | null> {
  const count = await markingsOn(api, piece);
  const markings = count ? await ask(piece.title, count) : false;
  if (markings === null) return null;
  return api.post<Piece>(`/api/pieces/${piece.id}/duplicate`, { markings });
}
