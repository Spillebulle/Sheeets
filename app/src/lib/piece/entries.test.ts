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
