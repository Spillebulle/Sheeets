import { describe, expect, it } from "vitest";
import { bare, dropIndex, entryFor, moved, summary, type Setlist } from "./setlists";

describe("a set list", () => {
  it("moves an entry up, down, and no further than its ends", () => {
    expect(moved(["a", "b", "c"], 2, 0)).toEqual(["c", "a", "b"]);
    expect(moved(["a", "b", "c"], 0, 1)).toEqual(["b", "a", "c"]);
    expect(moved(["a", "b", "c"], 0, 99)).toEqual(["b", "c", "a"]);
    expect(moved(["a", "b", "c"], 1, -4)).toEqual(["b", "a", "c"]);
    expect(moved(["a", "b"], 7, 0)).toEqual(["a", "b"]);
  });

  it("sends the server an entry's id, piece and note and nothing else", () => {
    const entry = { ...entryFor({ id: "p1", title: "Radetzky", current_version_id: "v" }), note: "sticks" };
    expect(bare([entry])).toEqual([{ id: entry.id, piece_id: "p1", note: "sticks" }]);
    expect(entry.id).toMatch(/^[A-Za-z0-9_-]{6,40}$/);
    expect(entryFor({ id: "p1", title: "x", current_version_id: null }).id).not.toBe(entry.id);
  });

  it("says how many pieces it holds and how many are gone", () => {
    const list: Setlist = { id: "s", name: "Gig", created: 0, updated: 0, revision: 1, items: [] };
    expect(summary(list)).toBe("Empty");
    const items = [{ id: "e1", piece_id: "p", note: "" }, { id: "e2", piece_id: "q", note: "", missing: true }];
    expect(summary({ ...list, items })).toBe("2 pieces, 1 no longer in the library");
    expect(summary({ ...list, items: items.slice(0, 1) })).toBe("1 piece");
  });

  it("drops a dragged row before the first row whose middle is below the pointer", () => {
    const rows = [{ top: 0, height: 50 }, { top: 50, height: 50 }, { top: 100, height: 50 }];
    expect(dropIndex(rows, 10)).toBe(0);
    expect(dropIndex(rows, 60)).toBe(1);
    expect(dropIndex(rows, 80)).toBe(2);
    expect(dropIndex(rows, 400)).toBe(3);
  });
});
