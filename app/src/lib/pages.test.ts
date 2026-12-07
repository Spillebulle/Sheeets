import { describe, expect, it } from "vitest";
import { canvasSize, pictureCoarse } from "./pages";

describe("a page's picture", () => {
  it("is the page's size in device pixels at the screen's density", () => {
    expect(canvasSize(443, 707, 1.25)).toEqual({ width: 554, height: 884 });
    expect(canvasSize(501, 799, 1.5)).toEqual({ width: 752, height: 1199 });
    expect(canvasSize(800, 1131, 1.5)).toEqual({ width: 1200, height: 1697 });
  });

  it("is never under one pixel to a point nor over three", () => {
    expect(canvasSize(400, 600, 0.8)).toEqual({ width: 400, height: 600 });
    expect(canvasSize(400, 600, 4)).toEqual({ width: 1200, height: 1800 });
  });

  it("is held under the ceiling on a page fit to a large screen's width, and is then coarse", () => {
    // Measured 2026-12-07 (NOTES.md): fit to width at 2560 x 1440 and 100 %,
    // 2,375 pixels across shown in 2,536; at 1707 x 960 and 150 %, in 2,526.
    expect(canvasSize(2536, 4046, 1)).toEqual({ width: 2375, height: 3789 });
    expect(pictureCoarse(2536, 4046, 1)).toBe(true);
    expect(canvasSize(1684, 2686, 1.5).width).toBe(2375);
    expect(pictureCoarse(1684, 2686, 1.5)).toBe(true);
  });

  it("is not coarse at the whole page on the tablet or a PC, nor fit to a 1080p screen's width", () => {
    expect(pictureCoarse(800, 1131, 1.5)).toBe(false);      // the tablet upright, fit to width
    expect(pictureCoarse(1280, 1810, 1.5)).toBe(false);     // lying down, fit to width
    expect(pictureCoarse(619, 987, 1.25)).toBe(false);      // two pages at 1920 x 1080, 125 %
    expect(pictureCoarse(1896, 3025, 1)).toBe(false);       // fit to width at 1920 x 1080, 100 %
    expect(pictureCoarse(600, 960, 4)).toBe(false);         // over three times is never asked for (at 4: 9.2 M)
  });
});
