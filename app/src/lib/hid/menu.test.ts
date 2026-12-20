import { describe, expect, it } from "vitest";
import { back, count, enter, find, level, marked, move, trail, type Item } from "./menu";

const tree: Item[] = [
  { id: "f:keys", name: "Keys", children: [{ id: "piano", name: "Piano" }, { id: "organ", name: "Organ" }] },
  { id: "f:strings", name: "Strings", children: [{ id: "violin", name: "Violin" }, { id: "viola", name: "Violas" }, { id: "cello", name: "Cello" }] },
  { id: "kit", name: "Drum kit" },
];

describe("a menu walked with the 4-D encoder", () => {
  it("opens on the instrument that plays, inside its family", () => {
    const at = find(tree, "viola")!;
    expect(at).toEqual([1, 1]);
    expect(marked(tree, at)?.name).toBe("Violas");
    expect(trail(tree, at)).toEqual(["Strings"]);
    expect(count(tree, at)).toBe("2 of 3");
  });
  it("turns through one level in both directions, round its ends: never stuck at the one chosen before", () => {
    const at = find(tree, "violin")!;
    expect(marked(tree, move(tree, at, -1))?.id).toBe("cello");
    expect(marked(tree, move(tree, at, 4))?.id).toBe("viola");
  });
  it("goes up a level with left, and into one with right, and chooses on the last level", () => {
    const up = back(find(tree, "organ")!)!;
    expect(marked(tree, up)?.name).toBe("Keys");
    const next = move(tree, up, 1);
    const inside = enter(tree, next);
    expect(inside.chosen).toBeNull();
    expect(level(tree, inside.at).map((i) => i.id)).toEqual(["violin", "viola", "cello"]);
    expect(enter(tree, inside.at).chosen?.id).toBe("violin");
    expect(back([1])).toBeNull();
  });
  it("chooses an item with no level under it at once", () => {
    expect(enter(tree, [2]).chosen?.id).toBe("kit");
  });
});
