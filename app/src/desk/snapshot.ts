// Python as it is once it has started and read the editor's code, kept on
// this device.
//
// Starting it is nearly all of the time the editor takes to be ready: Python
// itself, then some forty modules compiled from their text, in each of the
// two workers, at every start of the app.  What memory holds after that is
// the same every time for the same code, so it is kept once and the next
// start begins from it (Pyodide's own memory snapshot).  Made by the first
// worker that finds none, on its way (`desk.worker.ts`).
//
// Read and written in the workers: 30 MB never pass the page's own thread.
const NAME = "sheeets-desk", STORE = "snapshots";

const done = <T>(request: IDBRequest<T>) => new Promise<T>((resolve, reject) => {
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});
async function opened(): Promise<IDBDatabase> {
  const opening = indexedDB.open(NAME, 1);
  opening.onupgradeneeded = () => { opening.result.createObjectStore(STORE); };
  return done(opening);
}

/** What a snapshot is of: the editor's code (its bytes) in this Pyodide.  Two
 *  codes that differ never share one (106 bits: two hashes of 53). */
export function snapshotKey(code: ArrayBuffer, pyodide: string): string {
  const bytes = new Uint8Array(code);
  const hash = (seed: number) => {
    let a = 0xdeadbeef ^ seed, b = 0x41c6ce57 ^ seed;
    for (let i = 0; i < bytes.length; i++) {
      a = Math.imul(a ^ bytes[i], 2654435761);
      b = Math.imul(b ^ bytes[i], 1597334677);
    }
    a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
    b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
    return (4294967296 * (2097151 & b) + (a >>> 0)).toString(36);
  };
  return `${pyodide} ${bytes.length} ${hash(0)} ${hash(1)}`;
}

/** What memory held, and the files beside it: the editor's code, unpacked. */
export type Snapshot = { memory: Uint8Array; files: [path: string, bytes: Uint8Array][] };

/** Pyodide's own file system, as far as it is used here. */
type Files = {
  readdir(path: string): string[]; stat(path: string): { mode: number }; isDir(mode: number): boolean;
  readFile(path: string): Uint8Array; writeFile(path: string, bytes: Uint8Array): void; mkdirTree(path: string): void;
};
export function filesUnder(fs: Files, at: string): Snapshot["files"] {
  return fs.readdir(at).filter((name) => name !== "." && name !== "..").flatMap((name): Snapshot["files"] => {
    const path = `${at}/${name}`;
    return fs.isDir(fs.stat(path).mode) ? filesUnder(fs, path) : [[path, fs.readFile(path)]];
  });
}
export function putFiles(fs: Files, files: Snapshot["files"]): void {
  const made = new Set<string>();
  for (const [path, bytes] of files) {
    const folder = path.slice(0, path.lastIndexOf("/"));
    if (!made.has(folder)) { fs.mkdirTree(folder); made.add(folder); }
    fs.writeFile(path, bytes);
  }
}

/** The snapshot of this, or null: none, or no store on this device. */
export async function keptSnapshot(key: string): Promise<Snapshot | null> {
  try {
    if (typeof indexedDB === "undefined") return null;
    const db = await opened();
    try {
      const got = await done(db.transaction(STORE, "readonly").objectStore(STORE).get(key)) as Snapshot | undefined;
      return got?.memory instanceof Uint8Array && Array.isArray(got.files) ? got : null;
    } finally { db.close(); }
  } catch { return null; }
}

/** Keep this one, and none of another code or Pyodide.  Null: none at all.
 *  Answers whether it is kept. */
export async function keepSnapshot(key: string, snapshot: Snapshot | null): Promise<boolean> {
  try {
    if (typeof indexedDB === "undefined") return false;
    const db = await opened();
    try {
      const tx = db.transaction(STORE, "readwrite"), store = tx.objectStore(STORE);
      store.clear();
      if (snapshot) store.put(snapshot, key);
      await new Promise<void>((resolve, reject) => { tx.oncomplete = () => resolve(); tx.onabort = () => reject(tx.error); });
      return !!snapshot;
    } finally { db.close(); }
  } catch (error) { console.warn("The editor's start could not be kept on this device:", error); return false; }
}
