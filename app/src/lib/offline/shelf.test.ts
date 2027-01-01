// @vitest-environment node
// The database's opening, as Chromium does it.  Where there is none yet the request already says "done" and hands out
// a connection while `public/early.js` is letting go of what it began: taken then, it is refused everything after, and
// 80 of 240 starts after a loss had no library (qa, 2027-01-01).
import { readFileSync } from "node:fs";
import { afterEach, expect, it } from "vitest";
import { openShelf } from "./shelf";

type Handler = ((e: unknown) => void) | null;
const g = globalThis as Record<string, unknown>;
const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms));

/** As much of IndexedDB as opening asks: one database with one version, its events each a task of its own. */
function database(there: boolean, slow = 20) {
  const stores = new Map<string, Map<unknown, unknown>>();
  let made = there, opens = 0;
  if (there) for (const s of ["answers", "listed", "queue", "marks", "pending", "facts"]) stores.set(s, new Map([["k", s]]));
  const connection = () => {
    const db = { dying: false, closed: false, close() { this.closed = true; }, createObjectStore: (s: string) => { stores.set(s, new Map()); },
      transaction(s: string) {
        if (db.dying) throw new Error("A version change transaction is running.");
        return { objectStore: () => ({ get: (k: unknown) => { const r: Record<string, unknown> = {}; setTimeout(() => { r.result = stores.get(s)!.get(k); (r.onsuccess as Handler)?.({}); }); return r; } }) };
      } };
    return db;
  };
  let line: Promise<unknown> = Promise.resolve();
  const open = () => {
    opens++;
    const r: Record<string, unknown> = { readyState: "pending", result: undefined, transaction: null };
    line = line.then(async () => {
      await tick();
      const db = connection();
      if (made) { r.readyState = "done"; r.result = db; (r.onsuccess as Handler)?.({}); return; }
      let cut = false;
      Object.assign(r, { readyState: "done", result: db, transaction: { abort: () => { cut = true; } } });
      db.dying = true;
      (r.onupgradeneeded as Handler)?.({});
      await tick(slow);
      r.transaction = null;
      if (cut) { stores.clear(); await tick(slow); r.result = undefined; r.error = new Error("aborted"); (r.onerror as Handler)?.({}); return; }
      db.dying = false; made = true;
      (r.onsuccess as Handler)?.({});
    });
    return r;
  };
  return { indexedDB: { open }, get opens() { return opens; } };
}
/** `public/early.js` as the page runs it. */
function early() { new Function("window", "indexedDB", readFileSync(new URL("../../../public/early.js", import.meta.url), "utf8"))(g, g.indexedDB); }

afterEach(() => { for (const k of ["indexedDB", "__TAURI_INTERNALS__", "__shelf", "__safe"]) delete g[k]; });

it("where there is no database one is made and answers, however far the early opening had come", async () => {
  for (const after of [0, 5, 10, 25, 35, 50, 80]) {
    const world = database(false);
    Object.assign(g, { indexedDB: world.indexedDB, __TAURI_INTERNALS__: { invoke: async () => [] } });
    early();
    await tick(after);
    const shelf = await openShelf();
    await expect(shelf.get("facts", "k"), `taken ${after} ms after`).resolves.toBeUndefined();
  }
});

it("a database that is there is opened once, by the early opening", async () => {
  for (const after of [0, 30]) {
    const world = database(true);
    Object.assign(g, { indexedDB: world.indexedDB, __TAURI_INTERNALS__: { invoke: async () => [] } });
    early();
    await tick(after);
    expect(await (await openShelf()).get("facts", "k")).toBe("facts");
    expect(world.opens).toBe(1);
  }
});

it("a database that never answers is not waited for for ever", async () => {
  g.indexedDB = { open: () => ({}) };
  await expect(openShelf("sheeets", 30)).rejects.toThrow(/did not answer/);
});
