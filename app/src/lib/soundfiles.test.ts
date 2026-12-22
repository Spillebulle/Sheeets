import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";
import { failed, forgetOpened, forgetOthers, keepAhead, keptShas, onFetching, setWays, soundBytes, type Fetching } from "./soundfiles";

// The app's own sounds, lossless, fetched the first time they are needed and
// kept (the owner, 2026-12-22: "On demand, kept").

const sha = (b: Uint8Array) => createHash("sha256").update(b).digest("hex");
const FILE = new Uint8Array(Array.from({ length: 5000 }, (_, k) => k % 251)), SUM = sha(FILE);

/** IndexedDB as far as `soundfiles.ts` uses it: one store, kept in a Map. */
export function fakeIndexedDB(store = new Map<string, Blob>()) {
  const later = <T>(value: () => T) => {
    const r = { onsuccess: null as null | (() => void), onerror: null, result: undefined as T | undefined };
    setTimeout(() => { r.result = value(); r.onsuccess?.(); });
    return r;
  };
  const objectStore = () => ({
    get: (k: string) => later(() => store.get(k)),
    put: (v: Blob, k: string) => later(() => { store.set(k, v); return k; }),
    delete: (k: string) => later(() => { store.delete(k); }),
    getAllKeys: () => later(() => [...store.keys()]),
  });
  const db = { createObjectStore() {}, transaction: () => ({ objectStore }) };
  return { store, open: () => { const r = { onupgradeneeded: null as null | (() => void), onsuccess: null as null | (() => void), onerror: null, result: db };
    setTimeout(() => { r.onupgradeneeded?.(); r.onsuccess?.(); }); return r; } };
}

function server(files: Record<string, Uint8Array>) {
  const asked: string[] = [];
  setWays({ fetch: async (path) => {
    asked.push(path);
    const f = files[path.split("/").pop()!];
    return f ? new Response(f.slice(), { headers: { "Content-Length": String(f.byteLength) } }) : new Response('{"detail":"not here"}', { status: 404 });
  } });
  return asked;
}

describe("the app's own sounds as files", () => {
  beforeEach(() => forgetOpened());
  afterEach(() => { vi.unstubAllGlobals(); forgetOpened(); });

  it("are fetched by their sum the first time, checked, kept, and read from the device after", async () => {
    const idb = fakeIndexedDB();
    vi.stubGlobal("indexedDB", idb);
    const asked = server({ [SUM]: FILE });
    const got = await soundBytes("piano", SUM);
    expect(new Uint8Array(got!)).toEqual(FILE);
    expect(asked).toEqual([`/api/sounds/builtin/${SUM}`]);
    expect([...await keptShas()]).toEqual([SUM]);
    forgetOpened();
    vi.stubGlobal("indexedDB", idb);
    expect(new Uint8Array((await soundBytes("piano", SUM))!)).toEqual(FILE);
    expect(asked.length).toBe(1);                    // no network the second time
  });

  it("are asked for once however many ask at once", async () => {
    const asked = server({ [SUM]: FILE });
    const [a, b] = await Promise.all([soundBytes("piano", SUM), soundBytes("piano", SUM)]);
    expect(a).toBe(b);
    expect(asked.length).toBe(1);
  });

  it("are refused when what came is not the sound named, and say why", async () => {
    server({ [SUM]: new Uint8Array([1, 2, 3]) });
    expect(await soundBytes("piano", SUM)).toBeNull();
    expect(failed.get("piano")).toBe("What came was not the sound asked for.");
    setWays({ fetch: async () => { throw new Error("This device is offline, and this needs the server."); } });
    expect(await soundBytes("gong", sha(new Uint8Array([9])))).toBeNull();
    expect(failed.get("gong")).toBe("This device is offline, and this needs the server.");
    expect(await soundBytes("x", "../../etc")).toBeNull();
  });

  it("say how far a download has come while it comes", async () => {
    server({ [SUM]: FILE });
    const seen: Fetching[][] = [];
    const stop = onFetching((now) => seen.push(now.map((f) => ({ ...f }))));
    await soundBytes("piano", SUM, 5000);
    stop();
    expect(seen[0]).toEqual([]);
    expect(seen.some((now) => now.length === 1 && now[0].key === "piano" && now[0].total === 5000)).toBe(true);
    expect(seen.at(-1)).toEqual([]);
  });

  it("are fetched ahead one at a time, each after the owner is idle, what is kept skipped", async () => {
    const idb = fakeIndexedDB();
    vi.stubGlobal("indexedDB", idb);
    const two = new Uint8Array([7, 7, 7]), asked = server({ [SUM]: FILE, [sha(two)]: two });
    await soundBytes("piano", SUM);
    const turns: string[] = [];
    const whole = await keepAhead([{ key: "piano", sha: SUM }, { key: "gong", sha: sha(two) }, { key: "none", sha: sha(new Uint8Array([1])) }],
      async () => { turns.push(`turn ${asked.length}`); }, () => false);
    expect(whole).toBe(false);                        // one is not on the server
    expect(turns).toEqual(["turn 1", "turn 2"]);      // the kept piano asked nothing
    expect(asked.length).toBe(3);
    expect(await keepAhead([{ key: "gong", sha: sha(two) }], async () => { throw new Error("asked"); }, () => false)).toBe(true);
    expect(await keepAhead([{ key: "none", sha: "ab" }], async () => {}, () => true)).toBe(false);
  });

  it("made again let go of the old files kept", async () => {
    const idb = fakeIndexedDB(new Map([["old", new Blob([])], [SUM, new Blob([])]]));
    vi.stubGlobal("indexedDB", idb);
    expect(await forgetOthers(new Set([SUM]))).toBe(1);
    expect([...idb.store.keys()]).toEqual([SUM]);
  });
});
