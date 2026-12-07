// The drawing of a piece kept on the device, so that opening it again shows
// its pages at once instead of drawing them first.  It is the live drawing
// stored (`drawing.svelte.ts`), not a second one: a page is kept under the
// state it was drawn from (the version and the edits not sent yet) and the
// print it was drawn in (`printAddress`), and nothing else.
//
// IndexedDB, at most 64 MB (the plan's memory rule), the page read longest
// ago let go first.  Where the device refuses IndexedDB (a private window,
// storage switched off, the tests) the same store is kept in memory instead.
import type { Op, Preview } from "../editor";

export const KEPT_BYTES = 64 * 1024 * 1024;

export interface KeptStore {
  get(key: string): Promise<Preview | null>;
  put(key: string, page: Preview): Promise<void>;
  /** Every page whose name begins `fromPrefix` named `toPrefix` instead. */
  rename(fromPrefix: string, toPrefix: string): Promise<void>;
  /** About how many bytes are kept (the characters of the pages as JSON). */
  size(): Promise<number>;
  /** Every page let go. */
  clear(): Promise<void>;
}

export function pageKey(state: string, print: string, page: number): string {
  return `${state}|${print}|${page}`;
}

/** FNV-1a, 32 bits, of a string's UTF-16 units: a name, not a secret. */
function fnv1a(text: string): string {
  let hash = 0x811c9dc5;
  for (let k = 0; k < text.length; k++) {
    hash ^= text.charCodeAt(k);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash.toString(16).padStart(8, "0");
}

/** A version with nothing unsent is its id; with edits not sent yet, its id
 *  and a hash of them. */
export function stateKey(versionId: string, unsent: Op[]): string {
  return unsent.length ? `${versionId}+${fnv1a(JSON.stringify(unsent))}` : versionId;
}

type Meta = { bytes: number; read: number };

/** Where the pages lie: the eviction and the renaming are the same whatever
 *  holds them, and are tested through the memory one and a shelf of the
 *  tests' own. */
export interface Shelf {
  metas: Map<string, Meta>;            // all of them, read once when opened: small
  page(key: string): Promise<Preview | null>;
  write(key: string, page: Preview | null, meta: Meta): Promise<void>;   // a null page: only the meta
  drop(keys: string[]): Promise<void>;
}

export function storeOn(shelf: Shelf, limit: number): KeptStore {
  let tick = Math.max(0, ...[...shelf.metas.values()].map((m) => m.read));
  const total = () => [...shelf.metas.values()].reduce((sum, m) => sum + m.bytes, 0);
  return {
    async get(key) {
      const meta = shelf.metas.get(key);
      if (!meta) return null;
      const page = await shelf.page(key);
      if (!page) { shelf.metas.delete(key); return null; }
      meta.read = ++tick;
      shelf.write(key, null, meta).catch(() => {});
      return page;
    },
    async put(key, page) {
      const meta = { bytes: JSON.stringify(page).length, read: ++tick };
      shelf.metas.set(key, meta);
      let over = total() - limit;
      const gone: string[] = [];
      for (const [k, m] of [...shelf.metas].sort((a, b) => a[1].read - b[1].read)) {
        if (over <= 0) break;
        gone.push(k); over -= m.bytes; shelf.metas.delete(k);
      }
      // Dropped first: a device out of room refuses the write, and a drop
      // after it would never run, its keys already gone from `metas`.
      if (gone.length) await shelf.drop(gone);
      if (gone.includes(key)) return;
      try { await shelf.write(key, page, meta); } catch (error) {
        if (shelf.metas.get(key) === meta) shelf.metas.delete(key);
        throw error;
      }
    },
    async rename(fromPrefix, toPrefix) {
      const moving = [...shelf.metas.keys()].filter((k) => k.startsWith(fromPrefix));
      for (const from of moving) {
        const meta = shelf.metas.get(from)!, page = await shelf.page(from);
        shelf.metas.delete(from);
        await shelf.drop([from]);
        if (!page) continue;
        const to = toPrefix + from.slice(fromPrefix.length);
        shelf.metas.set(to, meta);
        await shelf.write(to, page, meta);
      }
    },
    async size() { return total(); },
    async clear() {
      const all = [...shelf.metas.keys()];
      shelf.metas.clear();
      if (all.length) await shelf.drop(all);
    },
  };
}

const DRAWN_BY = "sheeets.drawn-by";

/** The kept pages let go where the device's editor draws differently from the
 *  code that drew them (`drawnBy`: the server's `render.LAYOUT` and
 *  `viewer.VIEW`, which name its own kept pages too).  True where they were. */
export async function renewed(store: KeptStore, drawnBy: string,
  memo: Pick<Storage, "getItem" | "setItem"> = localStorage): Promise<boolean> {
  let said: string | null = null;
  try { said = memo.getItem(DRAWN_BY); } catch { /* storage blocked: as never said */ }
  if (said === drawnBy) return false;
  await store.clear();
  try { memo.setItem(DRAWN_BY, drawnBy); } catch { /* asked again next time */ }
  return true;
}

export function memoryStore(limit = KEPT_BYTES): KeptStore {
  const pages = new Map<string, Preview>();
  return storeOn({
    metas: new Map(),
    async page(key) { return pages.get(key) ?? null; },
    async write(key, page) { if (page) pages.set(key, page); },
    async drop(keys) { for (const k of keys) pages.delete(k); },
  }, limit);
}

const done = <T>(request: IDBRequest<T>) => new Promise<T>((resolve, reject) => {
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});
const finished = (tx: IDBTransaction) => new Promise<void>((resolve, reject) => {
  tx.oncomplete = () => resolve();
  tx.onerror = tx.onabort = () => reject(tx.error);
});

/** The store on this device, or one in memory where IndexedDB refuses. */
export async function keptStore(name = "sheeets-drawings", limit = KEPT_BYTES): Promise<KeptStore> {
  try {
    if (typeof indexedDB === "undefined") return memoryStore(limit);
    const opening = indexedDB.open(name, 1);
    opening.onupgradeneeded = () => {
      opening.result.createObjectStore("pages");
      opening.result.createObjectStore("meta");
    };
    const db = await done(opening);
    const tx = db.transaction("meta", "readonly");
    const [keys, values] = await Promise.all([done(tx.objectStore("meta").getAllKeys()), done(tx.objectStore("meta").getAll())]);
    const metas = new Map<string, Meta>(keys.map((k, i) => [String(k), values[i] as Meta]));
    return storeOn({
      metas,
      async page(key) { return (await done(db.transaction("pages", "readonly").objectStore("pages").get(key))) ?? null; },
      async write(key, page, meta) {
        const tx = db.transaction(page ? ["pages", "meta"] : ["meta"], "readwrite");
        if (page) tx.objectStore("pages").put(page, key);
        tx.objectStore("meta").put({ ...meta }, key);
        await finished(tx);
      },
      async drop(keys) {
        const tx = db.transaction(["pages", "meta"], "readwrite");
        for (const k of keys) { tx.objectStore("pages").delete(k); tx.objectStore("meta").delete(k); }
        await finished(tx);
      },
    }, limit);
  } catch (error) {
    console.warn("The drawings are kept for this visit only:", error);
    return memoryStore(limit);
  }
}
