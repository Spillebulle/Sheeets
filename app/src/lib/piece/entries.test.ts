import { describe, expect, it } from "vitest";
import { Entries, type Entry } from "./entries.svelte";

// A piece twice in a set list shares one drawing and one edit session
// (`shared.ts`): a version made by either copy is both copies' version.
const api = { get: () => new Promise(() => {}) } as never;
const marks = { sync: () => {} } as unknown as Entry["marks"];
const drawing = { name: "the one drawing of p1" } as unknown as Entry["drawing"];
const entry = (n: number, pieceId: string, versionId: string): Entry => ({
  key: `${n}:${pieceId}`, n, pieceId, title: "", note: "", piece: { id: pieceId, current_version_id: versionId } as Entry["piece"], versionId,
  version: null, drawing: pieceId === "p1" ? drawing : null, doubts: [], scanPages: 0, counted: 0, surface: "score", marks, rev: 0, problem: "", hidden: [],
});

describe("a piece twice in a set list", () => {
  it("a batch saved from one copy moves every copy of the piece to the new version", () => {
    const entries = new Entries(api, { setlistId: "s1" });
    entries.list = [entry(0, "p1", "v1"), entry(1, "p2", "w1"), entry(2, "p1", "v1")];
    entries.batchSaved("p1", "v2");
    expect(entries.list.map((e) => e.versionId)).toEqual(["v2", "w1", "v2"]);
    expect(entries.list[2].piece?.current_version_id).toBe("v2");
  });
});

describe("an older version opened from the history", () => {
  it("is drawn as it is: the edits not sent yet are not put on it, and the current version still has them", () => {
    localStorage.setItem("sheeets.unsent.p1", JSON.stringify({ pieceId: "p1", base: "v9", previous: "v9", history: { done: [[{ op: "move", part: "P1", measure: 0 }]], undone: [] },
      sent: 0, at: 0, takes: [] }));
    try {
      const current = new Entries(api, { pieceId: "p1" });
      expect([current.older, current.editsOf("p1")?.on]).toEqual([false, "v9"]);
      const older = new Entries(api, { pieceId: "p1", versionId: "v3" });
      expect([older.older, older.editsOf("p1")]).toEqual([true, null]);
    } finally { localStorage.removeItem("sheeets.unsent.p1"); }
  });
});
