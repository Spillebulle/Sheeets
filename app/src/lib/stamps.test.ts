import { describe, expect, it } from "vitest";
import { GLYPHS } from "./glyphs";
import { GROUPS, isSpan, spanPath, SPANS, stampDef, STAMPS } from "./stamps";

describe("the stamps", () => {
  it("each have an id of their own, a name, a group that exists and something to draw", () => {
    const ids = new Set(STAMPS.map((s) => s.id));
    expect(ids.size).toBe(STAMPS.length);
    for (const s of STAMPS) {
      expect(s.label).toBeTruthy();
      expect(GROUPS).toContain(s.group);
      expect(s.parts.length).toBeGreaterThan(0);
      for (const part of s.parts) if ("g" in part) expect(GLYPHS[part.g], `${s.id} uses ${part.g}`).toBeDefined();
      const [, , w, h] = s.box;
      expect(w).toBeGreaterThan(0);
      expect(h).toBeGreaterThan(0);
      expect(w).toBeLessThan(5);
    }
  });

  it("hold what a percussionist reaches for", () => {
    for (const id of ["note-quarter", "note-eighth", "note-sixteenth", "note-half", "note-whole", "head-x", "grace",
      "rest-quarter", "rest-eighth", "rest-half", "rest-whole", "breath", "caesura", "fermata",
      "dyn-pp", "dyn-p", "dyn-mp", "dyn-mf", "dyn-f", "dyn-ff", "dyn-fp", "dyn-sfz",
      "accent", "marcato", "staccato", "tenuto", "roll-3", "stick-r", "stick-l", "count-1", "count-and",
      "watch", "ring", "segno", "coda", "word-vs", "word-tacet", "word-mallets", "word-sticks"]) {
      expect(stampDef(id), id).toBeDefined();
    }
    for (const id of ["cresc", "dim", "slur", "line", "bracket", "arrow"]) expect(isSpan(id), id).toBe(true);
    expect(isSpan("accent")).toBe(false);
    expect(SPANS.every((s) => !stampDef(s.id))).toBe(true);
  });

  it("put a note's head, not its stem, on the point tapped", () => {
    const [x, y, w, h] = stampDef("note-quarter")!.box;
    expect(x).toBeCloseTo(-0.1475, 2);            // half a notehead to the left
    expect(y).toBeLessThan(-0.8);                 // the stem goes up
    expect(y + h).toBeCloseTo(0.141, 2);
    expect(w).toBeCloseTo(0.332, 2);
    const down = stampDef("note-quarter-down")!.box;
    expect(down[1]).toBeCloseTo(-0.141, 2);       // turned: the stem goes down
    expect(down[1] + down[3]).toBeGreaterThan(0.8);
  });
});

describe("a span's line", () => {
  const nums = (d: string) => d.match(/-?[\d.]+/g)!.map(Number);

  it("opens a crescendo at its end and a diminuendo at its start", () => {
    expect(nums(spanPath("cresc", 0, 0, 10, 0, 2).d)).toEqual([10, 1, 0, 0, 10, -1]);
    expect(nums(spanPath("dim", 0, 0, 10, 0, 2).d)).toEqual([0, 1, 10, 0, 0, -1]);
  });

  it("follows a slanted drag", () => {
    const [ax, ay, , , bx, by] = nums(spanPath("cresc", 0, 0, 3, 4, 1).d);
    expect(Math.hypot(ax - bx, ay - by)).toBeCloseTo(1);         // the opening is across the line
    expect((ax + bx) / 2).toBeCloseTo(3);
    expect((ay + by) / 2).toBeCloseTo(4);
  });

  it("bends a slur over the notes whichever way it was dragged", () => {
    const right = nums(spanPath("slur", 0, 0, 10, 0, 1).d), left = nums(spanPath("slur", 10, 0, 0, 0, 1).d);
    expect(right[3]).toBeLessThan(0);
    expect(left[3]).toBeLessThan(0);
    expect(nums(spanPath("slur-under", 0, 0, 10, 0, 1).d)[3]).toBeGreaterThan(0);
  });

  it("is dashed only when it is the dashed line, and an unknown one is a plain line", () => {
    expect(spanPath("dashed", 0, 0, 1, 0, 1).dashed).toBe(true);
    expect(spanPath("something-new", 0, 0, 1, 0, 1)).toEqual({ d: "M0 0L1 0", dashed: false });
    expect(spanPath("arrow", 0, 0, 10, 0, 1).d).toContain("M9.3 0.42L10 0L9.3 -0.42");
  });
});
