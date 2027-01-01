import { describe, expect, it } from "vitest";
import { WHOLE } from "../viewer";
import { centreOf, deskPage, deskZoomOf, scrollFor, storedOf } from "./handover";

describe("handing the place over between Play and Edit", () => {
  it("Edit opens on the page Play shows", () => expect(deskPage({ entry: 0, page: 4, surface: "score", zoom: WHOLE, two: true }, { starts: [0, 20, 40, 60, 80] }, null)).toBe(4));
  it("the original on the stand opens Edit at the music page of the bar last seen", () => expect(deskPage({ entry: 0, page: 1, surface: "scan", zoom: WHOLE, two: false }, { starts: [0, 20, 40] }, 25)).toBe(2));   // original page 1, bar 25 is on music page 2
  it("the original on the stand with no bar seen opens Edit at the first page", () => expect(deskPage({ entry: 0, page: 3, surface: "scan", zoom: WHOLE, two: false }, { starts: [0, 20, 40] }, null)).toBe(1));
  it("the original on the stand before the drawing knows where its pages begin opens Edit at the first page", () =>
    expect(deskPage({ entry: 0, page: 3, surface: "scan", zoom: WHOLE, two: false }, { starts: [] }, 25)).toBe(1));
  it("Play's pinch becomes the desk's nearest size", () => expect(deskZoomOf({ z: 1.6, x: -10, y: -40 })).toBe(1.5));
  it("the desk is never smaller than the page Play shows, nor more than four times it", () => {
    expect(deskZoomOf(WHOLE)).toBe(1);
    expect(deskZoomOf({ z: 7, x: 0, y: 0 })).toBe(4);
  });
  it("the music under the middle of the screen stays under it", () => {
    const at = centreOf({ z: 2, x: -400, y: -600 }, { width: 800, height: 1200 }, { left: 0, top: 0, width: 800, height: 1131 });
    expect(scrollFor(at, { width: 800, height: 1100 }, { width: 1600, height: 2262 })).toEqual({ left: 400, top: 650 });
  });
  it("the whole page in Play opens the desk at its top left", () => {
    const at = centreOf(WHOLE, { width: 800, height: 1200 }, { left: 34, top: 10, width: 732, height: 1035 });
    expect(scrollFor(at, { width: 800, height: 1100 }, { width: 732, height: 1035 })).toEqual({ left: 0, top: 0 });
  });
  it("a bar the edits put in is named by the stored bar before it", () => {
    expect(storedOf([0, 1, null, 2, 3], 3)).toBe(2);
    expect(storedOf([0, 1, null, 2, 3], 2)).toBe(1);
    expect(storedOf([null, 0, 1], 0)).toBe(null);
  });
});
