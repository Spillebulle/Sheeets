// Controls for a computer with a mouse and a keyboard (the owner, 2026-12-07:
// "control+scroll zooms in and out on the piece instead of the browsers
// integrated zoom that zooms everything").
import { describe, expect, it } from "vitest";
import { wheelTimes, zoomKey } from "./pc";

const key = (k: string, mods: Partial<{ ctrlKey: boolean; metaKey: boolean; altKey: boolean; shiftKey: boolean }> = { ctrlKey: true }) =>
  ({ key: k, ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, ...mods });

describe("the keys that zoom the piece", () => {
  it("are Ctrl with plus, minus and nought, as in a browser", () => {
    expect(zoomKey(key("="))).toBe(1);
    expect(zoomKey(key("+", { ctrlKey: true, shiftKey: true }))).toBe(1);
    expect(zoomKey(key("-"))).toBe(-1);
    expect(zoomKey(key("_", { ctrlKey: true, shiftKey: true }))).toBe(-1);
    expect(zoomKey(key("0"))).toBe(0);
  });
  it("are Cmd with them on a Mac", () => {
    expect(zoomKey(key("=", { metaKey: true }))).toBe(1);
  });
  it("are nothing without Ctrl, or with Alt (Alt and a number is a tuplet in Edit)", () => {
    expect(zoomKey(key("=", {}))).toBeNull();
    expect(zoomKey(key("0", { ctrlKey: true, altKey: true }))).toBeNull();
    expect(zoomKey(key("z"))).toBeNull();
  });
});

describe("one turn of the wheel", () => {
  it("towards you makes the piece smaller, away larger, by the same step", () => {
    const smaller = wheelTimes(100, 0), larger = wheelTimes(-100, 0);
    expect(smaller).toBeLessThan(1);
    expect(larger).toBeGreaterThan(1);
    expect(smaller * larger).toBeCloseTo(1);
  });
  it("one notch of a mouse wheel is a modest step, as a browser's zoom is", () => {
    expect(wheelTimes(-120, 0)).toBeGreaterThan(1.1);
    expect(wheelTimes(-120, 0)).toBeLessThan(1.25);
  });
  it("counted in lines (Firefox) is about as much as one counted in pixels", () => {
    expect(wheelTimes(3, 1)).toBeCloseTo(wheelTimes(48, 0));
  });
  it("is never more than twice or half at once, however fast it is spun", () => {
    expect(wheelTimes(-5000, 0)).toBe(2);
    expect(wheelTimes(5000, 0)).toBe(0.5);
    expect(wheelTimes(10, 2)).toBe(0.5);
  });
});
