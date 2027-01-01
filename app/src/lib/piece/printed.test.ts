import { describe, expect, it } from "vitest";
import { onScan } from "../feedback";
import type { Entry } from "./entries.svelte";
import { barNamed, barsNamed } from "./places.svelte";
import { barsRead, pageOfBar, sameOf, type Printed } from "./printed";

const printed: Printed = [
  { parts: ["P1"], pages: [[1, 0, 20], [2, 20, 12]] },
  { parts: ["P2", "P3"], pages: [[3, 0, 25]] },
];

describe("a piece of several printed parts", () => {
  it("has each bar on its own part's page", () => {
    expect(pageOfBar(printed, "P1", 21)).toBe(2);
    expect(pageOfBar(printed, "P3", 21)).toBe(3);
    expect(pageOfBar(printed, null, 3)).toBe(1);
    expect(pageOfBar(printed, "P2", 30)).toBeNull();        // an empty bar that fills the part up
    expect(pageOfBar(undefined, "P1", 3)).toBeNull();
  });

  it("never shows a bar at another paper's place", () => {
    const boxes = { P1: { 4: [1, 0.1, 0.1, 0.3, 0.2] }, P2: { 5: [3, 0.1, 0.1, 0.3, 0.2] } } as unknown as Parameters<typeof onScan>[0];
    expect(onScan(boxes, "P2", 4, 4, sameOf(printed, "P2"))).toBeNull();
    expect(onScan(boxes, "P3", 5, 5, sameOf(printed, "P3"))?.page).toBe(3);
    expect(onScan(boxes, "P2", 4, 4, sameOf(undefined, "P2"))?.page).toBe(1);      // a score's other staff, as ever
  });

  it("knows which bars a page of the original holds", () => {
    expect(barsRead(printed, [2])).toEqual([20, 32]);
    expect(barsRead(printed, [3])).toEqual([0, 25]);
    expect(barsRead(printed, [9])).toBeNull();
  });
});

describe("bar numbers that begin again", () => {
  const entry = { drawing: { shown: new Map([[1, { numbers: ["1", "2", "3", "1", "2", "3", "4"] }]]) } } as unknown as Entry;
  it("name every bar that has the number", () => {
    expect(barsNamed(entry, " 2 ")).toEqual([1, 4]);
    expect(barsNamed(entry, "9")).toEqual([]);
    expect(barsNamed(entry, "")).toEqual([]);
  });
  it("go to the next of them, else the first", () => {
    expect(barNamed(entry, "2", 2)).toBe(4);
    expect(barNamed(entry, "2", 5)).toBe(1);
    expect(barNamed(entry, "9", 0)).toBeNull();
  });
});
