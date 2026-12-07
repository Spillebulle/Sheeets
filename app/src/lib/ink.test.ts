import { describe, expect, it } from "vitest";
import { distance, flat, hasPressure, simplify, strokePath, unflat, type Pt } from "./ink";

describe("a stroke's points", () => {
  it("go to a flat list and back", () => {
    const points: Pt[] = [[0, 0, 0.5], [1.23456, -2, 0.257]];
    expect(flat(points)).toEqual([0, 0, 0.5, 1.2346, -2, 0.26]);
    expect(unflat([0, 0, 0.5, 1, 2, 0.3])).toEqual([[0, 0, 0.5], [1, 2, 0.3]]);
  });

  it("on a straight run are thinned to its ends, and a corner is kept", () => {
    const line: Pt[] = Array.from({ length: 50 }, (_, i) => [i, 0.001 * (i % 2), 0.5]);
    expect(simplify(line, 0.01)).toHaveLength(2);
    const corner: Pt[] = [[0, 0, 0.5], [5, 0, 0.5], [10, 0, 0.5], [10, 5, 0.5], [10, 10, 0.5]];
    expect(simplify(corner, 0.01)).toEqual([[0, 0, 0.5], [10, 0, 0.5], [10, 10, 0.5]]);
  });
});

describe("how a stroke is drawn", () => {
  it("is a line of one width where the pointer sent no pressure", () => {
    const drawn = strokePath([[0, 0, 0.5], [1, 1, 0.5], [2, 0, 0.5]], 0.1);
    expect(drawn.fill).toBe(false);
    expect(drawn.d.startsWith("M0 0")).toBe(true);
    expect(drawn.d.endsWith("L2 0")).toBe(true);
    expect(drawn.d).toContain("Q1 1");
  });

  it("is an outline, wider where the pen pressed, where it did", () => {
    const points: Pt[] = [[0, 0, 0.1], [1, 0, 0.9], [2, 0, 0.1]];
    expect(hasPressure(points)).toBe(true);
    const drawn = strokePath(points, 0.2);
    expect(drawn.fill).toBe(true);
    expect(drawn.d.endsWith("Z")).toBe(true);
    // the outline is further from the centre line in the middle than at the ends
    const ys = [...drawn.d.matchAll(/Q1 (-?[\d.]+)/g)].map((m) => Math.abs(Number(m[1])));
    expect(Math.max(...ys)).toBeGreaterThan(0.1);
  });

  it("is a dot for a single point", () => {
    const drawn = strokePath([[3, 4, 0.5]], 0.2);
    expect(drawn.fill).toBe(true);
    expect(drawn.d).toContain("a0.1 0.1");
  });
});

it("the distance to a stroke is to its nearest stretch", () => {
  const points: Pt[] = [[0, 0, 0.5], [10, 0, 0.5]];
  expect(distance(points, 5, 3)).toBeCloseTo(3);
  expect(distance(points, -4, 3)).toBeCloseTo(5);
  expect(distance([[1, 1, 0.5]], 4, 5)).toBeCloseTo(5);
});

describe("a stored stroke's outline", () => {
  it("is worked out once for the same points and again for new ones or a new width", async () => {
    const { storedStroke, strokePath, unflat } = await import("./ink");
    const pts = [0, 0, 0.5, 10, 5, 0.9, 20, 0, 0.2];
    const a = storedStroke(pts, 2);
    expect(storedStroke(pts, 2)).toBe(a);
    expect(a).toEqual(strokePath(unflat(pts), 2));
    expect(storedStroke(pts, 3)).not.toBe(a);
    expect(storedStroke([...pts], 3)).toEqual(storedStroke(pts, 3));
  });
});
