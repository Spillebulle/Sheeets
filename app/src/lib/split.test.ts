import { expect, it, vi } from "vitest";
import { OFFLINE, SAVING, pagesSaid, partLine, partName, splitOff, tickedAtFirst, whyNot, type Part } from "./split";

const part = (id: string, more: Partial<Part> = {}): Part => ({ part: id, name: id, title: `Invented: ${id}`, bars: 12, pages: [1], markings: 0, piece: null, ...more });

it("says which pages of the original are a part's", () => {
  expect([[], [4], [1, 2], [3, 4, 5], [2, 5, 6]].map(pagesSaid)).toEqual(["", "page 4 of the original", "pages 1 and 2 of the original",
    "pages 3 to 5 of the original", "pages 2, 5 and 6 of the original"]);
  expect(partLine(part("P1", { bars: 1, markings: 2 }))).toBe("1 bar · page 1 of the original · 2 markings");
});

it("ticks the one asked for, or all no piece was made of", () => {
  const parts = [part("P1"), part("P2", { piece: "made" }), part("P3")];
  expect([...tickedAtFirst(parts, null)]).toEqual(["P1", "P3"]);
  expect([...tickedAtFirst(parts, "P2")]).toEqual(["P2"]);
});

it("needs the server, and changes that are saved", () => {
  expect([whyNot({}, false, false), whyNot({}, true, true), whyNot({}, true, false)]).toEqual([OFFLINE, SAVING, ""]);
});

it("makes them one after another and stops between two", async () => {
  const post = vi.fn(async (_path: string, body: unknown) => ({ piece: `of ${(body as { part: string }).part}` }));
  const made: string[] = [];
  await splitOff({ post } as never, "p1", ["P1", "P2", "P3"], (_, id) => made.push(id), () => made.length === 2);
  expect(made).toEqual(["of P1", "of P2"]);
  expect(new Set(post.mock.calls.map(([, body]) => (body as { id: string }).id)).size).toBe(2);
});

it("a part is called by its name, and by its own tune where it has one: two cards, both Drums", () => {
  expect(partName({ name: "Timpani", title: "Overture: Timpani" }, "Overture")).toBe("Timpani");
  expect(partName({ name: "Drums", title: "Second March: Drums" }, "March cards")).toBe("Second March: Drums");
  expect(partName({ name: "", title: "Overture" }, "Overture")).toBe("Overture");
});
