// @vitest-environment node
import { describe, expect, it } from "vitest";
import type { Change } from "./changes";
import { guarded } from "./guard";
import { Local } from "./local";
import { memorySafe } from "./safe";
import { memoryShelf, type Shelf } from "./shelf";

const change = (what: string, extra: Partial<Change> = {}): Change => ({ method: "PUT", path: `/api/${what}`, json: { what }, what, tries: 0, ...extra });
const answer = (text: string) => ({ type: "application/json", pages: null, packed: false, body: new TextEncoder().encode(text).buffer as ArrayBuffer });
const text = (kept: unknown) => new TextDecoder().decode((kept as { body: ArrayBuffer }).body);
const keep = async (shelf: Shelf, path: string, body: string, at: number) => { await shelf.put("answers", path, answer(body)); await shelf.put("listed", path, { size: body.length, at }); };
const settle = () => new Promise((r) => setTimeout(r, 300));
const op = (id: string) => ({ op: "remove", id });

async function copied(shelf: Awaited<ReturnType<typeof guarded>>) { await shelf.copy.look(); while (await shelf.copy.step()); }

describe("what was said with no network", () => {
  it("is still in the queue, in its order, when the database comes up empty", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    for (const n of [1, 2, 11]) await one.shelf.put("queue", n, change(`n${n}`));
    await settle();
    const two = await guarded(memoryShelf(), safe);
    expect((await two.shelf.all<Change>("queue")).map(([k, c]) => [k, c.what])).toEqual([[1, "n1"], [2, "n2"], [11, "n11"]]);
  });
  it("brings an upload's file back byte for byte", async () => {
    const safe = memorySafe(), data = new Uint8Array(300_000).map((_, i) => i * 7).buffer as ArrayBuffer;
    const said = change("pieces", { json: undefined, form: [["title", "March"], ["files", { name: "a.pdf", type: "application/pdf", data }], ["files", { name: "b.pdf", type: "application/pdf", data: data.slice(0, 5) }]] });
    await (await guarded(memoryShelf(), safe)).shelf.put("queue", 1, said);
    await settle();
    const [, back] = (await (await guarded(memoryShelf(), safe)).shelf.first<Change>("queue"))!;
    expect(back.form).toEqual(said.form);
  });
  it("is not sent again once it was sent", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    await one.shelf.put("queue", 1, change("a"));
    await one.shelf.put("queue", 2, change("b"));
    await one.shelf.del("queue", 1);
    expect(await (await guarded(memoryShelf(), safe)).shelf.keys("queue")).toEqual([2]);
  });
  it("is there once where neither place was lost, start after start, tried again or not", async () => {
    const safe = memorySafe(), inner = memoryShelf(), one = await guarded(inner, safe);
    await one.shelf.put("queue", 1, change("a"));
    await one.shelf.put("queue", 1, change("a", { tries: 1 }));
    await one.shelf.put("pending", "p", { pending: [op("x")], refused: [] });
    await settle();
    for (let n = 0; n < 3; n++) {
      const again = await guarded(inner, safe);
      expect(again.said).toBe(0);
      expect(await again.shelf.keys("queue")).toEqual([1]);
    }
    expect(safe.held.get("said")!.size).toBe(2);
  });
  it("keeps both where a start that had lost it gave the same number to another", async () => {
    const safe = memorySafe();
    await (await guarded(memoryShelf(), safe)).shelf.put("queue", 1, change("first"));
    await settle();
    const other = memoryShelf();
    await other.put("queue", 1, change("second"));
    const got = await guarded(other, safe);
    expect((await got.shelf.all<Change>("queue")).map(([k, c]) => [k, c.what])).toEqual([[1, "second"], [2, "first"]]);
  });
  it("counts as said when the database refuses it and the files take it", async () => {
    const safe = memorySafe(), inner = memoryShelf(), broken: Shelf = { ...inner, put: async (s, k, v) => { if (s === "queue") throw new Error("closed"); return inner.put(s, k, v); } };
    await (await guarded(broken, safe)).shelf.put("queue", 1, change("a"));
    expect((await (await guarded(memoryShelf(), safe)).shelf.all("queue")).length).toBe(1);
  });
  it("fails where neither takes it", async () => {
    const safe = memorySafe(), inner = memoryShelf();
    safe.put = async () => { throw new Error("full"); };
    const both = await guarded({ ...inner, put: async (s, k, v) => { if (s === "queue") throw new Error("closed"); return inner.put(s, k, v); } }, safe);
    await expect(both.shelf.put("queue", 1, change("a"))).rejects.toThrow("closed");
  });
  it("works as before where the files cannot be used at all", async () => {
    const safe = memorySafe();
    for (const k of ["put", "get", "names", "heads", "drop", "clear"] as const) (safe as unknown as Record<string, unknown>)[k] = async () => { throw new Error("no"); };
    const { shelf } = await guarded(memoryShelf(), safe);
    await shelf.put("queue", 1, change("a"));
    await keep(shelf, "/api/pieces", "[]", 1);
    await shelf.del("queue", 1);
    expect(await shelf.keys("queue")).toEqual([]);
    expect(text(await shelf.get("answers", "/api/pieces"))).toBe("[]");
  });
  it("brings the markings not sent back, the newest of them", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    void one.shelf.put("pending", "p", { pending: [op("x")], refused: [] });
    await one.shelf.put("pending", "p", { pending: [op("x"), op("y")], refused: [] });
    await settle();
    expect(await (await guarded(memoryShelf(), safe)).shelf.get("pending", "p")).toEqual({ pending: [op("x"), op("y")], refused: [] });
    await one.shelf.del("pending", "p");
    expect(await (await guarded(memoryShelf(), safe)).shelf.keys("pending")).toEqual([]);
  });
  it("the last of a hundred quick strokes does not wait for those before it", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    let writes = 0;
    const put = safe.put;
    safe.put = async (...a) => { writes++; return put(...a); };
    const all = Array.from({ length: 100 }, (_, i) => op(`m${i}`));
    for (let n = 1; n <= 100; n++) void one.shelf.put("pending", "p", { pending: all.slice(0, n), refused: [] });
    await settle();
    expect(await (await guarded(memoryShelf(), safe)).shelf.get("pending", "p")).toEqual({ pending: all, refused: [] });
    expect(writes).toBeLessThan(4);
  });
  it("brings back what lies on a page whose bar is not known yet, and the saves made here", async () => {
    const safe = memorySafe(), kept = { pending: [], refused: [], loose: [{ m: { id: "ink" }, page: 2 }], links: [{ is: "v2", of: "v1", runs: [[0, 0, 3]] }] };
    await (await guarded(memoryShelf(), safe)).shelf.put("pending", "p", kept);
    await settle();
    expect(await (await guarded(memoryShelf(), safe)).shelf.get("pending", "p")).toEqual(kept);
  });
  it("is gone from both when somebody signs out, also what this start never saw", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    await one.shelf.put("queue", 1, change("a"));
    await settle();
    await safe.put("said", "unseen-1", { s: "queue", k: 9, v: change("z") });
    for (const s of ["answers", "listed", "marks", "queue", "pending", "facts"] as const) await one.shelf.clear(s);
    const next = await guarded(memoryShelf(), safe);
    expect([next.said, next.answers]).toEqual([0, 0]);
  });
});

describe("the library", () => {
  it("shows what was said since the files were copied", async () => {
    const safe = memorySafe(), away = async () => { throw new TypeError("no network"); };
    const start = async (inner: Shelf) => {
      const g = await guarded(inner, safe), local = new Local(g.shelf, away, () => "https://s", () => "token");
      await local.open();
      if (g.said || g.answers) await local.doneAgain();
      return { g, local };
    };
    const inner = memoryShelf();
    await keep(inner, "/api/setlists", "[]", 5);
    const one = await start(inner);
    await copied(one.g);
    const tell = (local: Local, method: string, path: string, json: unknown) => local.fetch(`https://s${path}`, { method, body: JSON.stringify(json) });
    await tell(one.local, "POST", "/api/setlists", { id: "l1", name: "Concert", items: [] });
    await tell(one.local, "PUT", "/api/setlists/l1", { name: "Spring concert" });
    await settle();
    for (const shelf of [memoryShelf(), memoryShelf()]) {
      const two = await start(shelf);
      expect((await (await two.local.fetch("https://s/api/setlists")).json() as { name: string }[]).map((l) => l.name)).toEqual(["Spring concert"]);
      expect(two.local.waiting).toBe(2);
    }
  });
  it("is there when the database comes up empty, read from the files until it is back", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    await keep(one.shelf, "/api/pieces", "[1]", 5);
    await keep(one.shelf, "/api/pieces/a", "{}", 6);
    await one.shelf.put("marks", "a", { live: [], cursor: 3, past: 1 });
    await copied(one);
    const inner = memoryShelf();
    let told = 0;
    const two = await guarded(inner, safe, () => { told++; });
    expect([two.answers, told]).toEqual([3, 1]);
    // (they may be a little old: the server is asked before they are trusted)
    expect(await two.shelf.get("listed", "/api/pieces")).toEqual({ size: 3, at: 5, doubt: true });
    expect(text(await two.shelf.get("answers", "/api/pieces"))).toBe("[1]");
    expect(await two.shelf.get("marks", "a")).toMatchObject({ cursor: 3 });
    while (await two.refill());
    expect((await inner.keys("answers")).length).toBe(2);
    expect(await inner.get("facts", "whole")).toBe("yes");
    expect((await guarded(inner, safe)).answers).toBe(0);
  });
  it("goes on being put back where the app was closed in the middle of it", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    for (const n of [1, 2, 3]) await keep(one.shelf, `/api/pieces/${n}`, `${n}`, n);
    await copied(one);
    const inner = memoryShelf(), two = await guarded(inner, safe);
    await two.refill();
    const three = await guarded(inner, safe);
    expect(three.answers).toBe(2);
    // The files are not let go of because the database lacks them.
    await copied(three);
    expect(safe.held.get("copy")!.size).toBe(3);
    for (const n of [1, 2, 3]) expect(text(await three.shelf.get("answers", `/api/pieces/${n}`))).toBe(`${n}`);
  });
  it("is not put over an answer newer than it", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    await keep(one.shelf, "/api/pieces", "old", 1);
    await copied(one);
    const two = await guarded(memoryShelf(), safe);
    await keep(two.shelf, "/api/pieces", "new", 2);
    while (await two.refill());
    expect(text(await two.shelf.get("answers", "/api/pieces"))).toBe("new");
    await copied(two);
    expect(safe.held.get("copy")!.size).toBe(1);
    expect(text(await (await guarded(memoryShelf(), safe)).shelf.get("answers", "/api/pieces"))).toBe("new");
  });
  it("an app from before the files copies what it has, and loses nothing by it", async () => {
    const safe = memorySafe(), inner = memoryShelf();
    await keep(inner, "/api/pieces", "[1]", 5);
    const one = await guarded(inner, safe);
    expect(one.answers).toBe(0);
    await copied(one);
    expect((await guarded(memoryShelf(), safe)).answers).toBe(1);
  });
  it("what was let go of does not come back", async () => {
    const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
    await keep(one.shelf, "/api/pieces/a", "a", 1);
    await keep(one.shelf, "/api/pieces/b", "b", 1);
    await copied(one);
    await one.shelf.del("answers", "/api/pieces/a");
    await one.shelf.del("listed", "/api/pieces/a");
    await settle();
    expect(await (await guarded(memoryShelf(), safe)).shelf.keys("listed")).toEqual(["/api/pieces/b"]);
  });
});
