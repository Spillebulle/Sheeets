import { describe, expect, it } from "vitest";
import { stillSelected } from "../editor";
import { foresee, foreseeOver, refusal } from "./foresee";
import { besideOf, cases, overs, refusals, said, voiceOf } from "./foresee.cases";

// The bar a press makes is worked out in the app so that it can be drawn in
// the press's own frame; what is saved is the Python code's.  The two must
// say the same, or the page shows what is not in the file: held here on
// random presses `sheeets.edits` made (`tools/foresee_fixture.py`).  Over
// 6,000 more (2026-12-22): 3,763 alike, 1 not (an old tie's flag), none
// foreseen that the Python code refuses.
describe("the bar a press makes", () => {
  const all = cases(), got = all.map((c) => ({ c, now: foresee(c.bar, c.op, voiceOf(c), besideOf(c)) }));

  it("is the bar the Python code makes of it, note for note, with the same notes selected", () => {
    for (const { c, now } of got) {
      if (!now) continue;
      const { events, length, adds_up, voices } = now.bar;
      expect({ events, length, adds_up, voices, select: now.select }, said(c))
        .toEqual({ events: c.after.events, length: c.after.length, adds_up: c.after.adds_up, voices: c.after.voices, select: c.select });
    }
  });

  it("is worked out for most presses of every kind", () => {
    const kinds = new Map<string, [number, number]>();
    for (const { c, now } of got) { const k = kinds.get(c.op.op) ?? [0, 0]; k[0] += 1; if (now) k[1] += 1; kinds.set(c.op.op, k); }
    for (const [op, [n, seen]] of kinds) expect(seen, `${op}: ${seen} of ${n}`).toBeGreaterThan(0);
    expect(got.filter((g) => g.now).length).toBeGreaterThan(all.length * 0.6);
  });

  it("is said not to be possible in the Python code's words, and never where it is", () => {
    const no = refusals(), told = no.map((c) => refusal(c.bar, c.op));
    told.forEach((t, k) => { if (t !== null) expect(t, JSON.stringify(no[k].op)).toBe(no[k].said); });
    expect(told.filter((t) => t !== null).length).toBeGreaterThan(no.length * 0.8);
    for (const c of all) expect(refusal(c.bar, c.op), said(c)).toBeNull();
  });

  it("is two bars for a tie over the barline, both as the Python code makes them", () => {
    let seen = 0;
    for (const c of overs()) {
      expect(foresee(c.bar, c.op, voiceOf(c), besideOf(c)), said(c)).toBeNull();
      expect(refusal(c.bar, c.op, besideOf(c)), said(c)).toBeNull();
      const got = foreseeOver(c.bar, c.op, c.beside[1]);
      if (!got) continue;
      seen += 1;
      got.forEach(({ bar }, k) => {
        const want = k ? c.next : c.after;
        expect({ events: bar.events, length: bar.length, adds_up: bar.adds_up, voices: bar.voices }, said(c)).toEqual({ events: want.events, length: want.length, adds_up: want.adds_up, voices: want.voices });
      });
      expect(got[0].select, said(c)).toEqual(c.select);
    }
    expect(seen).toBeGreaterThan(30);
  });

  it("says at once that no same note follows over the barline, and nothing where the bar after is not known", () => {
    const c = overs().find((one) => one.op.on)!, away = { ...c.beside[1]!, events: c.beside[1]!.events.map((e) => ({ ...e, spelled: "B9" })) };
    expect(refusal(c.bar, c.op, () => away)).toContain("A tie needs the same note");
    expect(refusal(c.bar, c.op, () => null)).toContain("A tie needs the same note");
    expect(refusal(c.bar, c.op)).toBeNull();
  });

  it("leaves the note before selected when a bar's last note is deleted, so that Delete can be pressed again, down to the first", () => {
    const c = all.find((one) => one.bar.events.length > 3 && one.bar.events.every((e) => !e.grace && !e.chord && !e.tuplet && !e.rest && !e.tie_start && !e.tie_stop && !e.slur_start && !e.slur_stop && e.layer === 1 && e.staff === 1))!;
    let bar = c.bar, ids = [bar.events[bar.events.length - 1].id];
    for (let left = bar.events.length - 1; left > 0; left--) {
      const now = foresee(bar, { op: "delete", part: bar.part, measure: bar.measure, notes: [bar.events.findIndex((e) => e.id === ids[0])] }, voiceOf(c), besideOf(c))!;
      bar = now.bar;
      ids = stillSelected(ids, now.select, [bar]);
      expect(bar.events).toHaveLength(left);
      expect(ids).toEqual([bar.events[left - 1].id]);
    }
    // (one in the middle: the note that came into its place, which has its name)
    const mid = foresee(c.bar, { op: "delete", part: bar.part, measure: bar.measure, notes: [1] }, voiceOf(c), besideOf(c))!;
    expect(stillSelected([c.bar.events[1].id], mid.select, [mid.bar])).toEqual([mid.bar.events[1].id]);
    expect(stillSelected(["n-9-9-9"], [], [bar])).toEqual([]);
  });

  it("says which of the bar's notes each one was", () => {
    for (const { c, now } of got) {
      if (!now) continue;
      const kept = now.from.filter((i) => i !== null);
      expect(new Set(kept).size, said(c)).toBe(kept.length);
      expect(now.from).toHaveLength(now.bar.events.length);
    }
  });

  it("lets the next press count its notes where one voice is told in order, and has it wait where two are", () => {
    const seen = got.filter((g) => g.now && ["insert", "delete", "duration", "write"].includes(g.c.op.op) && !g.c.op.chord);
    expect(seen.some((g) => g.c.op.op === "insert" && !g.now!.counted)).toBe(true);
    for (const { c, now } of seen) if (c.op.op === "write") expect(now!.counted, said(c)).toBe(true);
    for (const { now } of seen) if (!now!.counted) expect(new Set(now!.bar.events.map((e) => `${e.staff} ${e.voice}`)).size).toBeLessThan(2);
  });

  it("is worked out beside a tuplet, and for a note in one", () => {
    const seen = got.filter((g) => g.now && g.c.bar.events.some((e) => e.tuplet));
    expect(seen.length).toBeGreaterThan(15);
    expect(seen.some((g) => g.now!.bar.events.some((e, k) => e.tuplet && !e.rest && (g.now!.from[k] === null || g.c.bar.events[g.now!.from[k]!].rest)))).toBe(true);
  });

  it("is not worked out where a tuplet would be cut or a note go into the next bar", () => {
    const c = all.find((one) => one.op.op === "write" && foresee(one.bar, one.op, voiceOf(one), besideOf(one)))!;
    expect(foresee(c.bar, { ...c.op, onset: "7/2", type: "whole", dots: 0 }, voiceOf(c), besideOf(c))).toBeNull();
    const t = all.find((one) => one.bar.events.filter((e) => e.tuplet).length > 2 && one.bar.events.every((e) => e.layer === 1 && e.staff === 1))!, third = t.bar.events.filter((e) => e.tuplet)[1];
    const write = { op: "write", part: t.bar.part, measure: t.bar.measure, staff: 1, layer: 1, onset: third.onset, dots: 0, step: "C", octave: 5 };
    expect(foresee(t.bar, { ...write, type: third.type }, voiceOf(t), besideOf(t))).not.toBeNull();
    expect(foresee(t.bar, { ...write, type: "half" }, voiceOf(t), besideOf(t))).toBeNull();
  });
});
