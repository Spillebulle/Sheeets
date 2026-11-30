import { describe, expect, it } from "vitest";
import { Markings, type Keeper, type Kept, type Op, type Pulled } from "./markstore";
import type { Stamp } from "./marks";

const mark = (id: string): Stamp => ({ id, kind: "stamp", layer: "mine", colour: "red", stamp: "breath", size: 1,
  anchor: { surface: "scan", page: 1, x: 0.5, y: 0.5 } });

function memory(): Keeper & { kept: Record<string, Kept> } {
  const kept: Record<string, Kept> = {};
  return { kept, load: (p) => structuredClone(kept[p] ?? { pending: [], refused: [] }), save: (p, k) => { kept[p] = structuredClone(k); } };
}

/** A server that keeps what it is sent, the way the real one does. */
function server() {
  const rows = new Map<string, { m: Stamp; removed: boolean }>();
  const log: { seq: number; op: "add" | "remove"; id: string }[] = [];
  const send = async (ops: Op[], after: number): Promise<Pulled> => {
    for (const op of ops) {
      if (op.op === "add" && !rows.has(op.annotation.id)) {
        rows.set(op.annotation.id, { m: op.annotation as Stamp, removed: false });
        log.push({ seq: log.length + 1, op: "add", id: op.annotation.id });
      } else if (op.op === "remove" && rows.get(op.id)?.removed === false) {
        rows.get(op.id)!.removed = true;
        log.push({ seq: log.length + 1, op: "remove", id: op.id });
      }
    }
    const since = log.filter((l) => l.seq > after);
    return {
      cursor: log.length,
      added: since.filter((l) => l.op === "add" && !rows.get(l.id)!.removed).map((l) => rows.get(l.id)!.m),
      removed: since.filter((l) => l.op === "remove").map((l) => l.id),
    };
  };
  return { rows, send, live: () => [...rows.values()].filter((r) => !r.removed).map((r) => r.m.id).sort() };
}

const ids = (m: Markings) => [...m.live.keys()].sort();

describe("the markings of a piece on this device", () => {
  it("are on the page at once and reach the server on a sync", async () => {
    const remote = server(), store = new Markings("p", memory());
    store.act({ added: [mark("a"), mark("b")], removed: [] });
    expect(ids(store)).toEqual(["a", "b"]);
    expect(remote.live()).toEqual([]);
    await store.sync(remote.send);
    expect(remote.live()).toEqual(["a", "b"]);
    expect(store.pending).toEqual([]);
    expect(store.cursor).toBe(2);
  });

  it("drawn with no network wait in storage and go when it is back", async () => {
    const keeper = memory(), remote = server();
    const offline = async () => { throw Object.assign(new Error("The server could not be reached."), { status: 0 }); };
    const store = new Markings("p", keeper);
    store.act({ added: [mark("a")], removed: [] });
    await store.sync(offline);
    expect(store.trouble).toContain("1 change waiting");
    expect(keeper.kept.p.pending).toHaveLength(1);
    // the tab is closed and opened again: the marking is still on the page, and still waiting
    const again = new Markings("p", keeper);
    expect(ids(again)).toEqual(["a"]);
    await again.sync(remote.send);
    expect(remote.live()).toEqual(["a"]);
    expect(again.trouble).toBe("");
    expect(keeper.kept.p).toEqual({ pending: [], refused: [] });
  });

  it("sent twice because the answer was lost are kept once", async () => {
    const remote = server(), store = new Markings("p", memory());
    store.act({ added: [mark("a")], removed: [] });
    let lose = true;
    const flaky = async (ops: Op[], after: number) => {
      const answer = await remote.send(ops, after);
      if (lose) { lose = false; throw Object.assign(new Error("dropped"), { status: 0 }); }
      return answer;
    };
    await store.sync(flaky);
    await store.sync(flaky);
    expect(remote.live()).toEqual(["a"]);
    expect(ids(store)).toEqual(["a"]);
  });

  it("refused by the server are set aside, not thrown away, and the rest go", async () => {
    const keeper = memory(), remote = server(), store = new Markings("p", keeper);
    store.act({ added: [mark("bad")], removed: [] });
    await store.sync(async () => { throw Object.assign(new Error("A marking names its layer."), { status: 422 }); });
    expect(store.refused).toHaveLength(1);
    expect(keeper.kept.p.refused).toHaveLength(1);
    expect(store.trouble).toContain("refused");
    store.act({ added: [mark("good")], removed: [] });
    await store.sync(remote.send);
    expect(remote.live()).toEqual(["good"]);
  });

  it("take in what another device did, and keep what is still waiting here", async () => {
    const remote = server(), tablet = new Markings("p", memory()), laptop = new Markings("p", memory());
    tablet.act({ added: [mark("a"), mark("b")], removed: [] });
    await tablet.sync(remote.send);
    await laptop.sync(remote.send);
    expect(ids(laptop)).toEqual(["a", "b"]);
    laptop.act({ added: [mark("c")], removed: [mark("a")] });
    tablet.act({ added: [mark("d")], removed: [] });
    await laptop.sync(remote.send);
    await tablet.sync(remote.send);
    await laptop.sync(remote.send);
    expect(ids(tablet)).toEqual(["b", "c", "d"]);
    expect(ids(laptop)).toEqual(["b", "c", "d"]);
    expect(remote.live()).toEqual(["b", "c", "d"]);
  });

  it("removed on two devices at once are removed once and nothing breaks", async () => {
    const remote = server(), one = new Markings("p", memory()), two = new Markings("p", memory());
    one.act({ added: [mark("a")], removed: [] });
    await one.sync(remote.send);
    await two.sync(remote.send);
    one.act({ added: [], removed: [mark("a")] });
    two.act({ added: [], removed: [mark("a")] });
    await one.sync(remote.send);
    await two.sync(remote.send);
    expect(remote.live()).toEqual([]);
    expect(ids(one)).toEqual([]);
    expect(ids(two)).toEqual([]);
  });
});

describe("undo and redo", () => {
  it("take a drawn marking off and put it back as a new one", async () => {
    const remote = server(), store = new Markings("p", memory());
    store.act({ added: [mark("a")], removed: [] });
    expect(store.canUndo).toBe(true);
    store.undo();
    expect(ids(store)).toEqual([]);
    expect(store.canRedo).toBe(true);
    store.redo();
    expect(store.live.size).toBe(1);
    expect(ids(store)).not.toEqual(["a"]);        // a removed id is never used again
    store.undo();
    expect(store.live.size).toBe(0);
    store.redo();
    await store.sync(remote.send);
    expect(remote.live()).toHaveLength(1);
    expect(store.live.has(remote.live()[0])).toBe(true);
  });

  it("bring back what an eraser or a clear took off, as one step", () => {
    const store = new Markings("p", memory());
    store.act({ added: [mark("a"), mark("b"), mark("c")], removed: [] });
    store.act({ added: [], removed: [mark("a"), mark("b")] });
    expect(ids(store)).toEqual(["c"]);
    store.undo();
    expect(store.live.size).toBe(3);
    store.redo();
    expect(ids(store)).toEqual(["c"]);
  });

  it("undo a move as a move back", () => {
    const store = new Markings("p", memory());
    store.act({ added: [mark("a")], removed: [] });
    store.act({ added: [{ ...mark("a2"), anchor: { surface: "scan", page: 1, x: 0.9, y: 0.9 } }], removed: [mark("a")] });
    expect(ids(store)).toEqual(["a2"]);
    store.undo();
    expect(store.live.size).toBe(1);
    expect([...store.live.values()][0].anchor).toEqual({ surface: "scan", page: 1, x: 0.5, y: 0.5 });
  });

  it("undo all the way back through a move, and redo all the way forward", () => {
    const store = new Markings("p", memory());
    const moved = { ...mark("a2"), anchor: { surface: "scan" as const, page: 1, x: 0.9, y: 0.9 } };
    store.act({ added: [mark("a")], removed: [] });
    store.act({ added: [moved], removed: [mark("a")] });
    store.undo();
    store.undo();
    expect(store.live.size).toBe(0);          // the marking put back by the first undo is found by the second
    expect(store.canUndo).toBe(false);
    store.redo();
    expect([...store.live.values()].map((m) => m.anchor)).toEqual([mark("a").anchor]);
    store.redo();
    expect([...store.live.values()].map((m) => m.anchor)).toEqual([moved.anchor]);
    store.undo(); store.undo(); store.redo(); store.redo(); store.undo();
    expect([...store.live.values()].map((m) => m.anchor)).toEqual([mark("a").anchor]);
  });

  it("a new action forgets what could have been redone", () => {
    const store = new Markings("p", memory());
    store.act({ added: [mark("a")], removed: [] });
    store.undo();
    store.act({ added: [mark("b")], removed: [] });
    expect(store.canRedo).toBe(false);
    expect(store.redo()).toBeNull();
  });

  it("an action that changes nothing is not a step", () => {
    const store = new Markings("p", memory());
    store.act({ added: [], removed: [mark("never")] });
    expect(store.canUndo).toBe(false);
    expect(store.pending).toEqual([]);
  });
});
