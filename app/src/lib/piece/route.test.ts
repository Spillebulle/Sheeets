import { describe, expect, it } from "vitest";
import { addressOf, backToCurrent, pieceRoute, redirectOf, setlistAddress, type PieceRoute } from "./route";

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
    for (const a of ["piece/p1/play", "piece/p1/check/12", "piece/p1/edit/12", "piece/p1/edit/b12.0", "piece/p1/play/v/v9", "piece/p1/play/history", "play/s1/2/edit", "play/s1/2"]) {
      expect(addressOf(pieceRoute(a.split("/"))!)).toBe(a);
    }
  });
  it("the library's way to an older version opens the piece in Play with its History", () => {
    expect(pieceRoute(["piece", "p1", "play", "history"])).toEqual({ kind: "piece", pieceId: "p1", mode: "play", doubt: "", version: "", history: true });
    expect(pieceRoute(["piece", "p1", "edit", "history"])).toMatchObject({ mode: "edit", doubt: "history" });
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
  it("a set list names the entry on the stand in Edit and Check, and stays as opened in Play", () => {
    const opened = { address: "play/s1", route: pieceRoute(["play", "s1"]) as Extract<PieceRoute, { kind: "setlist" }> };
    expect(setlistAddress(opened, 1, "edit")).toBe("play/s1/1/edit");
    expect(setlistAddress(opened, 0, "check")).toBe("play/s1/0/check");
    expect(setlistAddress(opened, 1, "play")).toBe("play/s1");
  });
  it("a set list opened straight into Edit goes back to Play on the entry it was opened at", () => {
    const opened = { address: "play/s1/2/edit", route: pieceRoute(["play", "s1", "2", "edit"]) as Extract<PieceRoute, { kind: "setlist" }> };
    expect(setlistAddress(opened, 0, "play")).toBe("play/s1/2");
  });
});

describe("leaving an older version", () => {
  it("back to the current version goes back where the history was opened, on this screen", () => {
    expect(backToCurrent("piece/p1/check", "piece/p1", "piece/p1/play")).toBeNull();
    expect(backToCurrent("piece/p1/play", "piece/p1", "piece/p1/play")).toBeNull();
    expect(backToCurrent("play/s1", "play/s1", "play/s1")).toBeNull();
    expect(backToCurrent("play/s1/1/edit", "play/s1", "play/s1")).toBeNull();
  });
  it("opened from anywhere else, or from another older version, it is this screen in Play", () => {
    expect(backToCurrent("", "piece/p1", "piece/p1/play")).toBe("piece/p1/play");
    expect(backToCurrent("library", "piece/p1", "piece/p1/play")).toBe("piece/p1/play");
    expect(backToCurrent("piece/p2/play", "piece/p1", "piece/p1/play")).toBe("piece/p1/play");
    expect(backToCurrent("piece/p1/play/v/v3", "piece/p1", "piece/p1/play")).toBe("piece/p1/play");
    expect(backToCurrent("play/s12", "play/s1", "play/s1")).toBe("play/s1");
    expect(backToCurrent("play/s1/1/v/v3", "play/s1", "play/s1")).toBe("play/s1");
  });
});

describe("an older version from a set list", () => {
  it("is an address of the set list's own screen, naming the entry", () => {
    expect(pieceRoute("play/s1/1/v/v9".split("/"))).toEqual({ kind: "setlist", setlistId: "s1", entry: 1, mode: "play", version: "v9" });
    expect(addressOf(pieceRoute("play/s1/1/v/v9".split("/"))!)).toBe("play/s1/1/v/v9");
    expect(pieceRoute("play/s1/1/x/v9".split("/"))).toBeNull();
  });
  it("leaves the set list's addresses in Edit, Check and Play without the version", () => {
    const opened = { address: "play/s1/1/v/v9", route: pieceRoute("play/s1/1/v/v9".split("/")) as Extract<PieceRoute, { kind: "setlist" }> };
    expect(setlistAddress(opened, 1, "edit")).toBe("play/s1/1/edit");
    expect(setlistAddress(opened, 1, "play")).toBe("play/s1/1");
  });
});

const sources = import.meta.glob("../../**/*.{svelte,ts}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
describe("what the merge left behind", () => {
  it("nothing links to an old piece address or draws the stored engraving any more", () => {
    const old = /#\/(view|edit|review|proof)\/|go\(`(view|edit|proof)\/|route\.parts\[0\] === "(view|edit|proof)"|scorePath\(|PageLayer/;
    expect(Object.entries(sources).filter(([f, t]) => !/route\.ts|\.test\.ts/.test(f) && old.test(t)).map(([f]) => f)).toEqual([]);
  });
});
