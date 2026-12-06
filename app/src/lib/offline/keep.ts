// Fetching the whole library to this device, so that a piece never opened on
// it opens with no network.
//
// Everything goes through the same `Api` a screen uses, and what the server
// answers is kept on the way (`local.ts`).  So this only has to ask for what a
// screen would: the pieces, each one's version, its original and markings,
// and what this device's own editor needs to draw the reading: the editor
// itself (once), what a version's editor is given to start (`edit/desk`),
// and the index of each print this device lays a piece out in, upright and
// lying, as the viewer's settings would have it for the piece alone and in
// each set list it is in.  The reading is drawn here (the piece screen's
// live drawing), not fetched as pictures.  For a piece with an original, its
// doubts and what was said about its bars too: Check loads them in idle time
// and must find them with no network.
import type { Api } from "../api";
import { markingsKept } from "../markstore";
import { indexPath, SCAN_WIDTH, scanPath } from "../pages";
import { inForce, placeOf, printOf, type AllPrefs } from "../prefs";
import { loadPrefs } from "../prefstore";
import type { Setlist } from "../setlists";
import type { Piece, Version } from "../types";
import type { Local } from "./local";

export type Shape = { width: number; height: number };
export type Progress = { done: number; total: number; pieces: number };

/** A piece as the list had it when all of it was last looked at.  Looking
 *  again for nothing is a hundred questions for a hundred pieces. */
const looked = new Map<string, { row: string; at: number }>();
const LOOK_AGAIN = 30 * 60 * 1000;

const gone = (error: unknown) => (error as { status?: number }).status === 0;

export function printsOf(piece: string, prefs: AllPrefs, lists: Setlist[], shapes: Shape[]): string[] {
  const within = [null, ...lists.filter((l) => l.items.some((i) => i.piece_id === piece)).map((l) => l.id)];
  return [...new Set(within.flatMap((list) => {
    const values = inForce(prefs, list, piece).values;
    return shapes.map((s) => printOf(values, placeOf(values, s.width, s.height)));
  }))];
}

/**
 * One whole look at the library.  Answers whether everything there is here
 * now.  Throws where the server is not there; a piece that could not be had
 * for another reason is left for the next time.
 */
export async function keepAll(api: Api, local: Local, shapes: Shape[], say: (p: Progress) => void, stop: () => boolean): Promise<boolean> {
  const started = Date.now(), wanted = new Set<string>();
  let whole = true;

  const ask = async <T>(path: string): Promise<T> => { wanted.add(path); return api.get<T>(path); };
  /** Fetched only where it is not here. */
  const once = async (path: string) => {
    wanted.add(path);
    if (!local.has(path)) await (await api.request("GET", path)).arrayBuffer();
  };
  const each = async <T>(list: T[], work: (item: T) => Promise<unknown>, lanes = 3) => {
    const left = list.slice();
    await Promise.all(Array.from({ length: lanes }, async () => {
      for (let item = left.shift(); item !== undefined && !stop(); item = left.shift()) {
        try { await work(item); } catch (error) { if (gone(error)) throw error; whole = false; }
      }
    }));
  };

  await ask("/api/setup");
  const pieces = await ask<Piece[]>("/api/pieces");
  const lists = await ask<Setlist[]>("/api/setlists");
  await ask("/api/formats");
  // the editor this device runs: asked every time, kept as it passes
  wanted.add("/desk/sheeets.zip");
  // (a server with no editor to run here, or one that fails, stops nothing else)
  await api.request("GET", "/desk/sheeets.zip", undefined, true).then((r) => r.arrayBuffer()).catch(() => {});
  const prefs = await loadPrefs(api);
  await each(lists, (l) => ask(`/api/setlists/${l.id}`));

  let done = 0;
  const tell = () => say({ done, total: pieces.length, pieces: pieces.length });
  tell();

  await each(pieces, async (row) => {
    const prints = printsOf(row.id, prefs, lists, shapes);
    const mark = JSON.stringify([row, prints]), last = looked.get(row.id);
    const all: string[] = [];
    if (last?.row === mark && Date.now() - last.at < LOOK_AGAIN) {
      const mine = [`/api/pieces/${row.id}`, `/api/versions/${row.current_version_id}`];
      for (const path of local.paths()) if (mine.some((m) => path.startsWith(m))) wanted.add(path);
    } else {
      const piece = await ask<Piece>(`/api/pieces/${row.id}`);
      await ask(`/api/pieces/${row.id}/versions`);
      const current = piece.current_version_id;
      for (let p = 1; p <= (piece.scan_pages ?? 0); p++) all.push(scanPath(row.id, p, SCAN_WIDTH));
      if (current) {
        await ask<Version>(`/api/versions/${current}`);
        if ((piece.scan_pages ?? 0) > 0) {
          await ask(`/api/pieces/${row.id}/feedback`);
          await ask(`/api/versions/${current}/feedback`);
        }
        await ask(`/api/versions/${current}/edit/desk`);
        for (const print of prints) await ask(indexPath(current, print));
        await ask(`/api/versions/${current}/bars`).catch((e) => { if (gone(e)) throw e; });     // a server from before 0.3 has none
        await ask(`/api/versions/${current}/sound`).catch((e) => { if (gone(e)) throw e; });    // nor one from before 0.4
      }
      for (const path of all) { if (stop()) return; await once(path); }
      await markingsKept(api, row.id, current);
      looked.set(row.id, { row: mark, at: Date.now() });
    }
    done++;
    tell();
  }, 2);

  if (stop()) return false;
  // What nothing asked for and nobody has opened since yesterday.
  if (whole) await local.prune(wanted, started - 24 * 3600 * 1000);
  return whole;
}

export function lookAgain(): void { looked.clear(); }
