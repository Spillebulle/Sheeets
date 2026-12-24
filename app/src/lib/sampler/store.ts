// Sample libraries brought in, kept on this device (IndexedDB, a database of
// their own): what each set is and its instruments in one store, the
// recordings they use in another, so the list can be read without the
// recordings.  Nothing here is read until the Instruments tab asks.
import { nameOf, twinOf } from "../offline/safe";
import type { ImportedInstrument, Format } from "./zones";

/** An instrument as kept: from which definition file (a soundfont's samples
 *  are read again from it when it is played). */
export type KeptInstrument = ImportedInstrument & { source: string };

export type KeptSet = {
  id: string;
  name: string;
  format: Format | "mixed";
  created: number;
  /** Bytes of the recordings kept. */
  bytes: number;
  /** What the set says of its licence (a licence or readme file, a soundfont's copyright). */
  licence: { path: string; text: string } | null;
  says: string | null;
  instruments: KeptInstrument[];
  warnings: string[];
  /** When the server last took this set (its own clock, seconds): absent
   *  until it is sent there (`sync.ts`). */
  server?: number;
  /** For a set that came from the server: which file is which path, read
   *  when one of its instruments is first played. */
  files?: Record<string, string>;
};

const DB = "sheeets-sounds", SETS = "sets", FILES = "files";

let opened: Promise<IDBDatabase> | null = null;
function db(): Promise<IDBDatabase> {
  return (opened ??= new Promise((done, fail) => {
    const ask = indexedDB.open(DB, 1);
    ask.onupgradeneeded = () => { const d = ask.result; d.createObjectStore(SETS, { keyPath: "id" }); d.createObjectStore(FILES); };
    ask.onsuccess = () => done(ask.result);
    ask.onerror = () => { opened = null; fail(ask.error ?? new Error("This device would not keep the sounds.")); };
  }));
}

const asked = <T>(r: IDBRequest<T>): Promise<T> => new Promise((done, fail) => { r.onsuccess = () => done(r.result); r.onerror = () => fail(r.error); });
const finished = (t: IDBTransaction): Promise<void> => new Promise((done, fail) => { t.oncomplete = () => done(); t.onerror = () => fail(t.error); t.onabort = () => fail(t.error ?? new Error("Not kept: the device has no room?")); });

/** The key a recording is kept under. */
export const fileKey = (set: string, path: string) => `${set}\n${path}`;

// The same in the app's own files (`offline/safe.ts`), under `set|id` and
// `file|fileKey`: a set not sent to the server yet is nowhere else.
const SET = "set|", FILE = "file|";
const twin = () => twinOf("sets", async () => {
  const d = await db();
  return {
    async all() {
      const t = d.transaction([SETS, FILES]);
      const [sets, files] = await Promise.all([asked(t.objectStore(SETS).getAll()) as Promise<KeptSet[]>, asked(t.objectStore(FILES).getAllKeys())]);
      return new Map<string, string>([...sets.map((s): [string, string] => [SET + s.id, nameOf(JSON.stringify(s))]), ...files.map((k): [string, string] => [FILE + String(k), ""])]);
    },
    async read(key) {
      if (key.startsWith(SET)) {
        const set = await asked(d.transaction(SETS).objectStore(SETS).get(key.slice(SET.length))) as KeptSet | undefined;
        return set ? { stamp: nameOf(JSON.stringify(set)), head: { k: key, set }, body: async () => null } : null;
      }
      const blob = await asked(d.transaction(FILES).objectStore(FILES).get(key.slice(FILE.length))) as Blob | undefined;
      return blob ? { stamp: "", head: { k: key, type: blob.type }, body: () => blob.arrayBuffer() } : null;
    },
  };
});
/** The copy of them is made from now on (`offline/link.svelte.ts`). */
export function copySets(): void { twin(); }

let looked: Promise<void> | null = null;
/** Lost from the database, once a start: the records are put back, each recording as it is asked for. */
const back = (): Promise<void> => (looked ??= (async () => {
  const t = twin();
  if (!t || !(await t.any())) return;
  const d = await db();
  for (const [, h] of await t.heads()) if (h.set && !(await getSet((h.set as KeptSet).id))) {
    const w = d.transaction(SETS, "readwrite");
    w.objectStore(SETS).put(h.set);
    await finished(w);
  }
})().catch(() => { looked = null; }));

/** Every set kept here, newest first, without their recordings. */
export async function listSets(): Promise<KeptSet[]> {
  if (typeof indexedDB === "undefined") return [];
  const d = await db();
  const read = () => asked(d.transaction(SETS).objectStore(SETS).getAll()) as Promise<KeptSet[]>;
  let all = await read();
  if (!all.length) { await back(); all = await read(); }
  return all.sort((a, b) => b.created - a.created);
}

/** Keep a set and its recordings, in one go: all of it or nothing. */
export async function keepSet(set: KeptSet, files: Map<string, Blob>): Promise<void> {
  const d = await db(), t = d.transaction([SETS, FILES], "readwrite");
  t.objectStore(SETS).put(set);
  for (const [path, blob] of files) t.objectStore(FILES).put(blob, fileKey(set.id, path));
  await finished(t);
  twin()?.note(SET + set.id);
  for (const path of files.keys()) twin()?.note(FILE + fileKey(set.id, path));
}

/** One recording of a set. */
export async function fileOf(set: string, path: string): Promise<Blob | null> {
  const d = await db();
  const here = await asked(d.transaction(FILES).objectStore(FILES).get(fileKey(set, path))) as Blob | undefined;
  if (here) return here;
  const rec = await twin()?.read(FILE + fileKey(set, path)).catch(() => null);
  if (!rec) return null;
  const blob = new Blob([rec.body.buffer as ArrayBuffer], { type: String(rec.head.type ?? "") });
  await keepFile(set, path, blob).catch(() => {});
  return blob;
}

/** A set's record alone, put or put again. */
export async function putSet(set: KeptSet): Promise<void> {
  const d = await db(), t = d.transaction(SETS, "readwrite");
  t.objectStore(SETS).put(set);
  await finished(t);
  twin()?.note(SET + set.id);
}

/** One set's record, or null. */
export async function getSet(id: string): Promise<KeptSet | null> {
  const d = await db();
  return ((await asked(d.transaction(SETS).objectStore(SETS).get(id))) as KeptSet | undefined) ?? null;
}

/** One recording kept, fetched from the server when first played. */
export async function keepFile(set: string, path: string, blob: Blob): Promise<void> {
  const d = await db(), t = d.transaction(FILES, "readwrite");
  t.objectStore(FILES).put(blob, fileKey(set, path));
  await finished(t);
  twin()?.note(FILE + fileKey(set, path));
}

/** The paths of a set's recordings kept on this device. */
export async function pathsOf(set: string): Promise<string[]> {
  const d = await db();
  const keys = await asked(d.transaction(FILES).objectStore(FILES).getAllKeys(IDBKeyRange.bound(`${set}\n`, `${set}\n\uffff`)));
  return (keys as string[]).map((k) => k.slice(set.length + 1));
}

/** A set and its recordings gone from this device. */
export async function dropSet(id: string): Promise<void> {
  const paths = await pathsOf(id);
  const d = await db(), t = d.transaction([SETS, FILES], "readwrite");
  t.objectStore(SETS).delete(id);
  t.objectStore(FILES).delete(IDBKeyRange.bound(`${id}\n`, `${id}\n\uffff`));
  await finished(t);
  twin()?.gone(SET + id);
  for (const path of paths) twin()?.gone(FILE + fileKey(id, path));
}

/** How much the device lets this app keep, and has kept (where it says). */
export async function room(): Promise<{ used: number; quota: number } | null> {
  try { const e = await navigator.storage?.estimate?.(); return e ? { used: e.usage ?? 0, quota: e.quota ?? 0 } : null; } catch { return null; }
}
