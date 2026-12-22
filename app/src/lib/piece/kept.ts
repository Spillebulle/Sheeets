// The drawing of a piece kept on the device, so that opening it again shows
// its pages at once instead of drawing them first.  It is the live drawing
// stored (`drawing.svelte.ts`), not a second one: a page is kept under the
// state it was drawn from (the version and the edits not sent yet) and the
// print it was drawn in (`printAddress`), and nothing else.
//
// IndexedDB, packed (a page is 0.4 MB of text and about 40 KB packed), at most
// 256 MB, the page read longest ago let go first.  Until 2026-12-21 it held
// 64 MB unpacked, about 150 pages for a library of 170 pieces.  Pages are also
// put here before anybody has opened them (`offline/ahead.ts`, and the open
// piece's own by `Drawing`): those nobody has read go before any that were,
// and never push one out.  Where the device refuses IndexedDB (a private
// window, storage switched off, the tests) the same store is kept in memory
// instead.
import type { Op, Preview } from "../editor";
import { canPack } from "../offline/shelf";
import { packed, unpacked } from "./packing";

export const KEPT_BYTES = 256 * 1024 * 1024;

/** `spare`: kept ahead for a piece nobody has open: only where there is room.
 *  `by`: the drawing code that drew it (`renewed`), where it was said. */
export type Putting = { spare?: boolean; by?: string };

export interface KeptStore {
  get(key: string): Promise<Preview | null>;
  /** Here, without reading it. */
  has(key: string): boolean;
  put(key: string, page: Preview): Promise<void>;
  /** A page as the server answered it, kept without being read.  False where
   *  there was no room for a spare one. */
  putText(key: string, text: string, how?: Putting): Promise<boolean>;
  /** Every page whose name begins `fromPrefix` named `toPrefix` instead. */
  rename(fromPrefix: string, toPrefix: string): Promise<void>;
  /** Every page whose name begins so let go. */
  forget(prefix: string): Promise<void>;
  /** The spare pages nobody has read and `wanted` does not name let go. */
  tidy(wanted: (key: string) => boolean): Promise<void>;
  /** About how many bytes are kept. */
  size(): Promise<number>;
  /** Every page let go, but those drawn by this code. */
  clear(but?: string): Promise<void>;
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

type Meta = { bytes: number; read: number; spare?: true; by?: string };
/** A page as it lies in the store. */
export type Body = Preview | { packed: ArrayBuffer };

/** Where the pages lie: the eviction and the renaming are the same whatever
 *  holds them, and are tested through the memory one and a shelf of the
 *  tests' own. */
export interface Shelf {
  metas: Map<string, Meta>;            // all of them, read once when opened: small
  page(key: string): Promise<Body | null>;
  write(key: string, page: Body | null, meta: Meta): Promise<void>;   // a null page: only the meta
  drop(keys: string[]): Promise<void>;
  /** Packs a page's text, where pages lie packed. */
  pack?(text: string): Promise<ArrayBuffer>;
}

export function storeOn(shelf: Shelf, limit: number): KeptStore {
  let tick = 0, sum = 0;
  for (const m of shelf.metas.values()) { tick = Math.max(tick, m.read); sum += m.bytes; }
  const add = (key: string, meta: Meta) => { sum += meta.bytes - (shelf.metas.get(key)?.bytes ?? 0); shelf.metas.set(key, meta); };
  const take = (key: string) => { sum -= shelf.metas.get(key)?.bytes ?? 0; shelf.metas.delete(key); };
  const letGo = async (keys: string[]) => { for (const k of keys) take(k); if (keys.length) await shelf.drop(keys); };

  async function put(key: string, body: Body, bytes: number, { spare = false, by }: Putting): Promise<boolean> {
    if (spare && sum + bytes - (shelf.metas.get(key)?.bytes ?? 0) > limit) return false;
    const meta: Meta = { bytes, read: spare ? 0 : ++tick, ...(spare ? { spare: true as const } : {}), ...(by ? { by } : {}) };
    add(key, meta);
    const gone: string[] = [];
    if (sum > limit) {
      // (sorted only when something has to go: a library's worth of names)
      let over = sum - limit;
      for (const [k, m] of [...shelf.metas].sort((a, b) => a[1].read - b[1].read)) {
        if (over <= 0) break;
        gone.push(k); over -= m.bytes;
      }
    }
    // Dropped first: a device out of room refuses the write, and a drop
    // after it would never run, its keys already gone from `metas`.
    await letGo(gone);
    if (gone.includes(key)) return false;
    try { await shelf.write(key, body, meta); } catch (error) {
      if (shelf.metas.get(key) === meta) take(key);
      throw error;
    }
    return true;
  }

  return {
    async get(key) {
      const meta = shelf.metas.get(key);
      if (!meta) return null;
      const body = await shelf.page(key);
      if (!body) { if (shelf.metas.get(key) === meta) take(key); return null; }
      const page = "packed" in body ? JSON.parse(await unpacked(body.packed)) as Preview : body;
      meta.read = ++tick;
      delete meta.spare;
      if (shelf.metas.get(key) === meta) shelf.write(key, null, meta).catch(() => {});
      return page;
    },
    has: (key) => shelf.metas.has(key),
    async put(key, page) {
      const text = JSON.stringify(page);
      if (!shelf.pack) { await put(key, page, text.length, {}); return; }
      const body = await shelf.pack(text);
      await put(key, { packed: body }, body.byteLength, {});
    },
    async putText(key, text, how = {}) {
      if (!shelf.pack) return put(key, JSON.parse(text) as Preview, text.length, how);
      const body = await shelf.pack(text);
      return put(key, { packed: body }, body.byteLength, how);
    },
    async rename(fromPrefix, toPrefix) {
      const moving = [...shelf.metas.keys()].filter((k) => k.startsWith(fromPrefix));
      for (const from of moving) {
        const meta = shelf.metas.get(from), page = meta ? await shelf.page(from) : null;
        if (!meta) continue;
        await letGo([from]);
        if (!page) continue;
        const to = toPrefix + from.slice(fromPrefix.length);
        add(to, meta);
        await shelf.write(to, page, meta);
      }
    },
    forget: (prefix) => letGo([...shelf.metas.keys()].filter((k) => k.startsWith(prefix))),
    tidy: (wanted) => letGo([...shelf.metas].filter(([k, m]) => m.spare && !wanted(k)).map(([k]) => k)),
    async size() { return sum; },
    clear: (but) => letGo([...shelf.metas].filter(([, m]) => !but || m.by !== but).map(([k]) => k)),
  };
}

// (".2": everything let go once more, 2026-12-22.  0.8.2-beta.9 to .11 could keep pages of a version that were of
// another, after an undo past a save: `Desk.saved`)
const DRAWN_BY = "sheeets.drawn-by.2";

/** The kept pages let go where the device's editor draws differently from the
 *  code that drew them (all but those the server had already drawn that way
 *  and said so; `drawnBy`: the server's `render.LAYOUT` and
 *  `viewer.VIEW`, which name its own kept pages too).  True where they were. */
export async function renewed(store: KeptStore, drawnBy: string,
  memo: Pick<Storage, "getItem" | "setItem"> = localStorage): Promise<boolean> {
  let said: string | null = null;
  try { said = memo.getItem(DRAWN_BY); } catch { /* storage blocked: as never said */ }
  if (said === drawnBy) return false;
  await store.clear(drawnBy);
  try { memo.setItem(DRAWN_BY, drawnBy); } catch { /* asked again next time */ }
  return true;
}

export function memoryStore(limit = KEPT_BYTES): KeptStore {
  const pages = new Map<string, Body>();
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
      ...(canPack ? { pack: packed } : {}),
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

/** The one store of this device, opened once: two would each count and let go
 *  of pages the other holds. */
let once: Promise<KeptStore> | null = null;
export const keptOnce = (): Promise<KeptStore> => (once ??= keptStore());
