import { describe, expect, it } from "vitest";
import { cardTrouble } from "./readers";

describe("the reader's graphics card", () => {
  it("is named when it is gone, and when its reader is not heard from", () => {
    expect(cardTrouble("missing")?.badge).toBe("No graphics card");
    expect(cardTrouble("silent")?.badge).toBe("Fast reader away");
  });
  it("is not mentioned while it works, where there is none, or by a server from before it was asked", () => {
    for (const card of ["ok", null, undefined]) expect(cardTrouble(card)).toBeNull();
  });
});
