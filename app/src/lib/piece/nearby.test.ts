import { describe, expect, it } from "vitest";
import { leaves, screens } from "../viewer";
import { Nearby, type Hands, type Near, type Plan } from "./nearby";
import { aheadPages, readyPages } from "./stack";

const plan = (counts: number[], at: number, way: 1 | -1 = 1, two = false, cards = false) => {
  const all = leaves(counts, counts.map(() => cards)), list = screens(all, two), screen = list.findIndex((s) => s.includes(at));
  return { ...aheadPages(list, all, screen, way), all, ready: readyPages(list, all, screen, false).map((r) => r.leaf) };
};

describe("which pages are got ready beyond a turn's reach", () => {
  it("the next the way the pages are being turned, one behind, and no picture more than there is room for", () => {
    const on = plan([15], 5), back = plan([15], 9, -1);
    expect(on.near.map((n) => n.leaf)).toEqual([7, 8, 3, 9, 10, 11, 2]);
    expect(back.near.slice(0, 2).map((n) => n.leaf)).toEqual([7, 6]);
    for (const p of [on, back]) expect(p.near.filter((n) => n.picture).length + p.ready.length).toBeLessThanOrEqual(6);
    expect(on.near.filter((n) => n.picture).map((n) => n.leaf)).toEqual([7, 8, 3]);
  });
  it("two pages a screen: the whole next screen's", () => {
    const p = plan([20], 8, 1, true);
    expect(p.ready).toEqual([8, 9, 10, 11, 6, 7]);
    expect(p.near.filter((n) => n.picture).map((n) => n.leaf)).toContain(12);
  });
  it("every page of the piece shown, of the next and of the one before", () => {
    const p = plan([3, 15, 4, 9], 10);
    expect(p.far.map((l) => p.all[l].entry).filter((e) => e === 1)).toHaveLength(15);
    expect(new Set(p.far)).toEqual(new Set(Array.from({ length: 22 }, (_, k) => k)));
  });
  it("in a set list of one-page pieces counts pages, not pieces", () => {
    const p = plan(Array(30).fill(1), 10, 1, false, true);
    const pages = p.far.map((l) => p.all[l]);
    expect(pages.every((l) => l.kind === "page")).toBe(true);
    expect(Math.max(...pages.map((l) => l.entry))).toBeGreaterThanOrEqual(16);
    expect(p.near.every((n) => p.all[n.leaf].kind === "page")).toBe(true);
  });
});

function world(pages: number, on: { still?: number; missing?: number[]; pictured?: number[]; emptied?: boolean } = {}) {
  const log: string[] = [], rests: string[][] = [], held = new Set<string>(), loaded: string[] = [], closed: number[] = [];
  const state = { version: "v1", still: on.still ?? 10_000, now: 0, here: new Set<number>() };
  const kept = (p: number) => !on.missing?.includes(p);
  const drawing = {
    async bring(p: number) { log.push(`bring ${p}`); await null; if (kept(p)) state.here.add(p); },
    now: (p: number) => (state.here.has(p) ? { svg: `<svg viewBox="0 0 100 160">${state.version}/${p}` } : null),
    isFresh: (p: number) => state.here.has(p), keyOf: (p: number) => `${state.version}|a|${p}`, onDevice: kept,
    pictureId: (p: number) => (kept(p) ? `${state.version}.${p}` : null), spanIs: () => {},
  } as unknown as Near["drawing"];
  const bitmap = () => ({ close() { closed.push(1); } }) as unknown as ImageBitmap;
  const hands: Hands = {
    has: (name) => held.has(name), make: async (svg) => { log.push(`make ${svg.split(">")[1]}`); return bitmap(); }, load: async (pages) => { loaded.push(...pages.map((p) => `${p.page} ${p.size}`)); },
    whole: async (id) => { const has = on.pictured?.includes(Number(id.split(".")[1])); if (has) log.push(`whole ${id}`); return has ? { bitmap: bitmap(), span: "" } : null; },
    hold: (name) => { held.add(name); }, drop: (b) => b.close(),
    ready: async (key, id, w, h, aspect, how) => {
      log.push(`ready ${key} ${w}x${h}${how ? ` ${how}` : ""}`);
      if (Math.abs(aspect - 1.6) > 1e-9) return { kept: false, bitmap: null, aspect: 1.6 };
      return { kept: true, bitmap: how ? bitmap() : null };
    },
    glances: async (ids) => { log.push(`glances ${ids.length}`); return ids.filter((id) => on.pictured?.includes(Number(id.split(".")[1]))).map((page) => ({ page, aspect: 1.6, span: "", sizes: ["100x160"] })); },
    still: () => state.still, now: () => state.now, rest: (names) => { rests.push([...names].filter((n) => n.startsWith("#"))); return !!on.emptied; },
    wait: async (ms) => { state.still += ms; state.now += ms; await null; },
  };
  const of = (page: number): Near => ({ drawing, page, width: () => 100 });
  const near = (...of_: number[]) => of_.map((p) => ({ of: of(p), picture: true }));
  return { log, rests, held, loaded, closed, state, hands, of, nears: near, near: new Nearby(hands), far: Array.from({ length: pages }, (_, k) => of(k + 1)) };
}
const plan1 = (w: ReturnType<typeof world>, near: Plan["near"], far = w.far) => ({ near, far, density: 1, shown: 1 });

describe("getting them ready", () => {
  it("a page just edited, whose picture is held but not known by its name on the device, is named there at once, once", async () => {
    // (let go again it was had by reading the page anew: 0.1-0.4 s late, turned back to after an edit)
    const w = world(3); w.state.here.add(1); w.held.add("#v1.1"); w.state.still = 0;
    w.hands.wait = () => new Promise(() => {});              // (pages are being turned: nothing gets quiet)
    const plan = { ...plan1(w, w.nears(1), []), quick: true, gap: 125 };
    void w.near.look(plan); await new Promise((r) => setTimeout(r, 5));
    void w.near.look(plan); await new Promise((r) => setTimeout(r, 5));
    void w.near.look(plan); await new Promise((r) => setTimeout(r, 5));
    expect(w.log.filter((l) => l.startsWith("ready"))).toEqual(["ready v1|a|1 100x160"]);
  });
  it("a picture two looks asked for is held once and the other let go at once, not when garbage is collected", async () => {
    // (two turns quickly: 9 MB each on the graphics chip, and as much again beside it, for as long as nothing collected them)
    const w = world(1, { pictured: [1] }), plan = plan1(w, w.nears(1), []);
    await Promise.all([w.near.look(plan), w.near.look(plan)]);
    expect(w.log.filter((l) => l === "whole v1.1")).toHaveLength(2);
    expect(w.held).toEqual(new Set(["#v1.1"]));
    expect(w.closed).toHaveLength(1);
  });
  it("pages never drawn are drawn by the worker alone, whole, the one shown first where they are not flicked by", async () => {
    const w = world(4);
    await w.near.look(plan1(w, w.nears(2, 3), []));
    expect(w.log.filter((l) => /^(ready|make)/.test(l))).toEqual(["ready v1|a|2 100x141 now", "ready v1|a|2 100x160 now", "ready v1|a|3 100x160 now"]);
    expect(w.held).toEqual(new Set(["#v1.2", "#v1.3"]));
  });
  it("flicked by, first the page that will be shown when it is done, the one being left last", async () => {
    const order = async (gap: number) => {
      const w = world(5, { still: 0 }), near = [[1, 0], [2, 1], [3, 2], [4, 3], [5, -1]].map(([p, by]) => ({ of: w.of(p), picture: true, by }));
      const ready = w.hands.ready;
      w.hands.ready = async (...a) => { w.state.now += 150; return ready(...a); };
      w.hands.wait = async () => { await new Promise((done) => setTimeout(done, 20)); w.state.still = 10_000; w.state.now += 10_000; };        // (no press after the last)
      await w.near.look({ ...plan1(w, near, []), quick: true, gap });
      return w.log.filter((l) => / now$/.test(l) && !l.includes("x141")).map((l) => Number(l.split("|")[2][0]));
    };
    expect(await order(300)).toEqual([2, 3, 4, 1, 5]);        // (a page takes half of that)
    expect(await order(100)).toEqual([3, 4, 1, 2, 5]);        // (longer than a turn: the next would come late)
  });
  it("one page is drawn at a time however often they are turned, the next chosen as it can begin", async () => {
    const w = world(9), ready = w.hands.ready, going: (() => void)[] = [];
    let most = 0, now = 0;
    w.hands.ready = async (...a) => { most = Math.max(most, ++now); await new Promise<void>((done) => going.push(done)); now--; return ready(...a); };
    const looks = [2, 3, 4, 5].map((p) => w.near.look(plan1(w, w.nears(p), [])));
    for (let k = 0; k < 6; k++) { await new Promise((done) => setTimeout(done, 1)); going.shift()?.(); }
    await Promise.all(looks);
    expect(most).toBe(1);
    expect([w.held.has("#v1.3"), w.held.has("#v1.4"), w.held.has("#v1.5")]).toEqual([false, false, true]);
  });
  it("the pictures the device has are taken into memory as the piece opens, and again where that was let go", async () => {
    const w = world(3, { pictured: [1, 3], emptied: true });
    await w.near.look(plan1(w, []));
    expect(w.loaded.slice(0, 2)).toEqual(["v1.1 100x160", "v1.3 100x160"]);
    expect(w.loaded.slice(2)).toEqual(["v1.1 100x160", "v1.2 100x160", "v1.3 100x160"]);        // (the second made meanwhile)
    expect(w.log.filter((l) => l.startsWith("ready"))).toEqual(["ready v1|a|2 100x160"]);
  });
  it("finishes the near pictures and then every page once, and does nothing more when asked again", async () => {
    const w = world(4), plan = plan1(w, [...w.nears(2), { of: w.of(3), picture: false }]);
    await w.near.look(plan);
    expect(w.log.filter((l) => /^(make|ready)/.test(l))).toEqual(["ready v1|a|2 100x141 now", "ready v1|a|2 100x160 now", "ready v1|a|1 100x160", "ready v1|a|3 100x160", "ready v1|a|4 100x160"]);
    expect(w.held).toEqual(new Set(["#v1.2"]));
    await w.near.look(plan);
    expect(w.log.filter((l) => /^(make|ready)/.test(l))).toHaveLength(5);
  });
  it("a page whose picture the device has is shown by it, before any drawing is read and while pages are flicked by", async () => {
    const w = world(3, { still: 0, pictured: [1, 2, 3] });
    let read: number | null = null;
    w.hands.wait = async (ms) => { read ??= w.log.filter((l) => l.startsWith("bring")).length; w.state.still += ms; w.state.now += ms; };
    const look = w.near.look(plan1(w, w.nears(2, 3), []));
    await look;
    expect(read).toBe(0);                                  // nothing until the flicking stopped
    expect(w.log.slice(0, 3)).toEqual(["glances 2", "whole v1.2", "whole v1.3"]);
    expect(w.log).not.toContain("make v1/2");
  });
  it("where a page's bars are is handed on with its picture, by the name of its drawing", async () => {
    const w = world(2, { pictured: [1, 2] }), told: string[] = [], staves = { boxes: [], unit: 0.01 }, glances = w.hands.glances;
    (w.of(1).drawing as unknown as { stavesAre: (id: string) => void }).stavesAre = (id) => { told.push(id); };
    w.hands.glances = async (ids) => (await glances(ids)).map((g) => ({ ...g, staves }));
    await w.near.look(plan1(w, w.nears(1, 2), []));
    expect(new Set(told)).toEqual(new Set(["v1.1", "v1.2"]));
  });
  it("asks what the device has of every page as it opens, once, twelve at a time", async () => {
    const w = world(30, { pictured: [] });
    await w.near.look(plan1(w, []));
    await w.near.look(plan1(w, []));
    expect(w.log.filter((l) => l.startsWith("glances"))).toEqual(["glances 12", "glances 12", "glances 6"]);
  });
  it("asks again at a page's own shape where it was not the one thought", async () => {
    const w = world(2);
    await w.near.look(plan1(w, []));
    expect(w.log.filter((l) => l.startsWith("ready"))).toEqual(["ready v1|a|1 100x141", "ready v1|a|1 100x160", "ready v1|a|2 100x160"]);
  });
  it("waits with the far pages until nothing is pressed, and leaves them at the next turn", async () => {
    const w = world(3, { still: 0 });
    let waits = 0;
    w.hands.wait = async () => { waits++; if (waits === 2) w.near.stop(); w.state.still = 0; w.state.now += 150; };
    await w.near.look(plan1(w, []));
    expect(w.log.filter((l) => l.startsWith("ready"))).toEqual([]);
  });
  it("a page not on the device is not asked of the worker", async () => {
    const w = world(3, { missing: [2] });
    await w.near.look(plan1(w, w.nears(2)));
    expect(w.log.some((l) => !l.startsWith("bring") && (l.includes("/2") || l.includes("|2") || l.includes(".2")))).toBe(false);
  });
  it("a picture of a page edited meanwhile is thrown away, not kept under the new edit's name", async () => {
    const w = world(1, { still: 0 }), ready = w.hands.ready;
    w.hands.ready = async (...a) => { const got = await ready(...a); if (got?.bitmap) w.state.version = "v1+edit"; return got; };
    await w.near.look({ ...plan1(w, w.nears(1), []), quick: true });
    expect([w.held.has("#v1.1"), w.closed.length]).toEqual([false, 1]);
    const x = world(1, { pictured: [1] }), whole = x.hands.whole;
    x.hands.whole = async (...a) => { const got = await whole(...a); x.state.version = "v1+edit"; return got; };
    await x.near.look(plan1(x, x.nears(1), []));
    expect(x.held.has("#v1.1") || x.held.has("#v1+edit.1") && !x.log.some((l) => l.startsWith("ready v1+edit|a|1"))).toBe(false);
  });
  it("holds only the pages on the stand whole once nothing has been pressed for long, and not before", async () => {
    const w = world(3), waited: number[] = [], wait = w.hands.wait;
    w.hands.wait = async (ms) => { waited.push(ms); expect(w.rests).toEqual([]); await wait(ms); };
    await w.near.look({ ...plan1(w, w.nears(1, 2, 3)), shown: 2 });
    expect(waited.reduce((a, b) => a + b, 0)).toBeGreaterThanOrEqual(10_000);        // (from the look too, not from the last press alone)
    expect(w.rests).toEqual([["#v1.1", "#v1.2"]]);
  });
  it("a turn while it waits to rest leaves the pictures as they are", async () => {
    const w = world(2);
    w.hands.wait = async () => { w.near.stop(); };
    await w.near.look(plan1(w, w.nears(1), []));
    expect(w.rests).toEqual([]);
  });
});
