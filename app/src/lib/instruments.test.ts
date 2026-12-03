import { describe, expect, it } from "vitest";
import { abbreviation, another, found, INSTRUMENTS } from "./tools";

const flute = INSTRUMENTS.flatMap((f) => f.list).find((i) => i.name === "Flute")!;

describe("instruments put into a score", () => {
  it("numbers a second one of a kind, and the first with it", () => {
    expect(another(flute, ["Oboe"])).toEqual({ name: "Flute", short: "Fl.", first: null });
    expect(another(flute, ["Oboe", "Flute"])).toEqual({ name: "Flute 2", short: "Fl. 2", first: 1 });
    expect(another(flute, ["Flute 1", "Flute 3"])).toEqual({ name: "Flute 4", short: "Fl. 4", first: null });
  });
  it("finds them by name or family, and their short names", () => {
    expect(found("brass band").map((f) => f.family)).toEqual(["Brass band"]);
    expect(found("triang").flatMap((f) => f.list.map((i) => i.name))).toEqual(["Triangle", "Triangle, small"]);
    expect(found("stortromme").flatMap((f) => f.list.map((i) => [i.name, i.lines]))).toEqual([["Bass drum", 1]]);
    expect(found("china").flatMap((f) => f.list.map((i) => i.name))).toContain("China cymbal");
    expect([abbreviation("Flute 2"), abbreviation("Flute"), abbreviation("Kazoo")]).toEqual(["Fl. 2", "Fl.", ""]);
  });
});
