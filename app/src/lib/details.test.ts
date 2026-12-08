import { describe, expect, it } from "vitest";
import { byline, changes, draftOf, FILE_FIELDS, frontOp, howRead, movementAt, movementName, offeredTitle, offers, startsAt } from "./details";
import type { Piece } from "./types";

const piece = (more: Partial<Piece> = {}): Piece => ({
  id: "p", title: "scan", created: 1, current_version_id: "v", job: null, uploads: [], versions: [],
  subtitle: "", composer: "", arranger: "", lyricist: "", instrument: "", movements: [], read: {}, edited: [],
  ...more,
});

describe("a piece's details", () => {
  it("says who wrote it and what it is for under the title, leaving out what is not known", () => {
    expect(byline(piece({ composer: "Edvard Solheim", arranger: "J. P. Whitcombe", instrument: "Clarinet in Bb 1" })))
      .toBe("Edvard Solheim · arr. J. P. Whitcombe · Clarinet in Bb 1");
    expect(byline(piece({ instrument: "Timpani" }))).toBe("Timpani");
    expect(byline(piece())).toBe("");
  });

  it("says the part's name before the instruments, and a name that is both once", () => {
    expect(byline(piece({ composer: "Clara Lindqvist", part: "Percussion 2", instrument: "Tubular Bells, Tam-tam" })))
      .toBe("Clara Lindqvist · Percussion 2 · Tubular Bells, Tam-tam");
    expect(byline(piece({ part: "Timpani", instrument: "timpani" }))).toBe("Timpani");
    expect(byline(piece({ part: "Percussion 3" }))).toBe("Percussion 3");
    expect(byline({})).toBe("");
  });

  it("keeps the instruments in the library and the part's name in the file too", () => {
    const roles = FILE_FIELDS.map((f) => f.role);
    expect(roles).toContain("part");
    expect(roles).not.toContain("instrument");
    expect(FILE_FIELDS.find((f) => f.role === "part")?.label).toBe("Part name");
  });

  it("sends only what was changed, tidied, and never an empty title", () => {
    const now = piece({ composer: "Mikhail Gum" });
    const draft = { ...draftOf(now), composer: "  Mikhail   Glinka ", title: "  " };
    expect(changes(now, draft)).toEqual({ composer: "Mikhail Glinka" });
    expect(changes(now, draftOf(now))).toEqual({});
    expect(changes(now, { ...draftOf(now), composer: "" })).toEqual({ composer: "" });
  });

  it("offers what the page was read as saying where the piece says otherwise", () => {
    const now = piece({ composer: "Clara Lindqvist", read: { title: "Aubade", composer: "Clara Lindqvst", part: "Percussion 2", instrument: "Marimba, Tam-tam", arranger: "" } });
    expect(offers(now)).toEqual([
      { api: "title", label: "Title", text: "Aubade" },
      { api: "composer", label: "Composer", text: "Clara Lindqvst" },
      { api: "part", label: "Part name", text: "Percussion 2" },
      { api: "instrument", label: "Instruments", text: "Marimba, Tam-tam" },
    ]);
    expect(offers(piece({ title: "Ruslan", read: { title: "Ruslan" } }))).toEqual([]);
  });

  it("offers the printed title beside a piece named after its file, and not over a name someone chose", () => {
    expect(offeredTitle(piece({ read: { title: "Nocturne" } }))).toBe("Nocturne");
    expect(offeredTitle(piece({ title: "Nocturne", read: { title: "Nocturne" } }))).toBeNull();
    expect(offeredTitle(piece({ read: { title: "Nocturne" }, edited: ["title"] }))).toBeNull();
    expect(offeredTitle(piece())).toBeNull();
  });

  it("makes an edit for a detail only where the file says something else", () => {
    const front = { fields: { composer: "A. B." }, printed: {}, movements: [] };
    expect(frontOp(front, "composer", " A. B. ")).toBeNull();
    expect(frontOp(front, "composer", "C. D.")).toEqual({ op: "front", field: "composer", text: "C. D." });
    expect(frontOp(front, "rights", "")).toBeNull();
    expect(frontOp(null, "part", "Timpani")).toEqual({ op: "front", field: "part", text: "Timpani" });
  });
});

describe("movements", () => {
  const three = [
    { measure: 0, number: "I", title: "I. Allegro" },
    { measure: 12, number: "II", title: "" },
    { measure: 30, number: "", title: "" },
  ];

  it("knows which movement a bar is in and whether one starts there", () => {
    expect(movementAt(three, 11)?.number).toBe("I");
    expect(movementAt(three, 12)?.number).toBe("II");
    expect(movementAt(three.slice(1), 3)).toBeNull();
    expect(startsAt(three, 12)?.number).toBe("II");
    expect(startsAt(three, 13)).toBeNull();
  });

  it("names a movement by its heading, its number, or its place", () => {
    expect(three.map(movementName)).toEqual(["I. Allegro", "Movement II", "Movement 3"]);
  });
});

describe("how a field was read", () => {
  it("says a file's own text apart from words read off an image", () => {
    const base = { text: "x", page: 1, written: true };
    expect(howRead({ ...base, confidence: 1, source: "pdf-text" })).toBe("from the original's own text");
    expect(howRead({ ...base, confidence: 0.914, source: "ocr" })).toBe("read from the image, 91 % sure");
  });
});
