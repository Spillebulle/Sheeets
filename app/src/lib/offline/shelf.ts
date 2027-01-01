// Where the app keeps its copy of the library: the WebView's own database.
//
//   answers   what the server answered, by path, text of it packed
//   listed    the same, without the bodies: how big, and when
//   queue     what was said here and the server does not know yet, in order
//   marks     the markings of each piece as last seen
//   pending   markings drawn here and not sent yet
//   facts     a few single values

export const STORES = ["answers", "listed", "queue", "marks", "pending", "facts"] as const;
export type Store = (typeof STORES)[number];

export interface Shelf {
  get<T>(store: Store, key: string | number): Promise<T | undefined>;
  put(store: Store, key: string | number, value: unknown): Promise<void>;
  /** Many at once, all of them or none. */
  putAll(store: Store, entries: [string | number, unknown][]): Promise<void>;
  del(store: Store, key: string | number): Promise<void>;
  /** In the order of their keys. */
  all<T>(store: Store): Promise<[string | number, T][]>;
  first<T>(store: Store): Promise<[string | number, T] | undefined>;
  keys(store: Store): Promise<(string | number)[]>;
  clear(store: Store): Promise<void>;
}

const done = <T>(request: IDBRequest<T>): Promise<T> => new Promise((resolve, reject) => {
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});

/** Chromium says here whether it found the database broken and threw it away. */
function noteLoss(e: IDBVersionChangeEvent): void {
  const said = e as IDBVersionChangeEvent & { dataLoss?: string; dataLossMessage?: string }, at = globalThis as { __lost?: string };
  if (said.dataLoss && said.dataLoss !== "none") at.__lost ??= `${said.dataLoss}: ${said.dataLossMessage ?? ""}`;
}

/** Opened before the app's code had come (`public/early.js`); null where it was not, or was not there yet. */
async function openedEarly(name: string): Promise<IDBDatabase | null> {
  const at = globalThis as { __shelf?: Promise<IDBDatabase | null> }, early = at.__shelf;
  if (!early || name !== "sheeets") return null;
  delete at.__shelf;
  return early;
}

async function openedNow(name: string): Promise<IDBDatabase> {
  const early = await openedEarly(name);
  if (early) return early;
  const opening = indexedDB.open(name, 1);
  opening.onupgradeneeded = (e) => { noteLoss(e); for (const store of STORES) opening.result.createObjectStore(store); };
  return done(opening);
}

/** A store that has not answered by now is not going to: the start goes on without it (`begin.ts`). */
const ANSWERS = 8000;

export async function openShelf(name = "sheeets", limit = ANSWERS): Promise<Shelf> {
  const opening = openedNow(name);
  let clock: ReturnType<typeof setTimeout> | undefined, late = false;
  const silent = new Promise<never>((_, reject) => { clock = setTimeout(() => { late = true; reject(new Error("The storage on this device did not answer.")); }, limit); });
  opening.then((db) => { if (late) db.close(); }, () => {});
  const held = await Promise.race([opening, silent]).finally(() => clearTimeout(clock));
  // Another window wants a newer one: let go of this.
  held.onversionchange = () => held.close();
  // The transaction is begun at once, so that what is being written when the
  // app is put away is written.
  const write = (store: Store, work: (s: IDBObjectStore) => void): Promise<void> => new Promise((resolve, reject) => {
    const tx = held.transaction(store, "readwrite");
    tx.oncomplete = () => resolve();
    tx.onabort = () => reject(tx.error ?? new Error("This device has no room left for it."));
    work(tx.objectStore(store));
  });
  return {
    get: <T>(store: Store, key: string | number) => done(held.transaction(store).objectStore(store).get(key)) as Promise<T | undefined>,
    put: (store, key, value) => write(store, (s) => s.put(value, key)),
    putAll: (store, entries) => write(store, (s) => { for (const [key, value] of entries) s.put(value, key); }),
    del: (store, key) => write(store, (s) => s.delete(key)),
    async first<T>(store: Store) {
      const at = await done(held.transaction(store).objectStore(store).openCursor());
      return at ? [at.key as string | number, at.value as T] as [string | number, T] : undefined;
    },
    keys: (store) => done(held.transaction(store).objectStore(store).getAllKeys()) as Promise<(string | number)[]>,
    clear: (store) => write(store, (s) => s.clear()),
    async all<T>(store: Store) {
      const s = held.transaction(store).objectStore(store);
      const [keys, values] = await Promise.all([done(s.getAllKeys()), done(s.getAll())]);
      return keys.map((key, i): [string | number, T] => [key as string | number, values[i] as T]);
    },
  };
}

/** One in memory: for the tests, and where the database cannot be opened, so
 *  that what is said is still sent as long as the app is open. */
export function memoryShelf(): Shelf {
  const order = <T,>(all: [string | number, T][]) => all.sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  const held = Object.fromEntries(STORES.map((s) => [s, new Map<string | number, unknown>()])) as Record<Store, Map<string | number, unknown>>;
  return {
    get: async <T>(store: Store, key: string | number) => held[store].get(key) as T | undefined,
    put: async (store, key, value) => { held[store].set(key, value); },
    putAll: async (store, entries) => { for (const [key, value] of entries) held[store].set(key, value); },
    del: async (store, key) => { held[store].delete(key); },
    clear: async (store) => { held[store].clear(); },
    all: async <T>(store: Store) => order([...held[store]] as [string | number, T][]),
    first: async <T>(store: Store) => order([...held[store]] as [string | number, T][])[0],
    keys: async (store) => order([...held[store]]).map(([key]) => key),
  };
}

async function through(body: ArrayBuffer, stream: CompressionStream | DecompressionStream): Promise<ArrayBuffer> {
  const writer = stream.writable.getWriter();
  writer.write(new Uint8Array(body)).catch(() => {});
  writer.close().catch(() => {});
  return new Response(stream.readable).arrayBuffer();
}
/** Music drawn as SVG is a fifth of its size packed. */
export const canPack = typeof CompressionStream !== "undefined" && typeof DecompressionStream !== "undefined";
export const pack = (body: ArrayBuffer) => through(body, new CompressionStream("gzip"));
export const unpack = (body: ArrayBuffer) => through(body, new DecompressionStream("gzip"));
