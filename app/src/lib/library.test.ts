import { describe, expect, it, vi } from "vitest";
import { accepts, alphabetical, arrange, doubtsLine, fileName, latestOf, latestPath, listed, loadPlace, matches, pickOrder, pickPlace, savePlace, source, type VersionRow } from "./library";
import type { Piece } from "./types";

describe("the collator kept", () => {
  it("compares as localeCompare did, case, accents, numbers and all", () => {
    const words = ["Amber March No. 2", "amber march no. 10", "Ämber", "amber", "Zebra", "zebra", "Étude", "etude", "No. 9", "No. 10",
      "Percussion 3", "percussion 12", "", " ", "Ø", "o", "Œuvre", "oeuvre", "ß", "ss", "1", "01", "a-b", "a b", "ab"];
    for (const a of words) for (const b of words)
      expect(Math.sign(alphabetical(a, b))).toBe(Math.sign(a.localeCompare(b, "en-GB", { sensitivity: "base", numeric: true })));
  });
});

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

  it("does not find a piece by the name of the file it came from, which is not shown", () => {
    expect(matches(radetzky, "scan.pdf")).toBe(false);
  });

  it("finds a piece by its composer, arranger, instrument, a movement, or the title the page prints", () => {
    const suite = piece("scan", 1, {
      composer: "Edvard Solheim", arranger: "J. P. Whitcombe", instrument: "Clarinet in Bb 1",
      read: { title: "Three Northern Dances" }, movements: [{ measure: 9, number: "II", title: "II. Halling" }],
    });
    for (const query of ["solheim", "whitcombe", "clarinet bb", "northern dances", "halling"]) {
      expect(matches(suite, query)).toBe(true);
    }
    expect(matches(suite, "solheim trumpet")).toBe(false);
  });

  it("orders by composer or instrument, pieces without one last and then by title", () => {
    const all = [
      piece("B", 1, { composer: "Zimmer", instrument: "Timpani" }),
      piece("A", 2),
      piece("D", 3, { composer: "Arkwright", instrument: "Timpani" }),
      piece("C", 4, { composer: "arkwright", instrument: "Cornet" }),
    ];
    expect(arrange([...all], "", "composer").map((p) => p.title)).toEqual(["C", "D", "B", "A"]);
    expect(arrange([...all], "", "instrument").map((p) => p.title)).toEqual(["C", "B", "D", "A"]);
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

  it("is by title until another order is chosen, and keeps the one chosen", () => {
    expect(pickOrder(null)).toBe("title");
    expect(pickOrder("sideways")).toBe("title");
    expect(pickOrder("recent")).toBe("recent");
    expect(pickOrder("instrument")).toBe("instrument");
  });

  it("finds a piece by its part's name, and orders a part with no instruments by its name", () => {
    const parts = [
      piece("C", 1, { instrument: "Tubular Bells, Marimba", part: "Percussion 2" }),
      piece("B", 2, { part: "Percussion 3" }),
      piece("A", 3, { part: "Timpani", instrument: "Timpani" }),
    ];
    expect(matches(parts[1], "percussion 3")).toBe(true);
    expect(arrange([...parts], "", "instrument").map((p) => p.title)).toEqual(["B", "A", "C"]);
  });

  it("leaves out the pieces the measuring run made for itself", () => {
    const all = [piece("Mine", 1), piece("Measuring run (part)", 2, { measuring: true })];
    expect(listed(all).map((p) => p.title)).toEqual(["Mine"]);
  });
});

describe("what a row says", () => {
  it("says what a piece came from and how many versions it has, never the original's file name", () => {
    expect(source(piece("a", 1))).toBe("1 version");
    expect(source(piece("a", 1, { versions: [] }))).toBe("");
    const images = [0, 1, 2].map((position) => ({ position, filename: `p${position}.jpg`, media_type: "image/jpeg" }));
    expect(source(piece("a", 1, { uploads: images }))).toBe("3 images · 1 version");
    expect(source(piece("a", 1, { uploads: [], versions: [{ id: "v", created: 1, parent_id: null }, { id: "w", created: 2, parent_id: "v" }] })))
      .toBe("Imported file · 2 versions");
    expect(source(piece("a", 1, { uploads: [], origin: "written" }))).toMatch(/^Written here · /);
  });

  it("never calls a version with open doubts finished", () => {
    expect(doubtsLine(row(0, 0))).toBe("No doubts listed");
    expect(doubtsLine(row(5, 2))).toBe("2 of 5 doubts open");
    expect(doubtsLine(row(1, 0))).toBe("1 doubt, all answered");
  });

  it("asks for the current version alone, from a server that pages or one that sends every version", () => {
    expect(latestPath("p1")).toBe("/api/pieces/p1/versions?limit=0");
    const now = row(2, 1), old = { ...row(0, 0), id: "w", current: false };
    expect(latestOf({ versions: [], next: null, total: 238, current: now })).toEqual({ current: now, total: 238 });
    expect(latestOf([old, now])).toEqual({ current: now, total: 2 });
    expect(latestOf([])).toEqual({ current: null, total: 0 });
  });

  it("keeps the search, the scroll and the unfolded row for coming back from a piece", () => {
    const kept = new Map<string, string>();
    vi.stubGlobal("sessionStorage", { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) });
    expect(loadPlace()).toEqual({ query: "", scroll: 0, open: null });
    savePlace({ query: "trommel", scroll: 1900, open: "p7" });
    expect(loadPlace()).toEqual({ query: "trommel", scroll: 1900, open: "p7" });
    expect(pickPlace(null)).toEqual({ query: "", scroll: 0, open: null });
    expect(pickPlace({ query: 3, scroll: -5, open: 9 })).toEqual({ query: "", scroll: 0, open: null });
    expect(pickPlace({ query: "a", scroll: Number.NaN })).toEqual({ query: "a", scroll: 0, open: null });
    vi.unstubAllGlobals();
  });

  it("keeps the row that was at the top, for a list whose rows are not all made", () => {
    expect(pickPlace({ scroll: 900, top: { id: "p7", by: -12 } })).toEqual({ query: "", scroll: 900, open: null, top: { id: "p7", by: -12 } });
    expect(pickPlace({ scroll: 900, top: { id: 7, by: 0 } }).top).toBeUndefined();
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
