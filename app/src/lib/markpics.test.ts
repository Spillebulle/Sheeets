import { afterEach, describe, expect, it, vi } from "vitest";
import type { Placed } from "./marks";

const asked: { items: unknown; face: unknown; come: (p: unknown) => void }[] = [];
let worker = true;
vi.mock("./piece/flatpic", () => ({ marksPicture: (ask: { items: unknown; face: unknown }) => (worker ? new Promise((come) => asked.push({ items: ask.items, face: ask.face, come })) : null) }));
vi.stubGlobal("document", { baseURI: "http://here/" });
const { forgetMarks, HELD, marksReady, readyMarks } = await import("./markpics");

const how = { width: 10, height: 14, K: 1000, aspect: 1.4, night: false, ui: "x" };
const list = (kind = "ink") => [{ m: { kind } }] as unknown as Placed[];
const pics = () => ({ ink: { close: vi.fn() }, glow: { close: vi.fn() } });
afterEach(() => { forgetMarks(); asked.length = 0; worker = true; });

describe("a page's markings made ready as pictures", () => {
  it("are there for the same list at the same size, and for no other", async () => {
    const items = list(), made = pics(), come = readyMarks(items, how, true);
    expect(readyMarks(items, how, true)).toBe(come);              // (asked for twice, made once)
    expect([asked.length, marksReady(items, how)]).toEqual([1, null]);
    asked[0].come(made); await come;
    expect(marksReady(items, how)).toBe(made);
    expect([marksReady([...items], how), marksReady(items, { ...how, width: 11 }), marksReady(items, { ...how, night: true })]).toEqual([null, null, null]);
  });
  it("the oldest are let go and closed, and what comes for a piece left is closed too", async () => {
    const lists = Array.from({ length: HELD + 1 }, () => list()), made = lists.map(pics);
    const all = lists.map((l) => readyMarks(l, how, true));
    asked.forEach((a, k) => a.come(made[k])); await Promise.all(all);
    expect(made.map((m) => m.ink.close.mock.calls.length)).toEqual([1, 0, 0, 0, 0]);
    expect(made[0].glow.close).toHaveBeenCalledOnce();
    forgetMarks();
    expect(made.every((m) => m.ink.close.mock.calls.length === 1)).toBe(true);
  });
  it("the font is asked for only where there are words", () => {
    void readyMarks(list("ink"), how, false); void readyMarks(list("text"), how, false);
    expect([asked[0].face, !!asked[1].face]).toEqual([null, true]);
  });
  it("without a worker are said at once not to come", () => {
    worker = false;
    expect(readyMarks(list(), how, false)).toBeNull();
  });
});
