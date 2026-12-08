import { describe, expect, it } from "vitest";
import type { Marking, Placed } from "./marks";
import { paintMarks, partFont, type Paint2D } from "./markcanvas";
import { stampDef } from "./stamps";
import { inkColour } from "./viewer";

/** A 2D context that writes down what is asked of it, with the transform kept as a, d, e, f. */
function recorder() {
  const calls: { op: string; at: number[]; args: unknown[]; style: Record<string, unknown> }[] = [];
  let t = [1, 0, 0, 1, 0, 0];
  const stack: number[][] = [];
  const ctx = {
    fillStyle: "", strokeStyle: "", lineWidth: 1, lineCap: "butt", lineJoin: "miter", globalAlpha: 1, font: "", textAlign: "start", textBaseline: "alphabetic",
    save() { stack.push([...t]); }, restore() { t = stack.pop()!; },
    setTransform(a: number, b: number, c: number, d: number, e: number, f: number) { t = [a, b, c, d, e, f]; },
    getTransform() { return { a: t[0], d: t[3], e: t[4], f: t[5] }; },
    translate(x: number, y: number) { t = [t[0], 0, 0, t[3], t[4] + t[0] * x, t[5] + t[3] * y]; },
    scale(x: number, y: number) { t = [t[0] * x, 0, 0, t[3] * y, t[4], t[5]]; },
    setLineDash(d: number[]) { calls.push({ op: "dash", at: [...t], args: [d], style: {} }); },
    fill(p: unknown) { calls.push({ op: "fill", at: [...t], args: [p], style: { fill: ctx.fillStyle, alpha: ctx.globalAlpha } }); },
    stroke(p: unknown) { calls.push({ op: "stroke", at: [...t], args: [p], style: { stroke: ctx.strokeStyle, width: ctx.lineWidth, alpha: ctx.globalAlpha } }); },
    fillText(s: string, x: number, y: number) { calls.push({ op: "text", at: [...t], args: [s, x, y], style: { font: ctx.font, fill: ctx.fillStyle, align: ctx.textAlign } }); },
  };
  return { ctx: ctx as unknown as Paint2D, calls };
}
const path = (d: string) => ({ d }) as unknown as Path2D;
const base = { id: "a", layer: "mine", colour: "blue", anchor: { surface: "score", version: "v", measure: 0, staff: 1, fx: 0, sy: 0 } } as const;
const at = (m: Marking, x = 0.25, y = 0.5, unit = 0.02): Placed => ({ m, page: 1, x, y, unit, x2: x, y2: y });
const opts = (o: Partial<Parameters<typeof paintMarks>[2]> = {}) => ({ K: 1000, sx: 1.2, sy: 1.2, night: false, pass: "ink" as const, fonts: { ui: "Archivo" }, path, ...o });

describe("markings painted onto a canvas", () => {
  it("place a pen stroke where MarkArt's transform does, at the canvas's scale", () => {
    const { ctx, calls } = recorder();
    const ink = { ...base, kind: "ink", tool: "pen", width: 0.1, points: [0, 0, 0.5, 1, 1, 0.5] } as Marking;
    paintMarks(ctx, [at(ink)], opts());
    expect(calls).toHaveLength(2);
    const s = calls[1];
    expect(s.op).toBe("stroke");
    // translate(0.25 K, 0.5 K) scale(0.02 K), then the canvas's 1.2 device pixels a unit
    expect(s.at[4]).toBeCloseTo(1.2 * 250);
    expect(s.at[5]).toBeCloseTo(1.2 * 500);
    expect(s.at[0]).toBeCloseTo(1.2 * 20);
    expect(s.style).toMatchObject({ stroke: inkColour("blue", false), width: 0.1, alpha: 1 });
  });

  it("put the highlighter's strokes in their own pass, see-through as MarkArt's are, and leave them out of the other", () => {
    const glow = { ...base, id: "h", kind: "ink", tool: "highlighter", width: 0.4, points: [0, 0, 0.5, 2, 0, 0.5] } as Marking;
    const pen = { ...base, id: "p", kind: "ink", tool: "pen", width: 0.1, points: [0, 0, 0.5, 1, 1, 0.5] } as Marking;
    const day = recorder(), night = recorder(), rest = recorder();
    paintMarks(day.ctx, [at(glow), at(pen)], opts({ pass: "highlight" }));
    paintMarks(night.ctx, [at(glow)], opts({ pass: "highlight", night: true }));
    paintMarks(rest.ctx, [at(glow), at(pen)], opts());
    expect(day.calls.filter((c) => c.op === "stroke").map((c) => c.style.alpha)).toEqual([0.4]);
    expect(night.calls.filter((c) => c.op === "stroke").map((c) => c.style.alpha)).toEqual([0.45]);
    expect(rest.calls.filter((c) => c.op === "stroke").map((c) => c.style.width)).toEqual([0.1]);
  });

  it("leave out a marking that is hidden while it is moved", () => {
    const { ctx, calls } = recorder();
    const pen = { ...base, kind: "ink", tool: "pen", width: 0.1, points: [0, 0, 0.5, 1, 1, 0.5] } as Marking;
    paintMarks(ctx, [at(pen)], opts({ hide: new Set(["a"]) }));
    expect(calls.filter((c) => c.op !== "dash")).toHaveLength(0);
  });

  it("draw a stamp's glyph the right way up, as StampArt flips it", () => {
    const { ctx, calls } = recorder();
    const accent = { ...base, kind: "stamp", stamp: "accent", size: 1 } as Marking;
    paintMarks(ctx, [at(accent)], opts({ sx: 1, sy: 1 }));
    const g = stampDef("accent")!.parts[0] as { s: number };
    const fill = calls.find((c) => c.op === "fill")!;
    expect(fill.at[0]).toBeCloseTo(20 * g.s / 1000);
    expect(fill.at[3]).toBeCloseTo(-20 * g.s / 1000);
  });

  it("set a note's lines at the size they have on the canvas, one under another", () => {
    const { ctx, calls } = recorder();
    const note = { ...base, kind: "text", text: "count\n4 bars", size: 1 } as Marking;
    paintMarks(ctx, [at(note)], opts({ sx: 1.5, sy: 1.5 }));
    const lines = calls.filter((c) => c.op === "text");
    expect(lines.map((c) => c.args[0])).toEqual(["count", "4 bars"]);
    expect(lines[0].style.font).toBe("600 30px Archivo");
    expect(lines[1].at[5] - lines[0].at[5]).toBeCloseTo(1.25 * 20 * 1.5);
  });

  it("set a stamp's words in the faces StampArt gives them", () => {
    expect(partFont("word", 12, { ui: "Archivo" })).toBe("700 12px Archivo");
    expect(partFont("digit", 12, { ui: "Archivo" })).toBe("800 12px Archivo");
    expect(partFont("italic", 12, { ui: "Archivo" })).toMatch(/^italic 700 12px Georgia/);
  });
});
