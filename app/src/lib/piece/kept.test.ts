import { describe, expect, it } from "vitest";
import type { Preview } from "../editor";
import { KEPT_BYTES, keptStore, memoryStore, pageKey, renewed, stateKey, storeOn, type Shelf } from "./kept";

const page = (n: number, svg = `<svg data-page="${n}"/>`): Preview => ({
  pages: 3, page: n, svg, bars: [], measures: 30, parts: ["P1"], numbers: [], origins: [], flags: [], said: [],
  through: n * 10, names: [], shorts: [], select: [], scan_pages: [], starts: [0, 10, 20],
});
const bytes = (p: Preview) => JSON.stringify(p).length;

describe("the drawings kept on the device", () => {
  it("are named by the state, the print and the page", () => {
    expect(pageKey("v1", "page", 3)).toBe("v1|page|3");
    expect(pageKey("v1+0a1b2c3d", "large?rests=open", 1)).toBe("v1+0a1b2c3d|large?rests=open|1");
  });
  it("name a state by its version alone with nothing unsent, and by a hash of what is unsent otherwise", () => {
    const op = { op: "move", part: "P1", measure: 1, notes: [0], steps: 1 };
    expect(stateKey("v1", [])).toBe("v1");
    const one = stateKey("v1", [op]);
    expect(one).toMatch(/^v1\+[0-9a-f]{8}$/);
    expect(stateKey("v1", [op])).toBe(one);                       // the same edits, the same name
    expect(stateKey("v1", [op, op])).not.toBe(one);
    expect(stateKey("v1", [{ ...op, steps: 2 }])).not.toBe(one);
  });
  it("give back what was put, and nothing for what was not", async () => {
    const kept = memoryStore();
    await kept.put(pageKey("v1", "page", 1), page(1));
    expect((await kept.get(pageKey("v1", "page", 1)))?.svg).toBe(page(1).svg);
    expect(await kept.get(pageKey("v1", "page", 2))).toBeNull();
    expect(await kept.size()).toBe(bytes(page(1)));
  });
  it("the kept store lets the oldest page go past its size", async () => {
    const one = bytes(page(1));
    const kept = memoryStore(one * 2 + 1);                        // room for two pages
    await kept.put("v|page|1", page(1));
    await kept.put("v|page|2", page(2));
    await kept.put("v|page|3", page(3));
    expect(await kept.get("v|page|1")).toBeNull();
    expect((await kept.get("v|page|3"))?.page).toBe(3);
    expect(await kept.size()).toBeLessThanOrEqual(one * 2 + 1);
  });
  it("lets go the page read longest ago, not the one put first", async () => {
    const kept = memoryStore(bytes(page(1)) * 2 + 1);
    await kept.put("v|page|1", page(1));
    await kept.put("v|page|2", page(2));
    await kept.get("v|page|1");                                   // read again: now the newer
    await kept.put("v|page|3", page(3));
    expect(await kept.get("v|page|2")).toBeNull();
    expect(await kept.get("v|page|1")).not.toBeNull();
  });
  it("is sixty-four megabytes at most", () => {
    expect(KEPT_BYTES).toBe(64 * 1024 * 1024);
  });
  it("renames a state's pages and leaves another state's alone", async () => {
    const kept = memoryStore();
    await kept.put("v1+abc|page|1", page(1));
    await kept.put("v1+abc|page|2", page(2));
    await kept.put("v1+abcd|page|1", page(1, "<svg other/>"));
    await kept.rename("v1+abc|", "v2|");
    expect((await kept.get("v2|page|1"))?.svg).toBe(page(1).svg);
    expect((await kept.get("v2|page|2"))?.svg).toBe(page(2).svg);
    expect(await kept.get("v1+abc|page|1")).toBeNull();
    expect((await kept.get("v1+abcd|page|1"))?.svg).toBe("<svg other/>");
    expect(await kept.size()).toBe(bytes(page(1)) + bytes(page(2)) + bytes(page(1, "<svg other/>")));
  });
  it("is kept in memory where the device has no IndexedDB", async () => {
    // vitest's environment has none: the same store, for this visit only
    const kept = await keptStore("sheeets-drawings-test");
    await kept.put("v|page|1", page(1));
    expect((await kept.get("v|page|1"))?.page).toBe(1);
  });
});

// A page was kept by its version, print and number and nothing else, so a
// deploy that drew differently (rests as a bar with a number, LAYOUT 15) went
// on showing the pages drawn before it on a device that had them.
describe("the drawings kept from another drawing code", () => {
  const memo = () => { const m = new Map<string, string>(); return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) }; };

  it("are let go when the code draws differently, and kept while it draws the same", async () => {
    const store = memoryStore(), said = memo();
    await store.put(pageKey("v1", "page", 1), page(1));
    expect(await renewed(store, "15.9", said)).toBe(true);        // nothing said yet: drawn by code from before
    expect(await store.get(pageKey("v1", "page", 1))).toBeNull();
    await store.put(pageKey("v1", "page", 1), page(1));
    expect(await renewed(store, "15.9", said)).toBe(false);
    expect(await store.get(pageKey("v1", "page", 1))).not.toBeNull();
    expect(await renewed(store, "16.9", said)).toBe(true);
    expect(await store.size()).toBe(0);
  });
});

describe("a store that runs out of room (fix round 1)", () => {
  it("lets the old pages go before it writes the new one, and a write refused leaves it working", async () => {
    // IndexedDB refuses a write past the device's quota: the drop has to come first, or it never runs
    const pages = new Map<string, Preview>(), done: string[] = [];
    const room = 2;
    const shelf: Shelf = {
      metas: new Map(),
      async page(key) { return pages.get(key) ?? null; },
      async write(key, p) {
        if (!p) return;
        if (pages.size >= room) { done.push(`refused ${key}`); throw new DOMException("full", "QuotaExceededError"); }
        pages.set(key, p); done.push(`wrote ${key}`);
      },
      async drop(keys) { for (const k of keys) { pages.delete(k); done.push(`dropped ${k}`); } },
    };
    const kept = storeOn(shelf, bytes(page(1)) * 2 + 1);
    await kept.put("v|page|1", page(1));
    await kept.put("v|page|2", page(2));
    await kept.put("v|page|3", page(3));
    expect(done.slice(-2)).toEqual(["dropped v|page|1", "wrote v|page|3"]);
    // a write refused all the same: said, and not counted as kept
    pages.set("x", page(9)); pages.set("y", page(9));
    await expect(kept.put("v|page|4", page(4))).rejects.toThrow();
    expect(shelf.metas.has("v|page|4")).toBe(false);
    pages.delete("x"); pages.delete("y");
    await kept.put("v|page|5", page(5));
    expect((await kept.get("v|page|5"))?.page).toBe(5);
  });
});
