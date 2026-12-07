// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { clampSide, draggedSide, keyedSide, loadSide, pickSide, saveSide } from "./sidesize";

describe("a sidebar's size", () => {
  it("is kept between its limits and rounded to whole pixels", () => {
    expect(clampSide(100, 200, 400)).toBe(200);
    expect(clampSide(900, 200, 400)).toBe(400);
    expect(clampSide(250.6, 200, 400)).toBe(251);
  });
  it("is the minimum where the window is too small for the maximum", () => {
    expect(clampSide(300, 320, 200)).toBe(320);
    expect(clampSide(NaN, 320, 440)).toBe(320);
  });
  it("grows as the pointer goes away from a panel's left or top edge, and towards a right edge", () => {
    expect(draggedSide(400, -50, "left", 300, 700)).toBe(450);
    expect(draggedSide(400, 50, "right", 200, 700)).toBe(450);
    expect(draggedSide(400, -50, "top", 160, 700)).toBe(450);
    expect(draggedSide(400, 900, "left", 300, 700)).toBe(300);
  });
  it("is stepped by the arrow that points the way the edge moves", () => {
    expect(keyedSide("ArrowLeft", "left")).toBe(16);
    expect(keyedSide("ArrowRight", "left", true)).toBe(-64);
    expect(keyedSide("ArrowRight", "right")).toBe(16);
    expect(keyedSide("ArrowUp", "top")).toBe(16);
    expect(keyedSide("ArrowLeft", "top")).toBeNull();
    expect(keyedSide("Home", "left")).toBe(-Infinity);
    expect(keyedSide("End", "top")).toBe(Infinity);
    expect(keyedSide("a", "left")).toBeNull();
  });
  it("is read back from storage only where it is a size", () => {
    expect(pickSide("432")).toBe(432);
    expect(pickSide("abc")).toBeNull();
    expect(pickSide("5")).toBeNull();
    expect(pickSide(null)).toBeNull();
  });
});

describe("a sidebar's size on this device", () => {
  afterEach(() => localStorage.clear());
  it("is remembered for each sidebar and forgotten with null", () => {
    saveSide("a", 350.4); saveSide("b", 500);
    expect(loadSide("a")).toBe(350); expect(loadSide("b")).toBe(500);
    saveSide("a", null);
    expect(loadSide("a")).toBeNull();
  });
  it("is the default where storage throws", () => {
    const real = Object.getOwnPropertyDescriptor(globalThis, "localStorage")!;
    Object.defineProperty(globalThis, "localStorage", { configurable: true, get() { throw new Error("blocked"); } });
    try { expect(loadSide("a")).toBeNull(); expect(() => saveSide("a", 300)).not.toThrow(); }
    finally { Object.defineProperty(globalThis, "localStorage", real); }
  });
});
