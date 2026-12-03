import { describe, expect, it } from "vitest";
import {
  MISSING, answers, barSentence, barState, changeLine, columnState, onScan, partOfStaff,
  progress, rangeUpTo, remarkLine, sendState, type PieceFeedback, type Remark,
} from "./feedback";
import { summary, type Doubt } from "./doubts";

const none: PieceFeedback = {
  piece_id: "p", version_id: "v", reading_id: "v", versions: [], remarks: [], proofread: [],
  truth: { right: [], wrong: [], unclear: [] },
  bars: [{ part: "P1", staves: 1, numbers: ["1", "2", "3", "4"] }],
  changes: [], sent: [], unsent: true,
};
const remark: Remark = {
  id: "r", version_id: "v", kind: "missing", what: "roll", text: "", part: "P1", staff: null,
  measure: 2, number: "3", page: null, x: null, y: null, at: 0,
};
const doubt: Doubt = {
  index: 0, kind: "engines-differ", detail: "", page: 1, part: "P1", staff: 1, measure: 0,
  number: "1", suggestions: [], resolved: "", state: "open",
};

describe("what is known of a bar", () => {
  it("a bar nobody said anything about is open, not right", () => {
    // The whole design turns on this: silence is never counted as correct.
    expect(barState(none, "P1", 0).state).toBe("open");
    expect(barSentence("open", "")).toBe("Nothing has been said about this bar.");
  });

  it("a bar called wrong is wrong even where a mark covers it", () => {
    const said = { ...none, truth: { right: [["P1", 0, "marked"]], wrong: [["P1", 0, "remarked wrong"]], unclear: [] } } as PieceFeedback;
    expect(barState(said, "P1", 0)).toEqual({ state: "wrong", how: "remarked wrong" });
  });

  it("every way a bar came to be vouched for has its sentence", () => {
    for (const how of ["marked", "changed", "taken", "verdict"]) {
      expect(barSentence("right", how)).toMatch(/^You .*\.$/);
    }
    for (const how of ["remarked wrong", "doubt answered wrong", "doubt answered suggestion"]) {
      expect(barSentence("wrong", how)).toContain("still to");
    }
  });

  it("a column of a score is right only when every part is", () => {
    const two = {
      ...none, bars: [...none.bars, { part: "P2", staves: 1, numbers: ["1", "2", "3", "4"] }],
      truth: { right: [["P1", 0, "marked"], ["P1", 1, "marked"], ["P2", 1, "marked"]], wrong: [["P2", 2, "remarked wrong"]], unclear: [] },
    } as PieceFeedback;
    expect([0, 1, 2, 3].map((i) => columnState(two, i))).toEqual(["open", "right", "wrong", "open"]);
  });

  it("the count says how much is proofread and how much is marked wrong", () => {
    const said = { ...none, truth: { right: [["P1", 0, "marked"], ["P1", 1, "changed"]], wrong: [["P1", 2, "remarked wrong"]], unclear: [] } } as PieceFeedback;
    expect(progress(said).label).toBe("2 of 4 bars proofread, 1 marked wrong");
    expect(progress(none).label).toBe("0 of 4 bars proofread");
  });
});

describe("everything up to here is right", () => {
  it("reaches back to the bar after the last one vouched for", () => {
    const said = { ...none, truth: { right: [["P1", 0, "marked"]], wrong: [], unclear: [] } } as PieceFeedback;
    expect(rangeUpTo(said, "P1", 3)).toEqual({ first: 1, last: 3 });
    expect(rangeUpTo(none, "P1", 2)).toEqual({ first: 0, last: 2 });
  });

  it("passes over a bar called wrong, which the server keeps wrong", () => {
    const said = { ...none, truth: { right: [["P1", 0, "marked"]], wrong: [["P1", 2, "remarked wrong"]], unclear: [] } } as PieceFeedback;
    expect(rangeUpTo(said, "P1", 3)).toEqual({ first: 1, last: 3 });
  });
});

describe("where a bar is", () => {
  const boxes = { P1: { 0: [1, 0.1, 0.1, 0.3, 0.2], 1: [1, 0.3, 0.12, 0.5, 0.2], 2: [1, 0.1, 0.4, 0.3, 0.5], 4: [2, 0.1, 0.1, 0.3, 0.2] } } as const;
  const known = boxes as unknown as Parameters<typeof onScan>[0];

  it("is its box on the scan's page, for a part nothing is known of the other part's", () => {
    expect(onScan(known, "P1", 4)).toEqual({ page: 2, box: [0.1, 0.1, 0.3, 0.2] });
    expect(onScan(known, "P2", 4)?.page).toBe(2);
    expect(onScan(known, "P1", 3)).toBeNull();
  });

  it("is all of it for a rest of several bars, and not the next line", () => {
    expect(onScan(known, "P1", 0, 2)).toEqual({ page: 1, box: [0.1, 0.1, 0.5, 0.2] });
  });

  it("a staff belongs to the part whose staves reach it", () => {
    const bars = [{ part: "Pno", staves: 2, numbers: [] }, { part: "Perc", staves: 1, numbers: [] }];
    expect([0, 1, 2].map((i) => partOfStaff(bars, i))).toEqual(["Pno", "Pno", "Perc"]);
    expect(partOfStaff([], 0)).toBeNull();
  });
});

describe("the lines of what was said", () => {
  it("a remark says where it is and what is missing", () => {
    expect(remarkLine(remark)).toEqual({ where: "Bar 3", what: "Missing: roll" });
    expect(remarkLine({ ...remark, kind: "note", what: "", measure: null, page: 2, text: "letter C" }))
      .toEqual({ where: "Scan page 2", what: "Note. letter C" });
  });

  it("everything that can be missing has a label with no dash in it", () => {
    for (const thing of MISSING) expect(thing.label).toMatch(/^[A-Z][a-z ]+$/);
  });

  it("a corrected bar says what about it changed", () => {
    const change = { part: "P1", staff: 1, old: 1 as number | null, new: 1 as number | null, old_number: "2", new_number: "2", what: ["notes", "noteheads"], was: "", now: "" };
    expect(changeLine(change)).toBe("Bar 2: notes, notehead shapes changed");
    expect(changeLine({ ...change, old: null, what: ["bar"] })).toBe("Bar 2 put in");
    expect(changeLine({ ...change, new: null, what: ["bar"] })).toBe("Bar 2 taken out");
  });
});

describe("sending", () => {
  it("a piece never sent says nothing has left the library", () => {
    expect(sendState(none).label).toContain("Nothing about this piece has left your library");
    expect(sendState(none).action).toBe("Send to the developers");
  });

  it("a piece changed since it was sent says the developers have the earlier state", () => {
    const sent = { ...none, sent: [{ id: "s", sent: 1, note: "" }] };
    expect(sendState(sent).tone).toBe("caution");
    expect(sendState({ ...sent, unsent: false }).tone).toBe("good");
  });
});

describe("the answers on a doubt", () => {
  it("only a doubt that suggests something can be answered that its suggestion is right", () => {
    expect(answers(doubt).map((a) => a.state)).toEqual(["unclear"]);
    expect(answers({ ...doubt, suggestions: ["audiveris: x"] }).map((a) => a.state)).toEqual(["suggestion", "unclear"]);
    expect(answers({ ...doubt, suggestions: ["x"], resolved: "used it" }).map((a) => a.state)).toEqual(["unclear"]);
  });

  it("a suggestion called right is still a bar to fix in the summary", () => {
    const version = { doubts: [{ ...doubt, state: "suggestion" as const }], warnings: [], readings: {}, provenance: { engines: "copisteria" } };
    expect(summary(version).badge).toBe("1 marked wrong, to fix");
    expect(summary({ ...version, doubts: [{ ...doubt, state: "unclear" as const }] }).badge).toBe("All doubts checked");
  });
});
