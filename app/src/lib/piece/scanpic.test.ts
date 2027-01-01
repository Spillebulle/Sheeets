// @vitest-environment node
import { describe, expect, it } from "vitest";
import { pngSize } from "./scanpic";

describe("the size of an original's page", () => {
  it("is read from the head of its picture, and from nothing else", () => {
    const head = new Uint8Array(24);
    head.set([0x89, 0x50, 0x4E, 0x47, 13, 10, 26, 10, 0, 0, 0, 13, 0x49, 0x48, 0x44, 0x52, 0, 0, 0x08, 0x98, 0, 0, 0x0C, 0xE4]);
    expect(pngSize(head)).toEqual({ width: 2200, height: 3300 });
    expect([pngSize(head.slice(0, 20)), pngSize(new Uint8Array([0xFF, 0xD8, 0xFF, ...new Array(30).fill(1)]))]).toEqual([null, null]);
  });
});
