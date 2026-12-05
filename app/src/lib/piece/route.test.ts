import { describe, expect, it } from "vitest";
import { addressOf, pieceRoute, redirectOf } from "./route";

describe("piece addresses", () => {
  it("an old link to correct a doubt lands in Edit at that doubt", () => {
    expect(redirectOf(["edit", "p1", "12"])).toBe("piece/p1/edit/12");
    expect(redirectOf(["review", "p1"])).toBe("piece/p1/check");
    expect(redirectOf(["proof"])).toBe("review");
    expect(redirectOf(["library"])).toBeNull();
  });
  it("the other old links go to the mode they meant", () => {
    expect(redirectOf(["view", "p1"])).toBe("piece/p1/play");
    expect(redirectOf(["edit", "p1"])).toBe("piece/p1/edit");
    expect(redirectOf(["proof", "p1"])).toBe("piece/p1/check");
    expect(redirectOf(["piece", "p1"])).toBe("piece/p1/play");
  });
  it("a piece address round-trips through its parts", () => {
    for (const a of ["piece/p1/play", "piece/p1/check/12", "piece/p1/edit/12", "piece/p1/edit/b12.0", "piece/p1/play/v/v9", "play/s1/2/edit", "play/s1/2"]) {
      expect(addressOf(pieceRoute(a.split("/"))!)).toBe(a);
    }
  });
  it("an address that names no mode, or an impossible mix, is not a piece route", () => {
    expect(pieceRoute(["piece", "p1"])).toBeNull();
    expect(pieceRoute(["piece", "p1", "dance"])).toBeNull();
    expect(pieceRoute(["piece", "p1", "play", "12"])).toBeNull();
    expect(pieceRoute(["piece", "p1", "edit", "v", "v9"])).toBeNull();
    expect(pieceRoute(["library"])).toBeNull();
  });
  it("a set list with no entry starts at the first", () => {
    expect(pieceRoute(["play", "s1"])).toEqual({ kind: "setlist", setlistId: "s1", entry: 0, mode: "play" });
  });
});
