import { describe, expect, it } from "vitest";
import { fromRuns, runsSize, toRuns } from "./runs";

const page = (w: number, h: number, dark: (x: number, y: number) => number) => Uint32Array.from({ length: w * h }, (_, k) => (dark(k % w, Math.floor(k / w)) << 24) >>> 0);
const back = (pixels: Uint32Array, w: number, h: number) => { const to = new Uint32Array(w * h).fill(7), runs = toRuns(pixels, w, h)!; expect(fromRuns(runs, to)).toBe(true); return { to, runs }; };

describe("a page's picture as runs", () => {
  it("comes back with every pixel as it was, whatever is on it", () => {
    let seed = 5;
    const random = () => (seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff;
    const kinds: [string, (x: number, y: number) => number][] = [
      ["nothing", () => 0], ["all ink", () => 255], ["grey all over", () => 90], ["noise", () => Math.floor(random() * 256)],
      ["staves and stems", (x, y) => (y % 40 < 20 && y % 5 === 0 ? 255 : x % 17 === 3 ? 200 : x % 17 === 4 ? 40 : 0)],
      ["sparse specks", () => (random() < 0.02 ? Math.floor(random() * 256) : 0)],
      ["one row unlike the rest", (x, y) => (y === 9 ? x % 256 : 0)]];
    for (const [w, h] of [[1, 1], [1, 90], [90, 1], [23, 31], [300, 200]]) for (const [, dark] of kinds) {
      const pixels = page(w, h, dark);
      expect(back(pixels, w, h).to).toEqual(pixels);
    }
  });
  it("is a small part of the pixels, and says its size", () => {
    const { runs } = back(page(1200, 1914, (x, y) => (y % 100 < 45 && y % 10 === 0 ? 255 : x % 60 === 7 && y % 100 < 40 ? 180 : 0)), 1200, 1914);
    expect(runs.length).toBeLessThan((1200 * 1914 * 4) / 40);
    expect(runsSize(runs)).toEqual({ width: 1200, height: 1914 });
  });
  it("is refused for a picture with a colour in it, which is kept another way", () => {
    const pixels = page(10, 10, () => 0);
    pixels[44] = 0xff0000ff;
    expect(toRuns(pixels, 10, 10)).toBeNull();
  });
  it("says so where bytes are missing, are for another size, or are another kind of picture", () => {
    const pixels = page(40, 40, (x, y) => (x * y) % 256), runs = toRuns(pixels, 40, 40)!;
    expect(fromRuns(runs.slice(0, runs.length - 9), new Uint32Array(1600))).toBe(false);
    expect(fromRuns(runs, new Uint32Array(1599))).toBe(false);
    expect(runsSize(new TextEncoder().encode("RIFF1234"))).toBeNull();
  });
});
