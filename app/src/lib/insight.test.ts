// @vitest-environment jsdom
import { SvelteSet } from "svelte/reactivity";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { InSight } from "./insight.svelte";

type Told = { target: Element; isIntersecting: boolean; boundingClientRect: { top: number; bottom: number }; rootBounds: { top: number; bottom: number } };
let tell: (seen: Told[]) => void = () => {};
let watched: Set<Element>;
beforeEach(() => {
  vi.useFakeTimers(); watched = new Set();
  vi.stubGlobal("IntersectionObserver", class {
    constructor(come: (seen: Told[]) => void) { tell = come; }
    observe(el: Element) { watched.add(el); } unobserve(el: Element) { watched.delete(el); } disconnect() { watched.clear(); }
  });
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });
const seen = (target: Element, top: number, isIntersecting = true): Told => ({ target, isIntersecting, boundingClientRect: { top, bottom: top + 50 }, rootBounds: { top: 0, bottom: 400 } });
function laid(n: number, options = {}) {
  const list = new InSight<number>(options), box = document.createElement("div");
  const els = Array.from({ length: n }, (_, k) => { const el = document.createElement("div"); list.place(k)(el); return el; });
  const off = list.scroller(box);
  return { list, els, off };
}

describe("a list of which what is in sight is made", () => {
  it("makes nothing that is not near, and what is near nearest the middle first", async () => {
    const adds = vi.spyOn(SvelteSet.prototype, "add");
    const { list, els } = laid(5);
    expect(watched.size).toBe(5);
    tell([seen(els[0], 700), seen(els[1], 180), seen(els[2], 330), seen(els[3], 5000, false)]);
    await vi.advanceTimersByTimeAsync(300);
    expect(adds.mock.calls.map(([k]) => k)).toEqual([1, 2, 0]);
    expect([3, 4].map((k) => list.has(k))).toEqual([false, false]);
    adds.mockRestore();
  });
  it("leaves out what was flicked past before it was made", async () => {
    let quiet = 1000;
    const { list, els } = laid(3, { quiet: () => quiet });
    dispatchEvent(new KeyboardEvent("keydown", { key: "x" }));
    tell([seen(els[0], 100), seen(els[1], 200)]);
    tell([seen(els[0], -4000, false)]);
    quiet = -1;
    await vi.advanceTimersByTimeAsync(400);
    expect([0, 1, 2].map((k) => list.has(k))).toEqual([false, true, false]);
  });
  it("makes at once what is gone to, and forgets a place taken out", () => {
    const { list, off } = laid(3);
    list.make([2]);
    expect([0, 1, 2].map((k) => list.has(k))).toEqual([false, false, true]);
    off();
    expect(watched.size).toBe(0);
  });
  it("makes all of it where nothing can say what is in sight", () => {
    vi.stubGlobal("IntersectionObserver", undefined);
    const { list } = laid(3);
    expect([0, 1, 2].every((k) => list.has(k))).toBe(true);
  });
});
