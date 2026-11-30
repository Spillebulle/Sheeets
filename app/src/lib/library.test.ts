import { describe, expect, it } from "vitest";
import { accepts, arrange, doubtsLine, fileName, matches, source, type VersionRow } from "./library";
import type { Piece } from "./types";

const piece = (title: string, created: number, more: Partial<Piece> = {}): Piece => ({
  id: title, title, created, current_version_id: "v", job: null,
  uploads: [{ position: 0, filename: "scan.pdf", media_type: "application/pdf" }],
  versions: [{ id: "v", created, parent_id: null }], ...more,
});

const row = (doubts: number, open: number): VersionRow => ({
  id: "v", created: 0, parent_id: null, kind: "reading", what: "", doubts, doubts_open: open, current: true,
});

describe("searching the library", () => {
  const radetzky = piece("Radetzky-Marsch, Kleine Trommel", 3);

  it("finds a piece by any words of its title, in any order and case", () => {
    expect(matches(radetzky, "trommel RADETZKY")).toBe(true);
    expect(matches(radetzky, "radetzky pauken")).toBe(false);
    expect(matches(radetzky, "   ")).toBe(true);
  });

  it("finds a piece by the name of the file it came from", () => {
    expect(matches(radetzky, "scan.pdf")).toBe(true);
  });

  it("does not mind a missing accent", () => {
    expect(matches(piece("Boléro, caisse claire", 1), "bolero")).toBe(true);
    expect(matches(piece("Bolero", 1), "boléro")).toBe(true);
  });

  it("lists the newest first, or by title with numbers in counting order", () => {
    const all = [piece("Suite 10", 1), piece("suite 2", 3), piece("Alla marcia", 2)];
    expect(arrange(all, "", "recent").map((p) => p.title)).toEqual(["suite 2", "Alla marcia", "Suite 10"]);
    expect(arrange(all, "", "title").map((p) => p.title)).toEqual(["Alla marcia", "suite 2", "Suite 10"]);
    expect(arrange(all, "suite", "title").map((p) => p.title)).toEqual(["suite 2", "Suite 10"]);
    expect(all.map((p) => p.title)).toEqual(["Suite 10", "suite 2", "Alla marcia"]);   // not reordered in place
  });
});

describe("what a row says", () => {
  it("says what a piece came from and how many versions it has", () => {
    expect(source(piece("a", 1))).toBe("scan.pdf · 1 version");
    expect(source(piece("a", 1, { versions: [] }))).toBe("scan.pdf");
    expect(source(piece("a", 1, { uploads: [], versions: [{ id: "v", created: 1, parent_id: null }, { id: "w", created: 2, parent_id: "v" }] })))
      .toBe("Imported file · 2 versions");
  });

  it("never calls a version with open doubts finished", () => {
    expect(doubtsLine(row(0, 0))).toBe("No doubts listed");
    expect(doubtsLine(row(5, 2))).toBe("2 of 5 doubts open");
    expect(doubtsLine(row(1, 0))).toBe("1 doubt, all answered");
  });

  it("names a download after the piece, without what a file name cannot hold", () => {
    expect(fileName("Radetzky: Marsch / Trommel?", ".musicxml")).toBe("Radetzky Marsch Trommel.musicxml");
    expect(fileName("  ", ".mid")).toBe("score.mid");
  });

  it("offers for import only the formats the server can read", () => {
    expect(accepts({ export: [], import: [
      { name: "musicxml", label: "", lossy: false, note: "", available: true, extensions: [".musicxml", ".xml"] },
      { name: "mscz", label: "", lossy: true, note: "", available: false, extensions: [".mscz"] },
    ] })).toBe(".musicxml,.xml");
    expect(accepts(null)).toBe("");
  });
});
