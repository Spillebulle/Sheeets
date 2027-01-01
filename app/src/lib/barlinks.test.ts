import { describe, expect, it } from "vitest";
import { packed, unpacked, worked, type Link, type Maps } from "./barlinks";

const save = (is: string, bars: (number | null)[], of = "v1"): Link => ({ is, of, bars });

describe("which bar became which in the saves made here", () => {
  it("is kept as runs and comes back as it was", () => {
    const link = save("v2", [0, 1, null, null, 2, 5, 6]);
    expect(packed(link).runs).toEqual([[0, 0, 2], [2, -1, 2], [4, 2, 1], [5, 5, 2]]);
    expect(unpacked(packed(link))).toEqual(link);
    expect(unpacked(packed(save("v2", [])))).toEqual(save("v2", []));
  });
  it("leads on what was known of the version before: a bar put in, and one taken out", () => {
    const held: Record<string, Maps> = { v1: { v0: [0, null, 1, 2] } };
    // bar 1 of v1 taken out, one put in at the end
    expect(worked(save("v2", [0, 2, null]), [], (v) => held[v])).toEqual({ v1: [0, null, 1], v0: [0, null, null, 1] });
  });
  it("leads from one save of a stay to the next, each counted from the first version", () => {
    const two = save("v2", [0, null, 1, 2]), three = save("v3", [0, null, 1, null, 2]);
    // (the bar put in by v2 is in v3 too, at the same place)
    expect(worked(three, [two, three], () => undefined).v2).toEqual([0, 1, 2, 4]);
  });
  it("says nothing of a bar put in where it cannot be told which it is now", () => {
    const two = save("v2", [0, null, 1]), three = save("v3", [0, null, null, 1]);
    expect(worked(three, [two, three], () => undefined).v2).toEqual([0, undefined, 3]);
  });
});
