// The pictures of the library's rows (`rowpics.ts`) kept on the device for the next start.  Drawn anew they took 0.7 to
// 1.7 s of a flick just after the start, which has gone through 167 rows in 0.6 s, and its frames leave the page no time
// to draw in.  Read back they only have to be decoded, which the browser does beside the page (2026-12-22).
//
// All of them are one record: they are written together and read together.  What a picture says is kept with it, and none
// is shown that does not say what its rows say now.

import type { Drawn } from "./rowpics";

/** Raised when a row is drawn otherwise from the same `Look` and `Face`. */
const DRAWN = 2;
const NAME = "sheeets-rows", STORE = "rows", AT = "library";

export type Shot<P> = { k: number; rows: string[]; look: Drawn; top: number; css: string; picture: P };
type Saved = { drawn: number; as: string; shots: Shot<Blob>[] };
export type Kept = { as: string; shots: Shot<ImageBitmap>[] };

const answer = <T>(r: IDBRequest<T>) => new Promise<T>((ok, no) => { r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });

async function store<T>(mode: IDBTransactionMode, ask: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const opening = indexedDB.open(NAME, 1);
  opening.onupgradeneeded = () => { opening.result.createObjectStore(STORE); };
  const db = await answer(opening);
  // (closed each time: signing out deletes it, which would wait for whoever has it open)
  try { return await answer(ask(db.transaction(STORE, mode).objectStore(STORE))); } finally { db.close(); }
}

/** Those kept, ready to be shown; null where there are none, or anything about them fails. */
export async function readRows(): Promise<Kept | null> {
  if (typeof indexedDB === "undefined" || typeof createImageBitmap !== "function") return null;
  try {
    const saved = await store("readonly", (s) => s.get(AT) as IDBRequest<Saved | undefined>);
    if (!saved || saved.drawn !== DRAWN) return null;
    return { as: saved.as, shots: await Promise.all(saved.shots.map(async (s) => ({ ...s, picture: await createImageBitmap(s.picture) }))) };
  } catch { return null; }
}

/** These kept in place of what was. */
export async function keepRows(as: string, shots: Shot<Blob>[]): Promise<void> {
  if (typeof indexedDB === "undefined") return;
  await store("readwrite", (s) => s.put({ drawn: DRAWN, as, shots } satisfies Saved, AT)).catch(() => {});
}

/** Somebody signed out: their titles are not left here. */
export function dropRows(): void { try { indexedDB.deleteDatabase(NAME); } catch { /* none here */ } }
