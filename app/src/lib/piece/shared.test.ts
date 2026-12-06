import { describe, expect, it } from "vitest";
import { drawingToShare, drawingsOf, entriesOf } from "./shared";

const A = { name: "drawing of p1" }, B = { name: "drawing of p2" };
const list = [
  { key: "0:p1", pieceId: "p1", versionId: "v1", drawing: A },
  { key: "1:p2", pieceId: "p2", versionId: "w1", drawing: B },
  { key: "2:p1", pieceId: "p1", versionId: "v1", drawing: null as typeof A | null },
];
const prints: Record<string, string> = { "0:p1": "10x16", "1:p2": "10x16" };

describe("a piece in a set list more than once", () => {
  it("its second entry shows the first entry's drawing: the one its edit session edits", () => {
    expect(drawingToShare(list, list[2], "v1", "10x16", (k) => prints[k])).toBe(A);
  });
  it("another version or another print is not shared, nor another piece's drawing", () => {
    expect(drawingToShare(list, list[2], "v2", "10x16", (k) => prints[k])).toBeNull();
    expect(drawingToShare(list, list[2], "v1", "8x12", (k) => prints[k])).toBeNull();
    expect(drawingToShare(list, { key: "3:p3", pieceId: "p3" }, "v1", "10x16", (k) => prints[k])).toBeNull();
  });
  it("an entry never shares with itself", () => {
    expect(drawingToShare(list, list[0], "v1", "10x16", (k) => prints[k])).toBeNull();
  });
  it("a drawing two entries share is counted once", () => {
    expect(drawingsOf([...list.slice(0, 2), { ...list[2], drawing: A }])).toEqual([A, B]);
  });
  it("the entries of a piece are found wherever they are", () => {
    expect(entriesOf(list, "p1")).toEqual([0, 2]);
  });
});
