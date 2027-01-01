import { describe, expect, it } from "vitest";
import {
  inPrinted,
  TEXT_KINDS, textOp, between, chordEnd, draftIndex, dropFrom, emptyHistory, flagLine, flat, keyAction, lengthLine,
  loadLegacyDraft, nearest, neighbour, noteOps, parseId, pitchOf, placeAt, positionAt, positionOf, push,
  quarters, redo, shared, undo, type Bar, type Ev, type Op,
} from "./editor";

const ev = (p: number, measure: number, i: number, more: Partial<Ev> = {}): Ev => ({
  id: `n-${p}-${measure}-${i}`, i, rest: false, chord: false, grace: false, whole_bar: false,
  voice: "1", staff: 1, position: 35, spelled: "C5", unpitched: false, alter: 0, accidental: null,
  type: "quarter", dots: 0, head: "normal", cue: false, tie_start: false, tie_stop: false, tuplet: null,
  tremolo: 0, fermata: false, onset: "0", length: "1", layer: 1, marks: [], slur_start: false, slur_stop: false,
  gliss: false, sticking: "", lyrics: {}, ...more,
});

const bar = (p: number, measure: number, events: Ev[], more: Partial<Bar> = {}): Bar => ({
  id: `m-${p}-${measure}`, part: `P${p + 1}`, p, measure, was: measure, edited: false,
  number: String(measure + 1), time: [4, 4], keys: {}, clefs: {}, tops: { "1": 38 }, lines: { "1": 5 },
  staves: 1, expected: "4", length: "4", adds_up: true, voices: [], events, texts: [], signs: [],
  barlines: { right: "normal", repeat_start: false, repeat_end: 0, ending: "" }, multi_rest: 0, pickup: false, ...more,
});

const page = [
  bar(0, 0, [ev(0, 0, 0), ev(0, 0, 1), ev(0, 0, 2)]),
  bar(0, 1, [ev(0, 1, 0), ev(0, 1, 1)]),
  bar(1, 0, [ev(1, 0, 0)]),
];

const op = (name: string, measure = 0): Op => ({ op: name, part: "P1", measure, notes: [0] });

describe("an edit of the words beside the staff", () => {
  it("names the bar, and the text by its place among the bar's texts", () => {
    expect(textOp(page[1], { text: "rit.", kind: "tempo", placement: "above" }))
      .toEqual({ op: "text", part: "P1", measure: 1, text: "rit.", kind: "tempo", placement: "above" });
    expect(textOp(page[2], { index: 1, to: 3 })).toEqual({ op: "text", part: "P2", measure: 0, index: 1, to: 3 });
  });
  it("offers the four kinds the server knows", () => {
    expect(TEXT_KINDS.map((k) => k.kind)).toEqual(["tempo", "expression", "instrument", "rehearsal"]);
  });
});

describe("the list of edits", () => {
  it("undoes and redoes a whole step, however many bars it reached into", () => {
    let h = push(emptyHistory(), [op("move", 0), op("move", 1)]);
    h = push(h, [op("delete")]);
    expect(flat(h).map((o) => o.op)).toEqual(["move", "move", "delete"]);
    h = undo(h);
    expect(flat(h)).toHaveLength(2);
    h = undo(h);
    expect(flat(h)).toHaveLength(0);
    expect(undo(h)).toBe(h);
    h = redo(h);
    expect(flat(h).map((o) => o.measure)).toEqual([0, 1]);
  });

  it("forgets what was undone once something new is done", () => {
    let h = undo(push(emptyHistory(), [op("move")]));
    h = push(h, [op("delete")]);
    expect(h.undone).toEqual([]);
    expect(redo(h)).toBe(h);
  });

  it("does not record a step with nothing in it", () => {
    const h = emptyHistory();
    expect(push(h, [])).toBe(h);
  });

  it("drops the step the server refused, and everything after it", () => {
    let h = push(emptyHistory(), [op("a")]);
    h = push(h, [op("b"), op("c")]);
    h = push(h, [op("d")]);
    expect(flat(dropFrom(h, 2)).map((o) => o.op)).toEqual(["a"]);
    expect(flat(dropFrom(h, 3)).map((o) => o.op)).toEqual(["a", "b", "c"]);
    expect(flat(dropFrom(h, 0))).toEqual([]);
  });

  it("an old draft is read back as its operations", () => {
    const kept = new Map<string, string>();
    const storage = {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
      removeItem: (k: string) => void kept.delete(k),
    };
    const h = push(push(emptyHistory(), [op("move")]), [op("pitch"), op("pitch", 1)]);
    storage.setItem("sheeets.draft.v0", JSON.stringify(h.done));
    expect(loadLegacyDraft(storage, "v0")).toEqual(h.done);
    expect(loadLegacyDraft(storage, "v1")).toEqual([]);
    expect(loadLegacyDraft({ getItem: () => "[1]", setItem: () => {}, removeItem: () => {} }, "v0")).toEqual([]);
    expect(loadLegacyDraft({ getItem: () => { throw new Error("no"); }, setItem: () => {}, removeItem: () => {} }, "v0")).toEqual([]);
  });
});

describe("the selection", () => {
  it("reads where a note is from its id", () => {
    expect(parseId("n-1-12-3")).toEqual({ p: 1, measure: 12, note: 3 });
    expect(parseId("m-1-12")).toBeNull();
  });

  it("steps to the next note across the barline and stops at either end of the page", () => {
    expect(neighbour(page, "n-0-0-2", 1)).toBe("n-0-1-0");
    expect(neighbour(page, "n-0-1-0", -1)).toBe("n-0-0-2");
    expect(neighbour(page, "n-0-0-0", -1)).toBe("n-0-0-0");
    expect(neighbour(page, "n-0-1-1", 1)).toBe("n-0-1-1");
  });

  it("never steps from one part into another", () => {
    expect(neighbour(page, "n-1-0-0", 1)).toBe("n-1-0-0");
  });

  it("selects every note between two, whichever was tapped first", () => {
    const run = ["n-0-0-1", "n-0-0-2", "n-0-1-0"];
    expect(between(page, "n-0-0-1", "n-0-1-0")).toEqual(run);
    expect(between(page, "n-0-1-0", "n-0-0-1")).toEqual(run);
    expect(between(page, "n-0-0-1", "n-1-0-0")).toEqual(["n-1-0-0"]);
  });

  it("turns a selection over two bars into one operation for each bar", () => {
    expect(noteOps(page, ["n-0-1-0", "n-0-0-2", "n-0-0-0"], "head", { head: "x" })).toEqual([
      { op: "head", part: "P1", measure: 0, notes: [0, 2], head: "x" },
      { op: "head", part: "P1", measure: 1, notes: [0], head: "x" },
    ]);
    expect(noteOps(page, ["n-9-9-9"], "head")).toEqual([]);
  });

  it("shows a value as pressed only when every selected note has it", () => {
    expect(shared([ev(0, 0, 0, { head: "x" }), ev(0, 0, 1, { head: "x" })], "head")).toBe("x");
    expect(shared([ev(0, 0, 0, { head: "x" }), ev(0, 0, 1)], "head")).toBeUndefined();
    expect(shared([], "head")).toBeUndefined();
    expect(shared([ev(0, 0, 0, { tuplet: [3, 2] }), ev(0, 0, 1, { tuplet: [3, 2] })], "tuplet")).toEqual([3, 2]);
  });

  it("finds the end of a chord so a new note goes after all of it", () => {
    const b = bar(0, 0, [ev(0, 0, 0), ev(0, 0, 1, { chord: true }), ev(0, 0, 2, { chord: true }), ev(0, 0, 3)]);
    expect(chordEnd(b, 0)).toBe(2);
    expect(chordEnd(b, 3)).toBe(3);
  });
});

describe("a tap on the staff", () => {
  // Five lines 10 apart from y = 100, top line F5 (position 38) as under a treble or percussion clef.
  const lines = [100, 110, 120, 130, 140];

  it("is a line or a space counted down from the top line", () => {
    expect(pitchOf(positionAt(100, lines, 38))).toEqual({ step: "F", octave: 5 });
    expect(pitchOf(positionAt(105, lines, 38))).toEqual({ step: "E", octave: 5 });
    expect(pitchOf(positionAt(140, lines, 38))).toEqual({ step: "E", octave: 4 });
    expect(pitchOf(positionAt(121.9, lines, 38))).toEqual({ step: "B", octave: 4 });
  });

  it("reaches above and below the staff by the same steps", () => {
    expect(pitchOf(positionAt(95, lines, 38))).toEqual({ step: "G", octave: 5 });
    expect(pitchOf(positionAt(150, lines, 38))).toEqual({ step: "C", octave: 4 });
  });

  it("measures a one-line staff by the spacing of the page's other staves", () => {
    expect(positionAt(100, [100], 30, 10)).toBe(30);
    expect(positionAt(95, [100], 30, 10)).toBe(31);
    expect(positionAt(95, [100], 30)).toBe(30);       // no spacing known: the line itself
  });

  it("names a pitch and finds its place again", () => {
    expect(positionOf("F", 5)).toBe(38);
    expect(pitchOf(positionOf("B", 3))).toEqual({ step: "B", octave: 3 });
  });

  it("gives a typed letter the octave nearest the note before it", () => {
    expect(nearest("B", positionOf("C", 5))).toEqual({ step: "B", octave: 4 });
    expect(nearest("D", positionOf("C", 5))).toEqual({ step: "D", octave: 5 });
    expect(nearest("C", positionOf("C", 5))).toEqual({ step: "C", octave: 5 });
  });

  it("falls on a note when it is over its head and after the note to its left otherwise", () => {
    const heads = [{ i: 0, x: 100 }, { i: 2, x: 200 }, { i: 3, x: 300 }];
    expect(placeAt(204, heads, 8)).toEqual({ on: 2 });
    expect(placeAt(150, heads, 8)).toEqual({ after: 0 });
    expect(placeAt(400, heads, 8)).toEqual({ after: 3 });
    expect(placeAt(50, heads, 8)).toEqual({ after: -1 });
    expect(placeAt(50, [], 8)).toEqual({ after: -1 });
  });
});

describe("what a bar says about itself", () => {
  it("writes quarter notes the way a person counts them", () => {
    expect(quarters("4")).toBe("4");
    expect(quarters("7/2")).toBe("3½");
    expect(quarters("1/2")).toBe("½");
    expect(quarters("10/3")).toBe("3⅓");
    expect(quarters("17/16")).toBe("1 1/16");
  });

  it("warns only where the bar does not add up, and never calls a bar wrong with no time signature", () => {
    expect(lengthLine({ time: [4, 4], expected: "4", length: "4", adds_up: true })).toEqual({ text: "4/4 · adds up", warn: false });
    expect(lengthLine({ time: [4, 4], expected: "4", length: "7/2", adds_up: false })).toEqual({
      text: "4/4 · holds 3½ of 4 quarter notes", warn: true });
    expect(lengthLine({ time: null, expected: "None", length: "3", adds_up: true }).warn).toBe(false);
  });

  it("names a flagged bar by its printed number", () => {
    expect(flagLine({ part: "P1", measure: 4, number: "12", expected: "3", length: "5/2", edited: true }))
      .toBe("Bar 12 holds 2½ of 3 quarter notes");
    expect(flagLine({ part: "P1", measure: 4, number: null, expected: "3", length: "4", edited: true }))
      .toBe("Bar 5 holds 4 of 3 quarter notes");
  });

  it("finds where a doubt's bar is now, and that a bar taken out is nowhere", () => {
    const origins = [0, null, 1, 3];
    expect(draftIndex(origins, 1)).toBe(2);
    expect(draftIndex(origins, 2)).toBeNull();
    expect(draftIndex(origins, null)).toBeNull();
  });
});

describe("the keys", () => {
  it("uses the lengths notation programs taught: 5 is a quarter, 4 an eighth", () => {
    expect(keyAction({ key: "5" })).toEqual({ do: "length", type: "quarter" });
    expect(keyAction({ key: "4" })).toEqual({ do: "length", type: "eighth" });
    expect(keyAction({ key: "7" })).toEqual({ do: "length", type: "whole" });
  });

  it("moves a note by a step with the arrows and by an octave with Ctrl", () => {
    expect(keyAction({ key: "ArrowUp" })).toEqual({ do: "move", steps: 1 });
    expect(keyAction({ key: "ArrowDown", ctrlKey: true })).toEqual({ do: "move", steps: -7 });
  });

  it("walks the selection left and right, extending it with shift, and bar by bar with Ctrl", () => {
    expect(keyAction({ key: "ArrowRight" })).toEqual({ do: "select", by: 1, extend: false });
    expect(keyAction({ key: "ArrowLeft", shiftKey: true })).toEqual({ do: "select", by: -1, extend: true });
    expect(keyAction({ key: "ArrowRight", ctrlKey: true })).toEqual({ do: "bar", by: 1, extend: false });
  });

  it("types pitches by letter, and adds to a chord with shift", () => {
    expect(keyAction({ key: "g" })).toEqual({ do: "letter", step: "G", chord: false });
    expect(keyAction({ key: "E", shiftKey: true })).toEqual({ do: "letter", step: "E", chord: true });
  });

  it("begins a line with Enter, a page with Ctrl and Enter, and keeps bars on the line before with Shift and Enter", () => {
    expect(keyAction({ key: "Enter" })).toEqual({ do: "break", kind: "line" });
    expect(keyAction({ key: "Enter", ctrlKey: true })).toEqual({ do: "break", kind: "page" });
    expect(keyAction({ key: "Enter", shiftKey: true })).toEqual({ do: "break", kind: "keep" });
  });

  it("keeps deleting and resting apart: Delete takes a note out, 0 makes it a rest", () => {
    expect(keyAction({ key: "Delete" })).toEqual({ do: "delete" });
    expect(keyAction({ key: "Backspace" })).toEqual({ do: "delete" });
    expect(keyAction({ key: "0" })).toEqual({ do: "rest" });
  });

  it("makes tuplets with Alt, because Ctrl and a number belongs to the browser", () => {
    expect(keyAction({ key: "3", altKey: true })).toEqual({ do: "tuplet", actual: 3 });
    expect(keyAction({ key: "1", altKey: true })).toEqual({ do: "tuplet", actual: 0 });
    expect(keyAction({ key: "3", ctrlKey: true })).toBeNull();
  });

  it("undoes, redoes and saves with the usual keys, on a Mac too", () => {
    expect(keyAction({ key: "z", ctrlKey: true })).toEqual({ do: "undo" });
    expect(keyAction({ key: "Z", ctrlKey: true, shiftKey: true })).toEqual({ do: "redo" });
    expect(keyAction({ key: "y", ctrlKey: true })).toEqual({ do: "redo" });
    expect(keyAction({ key: "s", metaKey: true })).toEqual({ do: "save" });
  });

  it("has the percussion keys: X for a cross head, R for a roll, T for a tie, N to write", () => {
    expect(keyAction({ key: "x" })).toEqual({ do: "head", head: "x" });
    expect(keyAction({ key: "r" })).toEqual({ do: "roll" });
    expect(keyAction({ key: "t" })).toEqual({ do: "tie" });
    expect(keyAction({ key: "n" })).toEqual({ do: "write" });
    expect(keyAction({ key: "." })).toEqual({ do: "dot" });
  });

  it("copies, pastes and takes out as everywhere else", () => {
    expect(keyAction({ key: "c", ctrlKey: true })).toEqual({ do: "copy" });
    expect(keyAction({ key: "V", ctrlKey: true, shiftKey: true })).toEqual({ do: "paste", new: "after" });
    expect(keyAction({ key: "Delete", ctrlKey: true })).toEqual({ do: "bars-out" });
    expect(keyAction({ key: "<", shiftKey: true })).toEqual({ do: "line", kind: "crescendo" });
  });

  it("joins notes with a beam on J and parts them on Shift+J, and draws a tuplet's bracket on K and leaves it off on Shift+K", () => {
    expect(keyAction({ key: "j" })).toEqual({ do: "beam", on: true });
    expect(keyAction({ key: "J", shiftKey: true })).toEqual({ do: "beam", on: false });
    expect(keyAction({ key: "k" })).toEqual({ do: "bracket", on: true });
    expect(keyAction({ key: "K", shiftKey: true })).toEqual({ do: "bracket", on: false });
    expect(keyAction({ key: "k", ctrlKey: true })).toEqual({ do: "ask", what: "chord" });
  });

  it("leaves every other key to the browser", () => {
    expect(keyAction({ key: "F5" })).toBeNull();
    expect(keyAction({ key: "h" })).toBeNull();
    expect(keyAction({ key: "q" })).toEqual({ do: "cue" });
    expect(keyAction({ key: "Tab" })).toBeNull();
    expect(keyAction({ key: "f", ctrlKey: true })).toBeNull();
  });
});

describe("an edit in a piece of several printed parts", () => {
  const printed = [["P1"], ["P2", "P3"]];
  it("goes into the part chosen where it would go through a whole score", () => {
    expect(inPrinted([{ op: "insert-bar", measure: 3 }], printed, () => ["P3"])).toEqual([{ op: "insert-bar", measure: 3, alone: ["P2", "P3"] }]);
    expect(inPrinted([{ op: "delete-bars", measure: 3, to_measure: 4 }], printed, () => ["P1", "P2"])[0].alone).toEqual(["P1", "P2", "P3"]);
  });
  it("is left as it is in every other piece, and where it names its part", () => {
    const bar = [{ op: "insert-bar", measure: 3 }], note = [{ op: "move", part: "P2", measure: 1, steps: 1 }], key = [{ op: "key", part: "P2", measure: 1, fifths: 1 }];
    const never = () => { throw new Error("not asked"); };
    expect(inPrinted(bar, [], never)).toBe(bar);
    expect(inPrinted(bar, undefined, never)).toBe(bar);
    expect(inPrinted(note, printed, never)).toBe(note);
    expect(inPrinted(key, printed, never)).toEqual(key);
  });
  it("lays music of more staves than the part has over the parts below it, as before", () => {
    const over = { op: "paste", part: "P1", measure: 1, new: "after", passage: { staves: [1, 2] } };
    expect(inPrinted([over], printed, () => ["P1"])).toEqual([over]);
    expect(inPrinted([{ ...over, passage: { staves: [1] } }], printed, () => ["P1"])[0].alone).toEqual(["P1"]);
  });
});
