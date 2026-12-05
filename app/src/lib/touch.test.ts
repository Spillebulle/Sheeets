// What the owner found on the tablet on 2026-12-05, held down: where a tap
// takes a head, a pinch drawn larger before it is laid out, a sweep that
// turns the page, the tab that follows what is selected, and a drawing's
// places scaled instead of measured again.
import { describe, expect, it } from "vitest";
import { headUnder, type Rect } from "./select";
import { scaled, stemOf, type Drawn } from "./drawn";
import { pinchStep, sweptBy } from "./touch";
import { tabFor } from "./tools";

const heads = (list: [string, Rect][]) => ({ space: 10, heads: new Map(list) });

describe("a tap on a head", () => {
  // a half note: its head is 13 by 10, and the hole is its middle
  const geo = heads([["n-0-0-0", { x: 100, y: 50, w: 13, h: 10 }], ["n-0-0-1", { x: 140, y: 50, w: 13, h: 10 }]]);

  it("in the hole of a half note takes that note", () => {
    expect(headUnder(geo, 106.5, 55, 0)).toBe("n-0-0-0");
  });
  it("a finger's width beside a head still takes it", () => {
    expect(headUnder(geo, 92, 66, 14)).toBe("n-0-0-0");
    expect(headUnder(geo, 92, 66, 3)).toBeNull();
  });
  it("between two heads takes the nearer", () => {
    expect(headUnder(geo, 122, 55, 14)).toBe("n-0-0-0");
    expect(headUnder(geo, 132, 55, 14)).toBe("n-0-0-1");
  });
  it("on a head that sits inside another's margin takes the one it is on", () => {
    const close = heads([["a", { x: 100, y: 50, w: 13, h: 10 }], ["b", { x: 100, y: 60, w: 13, h: 10 }]]);
    expect(headUnder(close, 106, 63, 14)).toBe("b");
  });
  it("leaves out the heads it is told to", () => {
    expect(headUnder(geo, 106.5, 55, 14, (id) => id === "n-0-0-0")).toBeNull();
  });
  it("aims at a tiny head as if it were a space across", () => {
    const dot = heads([["dot", { x: 100, y: 50, w: 2, h: 2 }]]);
    expect(headUnder(dot, 105, 51, 0)).toBe("dot");
  });
});

describe("a pinch", () => {
  it("is drawn scaled while the fingers move, and laid out at the size they leave", () => {
    expect(pinchStep(1, 100, 200)).toEqual({ zoom: 2, scale: 2 });
    expect(pinchStep(2, 100, 50)).toEqual({ zoom: 1, scale: 0.5 });
  });
  it("stops at the smallest and the largest size", () => {
    expect(pinchStep(1, 100, 20).zoom).toBe(1);
    expect(pinchStep(3, 100, 400).zoom).toBe(4);
  });
});

describe("a finger swept sideways", () => {
  it("to the left turns on, to the right back", () => {
    expect(sweptBy(-120, 10, 200)).toBe(1);
    expect(sweptBy(120, -10, 200)).toBe(-1);
  });
  it("is not a sweep when it is short, mostly up or down, or slow", () => {
    expect(sweptBy(-40, 0, 100)).toBeNull();
    expect(sweptBy(-100, 90, 200)).toBeNull();
    expect(sweptBy(-200, 0, 1500)).toBeNull();
  });
});

describe("the tab that opens for what is selected", () => {
  it("is Notes for notes, Dynamics for ff and hairpins, Text for words, Bars for whole bars", () => {
    expect(tabFor({ notes: 1 })).toBe("notes");
    expect(tabFor({ sign: { what: "sign", kind: "dynamic" } })).toBe("dynamics");
    expect(tabFor({ sign: { what: "sign", kind: "crescendo" } })).toBe("dynamics");
    expect(tabFor({ sign: { what: "sign", kind: "8va" } })).toBe("dynamics");
    expect(tabFor({ sign: { what: "text", kind: "tempo" } })).toBe("text");
    expect(tabFor({ sign: { what: "sign", kind: "chord" } })).toBe("text");
    expect(tabFor({ sign: { what: "sign", kind: "segno" } })).toBe("bars");
    expect(tabFor({ bars: true, passage: true })).toBe("bars");
    expect(tabFor({ passage: true })).toBe("notes");
  });
  it("is none when nothing is selected", () => {
    expect(tabFor({})).toBeNull();
  });
});

describe("a drawing made larger", () => {
  it("has every place scaled with it, without being measured again", () => {
    const drawn: Drawn = { space: 10, staves: [{ row: 0, measure: 0, upTo: 1, ys: [10, 20], left: 5, right: 105, inner: 30 }],
      heads: new Map([["n", { x: 40, y: 12, w: 13, h: 10 }]]), signs: [{ cls: "dynam", measure: 0, text: "ff", rect: { x: 1, y: 2, w: 3, h: 4 } }] };
    const big = scaled(drawn, 2);
    expect(big.space).toBe(20);
    expect(big.staves[0]).toMatchObject({ ys: [20, 40], left: 10, right: 210, inner: 60 });
    expect(big.heads.get("n")).toEqual({ x: 80, y: 24, w: 26, h: 20 });
    expect(big.signs[0].rect).toEqual({ x: 2, y: 4, w: 6, h: 8 });
    expect(scaled(drawn, 1)).toBe(drawn);
  });
});

describe("a note drawn ahead", () => {
  it("has its stem up from the middle line down, down above it, and none on a whole note", () => {
    const ys = [0, 10, 20, 30, 40];
    expect(stemOf(30, ys, "quarter")).toBe(1);
    expect(stemOf(5, ys, "half")).toBe(-1);
    expect(stemOf(30, ys, "whole")).toBe(0);
  });
});
