import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { KINDS, barsOf, barsSaid, correctedSince, detailOf, doubtsOn, groupLabel, offer, reviewOrder, summary, taken, target, type Doubt } from "./doubts";

const base: Doubt = {
  index: 0, kind: "engines-differ", detail: "", page: null, part: null, staff: null,
  measure: null, number: null, suggestions: [], resolved: "", state: "open",
};

describe("doubts", () => {
  it("a doubt with no bar targets its page only", () => {
    expect(target({ ...base, kind: "page-failed", page: 2 })).toEqual({ scanPage: 2, measureNumber: null });
  });

  it("a doubt with no page and no bar targets nothing", () => {
    expect(target({ ...base, kind: "bar-count" })).toEqual({ scanPage: null, measureNumber: null });
  });

  it("a doubt on a bar targets its page and printed number", () => {
    expect(target({ ...base, page: 1, measure: 4, number: "5" })).toEqual({ scanPage: 1, measureNumber: "5" });
  });

  it("every kind of doubt has a sentence", () => {
    // `tests/test_doubt_kinds.py` reads the kinds out of the source and holds
    // them against this file, so a new kind without a sentence fails here.
    const fromEngine: string[] = JSON.parse(readFileSync("../tests/doubt_kinds.json", "utf8"));
    expect(fromEngine.length).toBeGreaterThan(30);
    expect([...Object.keys(KINDS)].sort()).toEqual([...fromEngine].sort());
    for (const kind of fromEngine) {
      expect(groupLabel(kind)).toMatch(/^[A-Z].*[.?]$/);
      expect(groupLabel(kind)).not.toContain("—");
    }
  });

  it("an unknown kind still gets a sentence", () => {
    expect(groupLabel("something-new")).toBe("Something to check.");
  });
});

describe("summary(version)", () => {
  const doubt: Doubt = { ...base, state: "open" };
  const version = (over: object) => ({
    doubts: [doubt], warnings: [], readings: { bars_compared: 40, bars_agreed: 30 },
    provenance: { engines: "copisteria, checked by audiveris" }, ...over,
  });

  it("says checked only when the second engine compared bars", () => {
    expect(summary(version({})).engines).toBe("Read by copisteria, checked by audiveris on 40 bars");
    const unchecked = summary(version({ readings: { bars_compared: 0, bars_agreed: 0 } }));
    expect(unchecked.engines).toBe("Read by copisteria. Not checked by a second engine.");
  });

  it("says read twice only when bars were", () => {
    const provenance = { engines: "copisteria, read twice" };
    expect(summary(version({ provenance })).engines).toBe("Read twice by copisteria");
    const once = summary(version({ provenance, readings: {}, doubts: [] }));
    expect(once.engines).toBe("Read by copisteria. No bar was read twice.");
    expect(once.tone).toBe("caution");
  });

  it("says how many bars the second engine did not check", () => {
    const part = summary(version({ readings: { bars_compared: 40, bars_agreed: 30, bars_unchecked: 12 } }));
    expect(part.engines).toBe("Read by copisteria, checked by audiveris on 40 bars; 12 bars not checked by it");
    const one = summary(version({ readings: { bars_compared: 40, bars_agreed: 30, bars_unchecked: 1 } }));
    expect(one.engines).toBe("Read by copisteria, checked by audiveris on 40 bars; 1 bar not checked by it");
    const all = summary(version({ readings: { bars_compared: 40, bars_agreed: 30, bars_unchecked: 0 } }));
    expect(all.engines).toBe("Read by copisteria, checked by audiveris on 40 bars");
  });

  it("a reading with no doubts is not called all checked", () => {
    const shown = summary(version({ doubts: [] }));
    expect(shown.badge).toBe("No doubts listed");
    expect(shown.tone).toBe("neutral");
  });

  it("open doubts are counted", () => {
    expect(summary(version({})).badge).toBe("1 doubt to check");
    // "483 doubts not checked" stood over a list with 16 questions in it
    expect(summary(version({ doubts: [doubt, { ...doubt, resolved: "written as the page prints it" }] })).badge).toBe("1 doubt to check");
    expect(summary(version({})).tone).toBe("caution");
  });

  it("warnings make the reading cautionary even with every doubt checked", () => {
    const shown = summary(version({ doubts: [{ ...doubt, state: "right" }], warnings: ["page 2 failed"] }));
    expect(shown.tone).toBe("caution");
  });

  it("bars marked wrong are still to fix and keep the reading cautionary", () => {
    const wrong = summary(version({ doubts: [{ ...doubt, state: "wrong" }, { ...doubt, state: "wrong" }] }));
    expect(wrong.badge).toBe("2 marked wrong, to fix");
    expect(wrong.tone).toBe("caution");
    const both = summary(version({ doubts: [doubt, { ...doubt, state: "wrong" }] }));
    expect(both.badge).toBe("1 doubt to check, 1 marked wrong");
  });

  it("doubts that are right or settled by taking the other bar are all checked", () => {
    const done = summary(version({ doubts: [{ ...doubt, state: "right" }, { ...doubt, state: "taken" }] }));
    expect(done.badge).toBe("All doubts checked");
    expect(done.tone).toBe("good");
  });

  it("the bars the first engine was least sure of come first, and nothing else moves", () => {
    const d = (index: number, kind: string, measure: number | null, confidence: number | null) =>
      ({ ...base, index, kind, measure, confidence });
    const list = [d(0, "bar-count", null, null), d(1, "engines-differ", 3, 0.9),
                  d(2, "engines-differ", 7, null), d(3, "text", null, null),
                  d(4, "engines-differ", 9, 0.4), d(5, "engines-differ", 5, null)];
    expect(reviewOrder(list).map((x) => x.index)).toEqual([0, 4, 1, 3, 5, 2]);
  });

  it("a bar the first engine read differently a second time comes before the rest", () => {
    // Measured against answer keys (NOTES.md, 2026-11-12): wrong bars rank
    // above right ones 0.73 to 0.83 of the time this way, 0.38 to 0.63 by
    // confidence alone.
    const d = (index: number, measure: number, confidence: number | null, again: boolean | null): Doubt =>
      ({ ...base, index, measure, confidence, reread_differs: again });
    const list = [d(0, 4, 0.2, null), d(1, 6, 0.9, true), d(2, 7, null, false), d(3, 2, 0.5, true), d(4, 1, null, true),
                  // a bar already taken from that second reading is not one to look at first
                  { ...d(5, 3, 0.6, true), resolved: "used copisteria's second reading" }];
    expect(reviewOrder(list).map((x) => x.index)).toEqual([3, 1, 4, 0, 5, 2]);
  });

  it("the order the server gives is the order shown, over every kind", () => {
    // One place decides (sheeets.review.order, NOTES.md 2026-11-13): measured
    // on 100 real piano systems, the first doubt shown was on a wrong bar 8
    // times in 100 while the words and the notes on the file came first, 63
    // this way.  It is an order: every doubt is shown, index unchanged.
    const d = (index: number, kind: string, measure: number | null, rank: number): Doubt =>
      ({ ...base, index, kind, measure, rank });
    const list = [d(0, "text", null, 4), d(1, "cut-off-line", null, 2), d(2, "engines-differ", 7, 1),
                  d(3, "missing-bars", null, 0), d(4, "written-as-printed", 2, 3)];
    expect(reviewOrder(list).map((x) => x.index)).toEqual([3, 2, 1, 4, 0]);
    expect(list.map((x) => x.index)).toEqual([0, 1, 2, 3, 4]);
  });

  it("a list the server gave no order for is shown as it was before there was one", () => {
    const d = (index: number, kind: string, measure: number | null, rank?: number): Doubt =>
      ({ ...base, index, kind, measure, rank });
    const list = [d(0, "text", null), d(1, "engines-differ", 7, 0), d(2, "engines-differ", 3)];
    expect(reviewOrder(list).map((x) => x.index)).toEqual([0, 2, 1]);
  });

  it("a bar one of the second engine's own readings holds as the file does comes last", () => {
    // Measured against answer keys (NOTES.md, 2026-11-13): the file's bar was
    // right on 30 of 31 such bars of real piano and on all 79 on generated
    // and engraved music.  A bar the first engine read differently a second
    // time stays first (2 of 11 such were wrong).  An order, not a filter.
    const d = (index: number, measure: number, confidence: number | null, again: boolean | null,
               agrees: number | null): Doubt =>
      ({ ...base, index, measure, confidence, reread_differs: again, checker_agrees: agrees });
    const list = [d(0, 4, 0.2, null, 1), d(1, 6, 0.9, false, 0), d(2, 7, null, null, null),
                  d(3, 2, 0.5, true, 2), d(4, 1, 0.7, true, null)];
    expect(reviewOrder(list).map((x) => x.index)).toEqual([4, 3, 1, 2, 0]);
  });
});

describe("what a doubt offers", () => {
  const offers = ["second-engine-bar", "second-reading-bar", "rhythm-as-printed", "put-bar-in", "take-bar-out", "repeat-previous-bar"];

  it("every offer the server names has a button that says what it does", () => {
    const labels = offers.map((take) => offer({ ...base, take, can_take: true })?.label);
    expect(labels).toEqual([
      "Use the other engine's bar", "Use the other reading", "Use the rhythm as printed", "Put this bar in",
      "Take this bar out", "Repeat the bar before",
    ]);
    for (const take of offers) {
      const found = offer({ ...base, take, can_take: true })!;
      expect(found.title).toMatch(/kept as an earlier version\.$/);
      expect(found.title).not.toContain("—");
    }
  });

  it("an older server says only that a bar can be taken: the other engine's", () => {
    expect(offer({ ...base, can_take: true })?.label).toBe("Use the other engine's bar");
  });

  it("nothing is offered that the server does not offer, or twice", () => {
    expect(offer({ ...base, take: null, can_take: false })).toBeNull();
    expect(offer({ ...base })).toBeNull();
    expect(offer({ ...base, take: "put-bar-in", can_take: true, state: "taken" })).toBeNull();
    // an offer this interface does not know is not shown as another one
    expect(offer({ ...base, take: "something-new", can_take: true })).toBeNull();
  });

  it("a doubt that was taken says what was done, by its kind", () => {
    const done = (kind: string) => taken({ ...base, kind, state: "taken" });
    expect(done("engines-differ")).toBe("Other bar used");
    expect(done("rhythm-as-printed")).toBe("Printed rhythm used");
    expect(done("missing-bars")).toBe("Bar put in");
    expect(done("bar-put-in")).toBe("Bar taken out");
    expect(done("repeat-sign-unread")).toBe("Bar before repeated");
    expect(taken({ ...base, state: "right" })).toBeNull();
  });
});

describe("doubtsOn", () => {
  const order: Doubt[] = [
    { ...base, index: 4, part: "P1", measure: 12, rank: 0 },
    { ...base, index: 5, part: "P2", measure: 12, rank: 1 },
    { ...base, index: 6, part: "P1", measure: 13, rank: 2 },
    { ...base, index: 7, part: null, measure: 12, rank: 3 },
    { ...base, index: 8, part: "P1", measure: null, rank: 4 },
  ];
  it("doubts on a bar are those of its part or of no part", () => expect(doubtsOn(order, "P1", 12).map((d) => d.index)).toEqual([4, 7]));
  it("doubts on a stretch of bars are those on any bar of it, in the order given", () =>
    expect(doubtsOn(order, "P1", 12, 13).map((d) => d.index)).toEqual([4, 6, 7]));
});

describe("one doubt about many bars", () => {
  const many: Doubt = { ...base, kind: "notehead-differs", part: "P1", measure: 2, number: "3", bars: [2, 5, 6], detail: "crosses on G5; the reading was not changed.  Bars: 3, 6, 7." };
  it("is on each of them", () => {
    expect([barsOf(many), barsOf({ ...base, measure: 4 }), barsOf(base)]).toEqual([[2, 5, 6], [4], []]);
    expect([2, 3, 5, 6].map((b) => doubtsOn([many], "P1", b).length)).toEqual([1, 0, 1, 1]);
    expect(doubtsOn([many], "P1", 3, 4)).toEqual([]);
    expect(correctedSince(many, [{ part: "P1", new: 6 }])).toBe(true);
  });
  it("says its first bar and how many more, and not the numbers it was read with", () => {
    expect([barsSaid(many), barsSaid({ ...base, measure: 4, number: "5" }), barsSaid(base)]).toEqual(["Bar 3 and 2 more", "Bar 5", ""]);
    expect(detailOf(many)).toBe("crosses on G5; the reading was not changed.");
    expect(detailOf({ ...many, bars: null })).toBe(many.detail);
  });
});
