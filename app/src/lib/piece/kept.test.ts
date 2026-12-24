import { spanIn } from "./spans";
import { describe, expect, it } from "vitest";
import type { Preview } from "../editor";
import { KEPT_BYTES, keptStore, memoryStore, pageKey, renewed, stateKey, storeOn, withFiles, type Body, type Shelf } from "./kept";
import { packed } from "./packing";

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
  it("is two hundred and fifty-six megabytes at most", () => {
    expect(KEPT_BYTES).toBe(256 * 1024 * 1024);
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
    const pages = new Map<string, Body>(), done: string[] = [];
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

describe("pages kept ahead, before anybody has opened them", () => {
  const text = (n: number) => JSON.stringify(page(n)), one = text(1).length;

  it("are read as any page is", async () => {
    const kept = memoryStore();
    expect(await kept.putText("v|page|1", text(1), { spare: true })).toBe(true);
    expect(kept.has("v|page|1") && !kept.has("v|page|2")).toBe(true);
    expect(await kept.get("v|page|1")).toEqual(page(1));
  });
  it("push nothing out: with no room they are refused", async () => {
    const kept = memoryStore(one * 2 + 1);
    await kept.put("v|page|1", page(1));
    await kept.put("v|page|2", page(2));
    expect(await kept.putText("w|page|1", text(1), { spare: true })).toBe(false);
    expect([kept.has("v|page|1"), kept.has("v|page|2"), kept.has("w|page|1")]).toEqual([true, true, false]);
  });
  it("go before a page somebody has read, and once read are as any other", async () => {
    const kept = memoryStore(one * 3 + 2);
    await kept.put("v|page|1", page(1));
    await kept.putText("w|page|1", text(1), { spare: true });
    await kept.putText("w|page|2", text(2), { spare: true });
    await kept.get("w|page|1");
    await kept.put("v|page|2", page(2));                         // one has to go: the one nobody read
    expect([kept.has("v|page|1"), kept.has("w|page|1"), kept.has("w|page|2")]).toEqual([true, true, false]);
    await kept.tidy(() => false);                                 // not wanted ahead any more
    expect(kept.has("w|page|1")).toBe(true);                      // but it was read
  });
  it("are let go by name, and those no longer wanted together", async () => {
    const kept = memoryStore();
    for (const k of ["v|page|1", "v|page|2", "vv|page|1"]) await kept.putText(k, text(1), { spare: true });
    await kept.forget("v|page|");
    expect([kept.has("v|page|1"), kept.has("v|page|2"), kept.has("vv|page|1")]).toEqual([false, false, true]);
    await kept.tidy((k) => k !== "vv|page|1");
    expect(await kept.size()).toBe(0);
  });
  it("stay when the device's editor turns out to draw as the server that drew them", async () => {
    const m = new Map<string, string>(), memo = { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) };
    const kept = memoryStore();
    await kept.putText("v|page|1", text(1), { spare: true, by: "16.9" });
    await kept.putText("v|page|2", text(2), { spare: true, by: "15.9" });
    await kept.put("v|page|3", page(3));                          // drawn here, by the code from before
    expect(await renewed(kept, "16.9", memo)).toBe(true);
    expect([1, 2, 3].map((n) => kept.has(`v|page|${n}`))).toEqual([true, false, false]);
  });
  it("lie packed where the device can pack, and are counted packed", async () => {
    const pages = new Map<string, Body>();
    const shelf: Shelf = { metas: new Map(), async page(k) { return pages.get(k) ?? null; }, async write(k, p) { if (p) pages.set(k, p); },
      async drop(keys) { for (const k of keys) pages.delete(k); }, pack: packed };
    const kept = storeOn(shelf, KEPT_BYTES), long = page(1, `<svg>${"<use/>".repeat(5000)}</svg>`);
    await kept.put("v|page|1", long);
    await kept.putText("v|page|2", JSON.stringify(long));
    expect(await kept.size()).toBeLessThan(bytes(long) / 10);
    expect([await kept.get("v|page|1"), await kept.get("v|page|2")]).toEqual([long, long]);
  });
});

describe("which bars a page kept holds", () => {
  it("is read from its text without the drawing in it, whatever the drawing says", () => {
    const page = { page: 2, pages: 3, starts: [0, 7, 15], origins: Array.from({ length: 20 }, (_, k) => k), svg: '<svg data-x="{&quot;starts&quot;:[9]}" y=\'"starts":[1]\'/>' };
    expect(spanIn(JSON.stringify(page))).toBe("7-15");
    expect(spanIn(JSON.stringify({ ...page, page: 3 }))).toBe("15-20");
    expect(spanIn("{}")).toBe("");
  });
});

describe("pages lost from the database that the app's own files have", () => {
  function shelf() {
    const pages = new Map<string, Body>(), writes: string[] = [];
    const plain: Shelf = {
      metas: new Map(),
      async page(key) { return pages.get(key) ?? null; },
      async write(key, body) { if (body) { pages.set(key, body); writes.push(key); } },
      async drop(keys) { for (const k of keys) pages.delete(k); },
    };
    return { plain, pages, writes };
  }
  const heads = [1, 2, 3].map((n) => ({ k: `v|p|${n}`, meta: { bytes: 10, read: n, id: `id${n}` } }));

  it("are known at once and read when asked for, before any was put back", async () => {
    const { plain, pages } = shelf(), asked: string[] = [];
    const store = storeOn(withFiles(plain, heads, async (k) => { asked.push(k); return page(Number(k.at(-1))); }), 1e6);
    expect(store.has("v|p|1")).toBe(true);
    expect(store.idOf("v|p|1")).toBeNull();                       // the picture worker cannot read it yet
    expect((await store.get("v|p|1"))?.page).toBe(1);
    expect(asked).toEqual(["v|p|1"]);
    expect(store.idOf("v|p|1")).toBe("id1");
    expect(pages.has("v|p|1")).toBe(true);
    expect(store.allIds()).toEqual(["id1", "id2", "id3"]);
  });
  it("are put back, the one read last first, each once", async () => {
    const { plain, writes } = shelf(), files = withFiles(plain, heads, async (k) => page(Number(k.at(-1))));
    const store = storeOn(files, 1e6);
    await Promise.all([files.refill(), store.get("v|p|3")]);
    expect(writes).toEqual(["v|p|3", "v|p|2", "v|p|1"]);
  });
  it("one let go of while it was read does not come back, and one drawn anew is not overwritten", async () => {
    const { plain, pages } = shelf(), go: (() => void)[] = [];
    const files = withFiles(plain, heads, (k) => new Promise((ok) => go.push(() => ok(page(Number(k.at(-1)))))));
    const store = storeOn(files, 1e6), filling = files.refill();   // (the third is being read)
    const gone = store.forget("v|p|3"), anew = store.put("v|p|2", page(2, "<svg>new</svg>"));
    go.shift()!();
    await Promise.all([gone, anew]);
    await new Promise((r) => setTimeout(r));
    for (const g of go.splice(0)) g();
    await filling;
    expect(pages.has("v|p|3")).toBe(false);
    expect((await store.get("v|p|2"))?.svg).toBe("<svg>new</svg>");
    expect(pages.has("v|p|1")).toBe(true);
  });
  it("one the files cannot give after all is drawn again", async () => {
    const { plain } = shelf(), store = storeOn(withFiles(plain, heads, async () => null), 1e6);
    expect(await store.get("v|p|1")).toBeNull();
    expect(store.has("v|p|1")).toBe(false);
  });
});
