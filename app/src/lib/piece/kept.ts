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
import { lost, twinOf } from "../offline/safe";
import { canPack } from "../offline/shelf";
import { packed, unpacked } from "./packing";
import { spanIn, spanText } from "./spans";

export const KEPT_BYTES = 256 * 1024 * 1024;

/** `spare`: kept ahead for a piece nobody has open: only where there is room.
 *  `by`: the drawing code that drew it (`renewed`), where it was said. */
export type Putting = { spare?: boolean; by?: string };

export interface KeptStore {
  get(key: string): Promise<Preview | null>;
  /** Here, without reading it. */
  has(key: string): boolean;
  /** What the page kept under a name is called whatever its name: another
   *  each time a page is written, the same for a page renamed or carried.
   *  Its pictures are found by it (`picshelf.ts`).  Null where none is kept. */
  idOf(key: string): string | null;
  /** The bars the page kept holds, `first-end`, where that is known without reading it. */
  spanOf(key: string): string | null;
  /** Whether the page's finished picture was made, by the code that draws them now and at the size it is shown. */
  glanced(key: string, by: string): boolean;
  glancedNow(key: string, by: string): void;
  /** What every page kept is called (`idOf`). */
  allIds(): string[];
  /** Said by whoever read the page elsewhere (the picture worker). */
  spanIs(key: string, id: string, span: string): void;
  /** The page kept under one name kept under another too, the piece said to
   *  be as `over` has it: a page an edit did not touch, for the version the
   *  edit made.  Only where it holds the bars said.  False where it did not. */
  carry(from: string, to: string, over: Partial<Preview>, span: string): Promise<boolean>;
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

type Meta = { bytes: number; read: number; spare?: true; by?: string; id?: string; span?: string; glance?: string };
/** A page as it lies in the store; `over`: what is said of the piece now (`carry`). */
export type Body = Preview | { packed: ArrayBuffer; over?: Partial<Preview> };

let ids = 0;
const newId = () => `${Date.now().toString(36)}.${(++ids).toString(36)}.${Math.random().toString(36).slice(2, 7)}`;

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
  /** In the app's own files and not in the database again yet (`withFiles`): read from there, but nobody
   *  else can (the picture worker reads the database), so it has no name for them until it is. */
  away?(key: string): boolean;
}

/** A page as the app's own files name it. */
export type Away = { k: string; meta: Meta };

/** A shelf that lost its pages, or some, while the app's own files have them: all of them are known at once, each is
 *  read from the files when it is asked for, and `refill` puts back the rest, those read last first.  Until 2026-12-24 a
 *  page counted as never drawn until it had been put back: a piece opened first was blank for 23 s on the tablet. */
export function withFiles(plain: Shelf, heads: Away[], file: (key: string) => Promise<Body | null>): Shelf & { refill(): Promise<void>; stop(): void } {
  const away = new Set<string>(), reading = new Map<string, Promise<Body | null>>();
  let stopped = false;
  // (their pictures are lost with them: made again)
  for (const { k, meta: { glance: _, ...meta } } of heads) if (!plain.metas.has(k)) { plain.metas.set(k, meta); away.add(k); }
  const back = (key: string): Promise<Body | null> => {
    let on = reading.get(key);
    if (!on) {
      on = (async () => {
        const body = await file(key).catch(() => null);
        if (!away.has(key)) return body;               // (let go of, or written anew, meanwhile)
        const meta = plain.metas.get(key);
        if (!body || !meta) { away.delete(key); plain.metas.delete(key); return null; }
        try { await plain.write(key, body, meta); away.delete(key); } catch { /* still in the files */ }
        return body;
      })().finally(() => reading.delete(key));
      reading.set(key, on);
    }
    return on;
  };
  return {
    ...plain,
    page: (key) => (away.has(key) ? back(key) : plain.page(key)),
    away: (key) => away.has(key),
    async write(key, page, meta) {
      if (!page && away.has(key)) return;              // (what is said of it goes with it when it is put back)
      await reading.get(key);
      await plain.write(key, page, meta);
      away.delete(key);
    },
    async drop(keys) {
      for (const k of keys) away.delete(k);
      await Promise.all(keys.map((k) => reading.get(k)));
      await plain.drop(keys);
    },
    async refill() {
      const order = [...away].sort((a, b) => (plain.metas.get(b)?.read ?? 0) - (plain.metas.get(a)?.read ?? 0));
      for (const k of order) { if (stopped) return; if (away.has(k)) await back(k); }
    },
    stop() { stopped = true; },
  };
}

export function storeOn(shelf: Shelf, limit: number): KeptStore {
  let tick = 0, sum = 0;
  for (const m of shelf.metas.values()) { tick = Math.max(tick, m.read); sum += m.bytes; }
  const add = (key: string, meta: Meta) => { sum += meta.bytes - (shelf.metas.get(key)?.bytes ?? 0); shelf.metas.set(key, meta); };
  const take = (key: string) => { sum -= shelf.metas.get(key)?.bytes ?? 0; shelf.metas.delete(key); };
  const letGo = async (keys: string[]) => { for (const k of keys) take(k); if (keys.length) await shelf.drop(keys); };

  async function put(key: string, body: Body, bytes: number, { spare = false, by }: Putting, span: string): Promise<boolean> {
    if (spare && sum + bytes - (shelf.metas.get(key)?.bytes ?? 0) > limit) return false;
    const meta: Meta = { bytes, read: spare ? 0 : ++tick, ...(spare ? { spare: true as const } : {}), ...(by ? { by } : {}), id: newId(), ...(span ? { span } : {}) };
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
      let page = "packed" in body ? JSON.parse(await unpacked(body.packed)) as Preview : body;
      if (!meta.span && !("over" in body && body.over)) { const span = spanText(page.starts, page.origins?.length, page.page); if (span) meta.span = span; }
      if ("over" in body && body.over) page = { ...page, ...body.over };
      meta.read = ++tick;
      delete meta.spare;
      if (shelf.metas.get(key) === meta) shelf.write(key, null, meta).catch(() => {});
      return page;
    },
    has: (key) => shelf.metas.has(key),
    idOf(key) {
      const meta = shelf.metas.get(key);
      if (!meta || shelf.away?.(key)) return null;
      if (!meta.id) { meta.id = newId(); shelf.write(key, null, meta).catch(() => {}); }        // (kept by an app before 0.8.2)
      return meta.id;
    },
    glanced: (key, by) => shelf.metas.get(key)?.glance === by,
    glancedNow(key, by) {
      const meta = shelf.metas.get(key);
      if (!meta || meta.glance === by) return;
      meta.glance = by;
      shelf.write(key, null, meta).catch(() => {});
    },
    allIds: () => [...shelf.metas.values()].flatMap((m) => m.id ?? []),
    spanOf: (key) => shelf.metas.get(key)?.span ?? null,
    spanIs(key, id, span) {
      const meta = shelf.metas.get(key);
      if (!meta || meta.id !== id || meta.span || !span) return;
      meta.span = span;
      shelf.write(key, null, meta).catch(() => {});
    },
    async carry(from, to, over, span) {
      const meta = shelf.metas.get(from);
      if (!meta || shelf.metas.has(to)) return false;
      const body = await shelf.page(from);
      if (!body || shelf.metas.get(from) !== meta) return false;
      const packed = "packed" in body;
      const was = meta.span ?? (packed ? spanIn(await unpacked(body.packed)) : spanText(body.starts, body.origins?.length, body.page));
      if (was !== span) return false;
      const now: Meta = { bytes: meta.bytes, read: ++tick, id: meta.id ?? newId(), span: spanText(over.starts, over.origins?.length, over.page ?? 0) || span, ...(meta.by ? { by: meta.by } : {}), ...(meta.glance ? { glance: meta.glance } : {}) };
      add(to, now);
      try { await shelf.write(to, packed ? { packed: body.packed, over: { ...body.over, ...over } } : { ...body, ...over }, now); }
      catch (error) { if (shelf.metas.get(to) === now) take(to); throw error; }
      return true;
    },
    async put(key, page) {
      const text = JSON.stringify(page);
      const span = spanText(page.starts, page.origins?.length, page.page);
      if (!shelf.pack) { await put(key, page, text.length, {}, span); return; }
      const body = await shelf.pack(text);
      await put(key, { packed: body }, body.byteLength, {}, span);
    },
    async putText(key, text, how = {}) {
      if (!shelf.pack) return put(key, JSON.parse(text) as Preview, text.length, how, spanIn(text));
      const body = await shelf.pack(text);
      return put(key, { packed: body }, body.byteLength, how, spanIn(text));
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

/** In localStorage while lost pages come back: the app can be closed before all of them have. */
const FILLING = "sheeets.drawn.filling";
function said(key: string, to?: string | null): string | null {
  try { if (to === undefined) return localStorage.getItem(key); if (to === null) localStorage.removeItem(key); else localStorage.setItem(key, to); } catch { /* not said */ }
  return null;
}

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
    const read = async (key: string) => (await done(db.transaction("pages", "readonly").objectStore("pages").get(key)) as Body | undefined) ?? null;
    const write = async (key: string, page: Body | null, meta: Meta) => {
      const tx = db.transaction(page ? ["pages", "meta"] : ["meta"], "readwrite");
      if (page) tx.objectStore("pages").put(page, key);
      tx.objectStore("meta").put({ ...meta }, key);
      await finished(tx);
    };
    // The same pages in the app's own files (`offline/safe.ts`).
    const twin = name === "sheeets-drawings" ? twinOf("drawn", async () => ({
      all: async () => new Map([...metas].map(([k, m]) => [k, m.id ?? "0"])),
      async read(key) {
        const meta = metas.get(key);
        if (!meta) return null;
        const page = await read(key);
        const packs = !!page && "packed" in page;
        return { stamp: meta.id ?? "0", head: { k: key, meta, packs, ...(packs && page.over ? { over: page.over } : {}) },
          body: async () => (!page ? undefined : packs ? page.packed : new TextEncoder().encode(JSON.stringify(page))) };
      },
    })) : null;
    const plain: Shelf = {
      metas,
      page: read,
      async write(key, page, meta) {
        await write(key, page, meta);
        if (page) twin?.note(key);
      },
      ...(canPack ? { pack: packed } : {}),
      async drop(keys) {
        const tx = db.transaction(["pages", "meta"], "readwrite");
        for (const k of keys) { tx.objectStore("pages").delete(k); tx.objectStore("meta").delete(k); }
        await finished(tx);
        if (twin) for (const k of keys) twin.gone(k);
      },
    };
    // Opened empty, and the files are not: they come back (or go on coming back).
    let shelf: Shelf | ReturnType<typeof withFiles> = plain;
    if (twin && (!metas.size || said(FILLING)) && await twin.any().catch(() => false)) {
      if (!metas.size) lost("drawn", (globalThis as { __lost?: string }).__lost ?? "");
      said(FILLING, "1");
      const heads = new Map((await twin.heads().catch(() => [])).map(([, h]) => { const head = h as Away & { packs: boolean; over?: Partial<Preview> }; return [head.k, head]; }));
      const filled = shelf = withFiles({ ...plain, write }, [...heads.values()], async (key) => {
        const rec = await twin.read(key), head = rec?.head as { packs: boolean; over?: Partial<Preview> } | undefined;
        if (!rec || !head) return null;
        return head.packs ? { packed: rec.body.buffer as ArrayBuffer, ...(head.over ? { over: head.over } : {}) } : JSON.parse(new TextDecoder().decode(rec.body)) as Preview;
      });
      const { write: put } = filled;
      shelf = { ...filled, async write(key, page, meta) { await put(key, page, meta); if (page) twin.note(key); } };
      void filled.refill().then(() => { if (heads.size && ![...metas.keys()].some(filled.away!)) said(FILLING, null); }).catch(() => {});
    }
    const store = storeOn(shelf, limit);
    // (some of them let go of: the files too, and those left are copied anew)
    return { ...store, async clear(but) { (shelf as Partial<ReturnType<typeof withFiles>>).stop?.(); await twin?.clear().catch(() => {}); await store.clear(but); if (twin) for (const k of metas.keys()) twin.note(k); } };
  } catch (error) {
    console.warn("The drawings are kept for this visit only:", error);
    return memoryStore(limit);
  }
}

/** The one store of this device, opened once: two would each count and let go
 *  of pages the other holds. */
let once: Promise<KeptStore> | null = null;
export const keptOnce = (): Promise<KeptStore> => (once ??= keptStore());
