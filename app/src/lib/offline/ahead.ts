// The library's pages kept on this device before anybody has opened them, so
// that a piece opened for the first time, and its pages turned, wait for
// nobody.  After the whole look (`keep.ts`), which has each piece's row and
// where the pages of its print begin; this has the pages themselves.
//
// A page is what the server answers the editor with for a saved version with
// no edits (`edit/preview`): its picture is the very one the viewer keeps
// (`desk.Desk.drawn`: 32 pages of 20 parts, all the same, 2026-12-21), and
// with it the bars as Edit needs them, which the picture alone does not have.
// It is put away packed and unread (`kept.ts`, `putText`), about 42 KB.
//
// Only the print of the screen the viewer was last on: another way up is
// another drawing, and would double it.  The first two pages of every piece
// first, those in set lists before the rest.  One request at a time, each
// waiting its turn (`polite.ts`), and only while there is room without
// letting go of a page somebody has read.
import { printAddress, type Desk } from "../desk";
import { indexPath } from "../pages";
import { standSize, viewOf, type AllPrefs, type Prefs } from "../prefs";
import { pageKey, type KeptStore } from "../piece/kept";
import type { Setlist } from "../setlists";
import type { Piece } from "../types";
import { drawnAs, type Shape } from "./keep";
import type { Local } from "./local";

/** What the pages of a version in a print were drawn as (the index's
 *  `drawn`), by `version|print`: another now, and they are let go. */
type Drawn = Record<string, string>;
const DRAWN = "ahead";
/** Pages of each piece kept before any piece's others. */
const OPENING = 2;

type Part = { version: string; view: Record<string, string>; name: string; pages: number; by?: string; width: (aspect: number) => number };
/** How wide its pages are shown, on a screen of this shape. */
const widthOn = (prefs: Prefs, shape: Shape) => (aspect: number) => standSize(prefs, aspect, shape, prefs.two && shape.width > shape.height && prefs.fit === "page").width;
export type Filled = { pages: number; asked: number; full: boolean };

/** How a page's finished picture is made and kept at the size it is shown
 *  (`flatpic.ts`), so that a piece opened and turned through at once has its
 *  pages.  `by`: the code that draws them, and the screen's density. */
export type Glancing = { by: string; made(key: string, id: string, width: (aspect: number) => number): Promise<unknown>; tidy(ids: string[]): Promise<void> };

/** The pictures of pages kept that have none, `of` them in order. */
async function glances(kept: KeptStore, of: Iterable<[string, Part]>, glancing: Glancing, stop: () => boolean, turn: () => Promise<void>): Promise<boolean> {
  for (const [key, { width }] of of) {
    const by = `${glancing.by}|${Math.round(width(1.414))}`;
    if (!kept.has(key) || kept.glanced(key, by)) continue;
    await turn();
    if (stop()) return false;
    const id = kept.idOf(key);
    // (one the worker cannot draw is not asked for again either: the page itself says why)
    if (id) { await glancing.made(key, id, width); kept.glancedNow(key, by); }
  }
  return true;
}
const pagesOf = (parts: Part[], from = 1, to = Infinity) => parts.flatMap((p) => Array.from({ length: Math.max(0, Math.min(to, p.pages) - from + 1) }, (_, k): [string, Part] => [`${p.name}|${from + k}`, p]));

/** The pages of a few pieces got ready to be played: a set list on the
 *  screen.  What the device lacks of them fetched, and their pictures
 *  made: every piece's first page, then the rest. */
export async function readyPieces(desk: Pick<Desk, "ahead">, local: Pick<Local, "atHand">, kept: KeptStore, prefs: AllPrefs, shape: Shape,
  ids: string[], stop: () => boolean, turn: () => Promise<void>, glancing: Glancing | null): Promise<number> {
  const read = async <T>(path: string): Promise<T | null> => { const r = await local.atHand(path); return r ? await r.json() as T : null; };
  const lists = await read<Setlist[]>("/api/setlists") ?? [], parts: Part[] = [];
  let asked = 0;
  for (const id of new Set(ids)) {
    if (stop()) return asked;
    const version = (await read<Piece>(`/api/pieces/${id}`))?.current_version_id;
    for (const [print, values] of version ? drawnAs(id, prefs, lists, [shape]) : []) {
      const view = viewOf(print), index = await read<{ pages: number; by?: string }>(indexPath(version!, print));
      if (index?.pages) parts.push({ version: version!, view, name: pageKey(version!, printAddress(view), 0).slice(0, -2), pages: index.pages, by: index.by, width: widthOn(values, shape) });
    }
  }
  for (const [from, to] of [[1, 1], [2, Infinity]]) for (const p of parts) {
    for (let page = from; page <= Math.min(to, p.pages); page++) {
      const key = `${p.name}|${page}`;
      if (!kept.has(key)) {
        await turn();
        if (stop()) return asked;
        try { await kept.putText(key, await desk.ahead(p.version, p.view, page), { spare: true, by: p.by }); asked++; }
        catch (error) { if ((error as { status?: number }).status) break; throw error; }
      }
      if (glancing && !(await glances(kept, [[key, p]], glancing, stop, turn))) return asked;
    }
  }
  return asked;
}

export async function keepPages(desk: Pick<Desk, "ahead">, local: Pick<Local, "atHand" | "fact" | "setFact">, kept: KeptStore,
  prefs: AllPrefs, shape: Shape, stop: () => boolean, turn: () => Promise<void> = async () => {}, glancing: Glancing | null = null): Promise<Filled> {
  const read = async <T>(path: string): Promise<T | null> => { const r = await local.atHand(path); return r ? await r.json() as T : null; };
  const pieces = await read<Piece[]>("/api/pieces"), lists = await read<Setlist[]>("/api/setlists") ?? [];
  const out: Filled = { pages: 0, asked: 0, full: false };
  // (the list doubtful: something was said since the look, and there is another look coming)
  if (!pieces) return out;

  const played = new Set(lists.flatMap((l) => l.items.map((i) => i.piece_id)));
  const parts: Part[] = [], wanted = new Set<string>(), current = new Set(pieces.map((p) => p.current_version_id));
  // (what is known of the other way up, and of a piece whose index is doubtful now, is known still)
  const was = await local.fact<Drawn>(DRAWN).catch(() => undefined) ?? {};
  const now: Drawn = Object.fromEntries(Object.entries(was).filter(([name]) => current.has(name.slice(0, name.indexOf("|")))));
  for (const piece of [...pieces].sort((a, b) => Number(played.has(b.id)) - Number(played.has(a.id)))) {
    if (stop()) return out;
    const version = piece.current_version_id;
    if (!version) continue;
    for (const [print, values] of drawnAs(piece.id, prefs, lists, [shape])) {
      const view = viewOf(print), name = pageKey(version, printAddress(view), 0).slice(0, -2);      // as `Drawing` names it
      wanted.add(name);
      const index = await read<{ pages: number; drawn?: string; by?: string }>(indexPath(version, print));
      if (!index?.pages) continue;
      // Drawn another way since: a release, or the piece's name on its first page.
      if (index.drawn && was[name] && was[name] !== index.drawn) await kept.forget(`${name}|`);
      if (index.drawn) now[name] = index.drawn;
      parts.push({ version, view, name, pages: index.pages, by: index.by, width: widthOn(values, shape) });
      out.pages += index.pages;
    }
  }
  await local.setFact(DRAWN, now).catch(() => {});
  await kept.tidy((key) => wanted.has(key.slice(0, key.lastIndexOf("|"))));

  if (glancing) await glancing.tidy(kept.allIds()).catch(() => {});
  // Pictures of what is here already, then what is not, then theirs.
  const inOrder = [...pagesOf(parts, 1, OPENING), ...pagesOf(parts, OPENING + 1)];
  if (glancing && !(await glances(kept, inOrder, glancing, stop, turn))) return out;
  for (const [from, to] of [[1, OPENING], [OPENING + 1, Infinity]]) for (const p of parts) {
    for (let page = from; page <= Math.min(to, p.pages); page++) {
      const key = `${p.name}|${page}`;
      if (kept.has(key)) continue;
      await turn();
      if (stop()) return out;
      let text: string;
      try { text = await desk.ahead(p.version, p.view, page); out.asked++; }
      catch (error) { if ((error as { status?: number }).status) break; throw error; }     // this piece not, the next may be
      if (!(await kept.putText(key, text, { spare: true, by: p.by }))) { out.full = true; return out; }
    }
  }
  if (glancing) await glances(kept, inOrder, glancing, stop, turn);
  return out;
}
