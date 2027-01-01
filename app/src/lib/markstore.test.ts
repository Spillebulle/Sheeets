import { describe, expect, it, vi } from "vitest";
import type { Action } from "./history";
import { Markings, marksSender, type Keeper, type Kept, type Op, type Pulled, type Said, type Seen } from "./markstore";
import type { Marking, Stamp } from "./marks";

const mark = (id: string): Stamp => ({ id, kind: "stamp", layer: "mine", colour: "red", stamp: "breath", size: 1,
  anchor: { surface: "scan", page: 1, x: 0.5, y: 0.5 } });
const onScore = (measure: number) => ({ surface: "score", version: "v", measure, staff: 1, fx: 0.5, sy: 0.5 }) as const;
const said = (label = "Stamp: breath mark"): Said => ({ kind: "stamp", label, surface: "scan", page: 1 });

function memory(): Keeper & { kept: Record<string, Kept> } {
  const kept: Record<string, Kept> = {};
  return { kept, load: (p) => structuredClone(kept[p] ?? { pending: [], refused: [] }), save: (p, k) => { kept[p] = structuredClone(k); } };
}

/** A server that keeps what it is sent, the way the real one does
 *  (`server/viewer.py`, `push` and `state`), for as many devices as ask. */
function server(page = 200) {
  const rows = new Map<string, { m: Marking; removed: boolean }>();
  const log: { seq: number; id: string }[] = [];
  const actions: (Omit<Action, "mine"> & { device: string; rev: number })[] = [];
  let rev = 0;
  const describe_ = (a: (typeof actions)[number], device: string): Action => {
    const { device: by, rev: _, ...rest } = a;
    return { ...structuredClone(rest), mine: by === device };
  };
  const held = (list: typeof actions) => {
    const out: Record<string, Marking> = {};
    for (const a of list) if (a.state !== "dropped") for (const id of [...a.added, ...a.removed]) if (rows.get(id)?.removed) out[id] = rows.get(id)!.m;
    return out;
  };
  const sender = (device: string) => async (ops: Op[], after: number, history: number): Promise<Pulled> => {
    for (const op of ops) {
      if (op.op === "add") {
        if (!rows.has(op.annotation.id)) { rows.set(op.annotation.id, { m: op.annotation, removed: false }); log.push({ seq: log.length + 1, id: op.annotation.id }); }
      } else if (op.op === "remove") {
        if (rows.get(op.id)?.removed === false) { rows.get(op.id)!.removed = true; log.push({ seq: log.length + 1, id: op.id }); }
      } else if (op.op === "restore") {
        if (rows.get(op.id)?.removed === true) { rows.get(op.id)!.removed = false; log.push({ seq: log.length + 1, id: op.id }); }
      } else if (op.op === "action") {
        if (!actions.some((a) => a.id === op.action.id)) {
          actions.push({ ...op.action, at: op.action.at ?? 0, seq: actions.length + 1, state: "done", device, rev: ++rev });
        }
      } else {
        const a = actions.find((x) => x.id === op.id);
        if (a && a.state !== "dropped" && a.state !== op.state) { a.state = op.state; a.rev = ++rev; }
      }
    }
    const touched = after <= 0 ? [...rows.keys()] : [...new Set(log.filter((l) => l.seq > after).map((l) => l.id))];
    let list = history <= 0 ? actions.filter((a) => a.state !== "dropped") : actions.filter((a) => a.rev > history);
    const more = history <= 0 ? list.length > page : undefined;
    if (history <= 0) list = list.slice(-page);
    return {
      cursor: log.length,
      added: touched.filter((id) => !rows.get(id)!.removed).map((id) => rows.get(id)!.m),
      removed: after <= 0 ? [] : touched.filter((id) => rows.get(id)!.removed),
      history: { cursor: rev, actions: list.map((a) => describe_(a, device)), held: held(list), ...(more === undefined ? {} : { more }) },
    };
  };
  const older = (device: string) => async (before: number) => {
    const list = actions.filter((a) => a.seq! < before && a.state !== "dropped");
    return { actions: list.slice(-page).map((a) => describe_(a, device)), held: held(list.slice(-page)), more: list.length > page };
  };
  return { rows, actions, send: sender("one"), sender, older, live: () => [...rows.values()].filter((r) => !r.removed).map((r) => r.m.id).sort() };
}

const ids = (m: Markings) => [...m.live.keys()].sort();
const labels = (m: Markings) => m.actions.map((a) => `${a.label}${a.state === "undone" ? " (undone)" : ""}`);

describe("the markings of a piece on this device", () => {
  it("are on the page at once and reach the server on a sync", async () => {
    const remote = server(), store = new Markings("p", memory());
    store.act({ added: [mark("a"), mark("b")], removed: [] }, said());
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
    store.act({ added: [mark("a")], removed: [] }, said());
    await store.sync(offline);
    expect(store.trouble).toContain("2 changes waiting");       // the marking, and its row of the history
    expect(keeper.kept.p.pending).toHaveLength(2);
    // the tab is closed and opened again: the marking is still on the page, and still waiting
    const again = new Markings("p", keeper);
    expect(ids(again)).toEqual(["a"]);
    expect(again.canUndo).toBe(true);
    await again.sync(remote.send);
    expect(remote.live()).toEqual(["a"]);
    expect(again.trouble).toBe("");
    expect(keeper.kept.p).toEqual({ pending: [], refused: [] });
  });

  it("sent twice because the answer was lost are kept once", async () => {
    const remote = server(), store = new Markings("p", memory());
    store.act({ added: [mark("a")], removed: [] }, said());
    let lose = true;
    const flaky = async (ops: Op[], after: number, history: number) => {
      const answer = await remote.send(ops, after, history);
      if (lose) { lose = false; throw Object.assign(new Error("dropped"), { status: 0 }); }
      return answer;
    };
    await store.sync(flaky);
    await store.sync(flaky);
    expect(remote.live()).toEqual(["a"]);
    expect(ids(store)).toEqual(["a"]);
    expect(remote.actions).toHaveLength(1);
    expect(store.actions).toHaveLength(1);
  });

  it("refused by the server are set aside, not thrown away, and the rest go", async () => {
    const keeper = memory(), remote = server(), store = new Markings("p", keeper);
    store.act({ added: [mark("bad")], removed: [] }, said());
    await store.sync(async () => { throw Object.assign(new Error("A marking names its layer."), { status: 422 }); });
    expect(store.refused).toHaveLength(2);
    expect(keeper.kept.p.refused).toHaveLength(2);
    expect(store.trouble).toContain("refused");
    store.act({ added: [mark("good")], removed: [] }, said());
    await store.sync(remote.send);
    expect(remote.live()).toEqual(["good"]);
  });

  it("take in what another device did, and keep what is still waiting here", async () => {
    const remote = server(), tablet = new Markings("p", memory()), laptop = new Markings("p", memory());
    tablet.act({ added: [mark("a"), mark("b")], removed: [] }, said());
    await tablet.sync(remote.sender("tablet"));
    await laptop.sync(remote.sender("laptop"));
    expect(ids(laptop)).toEqual(["a", "b"]);
    laptop.act({ added: [mark("c")], removed: [mark("a")] }, said());
    tablet.act({ added: [mark("d")], removed: [] }, said());
    await laptop.sync(remote.sender("laptop"));
    await tablet.sync(remote.sender("tablet"));
    await laptop.sync(remote.sender("laptop"));
    expect(ids(tablet)).toEqual(["b", "c", "d"]);
    expect(ids(laptop)).toEqual(["b", "c", "d"]);
    expect(remote.live()).toEqual(["b", "c", "d"]);
  });

  it("removed on two devices at once are removed once and nothing breaks", async () => {
    const remote = server(), one = new Markings("p", memory()), two = new Markings("p", memory());
    one.act({ added: [mark("a")], removed: [] }, said());
    await one.sync(remote.sender("one"));
    await two.sync(remote.sender("two"));
    one.act({ added: [], removed: [mark("a")] }, said("Erased breath mark"));
    two.act({ added: [], removed: [mark("a")] }, said("Erased breath mark"));
    await one.sync(remote.sender("one"));
    await two.sync(remote.sender("two"));
    expect(remote.live()).toEqual([]);
    expect(ids(one)).toEqual([]);
    expect(ids(two)).toEqual([]);
  });
});

describe("undo and redo", () => {
  it("take a drawn marking off and put the same one back", async () => {
    const remote = server(), store = new Markings("p", memory());
    store.act({ added: [mark("a")], removed: [] }, said());
    expect(store.canUndo).toBe(true);
    store.undo();
    expect(ids(store)).toEqual([]);
    expect(store.canRedo).toBe(true);
    store.redo();
    expect(ids(store)).toEqual(["a"]);
    store.undo();
    store.redo();
    await store.sync(remote.send);
    expect(remote.live()).toEqual(["a"]);
    expect(remote.rows.size).toBe(1);             // one marking, taken off and put back; no copies
  });

  it("bring back what an eraser or a clear took off, as one step", () => {
    const store = new Markings("p", memory());
    store.act({ added: [mark("a"), mark("b"), mark("c")], removed: [] }, said());
    store.act({ added: [], removed: [mark("a"), mark("b")] }, said("Erased 2 markings"));
    expect(ids(store)).toEqual(["c"]);
    store.undo();
    expect(ids(store)).toEqual(["a", "b", "c"]);
    store.redo();
    expect(ids(store)).toEqual(["c"]);
  });

  it("undo all the way back through a move, and redo all the way forward", () => {
    const store = new Markings("p", memory());
    const moved = { ...mark("a2"), anchor: { surface: "scan" as const, page: 1, x: 0.9, y: 0.9 } };
    store.act({ added: [mark("a")], removed: [] }, said());
    store.act({ added: [moved], removed: [mark("a")] }, said("Moved breath mark"));
    expect(ids(store)).toEqual(["a2"]);
    store.undo();
    expect(ids(store)).toEqual(["a"]);
    store.undo();
    expect(store.live.size).toBe(0);
    expect(store.canUndo).toBe(false);
    store.redo();
    expect(ids(store)).toEqual(["a"]);
    store.redo();
    expect(ids(store)).toEqual(["a2"]);
    store.undo(); store.undo(); store.redo(); store.redo(); store.undo();
    expect(ids(store)).toEqual(["a"]);
  });

  it("a new action drops what could have been redone, on the server too", async () => {
    const remote = server(), store = new Markings("p", memory());
    store.act({ added: [mark("a")], removed: [] }, said("first"));
    store.act({ added: [mark("b")], removed: [] }, said("second"));
    store.undo();
    expect(labels(store)).toEqual(["first", "second (undone)"]);
    store.act({ added: [mark("c")], removed: [] }, said("third"));
    expect(labels(store)).toEqual(["first", "third"]);
    expect(store.canRedo).toBe(false);
    expect(store.redo()).toBeNull();
    await store.sync(remote.send);
    expect(remote.actions.map((a) => `${a.label}:${a.state}`)).toEqual(["first:done", "second:dropped", "third:done"]);
    expect(remote.rows.has("b")).toBe(true);        // the marking itself is kept, off the page
    expect(remote.live()).toEqual(["a", "c"]);
  });

  it("an action that changes nothing is not a row", () => {
    const store = new Markings("p", memory());
    expect(store.act({ added: [], removed: [mark("never")] }, said())).toBeNull();
    expect(store.canUndo).toBe(false);
    expect(store.pending).toEqual([]);
  });
});

describe("the history, kept with the piece", () => {
  async function five(remote = server(), keeper = memory()) {
    const store = new Markings("p", keeper);
    for (const id of ["a", "b", "c", "d", "e"]) store.act({ added: [mark(id)], removed: [] }, said(id));
    await store.sync(remote.send);
    return { remote, keeper, store };
  }

  it("is there after the tab was closed, and a row made before can be undone", async () => {
    const { remote } = await five();
    const again = new Markings("p", memory());
    await again.sync(remote.send);
    expect(labels(again)).toEqual(["a", "b", "c", "d", "e"]);
    expect(again.actions.every((a) => a.seq !== null && a.mine)).toBe(true);
    again.undo();
    await again.sync(remote.send);
    expect(remote.live()).toEqual(["a", "b", "c", "d"]);
    expect(remote.actions[4].state).toBe("undone");
  });

  it("goes back three rows at once, stays there over a reload, and comes forward again", async () => {
    const { remote, store } = await five();
    expect(store.jump(1)).toBe(3);
    expect(ids(store)).toEqual(["a", "b"]);
    expect(labels(store)).toEqual(["a", "b", "c (undone)", "d (undone)", "e (undone)"]);
    await store.sync(remote.send);
    expect(remote.live()).toEqual(["a", "b"]);
    // another visit: the page and the list are as they were left
    const again = new Markings("p", memory());
    await again.sync(remote.send);
    expect(ids(again)).toEqual(["a", "b"]);
    expect(labels(again)).toEqual(["a", "b", "c (undone)", "d (undone)", "e (undone)"]);
    again.redo();
    expect(ids(again)).toEqual(["a", "b", "c"]);      // put back from what the server sent with the rows
    expect(again.jump(4)).toBe(2);
    expect(ids(again)).toEqual(["a", "b", "c", "d", "e"]);
    await again.sync(remote.send);
    expect(remote.live()).toEqual(["a", "b", "c", "d", "e"]);
    expect(remote.rows.size).toBe(5);
  });

  it("goes back before everything, and a new action then drops every greyed row", async () => {
    const { remote, store } = await five();
    store.jump(-1);
    expect(ids(store)).toEqual([]);
    store.act({ added: [mark("z")], removed: [] }, said("z"));
    expect(labels(store)).toEqual(["z"]);
    await store.sync(remote.send);
    expect(remote.actions.filter((a) => a.state === "dropped")).toHaveLength(5);
    expect(remote.live()).toEqual(["z"]);
    const again = new Markings("p", memory());
    await again.sync(remote.send);
    expect(labels(again)).toEqual(["z"]);
  });

  it("jumps through a move and an erase with every marking ending where the row says", async () => {
    const remote = server(), store = new Markings("p", memory());
    const moved = { ...mark("a2"), anchor: { surface: "scan" as const, page: 1, x: 0.9, y: 0.9 } };
    store.act({ added: [mark("a")], removed: [] }, said("drawn"));
    store.act({ added: [moved], removed: [mark("a")] }, said("moved"));
    store.act({ added: [mark("b")], removed: [] }, said("another"));
    store.act({ added: [], removed: [moved, mark("b")] }, said("cleared"));
    expect(ids(store)).toEqual([]);
    store.jump(0);
    expect(ids(store)).toEqual(["a"]);
    store.jump(2);
    expect(ids(store)).toEqual(["a2", "b"]);
    store.jump(3);
    expect(ids(store)).toEqual([]);
    store.jump(1);
    await store.sync(remote.send);
    expect(remote.live()).toEqual(["a2"]);
  });

  it("holds the newest rows and fetches older ones when asked", async () => {
    const { remote } = await five(server(3));
    const again = new Markings("p", memory());
    await again.sync(remote.send);
    expect(labels(again)).toEqual(["c", "d", "e"]);
    expect(again.more).toBe(true);
    await again.older(remote.older("one"));
    expect(labels(again)).toEqual(["a", "b", "c", "d", "e"]);
    expect(again.more).toBe(false);
  });

  it("undone with no network after a reload still takes the marking off, and says so to the server later", async () => {
    const { remote } = await five();
    const keeper = memory(), again = new Markings("p", keeper);
    await again.sync(remote.send);
    const offline = async () => { throw Object.assign(new Error("offline"), { status: 0 }); };
    again.undo();
    again.undo();
    again.redo();
    await again.sync(offline);
    expect(ids(again)).toEqual(["a", "b", "c", "d"]);
    const later = new Markings("p", keeper);      // the tab closed and opened, still offline
    expect(later.pending.length).toBeGreaterThan(0);
    await later.sync(remote.send);
    expect(remote.live()).toEqual(["a", "b", "c", "d"]);
    expect(labels(later)).toEqual(["a", "b", "c", "d", "e (undone)"]);
  });
});

describe("two devices and one history", () => {
  it("each sees the other's rows, in the order the server took them, and whose they are", async () => {
    const remote = server(), tablet = new Markings("p", memory()), laptop = new Markings("p", memory());
    tablet.act({ added: [mark("t1")], removed: [] }, said("tablet one"));
    await tablet.sync(remote.sender("tablet"));
    laptop.act({ added: [mark("l1")], removed: [] }, said("laptop one"));
    await laptop.sync(remote.sender("laptop"));
    tablet.act({ added: [mark("t2")], removed: [] }, said("tablet two"));
    await tablet.sync(remote.sender("tablet"));
    await laptop.sync(remote.sender("laptop"));
    expect(labels(laptop)).toEqual(["tablet one", "laptop one", "tablet two"]);
    expect(laptop.actions.map((a) => a.mine)).toEqual([false, true, false]);
    expect(labels(tablet)).toEqual(["tablet one", "laptop one", "tablet two"]);
  });

  it("a row undone on one is greyed on the other, and can be done again there", async () => {
    const remote = server(), tablet = new Markings("p", memory()), laptop = new Markings("p", memory());
    tablet.act({ added: [mark("t1")], removed: [] }, said("tablet one"));
    await tablet.sync(remote.sender("tablet"));
    await laptop.sync(remote.sender("laptop"));
    tablet.undo();
    await tablet.sync(remote.sender("tablet"));
    await laptop.sync(remote.sender("laptop"));
    expect(labels(laptop)).toEqual(["tablet one (undone)"]);
    expect(ids(laptop)).toEqual([]);
    laptop.redo();
    expect(ids(laptop)).toEqual(["t1"]);
    await laptop.sync(remote.sender("laptop"));
    await tablet.sync(remote.sender("tablet"));
    expect(ids(tablet)).toEqual(["t1"]);
    expect(labels(tablet)).toEqual(["tablet one"]);
  });

  it("undoing a row takes back only what that row did: what the other device did after it stays", async () => {
    const remote = server(), tablet = new Markings("p", memory()), laptop = new Markings("p", memory());
    tablet.act({ added: [mark("x")], removed: [] }, said("drawn on the tablet"));
    await tablet.sync(remote.sender("tablet"));
    await laptop.sync(remote.sender("laptop"));
    // the laptop moves it; the tablet, which has not heard, draws something and undoes its own two rows
    const moved = { ...mark("x2"), anchor: { surface: "scan" as const, page: 1, x: 0.2, y: 0.2 } };
    laptop.act({ added: [moved], removed: [mark("x")] }, said("moved on the laptop"));
    await laptop.sync(remote.sender("laptop"));
    tablet.act({ added: [mark("y")], removed: [] }, said("another on the tablet"));
    tablet.undo();
    const first = tablet.undo();                    // "drawn on the tablet": x is still on the page here
    expect(first?.missed).toBe(0);
    await tablet.sync(remote.sender("tablet"));
    // x was already off (moved); the moved one is the laptop's and stays
    expect(remote.live()).toEqual(["x2"]);
    expect(ids(tablet)).toEqual(["x2"]);
    await laptop.sync(remote.sender("laptop"));
    expect(ids(laptop)).toEqual(["x2"]);
    await tablet.sync(remote.sender("tablet"));
    expect(labels(tablet)).toEqual(["drawn on the tablet (undone)", "moved on the laptop", "another on the tablet (undone)"]);
    // a row whose marking is already off has nothing of its own left to take off, and says so
    const moveRow = laptop.undo();                  // the laptop takes its move back: x2 off, x back
    expect(moveRow?.missed).toBe(0);
    expect(ids(laptop)).toEqual(["x"]);
  });
});

describe("the app, which keeps what it has seen", () => {
  const keeper = () => {
    const inner = memory(), seen: Record<string, Seen> = {};
    return { ...inner, seen, keep: (p: string, s: Seen | null) => { if (s) seen[p] = structuredClone(s); else delete seen[p]; }, recall: async (p: string) => structuredClone(seen[p]) };
  };

  it("opens a piece with no network as it was, with what was drawn since on it, and then asks only for what is new", async () => {
    const k = keeper();
    const first = new Markings("p", k);
    first.act({ added: [mark("one")], removed: [] }, said());
    await first.sync(async (ops, after) => ({ cursor: after + ops.length, added: [mark("other")], removed: [] }));
    first.act({ added: [mark("two")], removed: [mark("other")] }, said());

    const later = new Markings("p", k);               // the app was closed
    await later.recalled();
    expect([...later.live.keys()].sort()).toEqual(["one", "two"]);
    expect(later.canUndo).toBe(true);
    const asked: number[] = [];
    await later.sync(async (_, after) => { asked.push(after); return { cursor: after, added: [], removed: [] }; });
    expect(asked[0]).toBe(first.cursor);
    expect([...new Markings("p", k).pending]).toEqual([]);
  });

  it("is not told again what it already has, and always what is new or was sent from here", async () => {
    const k = keeper(), keep = vi.spyOn(k, "keep"), nothing = async (_: unknown, after: number) => ({ cursor: after, added: [], removed: [], maps: { v: [0, 1] } });
    const first = new Markings("p", k);
    await first.sync(async () => ({ cursor: 3, added: [mark("other")], removed: [], maps: { v: [0, 1] } }));
    expect(keep).toHaveBeenCalledTimes(1);
    const later = new Markings("p", k);
    await later.recalled();
    await later.sync(nothing);
    expect(keep).toHaveBeenCalledTimes(1);
    // one drawn here is written even where the server's answer says nothing new
    later.act({ added: [mark("mine")], removed: [] }, said());
    await later.sync(nothing);
    expect(keep).toHaveBeenCalledTimes(2);
    expect(k.seen.p.live.map((m) => m.id).sort()).toEqual(["mine", "other"]);
    await later.sync(async () => ({ cursor: 9, added: [], removed: ["other"] }));
    expect(k.seen.p.live.map((m) => m.id)).toEqual(["mine"]);
  });

  it("is told what was still waiting when the app closed, once that is sent", async () => {
    const k = keeper(), first = new Markings("p", k);
    await first.sync(async () => ({ cursor: 3, added: [mark("other")], removed: [] }));
    first.act({ added: [mark("mine")], removed: [] }, said());
    const later = new Markings("p", k);
    await later.recalled();
    await later.sync(async (_, after) => ({ cursor: after, added: [], removed: [] }));
    expect(k.seen.p.live.map((m) => m.id).sort()).toEqual(["mine", "other"]);
  });

  describe("where the bars of other versions are", () => {
    it("is known of the versions asked about, and of no other", async () => {
      const k = keeper(), m = new Markings("p", k), told = (of: string, v: number[]) => async () => ({ cursor: 1, added: [], removed: [], maps: { v }, of });
      await m.sync(told("v1", [0, 1]));
      expect([m.knows("v1"), m.knows("v2"), m.mapsTo("v2")]).toEqual([true, false, {}]);
      await m.sync(told("v2", [0, 2]));                                 // a save: the pages are v1's for a moment yet
      expect([m.mapsTo("v1"), m.mapsTo("v2")]).toEqual([{ v: [0, 1] }, { v: [0, 2] }]);
      const later = new Markings("p", k);                               // the app begun again, with no network
      await later.recalled();
      expect([later.mapsTo("v2"), later.knows("v3")]).toEqual([{ v: [0, 2] }, false]);
    });
    // A stay in Edit: every save is counted from the version it began on.  At the fifth save that one's places were let
    // go of, and every marking left Play until the server answered, 6.4 s on a piece with 33 versions (qa, 2027-01-01).
    describe("after saves made here", () => {
      const onBar = (id: string, version: string, measure: number): Marking => ({ ...mark(id), anchor: { surface: "score", version, measure, staff: 1, fx: 0.5, sy: 0.5 } });
      const begun = async (k = keeper()) => {
        const m = new Markings("p", k);
        m.act({ added: [onBar("old", "v0", 2)], removed: [] }, said());
        await m.sync(async () => ({ cursor: 1, added: [], removed: [], maps: { v0: [0, 1, 2, 3] }, of: "v1" }));
        return { k, m };
      };
      it("is known at once, however many, and the version the stay began on stays known", async () => {
        const { m } = await begun();
        for (let n = 2; n <= 12; n++) {
          m.link(`v${n}`, "v1", [0, null, 1, 2, 3]);
          expect([m.knows(`v${n}`), m.mapsTo(`v${n}`).v0]).toEqual([true, [0, 2, 3, 4]]);
          m.act({ added: [onBar(`on${n}`, `v${n}`, 3)], removed: [] }, said());
          expect(m.knows("v1")).toBe(true);
        }
        expect(m.mapsTo("v12").v2[3]).toBe(3);                           // (and what was drawn between two of them)
        expect(m.mapsTo("v1").v0).toEqual([0, 1, 2, 3]);
      });
      it("of several printed parts is the server's to say, and the version the stay began on stays known", async () => {
        const { m } = await begun();
        for (let n = 2; n <= 9; n++) {
          m.link(`v${n}`, "v1", null);
          expect([m.knows(`v${n}`), m.knows("v1")]).toEqual([false, true]);     // (its pages speak of v1 until the answer)
          await m.sync(async () => ({ cursor: n, added: [], removed: [], maps: { v0: [0, 1, 2, 3], "v0/1": [1, 0, 1, 1] }, of: `v${n}` }));
          expect([m.knows(`v${n}`), m.knows("v1")]).toEqual([true, true]);
        }
      });
      it("is known where the server's answers come between", async () => {
        const { m } = await begun();
        for (let n = 2; n <= 9; n++) {
          m.link(`v${n}`, "v1", [0, 1, 2, 3]);
          await m.sync(async () => ({ cursor: n, added: [], removed: [], maps: { v0: [0, 1, 2, 3], v1: [0, 1, 2, 3] }, of: `v${n}` }));
          expect([m.knows("v1"), m.unsure(`v${n}`)]).toEqual([true, false]);
        }
      });
      it("is known with no network after the app was killed", async () => {
        const { k, m } = await begun();
        m.link("v2", "v1", [0, null, 1, 2, 3]);
        m.link("v3", "v1", [null, 0, null, 1, 2, 3]);
        const later = new Markings("p", k);
        await later.recalled();
        expect([later.knows("v3"), later.mapsTo("v3").v0]).toEqual([true, [1, 3, 4, 5]]);
      });
      it("is left to the server once it has answered, and asked for where a send was on its way", async () => {
        const { m } = await begun(), asked: (string | undefined)[] = [];
        const send = (of: string) => Object.assign(async () => { asked.push(of); await Promise.resolve(); return { cursor: 2, added: [], removed: [], maps: { v0: [3, 2, 1, 0] }, of }; }, { of });
        const first = m.sync(send("v1"));
        m.link("v2", "v1", [0, 1, 2, 3]);
        await Promise.all([first, m.sync(send("v2"))]);
        expect(asked).toEqual(["v1", "v2"]);
        expect([m.mapsTo("v2").v0, m.unsure("v2")]).toEqual([[3, 2, 1, 0], false]);
      });
    });
    describe("what lies on a page whose bar is not known", () => {
      const lying = (id: string, removed: string[] = []) => ({ m: mark(id), page: 2, x: 0.5, y: 0.5, x2: 0.5, y2: 0.5, unit: 0.03, removed, said: said() });
      it("is taken back first, rubbed out, and changed where it lies", () => {
        const m = new Markings("p", memory());
        m.act({ added: [mark("first")], removed: [] }, said());
        m.hold(lying("a")); m.hold(lying("b")); m.hold(lying("c", ["first"]));
        expect(m.canUndo).toBe(true);
        expect(m.undo()?.action.added).toEqual(["c"]);
        m.act({ added: [], removed: [m.loose[0].m] }, said());           // the eraser
        expect(m.loose.map((o) => o.m.id)).toEqual(["b"]);
        m.act({ added: [{ ...m.loose[0].m, id: "b2", size: 2 } as Marking], removed: [m.loose[0].m] }, said());
        expect(m.loose).toMatchObject([{ m: { id: "b2", size: 2 }, x: 0.5, removed: [] }]);
        expect([...m.live.keys()]).toEqual(["first"]);
        m.undo(); m.undo();
        expect([m.live.size, m.loose.length]).toEqual([0, 0]);
      });
      it("rubbed out after it was moved there takes the marking it was with it", () => {
        const m = new Markings("p", memory());
        m.act({ added: [mark("first")], removed: [] }, said());
        m.hold(lying("moved", ["first"]));
        m.act({ added: [], removed: [m.loose[0].m] }, said());
        expect([m.live.size, m.loose.length]).toEqual([0, 0]);
      });
      it("taken hold of before it got its bar and let go after keeps the bar", () => {
        const m = new Markings("p", memory()), bar = onScore(4);
        m.hold(lying("a"));
        const held = m.loose[0].m;
        m.settle(2, 3, (one) => ({ ...one.m, anchor: bar }));
        m.act({ added: [{ ...held, id: "a2", size: 3 } as Marking], removed: [held] }, said());
        expect([...m.live.values()]).toMatchObject([{ id: "a2", size: 3, anchor: bar }]);
      });
    });
    it("is asked of the version shown, and the answer says which that was", async () => {
      const api = { get: async () => ({ cursor: 0, added: [], removed: [], maps: {} }), post: async () => ({}) };
      expect((await marksSender(api as never, "p", "v7")([], 0, 0)).of).toBe("v7");
    });
  });
});
