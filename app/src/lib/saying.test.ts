// A mark shown before the server has it (feedback.ts, withMark and the rest).
import { describe, expect, it } from "vitest";
import { barState, withMark, withRemark, withoutRemark, type PieceFeedback } from "./feedback";

const empty = (): PieceFeedback => ({
  piece_id: "p", version_id: "v", reading_id: "v", versions: [], remarks: [], proofread: [],
  truth: { right: [["P1", 2, "verdict"]], wrong: [["P1", 3, "doubt answered wrong"]], unclear: [] },
  bars: [{ part: "P1", staves: 1, numbers: ["1", "2", "3", "4", "5"] }, { part: "P2", staves: 1, numbers: ["1", "2", "3", "4", "5"] }],
  changes: [], sent: [], unsent: false,
});
const state = (f: PieceFeedback, bar: number, part = "P1") => barState(f, part, bar);

describe("a mark shown before the server has it", () => {
  it("marks a stretch right, and leaves a bar called wrong in it wrong", () => {
    const f = withMark(empty(), "P1", 0, 4, "proofread");
    expect([0, 1, 2, 3, 4].map((b) => state(f, b).state)).toEqual(["right", "right", "right", "wrong", "right"]);
    expect(state(f, 2).how).toBe("marked");
    expect(state(f, 0, "P2").state).toBe("open");
    expect(f.unsent).toBe(true);
  });

  it("takes back only what was marked", () => {
    const f = withMark(withMark(empty(), "P1", 0, 1, "proofread"), null, null, null, "not");
    expect(f.truth.right).toEqual([["P1", 2, "verdict"]]);
  });

  it("puts a marked bar back as it was when a remark on it is withdrawn", () => {
    const marked = withMark(empty(), "P1", 0, 1, "proofread");
    const wrong = withRemark(marked, { id: "new-1", kind: "wrong", part: "P1", measure: 1, number: "2" });
    expect(state(wrong, 1)).toEqual({ state: "wrong", how: "remarked wrong" });
    const both = withRemark(wrong, { id: "new-2", kind: "unclear", part: "P1", measure: 1, number: "2" });
    expect(state(both, 1).state).toBe("unclear");
    expect(state(withoutRemark(both, "new-2"), 1).state).toBe("wrong");
    expect(state(withoutRemark(withoutRemark(both, "new-2"), "new-1"), 1)).toEqual({ state: "right", how: "marked" });
  });

  it("changes no bar for a pin on the scan", () => {
    const f = withRemark(empty(), { id: "new-1", kind: "missing", what: "roll", page: 1, x: 0.5, y: 0.5 });
    expect(f.truth).toEqual(empty().truth);
    expect(f.remarks).toHaveLength(1);
  });
});
