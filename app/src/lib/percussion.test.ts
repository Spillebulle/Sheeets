import { describe, expect, it } from "vitest";
import sounds from "./sounds.json";
import { also, PERCUSSION, percussion, search, taste } from "./percussion";

const keys = (text: string) => search(text).map((one) => one.key);

describe("finding a percussion instrument", () => {
  it("is all of them before anything is typed", () => expect(keys("")).toHaveLength(PERCUSSION.length));
  it("has what is called that before what is only called something like it", () => {
    expect(keys("tam")[0]).toBe("tamtam");
    expect(keys("glo")[0]).toBe("glockenspiel");
    expect(keys("triangle")[0]).toBe("triangle");
  });
  it("knows the names in other languages and the short ones", () => {
    expect([keys("stortromme")[0], keys("gran cassa")[0], keys("Große Trommel".toLowerCase().replace("ß", "ss"))[0], keys("S. Dr.")[0], keys("klokkespill")[0]]).toEqual(["bass", "bass", "bass", "snare", "glockenspiel"]);
    expect(also(percussion("bass")!, "stortr")).toBe("stortromme");
    expect(also(percussion("bass")!, "bass")).toBeNull();
  });
  it("takes the beginnings of words in any order", () => {
    expect(keys("cym sus")[0]).toBe("suspended");
    expect(keys("wo bl")[0]).toBe("wood");
  });
  it("has a whole family by its name, and nothing for nonsense", () => {
    expect(keys("drum kit")).toContain("china");
    expect(keys("zzz")).toEqual([]);
  });
  it("lets every one be heard", () => {
    const there = { ...sounds.sounds, ...sounds.like };
    for (const one of PERCUSSION) {
      const made = taste(one);
      expect(made.notes.length + made.strokes.length).toBeGreaterThan(0);
      for (const what of one.heard) expect(there).toHaveProperty(what);
    }
  });
});
