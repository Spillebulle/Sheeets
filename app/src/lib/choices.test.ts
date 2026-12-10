import { describe, expect, it } from "vitest";
import {
  canUndo, checkerAgrees, chosen, cropStyle, differsLine, doneLine, headings, keyMeaning, neighbour,
  nextToAnswer, request, toAnswer, type Choice, type Look, againBeside, marksOn, musicRatio, placesOf, wholePage, within, type Place } from "./choices";
import type { Doubt } from "./doubts";

const base: Doubt = {
  index: 0, kind: "engines-differ", detail: "", page: 1, part: "P1", staff: 1,
  measure: 4, number: "5", suggestions: ["audiveris: C5"], resolved: "", state: "open",
};
const doubt = (index: number, more: Partial<Doubt> = {}): Doubt => ({ ...base, index, measure: index, number: String(index + 1), ...more });

const file: Choice = { id: "file", label: "In the reading", doubt: 3, take: false, answer: "right", svg: "<svg/>", note: "", differs: 2 };
const second: Choice = { id: "second-engine-bar", label: "Second engine", doubt: 3, take: true, answer: "taken", svg: "<svg/>", note: "", differs: 1 };
const seenOnly: Choice = { ...second, take: false, answer: "suggestion", note: "another clef" };
const rhythm: Choice = { id: "rhythm-as-printed", label: "Rhythm as printed", doubt: 9, take: true, answer: "taken", svg: "<svg/>", note: "", differs: 4 };

describe("a choice is the request the old buttons made", () => {
  it("the file's own bar is the answer right, on this doubt", () => {
    expect(request(file, doubt(3))).toEqual({ kind: "answer", doubt: 3, state: "right" });
  });

  it("a bar that can be taken is a take", () => {
    expect(request(second, doubt(3))).toEqual({ kind: "take", doubt: 3, offer: second.id });
  });

  it("another doubt's offer on the same bar is taken on that doubt", () => {
    expect(request(rhythm, doubt(3))).toEqual({ kind: "take", doubt: 9, offer: "rhythm-as-printed" });
  });

  it("a bar that can only be seen is the answer suggestion: wrong, and still to fix", () => {
    expect(request(seenOnly, doubt(3))).toEqual({ kind: "answer", doubt: 3, state: "suggestion" });
  });

  it("choosing the answer already given takes it back", () => {
    expect(request(file, doubt(3, { state: "right" }))).toEqual({ kind: "answer", doubt: 3, state: "open" });
    expect(request(seenOnly, doubt(3, { state: "suggestion" }))).toEqual({ kind: "answer", doubt: 3, state: "open" });
    // right on a doubt answered wrong is a change of mind, not a taking back
    expect(request(file, doubt(3, { state: "wrong" }))).toEqual({ kind: "answer", doubt: 3, state: "right" });
  });

  it("the card shown as chosen follows the doubt's state", () => {
    const look: Look = { index: 3, choices: [file, seenOnly], scan: null };
    expect(chosen(look, doubt(3))).toBeNull();
    expect(chosen(look, doubt(3, { state: "right" }))).toBe("file");
    expect(chosen(look, doubt(3, { state: "suggestion" }))).toBe("second-engine-bar");
    expect(chosen(look, doubt(3, { state: "wrong" }))).toBeNull();
    // a bar that can be taken is never shown as chosen: taking it ends the choice
    expect(chosen({ index: 3, choices: [file, second], scan: null }, doubt(3, { state: "suggestion" }))).toBeNull();
    expect(chosen(null, doubt(3, { state: "right" }))).toBeNull();
  });
});

describe("the doubt that comes next", () => {
  const order = [doubt(4), doubt(1, { state: "right" }), doubt(7), doubt(2, { resolved: "done by the ingest" }), doubt(5)];

  it("is the next one still to answer, in the order shown", () => {
    expect(nextToAnswer(order, 4)?.index).toBe(7);
    expect(nextToAnswer(order, 7)?.index).toBe(5);
  });

  it("goes back to the top when nothing is left below", () => {
    expect(nextToAnswer(order, 5)?.index).toBe(4);
  });

  it("is none when every doubt has an answer or is a record", () => {
    const answered = order.map((d) => ({ ...d, state: "right" as const }));
    expect(nextToAnswer(answered, 4)).toBeNull();
    expect(nextToAnswer([doubt(4)], 4)).toBeNull();
  });

  it("never lands on a record of something already done", () => {
    expect(toAnswer(doubt(2, { resolved: "written as printed" }))).toBe(false);
    expect(toAnswer(doubt(2, { state: "unclear" }))).toBe(false);
    expect(toAnswer(doubt(2))).toBe(true);
  });

  it("the arrows move one doubt at a time whatever its state, and stop at the ends", () => {
    expect(neighbour(order, 4, 1)?.index).toBe(1);
    expect(neighbour(order, 4, -1)?.index).toBe(4);
    expect(neighbour(order, 5, 1)?.index).toBe(5);
    expect(neighbour(order, null, 1)?.index).toBe(4);
    expect(neighbour([], null, 1)).toBeNull();
  });
});

describe("the keys", () => {
  it("1 to 9 choose a card that is there, and only one that is there", () => {
    expect(keyMeaning("1", 2)).toEqual({ do: "choose", card: 0 });
    expect(keyMeaning("2", 2)).toEqual({ do: "choose", card: 1 });
    expect(keyMeaning("3", 2)).toBeNull();
  });

  it("with no cards, 1 is right and nothing else is a card", () => {
    expect(keyMeaning("1", 0)).toEqual({ do: "right" });
    expect(keyMeaning("2", 0)).toBeNull();
  });

  it("0 or N is wrong, C corrected, Z undo, Enter the larger view, Escape closes it", () => {
    expect(keyMeaning("0", 2)).toEqual({ do: "wrong" });
    expect(keyMeaning("N", 2)).toEqual({ do: "wrong" });
    expect(keyMeaning("c", 0)).toEqual({ do: "corrected" });
    expect(keyMeaning("C", 2)).toEqual({ do: "corrected" });
    // "the original is unclear" is no longer one of the answers (2026-12-08)
    expect(keyMeaning("u", 0)).toBeNull();
    expect(keyMeaning("z", 2)).toEqual({ do: "undo" });
    expect(keyMeaning("Enter", 2)).toEqual({ do: "larger" });
    expect(keyMeaning("Escape", 2)).toEqual({ do: "close" });
  });

  it("the arrows move between doubts", () => {
    expect(keyMeaning("ArrowRight", 2)).toEqual({ do: "move", by: 1 });
    expect(keyMeaning("ArrowDown", 0)).toEqual({ do: "move", by: 1 });
    expect(keyMeaning("ArrowLeft", 2)).toEqual({ do: "move", by: -1 });
    expect(keyMeaning("ArrowUp", 2)).toEqual({ do: "move", by: -1 });
  });

  it("any other key means nothing", () => {
    for (const key of ["a", "Tab", "F5", "Shift", " ", "x"]) expect(keyMeaning(key, 2)).toBeNull();
  });
});

describe("undo", () => {
  it("is offered only on the version the choice was made on", () => {
    const answered = { kind: "answer" as const, version: "v1", doubt: 3, before: "open" as const, after: "right" as const, where: "Bar 5" };
    expect(canUndo(answered, "v1")).toBe(true);
    expect(canUndo(answered, "v2")).toBe(false);
    expect(canUndo(undefined, "v1")).toBe(false);
    // a take is undone from the version it made
    const took = { kind: "take" as const, version: "v2", parent: "v1", doubt: 3, where: "Bar 5", what: "the second engine's bar was put in the file" };
    expect(canUndo(took, "v2")).toBe(true);
    expect(canUndo(took, "v1")).toBe(false);
  });

  it("says what the last choice was", () => {
    const at = { kind: "answer" as const, version: "v1", doubt: 3, before: "open" as const, where: "Bar 5" };
    expect(doneLine({ ...at, after: "right" })).toBe("Bar 5: the reading is right.");
    expect(doneLine({ ...at, after: "wrong" })).toBe("Bar 5: marked wrong, to fix.");
    expect(doneLine({ ...at, after: "unclear" })).toBe("Bar 5: the original is unclear.");
    expect(doneLine({ ...at, after: "corrected" })).toBe("Bar 5: corrected in the reading.");
    expect(doneLine({ kind: "take", version: "v2", parent: "v1", doubt: 3, where: "Bar 5", what: "the bar was put in" }))
      .toBe("Bar 5: the bar was put in.");
  });
});

describe("the headings in the list", () => {
  const agreeing = (index: number, more: Partial<Doubt> = {}) => doubt(index, { checker_agrees: 1, ...more });

  it("one stands before the bars a third reading has as the file does, and says how many are left", () => {
    const order = [doubt(1), agreeing(2), agreeing(3, { state: "right" }), agreeing(4), doubt(5, { resolved: "done" })];
    const found = headings(order);
    expect([...found.keys()]).toEqual([2, 5]);
    expect(found.get(2)?.title).toBe("3 bars that are probably right");
    expect(found.get(2)?.text).toContain("118 of 121");
    expect(found.get(2)?.text).toContain("2 to go");
    expect(found.get(5)?.title).toBe("1 record");
  });

  it("never offers to answer them all at once: it is words only", () => {
    const found = headings([agreeing(2), agreeing(3)]);
    expect(found.get(2)?.text).toContain("each is still yours to look at");
    expect(Object.keys(found.get(2) ?? {})).toEqual(["title", "text"]);
  });

  it("is left out where those bars are not together in the order shown", () => {
    expect(headings([agreeing(2), doubt(1), agreeing(3)]).size).toBe(0);
    expect(headings([doubt(1), agreeing(2)]).size).toBe(0);      // one bar is not a group
  });

  it("a bar is one of them only as sheeets.review.order groups it", () => {
    expect(checkerAgrees(agreeing(2))).toBe(true);
    expect(checkerAgrees(agreeing(2, { resolved: "taken" }))).toBe(false);
    expect(checkerAgrees(agreeing(2, { measure: null }))).toBe(false);
    expect(checkerAgrees(agreeing(2, { checker_agrees: 0 }))).toBe(false);
    expect(checkerAgrees(agreeing(2, { kind: "missing-bars" }))).toBe(false);
    // it keeps its group even where the first engine read the bar two ways
    expect(checkerAgrees(agreeing(2, { reread_differs: true }))).toBe(true);
  });

  it("the records get a heading only where they end the list", () => {
    expect(headings([doubt(1), doubt(2, { resolved: "x" }), doubt(3, { kind: "text" })]).get(2)?.title).toBe("2 records");
    expect(headings([doubt(2, { resolved: "x" }), doubt(1)]).size).toBe(0);
    expect(headings([doubt(2, { resolved: "x" })]).size).toBe(0);  // nothing but records: no heading needed
  });
});

describe("the bar cut out of the scan", () => {
  it("the frame has the box's shape and the page sits behind it", () => {
    // a box a quarter of the page wide and a tenth high, on a page 0.7 wide to 1 high
    const shape = cropStyle([0.5, 0.2, 0.75, 0.3], 0.7);
    expect(shape.aspect).toBe("0.1750 / 0.1000");
    expect(shape.shape).toBe("1.7500");
    expect(shape.width).toBe("400.000%");     // the page is four frames wide
    expect(shape.left).toBe("-200.000%");     // and starts two frames to the left
    expect(shape.top).toBe("-200.000%");      // and two frames up
  });

  it("an empty box does not divide by nothing", () => {
    const shape = cropStyle([0.5, 0.2, 0.5, 0.2], 0.7);
    expect(Number.isFinite(parseFloat(shape.width))).toBe(true);
  });
});

it("a card says how many of its notes are coloured, or nothing", () => {
  expect(differsLine(0)).toBe("");
  expect(differsLine(1)).toContain("1 coloured");
  expect(differsLine(3)).toContain("3 coloured");
});

describe("what a doubt is about, on the page", () => {
  const place = (over: Partial<Place> = {}): Place => ({ label: "Bar 4", page: 2, box: [0.1, 0.2, 0.5, 0.3], mark: null, text: null, svg: "<svg/>", again: null, agree: false, ...over });
  const look = (places: Place[], choices: Choice[] = []): Look => ({ index: 0, choices, scan: null, places });

  it("is the server's places, or the bar a server from before them outlined", () => {
    expect(placesOf(look([place()]))).toHaveLength(1);
    expect(placesOf({ index: 0, choices: [], scan: { page: 3, box: [0, 0, 0.5, 0.1] } })[0]).toMatchObject({ page: 3, box: [0, 0, 0.5, 0.1] });
    expect(placesOf({ index: 0, choices: [], scan: { page: 3, box: null } })).toEqual([]);
    expect(placesOf(null)).toEqual([]);
  });

  it("outlines the very words where they are known, and never the whole page", () => {
    const words = place({ mark: [0.2, 0.22, 0.3, 0.24] });
    expect(marksOn(look([words, place(), place({ page: 9 })]), 2)).toEqual([words.mark, place().box]);
    expect(marksOn(look([place({ box: [0, 0, 1, 1] })]), 2)).toEqual([]);
    expect(wholePage([0, 0, 1, 1])).toBe(true);
    expect(within([0.2, 0.25, 0.3, 0.3], [0.1, 0.2, 0.5, 0.3]).map((v) => Math.round(v * 100))).toEqual([25, 50, 50, 100]);
  });

  it("outlines nothing for a place the server knows no page for", () => {
    // Task 14: Check's sidebar is made ready behind Play, and a place with
    // `page` and `box` null (evidence._bars, no page known) threw "Cannot read
    // properties of null" on every frame of the mode-switch walk.
    expect(marksOn(look([place({ page: null, box: null }), place()]), 2)).toEqual([place().box]);
    expect(marksOn(look([place({ page: null, box: null })]), 2)).toEqual([]);
  });

  it("shows the second reading only where it differs and no card is it", () => {
    const differs = place({ again: { svg: "<svg/>", differs: 1 } });
    expect(againBeside(look([differs], [file]), differs)).toBe(true);
    expect(againBeside(look([differs], [file, { ...file, id: "second-reading-bar" }]), differs)).toBe(false);
    expect(againBeside(look([place({ agree: true })]), place({ agree: true }))).toBe(false);
  });
});

describe("an engraved bar's shape", () => {
  it("is read from its viewBox, and is none where it has none", () => {
    expect(musicRatio('<svg viewBox="0 0 223 157" version="1.1">')).toBeCloseTo(223 / 157);
    expect(musicRatio('<svg width="10" height="5">')).toBeNull();
    expect(musicRatio("")).toBeNull();
  });
});
