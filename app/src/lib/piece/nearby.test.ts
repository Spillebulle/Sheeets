import { describe, expect, it } from "vitest";
import { leaves, screens } from "../viewer";
import { Nearby, type Hands, type Near } from "./nearby";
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
    for (const p of [on, back]) expect(p.near.filter((n) => n.picture).length + p.ready.length).toBeLessThanOrEqual(8);
    expect(on.near.filter((n) => n.picture).map((n) => n.leaf)).toEqual([7, 8, 3, 9, 10]);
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

function world(pages: number, on: { still?: number; missing?: number[] } = {}) {
  const log: string[] = [], held = new Set<string>(), ready = new Set<string>(), closed: number[] = [];
  const state = { version: "v1", still: on.still ?? 10_000, here: new Set<number>() };
  const drawing = {
    async bring(p: number) { await null; if (!on.missing?.includes(p)) state.here.add(p); },
    now: (p: number) => (state.here.has(p) ? { svg: `<svg viewBox="0 0 100 160">${state.version}/${p}` } : null),
    isFresh: (p: number) => state.here.has(p), keyOf: (p: number) => `${state.version}|a|${p}`, onDevice: (p: number) => !on.missing?.includes(p),
  } as unknown as Near["drawing"];
  const hands: Hands = {
    has: (svg) => held.has(svg), make: async (svg) => { log.push(`make ${svg.split(">")[1]}`); return { close() {} } as ImageBitmap; },
    hold: (svg) => { held.add(svg); }, drop: () => {},
    ready: async (key, w, h, aspect) => {
      log.push(`ready ${key} ${w}x${h}`);
      if (Math.abs(aspect - 1.6) > 1e-9) return { kept: false, small: null, aspect: 1.6 };
      return { kept: true, small: { close() { closed.push(1); } } as unknown as ImageBitmap };
    },
    isReady: (key, w, h) => ready.has(`${key} ${w}x${h}`), holdSmall: (key, w, h) => { ready.add(`${key} ${w}x${h}`); },
    still: () => state.still, wait: async () => { state.still += 100; await null; },
  };
  const of = (page: number): Near => ({ drawing, page, width: () => 100 });
  return { log, held, ready, closed, state, hands, of, near: new Nearby(hands), far: Array.from({ length: pages }, (_, k) => of(k + 1)) };
}

describe("getting them ready", () => {
  it("finishes the near pictures in order and then every page once, and does nothing more when asked again", async () => {
    const w = world(4), plan = { near: [{ of: w.of(2), picture: true }, { of: w.of(3), picture: false }], far: w.far, density: 1 };
    await w.near.look(plan);
    expect(w.log).toEqual(["make v1/2", "ready v1|a|1 100x160", "ready v1|a|2 100x160", "ready v1|a|3 100x160", "ready v1|a|4 100x160"]);
    await w.near.look(plan);
    expect(w.log).toHaveLength(5);
  });
  it("asks again at a page's own shape where it was not the one thought", async () => {
    const w = world(2);
    await w.near.look({ near: [], far: w.far, density: 1 });
    expect(w.log).toEqual(["ready v1|a|1 100x141", "ready v1|a|1 100x160", "ready v1|a|2 100x160"]);
  });
  it("waits with the far pages until nothing is pressed, and leaves them at the next turn", async () => {
    const w = world(3, { still: 0 });
    let waits = 0;
    w.hands.wait = async () => { waits++; if (waits === 2) void w.near.look({ near: [], far: [], density: 1 }); w.state.still += 150; };
    await w.near.look({ near: [], far: w.far, density: 1 });
    expect(w.log).toEqual([]);
  });
  it("a page not on the device is not asked of the worker", async () => {
    const w = world(3, { missing: [2] });
    await w.near.look({ near: [{ of: w.of(2), picture: true }], far: w.far, density: 1 });
    expect(w.log.some((l) => l.includes("/2") || l.includes("|2"))).toBe(false);
  });
  it("a small picture of a page edited meanwhile is thrown away, not kept under the new edit's name", async () => {
    const w = world(1), ready = w.hands.ready;
    w.hands.ready = async (...a) => { const got = await ready(...a); if (got?.small) w.state.version = "v1+edit"; return got; };
    await w.near.look({ near: [], far: w.far, density: 1 });
    expect([w.ready.size, w.closed.length]).toEqual([0, 1]);
  });
});
