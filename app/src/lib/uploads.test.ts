import { expect, test } from "vitest";
import { apart, formFor, stage, warning } from "./uploads";

const file = (name: string, type = "") => new File(["x"], name, { type });

test("each PDF is a piece, and images are the pages of one in the order of their numbers", () => {
  const { staged, refused } = stage([file("a.pdf"), file("page 10.jpg"), file("page 2.jpg"), file("b.PDF"), file("notes.txt")]);
  expect(staged.map((s) => s.files.map((f) => f.name))).toEqual([["a.pdf"], ["b.PDF"], ["page 2.jpg", "page 10.jpg"]]);
  expect(refused).toEqual(["notes.txt"]);
  expect(new Set(staged.map((s) => s.id)).size).toBe(3);
});

test("the images can be made a piece each, and nothing else moves", () => {
  const { staged } = stage([file("a.pdf"), file("1.png"), file("2.png")]);
  expect(apart(staged, staged[1].id).map((s) => s.files.map((f) => f.name))).toEqual([["a.pdf"], ["1.png"], ["2.png"]]);
});

test("a fourth piece to be read is worth a word, and one kept as it is never is", () => {
  expect(warning(3, true)).toBeNull();
  expect(warning(4, true)).toContain("4 pieces");
  expect(warning(40, false)).toBeNull();
});

test("what is sent says whether it is to be read, and a title only where one was written", () => {
  const [item] = stage([file("a.pdf")]).staged;
  const form = formFor(item, false);
  expect(form.get("read")).toBe("0");
  expect(form.get("id")).toBe(item.id);
  expect(form.has("title")).toBe(false);
  expect(formFor({ ...item, title: " March " }, true).get("title")).toBe("March");
});
