// @vitest-environment jsdom
import { beforeAll, describe, expect, it } from "vitest";
import { engraver, SCREEN, type Engraver } from "./drawings.fixture";
import engraved from "./engraved.json";
import { asOutlines, outlineAt, outlinesIn } from "./glyphs";

/** An outline as the corners it goes through, whatever way it is written: moved by `at` on the way. */
function corners(d: string, at: (x: number, y: number) => [number, number] = (x, y) => [x, y]): number[][] {
  const out: number[][] = [];
  let x = 0, y = 0, sx = 0, sy = 0;
  for (const [, c, text] of d.matchAll(/([a-zA-Z])([^a-zA-Z]*)/g)) {
    const v = (text.match(/-?(?:\d+\.?\d*|\.\d+)/g) ?? []).map(Number);
    if (c === "z") { x = sx; y = sy; out.push([]); continue; }
    if (c === "h") for (const n of v) out.push(at(x += n, y));
    else if (c === "v") for (const n of v) out.push(at(x, y += n));
    else {
      const size = { M: 2, m: 2, l: 2, c: 6, s: 4 }[c]!;
      expect(v.length % size, d).toBe(0);
      for (let k = 0; k < v.length; k += size) {
        for (let i = 0; i < size; i += 2) out.push(at((c === "M" ? 0 : x) + v[k + i], (c === "M" ? 0 : y) + v[k + i + 1]));
        [x, y] = [(c === "M" ? 0 : x) + v[k + size - 2], (c === "M" ? 0 : y) + v[k + size - 1]];
        if (c === "M" || c === "m") [sx, sy] = [x, y];
      }
    }
  }
  return out;
}

describe("a sign's outline written where it stands", () => {
  it("goes through the same places as the glyph moved, scaled and turned over", () => {
    for (const [code, d] of Object.entries(engraved as Record<string, string>)) {
      const got = outlineAt(d, 4520, 2030, 0.72, 0.72);
      expect(got, code).not.toBeNull();
      const want = corners(d, (x, y) => [4520 + 0.72 * x, 2030 - 0.72 * y]), have = corners(got!);
      expect(have.length, code).toBe(want.length);
      // (a hundredth is lost at each corner; 26 of these units are a pixel of the tablet's page)
      have.forEach((p, k) => p.forEach((n, i) => expect(Math.abs(n - want[k][i]), `${code} corner ${k}`).toBeLessThan(1)));
    }
  });

  let e: Engraver;
  beforeAll(async () => { e = await engraver(SCREEN); });

  it("takes the place of every use of a page the engraver draws, and changes nothing else in it", () => {
    const page = e.shown(12, [0, 4, 8]), outlines = outlinesIn(page), got = asOutlines(page, (id) => outlines.get(id));
    expect(outlines.size).toBeGreaterThan(2);
    expect((page.match(/<use/g) ?? []).length).toBeGreaterThan(30);
    expect(got).not.toContain("<use");
    expect(got.replace(/<path data-glyph="[^>]*>/g, "")).toBe(page.replace(/<use[^>]*>/g, ""));
    expect([...got.matchAll(/data-glyph="([^"]+)" data-at="([^"]+)"/g)].map((m) => [m[1], m[2]]))
      .toEqual([...page.matchAll(/<use xlink:href="#([^"]+)" transform="([^"]+)"/g)].map((m) => [m[1], m[2]]));
  });

  it("leaves a use whose glyph it does not know, or cannot say the outline of", () => {
    const use = '<use xlink:href="#E0A4-a" transform="translate(1, 2) scale(0.72, 0.72)" />';
    expect(asOutlines(use, () => null)).toBe(use);
    expect(asOutlines(use, () => "M0 0A5 5 0 0 1 3 3z")).toBe(use);
  });
});
