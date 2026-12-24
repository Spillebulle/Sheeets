// The app's own sounds as files (`tools/make_sounds.py`: lossless FLAC, 48
// kHz, 24 bits, 3.2 GB in all), which the app does not carry.  The owner,
// 2026-12-22: "On demand, kept".  Each sound is in parts (since 2026-12-23:
// the takes of a note or a few neighbouring notes of one layer, `samples.ts`
// asks only for those a piece plays).  A part is fetched from the server the
// first time it is needed, by the sha256 the index names it by
// (`sounds.json`, `src/sheeets/server/builtin_sounds.py`), checked against
// it, and kept on this device for good: in IndexedDB, a database of its own,
// which signing out does not clear (nothing in it is anybody's own).  The
// offline copy fetches those its library's pieces use, when the owner is
// idle (`offline/keep.ts`).  Nothing here is done at start.
import { twinOf } from "./offline/safe";

const DB = "sheeets-builtin-sounds", FILES = "files";
const HEX = /^[0-9a-f]+$/;

/** A sound on its way: its name, bytes come and bytes in all (0: not said). */
export type Fetching = { key: string; sha: string; got: number; total: number };

/** Where a sound is fetched from, and the sha256 of some bytes: the app's
 *  server and the browser's own, or a test's. */
export type Ways = {
  fetch: (path: string) => Promise<Response>;
  /** For sounds got ahead with nobody waiting: past the count of what the
   *  screens ask (`offline/link.svelte.ts`).  Counted there, each sound was
   *  the owner's own doing to the next, which waited five seconds for quiet. */
  ahead?: (path: string) => Promise<Response>;
  digest: (bytes: ArrayBuffer) => Promise<string>;
};

async function digest(bytes: ArrayBuffer): Promise<string> {
  const subtle = globalThis.crypto?.subtle;
  if (subtle) return [...new Uint8Array(await subtle.digest("SHA-256", bytes))].map((b) => b.toString(16).padStart(2, "0")).join("");
  // (a page not served over https has no crypto.subtle)
  const { sha256 } = await import("./sampler/sync");
  return sha256(new Uint8Array(bytes));
}

// (the session is looked up when a sound is first fetched, not when this is loaded: score playback's tests load it)
let ways: Ways = { fetch: async (path) => (await import("./client.svelte")).api.request("GET", path), digest };

/** The offline copy's way for what is got ahead, and for tests all of them. */
export function setWays(w: Partial<Ways>): void { ways = { ...ways, ...w }; }

// ------------------------------------------------------------------ kept

let opened: Promise<IDBDatabase | null> | null = null;
function db(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return Promise.resolve(null);
  return (opened ??= new Promise((done) => {
    const ask = indexedDB.open(DB, 1);
    ask.onupgradeneeded = () => ask.result.createObjectStore(FILES);
    ask.onsuccess = () => done(ask.result);
    // a device that will not keep them still plays them, fetched each time it starts
    ask.onerror = () => { opened = null; done(null); };
  }));
}
const asked = <T>(r: IDBRequest<T>): Promise<T> => new Promise((done, fail) => { r.onsuccess = () => done(r.result); r.onerror = () => fail(r.error); });

async function inDatabase(sha: string): Promise<ArrayBuffer | null> {
  const d = await db();
  if (!d) return null;
  try {
    const blob = await asked(d.transaction(FILES).objectStore(FILES).get(sha)) as Blob | undefined;
    return blob ? await blob.arrayBuffer() : null;
  } catch { return null; }
}

/** The same sounds in the app's own files (`offline/safe.ts`): none in a browser. */
const twin = () => twinOf("sounds", async () => ({
  all: async () => new Map([...await keptShas()].map((sha) => [sha, ""])),
  read: async (sha) => {
    const bytes = await inDatabase(sha);
    return bytes && { stamp: "", head: { k: sha }, body: async () => bytes };
  },
}));
/** The copy of them is made from now on (`offline/link.svelte.ts`). */
export function copySounds(): void { twin(); }

async function kept(sha: string): Promise<ArrayBuffer | null> {
  const here = await inDatabase(sha);
  if (here) return here;
  // Lost from the database: there in the files, and put back.
  const rec = await twin()?.read(sha).catch(() => null);
  if (!rec?.body.length || (await ways.digest(rec.body.buffer as ArrayBuffer)) !== sha) return null;
  await keep(sha, rec.body.buffer as ArrayBuffer);
  return rec.body.buffer as ArrayBuffer;
}

async function keep(sha: string, bytes: ArrayBuffer): Promise<void> {
  const d = await db();
  if (!d) return;
  try {
    // a Blob: kept on disk, not held in memory with the database
    await asked(d.transaction(FILES, "readwrite").objectStore(FILES).put(new Blob([bytes], { type: "audio/flac" }), sha));
    twin()?.note(sha);
  } catch { /* the device is full: played this time, fetched again next */ }
}

/** The shas of every sound kept on this device. */
export async function keptShas(): Promise<Set<string>> {
  const d = await db();
  if (!d) return new Set();
  try { return new Set((await asked(d.transaction(FILES).objectStore(FILES).getAllKeys())).map(String)); } catch { return new Set(); }
}

/** Let go of some kept sounds (to free room: Settings, `soundpacks`). */
export async function forget(shas: Iterable<string>): Promise<number> {
  const d = await db();
  if (!d) return 0;
  let n = 0;
  for (const sha of shas) { try { await asked(d.transaction(FILES, "readwrite").objectStore(FILES).delete(sha)); twin()?.gone(sha); n++; } catch { /* next time */ } }
  return n;
}

/** Let go of kept sounds the app's index no longer names (made again since). */
export async function forgetOthers(current: Set<string>): Promise<number> {
  const d = await db();
  if (!d) return 0;
  const old = [...await keptShas()].filter((sha) => !current.has(sha));
  for (const sha of old) { try { await asked(d.transaction(FILES, "readwrite").objectStore(FILES).delete(sha)); twin()?.gone(sha); } catch { /* next time */ } }
  return old.length;
}

// --------------------------------------------------------------- fetched

const coming = new Map<string, Promise<ArrayBuffer | null>>();
const fetching = new Map<string, Fetching>();
const listeners = new Set<(now: Fetching[]) => void>();
const told = () => { const now = [...fetching.values()]; for (const l of listeners) l(now); };

/** Be told of every sound on its way, as it comes.  Returns a function that stops it. */
export function onFetching(listener: (now: Fetching[]) => void): () => void {
  listeners.add(listener);
  listener([...fetching.values()]);
  return () => listeners.delete(listener);
}

/** Why the last sound that could not be had was not had, by its name. */
export const failed = new Map<string, string>();

/** A sound's file: kept here, or fetched, checked and kept.  Null where it
 *  cannot be had (no network, not on the server, not what its sum says); the
 *  player has a stand-in. */
export function soundBytes(key: string, sha: string, total = 0, ahead = false): Promise<ArrayBuffer | null> {
  if (!HEX.test(sha)) { failed.set(key, "The app's list of sounds does not name this one."); return Promise.resolve(null); }
  let on = coming.get(sha);
  if (!on) {
    on = (async () => (await kept(sha)) ?? (await fetched(key, sha, total, (ahead && ways.ahead) || ways.fetch)))().finally(() => coming.delete(sha));
    coming.set(sha, on);
  }
  return on;
}

async function fetched(key: string, sha: string, total: number, way: Ways["fetch"]): Promise<ArrayBuffer | null> {
  const now: Fetching = { key, sha, got: 0, total };
  fetching.set(sha, now);
  told();
  try {
    const answer = await way(`/api/sounds/builtin/${sha}`);
    if (!answer.ok) { failed.set(key, answer.status === 404 ? "It is not on the server yet." : `The server answered ${answer.status}.`); return null; }
    now.total = Number(answer.headers.get("Content-Length")) || total;
    const bytes = await read(answer, (got) => { now.got = got; told(); });
    if ((await ways.digest(bytes)) !== sha) { failed.set(key, "What came was not the sound asked for."); return null; }
    failed.delete(key);
    await keep(sha, bytes);
    return bytes;
  } catch (error) {
    failed.set(key, (error as Error).message || "The server could not be reached.");
    return null;
  } finally {
    fetching.delete(sha);
    told();
  }
}

/** A response's body whole, saying how much has come at most ten times a second. */
async function read(answer: Response, said: (got: number) => void): Promise<ArrayBuffer> {
  const reader = answer.body?.getReader();
  if (!reader) return answer.arrayBuffer();
  const parts: Uint8Array[] = [];
  let got = 0, last = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value);
    got += value.byteLength;
    if (Date.now() - last > 100) { last = Date.now(); said(got); }
  }
  const whole = new Uint8Array(got);
  let at = 0;
  for (const p of parts) { whole.set(p, at); at += p.byteLength; }
  return whole.buffer;
}

/** Sounds fetched ahead and kept, one at a time, each after `turn` says the
 *  owner is not waiting for anything (the offline copy's way).  Returns
 *  whether every one is here now. */
export async function keepAhead(wanted: { key: string; sha: string; bytes?: number }[], turn: () => Promise<void>, stop: () => boolean): Promise<boolean> {
  const here = await keptShas();
  let whole = true;
  for (const one of wanted) {
    if (stop()) return false;
    if (here.has(one.sha)) continue;
    await turn();
    if (stop()) return false;
    if (!(await soundBytes(one.key, one.sha, one.bytes ?? 0, true))) whole = false;
  }
  return whole;
}

/** For tests: forget the database opened and what is on its way. */
export function forgetOpened(): void { opened = null; coming.clear(); fetching.clear(); failed.clear(); }
