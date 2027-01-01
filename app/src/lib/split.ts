// A piece of several printed parts split into pieces of their own, from the
// piece screen's More and from Edit's list of instruments.
//
// The server makes them (`server/split.py`), one part a call: a book of
// fifty-five takes a while, so it is said how far it is, it can be stopped
// between two, and what was made stays made.  Like duplicating it needs the
// server and is not queued offline.
import { mount, unmount } from "svelte";
import type { Api } from "./api";
import { newId } from "./marks";
import { markingsKept } from "./markstore";
import { whyNot as notNow } from "./duplicate";
import type { Piece } from "./types";
import SplitDialog from "../components/SplitDialog.svelte";

export const OFFLINE = "Splitting needs the server, and this device is offline.";
export const SAVING = "The last changes are still being saved. The new pieces are made of what is saved.";
export const HOW = "Make each part a piece of its own, with its pages of the original, its doubts and its markings. This piece stays as it is.";

/** A printed part, and the piece that was made of it before (`GET /api/pieces/<id>/split`). */
export type Part = { part: string; name: string; title: string; bars: number; pages: number[]; markings: number; piece: string | null;
  /** More than one instrument may stand on its staff (absent from a server from before that could be chosen). */
  choose?: boolean };
export type Parts = { parts: Part[]; unplaced: number };

/** Why the piece cannot be split now, or "" where it can. */
export function whyNot(piece: Pick<Piece, "unsent">, online: boolean, unsaved: boolean): string {
  if (!online) return OFFLINE;
  return notNow(piece, online) || (unsaved ? SAVING : "");
}

/** "pages 3 to 5 of the original", "page 4 of the original"; "" where nothing says which are its. */
export function pagesSaid(pages: number[]): string {
  if (!pages.length) return "";
  const runs: string[] = [];
  for (let k = 0; k < pages.length; k++) {
    const from = pages[k];
    while (pages[k + 1] === pages[k] + 1) k++;
    runs.push(pages[k] === from ? `${from}` : pages[k] === from + 1 ? `${from} and ${pages[k]}` : `${from} to ${pages[k]}`);
  }
  return `${pages.length === 1 ? "page" : "pages"} ${runs.join(", ")} of the original`;
}

/** What a part is called in the list: its name, or the whole title of its piece where that is not the split piece's own
 *  (two cards, each of another tune and both "Drums", could not be told apart). */
export function partName(p: Pick<Part, "name" | "title">, piece: string): string {
  return p.name && p.title.startsWith(piece) ? p.name : p.title || p.name;
}

/** What is said of a part under its name. */
export function partLine(p: Part): string {
  return [`${p.bars} bar${p.bars === 1 ? "" : "s"}`, pagesSaid(p.pages), p.markings ? `${p.markings} marking${p.markings === 1 ? "" : "s"}` : ""].filter(Boolean).join(" · ");
}

/** What is ticked at first: the one asked for, or all that no piece was made of yet. */
export function tickedAtFirst(parts: Part[], only: string | null): Set<string> {
  return new Set(parts.filter((p) => (only ? p.part === only : !p.piece)).map((p) => p.part));
}

/** The printed parts of a piece; the markings of this device are sent first. */
export async function partsOf(api: Pick<Api, "get" | "post">, pieceId: string): Promise<Parts> {
  await markingsKept(api as Api, pieceId, null).catch(() => {});
  return api.get<Parts>(`/api/pieces/${pieceId}/split`);
}

/** Make them one after another; each is told as it is made, and `stop` is asked before the next. */
export async function splitOff(api: Pick<Api, "post">, pieceId: string, parts: string[], made: (part: string, piece: string) => void,
  stop: () => boolean = () => false): Promise<void> {
  for (const part of parts) {
    if (stop()) return;
    const got = await api.post<{ piece: string }>(`/api/pieces/${pieceId}/split`, { part, id: newId() });
    made(part, got.piece);
  }
}

/** The question, with what it would make.  Settles when it is closed: the piece to open, or null.
 *  `some`: of a piece that is one part, only some of its instruments. */
export function askSplit(api: Pick<Api, "get" | "post">, piece: Pick<Piece, "id" | "title">, only: string | null = null, some = false,
  target: HTMLElement = document.body): Promise<string | null> {
  return new Promise((resolve) => {
    const shown = mount(SplitDialog, {
      target,
      props: { api, piece, only, some, onclose: (open: string | null) => { queueMicrotask(() => unmount(shown)); resolve(open); } },
    });
  });
}
