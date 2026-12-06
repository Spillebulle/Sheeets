import { describe, expect, it } from "vitest";
import { stavesPdf } from "./stavespdf";

describe("the measuring run's original", () => {
  it("is a PDF of as many pages as asked, its cross-reference pointing at each object", () => {
    const pdf = stavesPdf(4), text = String.fromCharCode(...pdf);
    expect(text.startsWith("%PDF-1.4\n")).toBe(true);
    expect(text).toContain("/Count 4");
    const offsets = [...text.matchAll(/^(\d{10}) 00000 n $/gm)].map((m) => Number(m[1]));
    offsets.forEach((at, k) => expect(text.slice(at, at + 12)).toMatch(new RegExp(`^${k + 1} 0 obj`)));
  });
});
