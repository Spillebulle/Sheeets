// Sample libraries brought in, kept on this device (IndexedDB, a database of
// their own): what each set is and its instruments in one store, the
// recordings they use in another, so the list can be read without the
// recordings.  Nothing here is read until the Instruments tab asks.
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

/** Every set kept here, newest first, without their recordings. */
export async function listSets(): Promise<KeptSet[]> {
  if (typeof indexedDB === "undefined") return [];
  const d = await db();
  const all = await asked(d.transaction(SETS).objectStore(SETS).getAll()) as KeptSet[];
  return all.sort((a, b) => b.created - a.created);
}

/** Keep a set and its recordings, in one go: all of it or nothing. */
export async function keepSet(set: KeptSet, files: Map<string, Blob>): Promise<void> {
  const d = await db(), t = d.transaction([SETS, FILES], "readwrite");
  t.objectStore(SETS).put(set);
  for (const [path, blob] of files) t.objectStore(FILES).put(blob, fileKey(set.id, path));
  await finished(t);
}

/** One recording of a set. */
export async function fileOf(set: string, path: string): Promise<Blob | null> {
  const d = await db();
  return ((await asked(d.transaction(FILES).objectStore(FILES).get(fileKey(set, path)))) as Blob | undefined) ?? null;
}

/** A set's record alone, put or put again. */
export async function putSet(set: KeptSet): Promise<void> {
  const d = await db(), t = d.transaction(SETS, "readwrite");
  t.objectStore(SETS).put(set);
  await finished(t);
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
}

/** The paths of a set's recordings kept on this device. */
export async function pathsOf(set: string): Promise<string[]> {
  const d = await db();
  const keys = await asked(d.transaction(FILES).objectStore(FILES).getAllKeys(IDBKeyRange.bound(`${set}\n`, `${set}\n\uffff`)));
  return (keys as string[]).map((k) => k.slice(set.length + 1));
}

/** A set and its recordings gone from this device. */
export async function dropSet(id: string): Promise<void> {
  const d = await db(), t = d.transaction([SETS, FILES], "readwrite");
  t.objectStore(SETS).delete(id);
  t.objectStore(FILES).delete(IDBKeyRange.bound(`${id}\n`, `${id}\n\uffff`));
  await finished(t);
}

/** How much the device lets this app keep, and has kept (where it says). */
export async function room(): Promise<{ used: number; quota: number } | null> {
  try { const e = await navigator.storage?.estimate?.(); return e ? { used: e.usage ?? 0, quota: e.quota ?? 0 } : null; } catch { return null; }
}
