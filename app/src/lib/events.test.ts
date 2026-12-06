import { describe, expect, it } from "vitest";
import { currentRow, eventsPath, FILTERS, merged, olderLine, opens, unsentLine, type PieceEvent } from "./events";

const e = (id: string, at: number): PieceEvent => ({ id, at, device: null, kind: "edit", line: `row ${id}`, version_id: null, detail: {}, backfilled: false });

describe("the history of a piece", () => {
  it("a page of older rows is put under the ones held, once each", () => expect(merged([e("b", 20), e("a", 30)], [e("b", 20), e("c", 10)]).map((x) => x.id)).toEqual(["a", "b", "c"]));

  it("rows made in the same tick of the clock keep the server's order", () =>
    expect(merged([e("x2", 5)], [e("x1", 5), e("x3", 5)]).map((x) => x.id)).toEqual(["x3", "x2", "x1"]));

  it("edits not yet sent are a line of their own, never a row of the history", () => {
    expect(unsentLine(3)).toBe("Not sent yet: 3 changes");
    expect(unsentLine(1)).toBe("Not sent yet: 1 change");
    expect(unsentLine(0)).toBeNull();
  });

  it("the filter is asked of the server", () => expect(eventsPath("p1", "doubt", "30:x")).toBe("/api/pieces/p1/events?kind=doubt&before=30%3Ax"));

  it("all of it, from the newest, asks for no kind and no place", () => {
    expect(eventsPath("p1", "all", null)).toBe("/api/pieces/p1/events");
    expect(eventsPath("p1", "all", "1733482000.5:abc")).toBe("/api/pieces/p1/events?before=1733482000.5%3Aabc");
  });

  it("reading the original is its own filter, named with the two names", () => {
    expect(FILTERS.map((f) => f.id)).toEqual(["all", "edit", "doubt", "proofread", "drawing", "reading"]);
    expect(FILTERS.find((f) => f.id === "reading")?.label).toBe("Reading the original");
  });

  it("an older version says when it was made and that it is not the current one", () => {
    const made = new Date(2026, 11, 6, 14, 5).getTime() / 1000;
    expect(olderLine(made)).toBe("A version from 6 Dec 2026, 14:05, not the current one");
    expect(olderLine(null)).toBe("A version that is not the current one");
  });
});

describe("the current version's rows", () => {
  const v = (id: string, version: string | null): PieceEvent => ({ ...e(id, 1), version_id: version });
  it("only a row of another version opens one; the current version's newest row says it is the current one", () => {
    const rows = [v("d", "v2"), v("c", "v2"), v("b", "v1"), v("a", null)];
    expect(rows.map((r) => opens(r, "v2"))).toEqual([false, false, true, false]);
    expect(currentRow(rows, "v2")).toBe("d");
    expect(currentRow(rows, null)).toBeNull();
  });
});
