import { describe, expect, it } from "vitest";
import { bare, byName, dropIndex, entryFor, merged, moved, summary, type Setlist } from "./setlists";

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

  it("lists every set list by its name, numbers in counting order", () => {
    const list = (name: string, updated: number): Setlist => ({ id: name, name, created: 0, updated, revision: 1, items: [] });
    const all = [list("Concert 10", 3), list("autumn", 1), list("Concert 2", 2)];
    expect(byName(all).map((l) => l.name)).toEqual(["autumn", "Concert 2", "Concert 10"]);
    expect(all[0].name).toBe("Concert 10");     // not reordered in place
  });
});

describe("a set list changed here before the server had said what it is now", () => {
  const of = (ids: string, name = "Friday", notes: Record<string, string> = {}): Setlist => ({ id: "s", name, created: 0, updated: 0, revision: 1,
    items: [...ids].map((id) => ({ id, piece_id: `p-${id}`, note: notes[id] ?? "" })) });
  const ids = (l: Setlist) => l.items.map((i) => i.id).join("");

  it("keeps what both devices put in, and what neither took out", () => {
    expect(ids(merged(of("abc"), of("abcx"), of("aybc")))).toBe("aybcx");
    expect(ids(merged(of("abc"), of("ac"), of("ab")))).toBe("a");
  });
  it("takes the order of the device that changed it, this one's where both did", () => {
    expect(ids(merged(of("abc"), of("cab"), of("abc")))).toBe("cab");
    expect(ids(merged(of("abc"), of("abc"), of("bca")))).toBe("bca");
    expect(ids(merged(of("abc"), of("cab"), of("bcay")))).toBe("cayb");
  });
  it("keeps a name and a note changed on either", () => {
    const both = merged(of("ab"), of("ab", "Friday", { a: "mute" }), of("ab", "Saturday", { b: "sticks" }));
    expect([both.name, both.items.map((i) => i.note)]).toEqual(["Saturday", ["mute", "sticks"]]);
    expect(merged(of("ab"), of("ab", "Sunday"), of("ab", "Saturday")).name).toBe("Sunday");
  });
  it("is the server's where nothing was changed here", () => {
    expect(merged(of("ab"), of("ab"), of("cb", "New"))).toEqual(of("cb", "New"));
  });
});
