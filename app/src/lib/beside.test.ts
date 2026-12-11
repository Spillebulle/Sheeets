import { describe, expect, it } from "vitest";
import { besideBar, isHeld, stepped } from "./beside";
import { heldBy, scaled, signAt, textBox, type Drawn, type DrawnSign } from "./drawn";
import { keyAction, type Bar, type Said, type Sign } from "./editor";

const said = (i: number, text: string, kind: Said["kind"] = "tempo"): Said => ({ i, kind, text, placement: "above", note: null, staff: 1 });
const sign = (i: number, kind: string, text: string): Sign => ({ i, kind, text, at: "0", placement: "below", staff: 1 });
const bar = (measure: number, more: Partial<Bar> = {}): Bar => ({
  id: `m-0-${measure}`, part: "P1", p: 0, measure, was: measure, edited: false,
  number: String(measure + 1), time: [4, 4], keys: {}, clefs: {}, tops: { "1": 38 }, lines: { "1": 5 },
  staves: 1, expected: "4", length: "4", adds_up: true, voices: [], events: [], texts: [], signs: [],
  barlines: { right: "normal", repeat_start: false, repeat_end: 0, ending: "" }, multi_rest: 0, pickup: false, ...more,
});
const name = (m: number) => String(m + 1);

describe("what is written over and under a bar", () => {
  // The owner's bars 184 to 187: "poco accel." with its line, ended three bars on.
  const start = bar(183, { texts: [said(0, "poco accel.")], dashed: [{ from: 183, i: 0, text: "poco accel.", to: 186 }] });
  const end = bar(186, { signs: [sign(0, "dynamic", "mf"), sign(1, "crescendo", "crescendo")],
    dashed: [{ from: 183, i: 0, text: "poco accel.", to: 186 }] });
  const known = (p: number, m: number) => [start, end].find((b) => b.p === p && b.measure === m);

  it("lists a text with where its line goes", () => {
    expect(besideBar(start, known, name).map((x) => x.label)).toEqual(["poco accel. (line to bar 187)"]);
  });

  it("lists the end of a line begun in a bar before as that bar's text, then the signs", () => {
    const items = besideBar(end, known, name);
    expect(items.map((x) => x.label)).toEqual(["poco accel. (line from bar 184)", "mf", "Crescendo"]);
    const first = items[0].held;
    expect(first.measure).toBe(183);
    expect(first.what === "text" && first.said).toEqual(said(0, "poco accel."));
  });

  it("names the text of a line whose bar is not known yet from the line itself", () => {
    const items = besideBar(end, () => undefined, name);
    expect(items[0].held).toMatchObject({ measure: 183, what: "text", said: { i: 0, text: "poco accel." } });
  });

  it("says a line nothing ends and a line inside its own bar", () => {
    const open = bar(3, { texts: [said(0, "rit.")], dashed: [{ from: 3, i: 0, text: "rit.", to: null }] });
    const short = bar(3, { texts: [said(0, "rit.")], dashed: [{ from: 3, i: 0, text: "rit.", to: 3 }] });
    expect(besideBar(open, known, name)[0].label).toBe("rit. (line to the end)");
    expect(besideBar(short, known, name)[0].label).toBe("rit. (with a line)");
  });

  it("steps through them round the end, from the first or the last where none is held", () => {
    const items = besideBar(end, known, name);
    expect(stepped(items, null, 1)).toBe(items[0]);
    expect(stepped(items, null, -1)).toBe(items[2]);
    expect(stepped(items, items[2].held, 1)).toBe(items[0]);
    expect(stepped(items, items[0].held, -1)).toBe(items[2]);
    expect(isHeld(items[1], items[1].held) && !isHeld(items[1], items[2].held)).toBe(true);
    expect(stepped([], null, 1)).toBeNull();
  });

  it("is stepped through with W, and back with Shift+W", () => {
    expect(keyAction({ key: "w" })).toEqual({ do: "sign", by: 1 });
    expect(keyAction({ key: "W", shiftKey: true })).toEqual({ do: "sign", by: -1 });
  });
});

const drawnSign = (cls: string, measure: number, text: string, rect = { x: 0, y: 0, w: 10, h: 10 }): DrawnSign => ({ cls, measure, text, rect });

describe("which text a drawn one is", () => {
  it("finds a tempo's words drawn as a direction, with its dashed line", () => {
    // Verovio draws words with a dashed line as `dir`, whatever the file calls them.
    const b = bar(183, { texts: [said(0, "poco accel.")] });
    const one = drawnSign("dir", 183, "poco accel.");
    expect(heldBy([one], one, [b])).toMatchObject({ what: "text", said: { text: "poco accel." } });
  });

  it("finds words drawn as a tempo though the file calls them how to play", () => {
    const b = bar(2, { texts: [said(0, "K", "rehearsal"), said(1, "Alla Marcia pesante. ♩ = 112", "expression")] });
    const shown = [drawnSign("reh", 2, "K"), drawnSign("tempo", 2, "Alla Marcia pesante.  = 112")];
    expect(heldBy(shown, shown[1], [b])).toMatchObject({ what: "text", said: { i: 1 } });
    expect(heldBy(shown, shown[0], [b])).toMatchObject({ what: "text", said: { i: 0 } });
  });
});

describe("a dashed line carried on to the next line of music", () => {
  it("is its text's, in the bar the line began in", () => {
    const start = bar(183, { texts: [said(0, "poco accel.")], dashed: [{ from: 183, i: 0, text: "poco accel.", to: 186 }] });
    const end = bar(186, { dashed: [{ from: 183, i: 0, text: "poco accel.", to: 186 }] });
    const dashes = drawnSign("dir", 184, "");
    expect(heldBy([dashes], dashes, [start, bar(184), bar(185), end])).toMatchObject({ measure: 183, what: "text", said: { i: 0, text: "poco accel." } });
    expect(heldBy([dashes], dashes, [bar(184)])).toBeNull();
  });

  it("is its first part's where the drawing names it, page made larger or not", () => {
    const b = bar(10, { signs: [sign(0, "crescendo", "crescendo"), sign(1, "diminuendo", "diminuendo")] });
    const first = drawnSign("hairpin", 10, ""), second = drawnSign("hairpin", 10, "");
    const drawn: Drawn = { space: 5, staves: [], heads: new Map(), signs: [first, second, { ...second, rect: { x: 0, y: 50, w: 30, h: 5 }, same: second }] };
    for (const at of [drawn, scaled(drawn, 2)]) {
      expect(heldBy(at.signs, at.signs[2], [b])).toMatchObject({ what: "sign", sign: { i: 1 } });
    }
  });
});

describe("where a sign is on the page", () => {
  it("counts a music-font note in a tempo as one em, not its font's line", () => {
    // Bar 180 of the owner's part: the words 11 px high, the note's line 52 px.
    const box = textBox([{ x: 611, y: 664, w: 89, h: 11 }, { x: 704, y: 664, w: 25, h: 11 }], [{ x: 697, w: 9, base: 673, em: 17 }]);
    expect(box).toMatchObject({ x: 611, y: 661.1, w: 118 });
    expect(box!.y + box!.h).toBeCloseTo(675.55);         // over the staff's top line, at 676
  });

  const staff = { row: 0, measure: 0, upTo: 1, ys: [100, 105, 110, 115, 120], left: 0, right: 200 };
  const near = drawnSign("tempo", 0, "Allegro", { x: 20, y: 80, w: 60, h: 12 });
  const drawn: Drawn = { space: 5, staves: [staff], heads: new Map(), signs: [near] };

  it("takes a sign near a press beside the staff", () => {
    expect(signAt(drawn, 50, 96, 10)).toBe(near);
  });

  it("leaves a press on the staff's lines to the bar unless it is on the sign itself", () => {
    expect(signAt(drawn, 50, 101, 10)).toBeNull();
    const over = drawnSign("reh", 0, "A", { x: 40, y: 95, w: 10, h: 10 });
    expect(signAt({ ...drawn, signs: [near, over] }, 45, 102, 10)).toBe(over);
  });
});
