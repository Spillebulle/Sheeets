// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { Bar } from "../editor";
import { foresee, foreseeOver } from "./foresee";
import { besideOf, cases, overs, said, voiceOf, type Case } from "./foresee.cases";
import { drawBar } from "./instant";

// The bar drawn in the press's own frame against the same bar as the engraver
// draws it: heads, signs, stems, flags, beams, dots, rests and ledger lines
// at the same heights, with the same glyphs, as far from their own notes.
// Not compared: where a note stands across, which only the engraving of the
// whole line can say.  And a beam's lean: that depends on how far its notes
// stand apart (`beams.ts`), so its ends are let differ by one space.
const LEAN = 185;

const group = (text: string): Element => {
  const holder = document.createElement("div");
  holder.innerHTML = `<svg><defs></defs><g class="system">${text}</g></svg>`;
  return holder.querySelector(".measure")!;
};
const numbers = (text: string | null | undefined) => (text?.match(/-?[\d.]+/g) ?? []).map(Number);
const inside = (el: Element, cls: string) => [...el.children].find((c) => c.classList.contains(cls));
const glyph = (el: Element | null | undefined) => {
  const [, x, y] = /translate\((-?[\d.]+)[,\s]+(-?[\d.]+)\)/.exec(el?.getAttribute("data-at") ?? el?.getAttribute("transform") ?? "") ?? [];
  return el ? { is: ((el.hasAttribute("data-glyph") ? `#${el.getAttribute("data-glyph")}` : null) ?? el.getAttribute("xlink:href") ?? el.getAttributeNS("http://www.w3.org/1999/xlink", "href") ?? "a path").slice(0, 5), x: Number(x), y: Number(y) } : null;
};

/** What stands in a bar, each note's things from its own head and all heights from its staff's top line. */
function read(measure: Element, c: Case, bar: Bar) {
  const staves = [...measure.children].filter((s) => s.classList.contains("staff")).slice(c.row, c.row! + bar.staves);
  const tops = staves.map((s) => numbers(s.querySelector("path")!.getAttribute("d"))[1]);
  const notes = bar.events.map((e) => {
    const el = [...measure.querySelectorAll('[id^="n-"]')].filter((n) => n.id === e.id), top = tops[e.staff - 1];
    if (el.length !== 1) return { drawn: el.length };
    const head = glyph([...(inside(el[0], "notehead")?.children ?? [])].find((c) => !c.classList.contains("ring")) ?? el[0].querySelector("use, [data-glyph]"))!;
    const holder = el[0].parentElement!.classList.contains("chord") ? el[0].parentElement! : el[0], stem = inside(holder, "stem");
    const line = numbers(stem?.querySelector("path")?.getAttribute("d")), flag = glyph(stem?.querySelector(".flag use, .flag [data-glyph]")), sign = glyph(inside(el[0], "accid")?.querySelector("use, [data-glyph]"));
    return { is: head.is, ring: !!el[0].querySelector(".notehead .ring"), y: Math.round(head.y - top), sign: sign?.is ?? null, flag: flag ? [flag.is, Math.round((flag.x - head.x) / 10)] : null,
      stem: line.length && line[1] !== line[3] ? { x: Math.round((line[0] - head.x) / 4), from: line[1] - top, to: line[3] - top } : null,
      dots: [...(inside(holder, "dots")?.children ?? [])].map((d) => Math.round((Number(d.getAttribute("cy")) - top) / 4)).sort((a, b) => a - b) };
  });
  const ledger = staves.flatMap((s, k) => [...s.querySelectorAll(".ledgerLines path")].map((p) => numbers(p.getAttribute("d"))[1] - tops[k]));
  const beams = staves.map((s) => [...s.querySelectorAll("polygon")].length);
  const ties = [...measure.children].filter((t) => t.classList.contains("tie")).length;
  return { notes, beams, ties, ledger: [...new Set(ledger)].sort((a, b) => a - b) };
}

describe("a bar drawn in the press's own frame", () => {
  const all = cases().filter((c) => c.was).map((c) => ({ c, now: foresee(c.bar, c.op, voiceOf(c), besideOf(c)) })).filter((o) => o.now);
  const draw = (c: Case, now: NonNullable<ReturnType<typeof foresee>>, measure: Element) =>
    drawBar(measure, c.bar, now, c.row!, "x", { others: c.others, around: [c.line![0] ? c.beside[0] : null, c.line![1] ? c.beside[1] : null] });

  it("has every note, stem, flag, beam, dot, sign and rest the engraver draws, at its height", () => {
    expect(all.length).toBeGreaterThan(20);
    expect(all.filter((o) => o.now!.bar.events.some((e) => e.head === "circled")).length).toBeGreaterThan(10);
    for (const { c, now } of all) {
      const measure = group(c.was!);
      expect(draw(c, now!, measure), said(c)).not.toBeNull();
      const got = read(measure, c, now!.bar), want = read(group(c.now!), c, now!.bar);
      got.notes.forEach((n, k) => {
        const to = want.notes[k];
        if (!("stem" in n) || !("stem" in to) || !n.stem || !to.stem) return;
        for (const end of ["from", "to"] as const) {
          expect(Math.abs(n.stem[end] - to.stem[end]), `${said(c)}: note ${k}`).toBeLessThanOrEqual(now!.bar.events[k].beam && end === "to" ? LEAN : 1);
          n.stem[end] = to.stem[end];
        }
      });
      expect(got, said(c)).toEqual(want);
    }
  });

  // (what hangs from the line itself too)
  const curves = (measure: Element) => [...measure.parentElement!.querySelectorAll(".tie path")].map((p) => numbers(p.getAttribute("d")));
  it("has a new tie where the engraver has it, in the bar and over the barline", () => {
    let seen = 0;
    const alike = (got: number[][], want: number[][], what: string) => {
      expect(got.length, what).toBe(want.length);
      const by = (a: number[], b: number[]) => a[0] - b[0] || a[1] - b[1];
      got.sort(by); want.sort(by);
      got.forEach((p, k) => p.forEach((v, i) => expect(Math.abs(v - want[k][i]), `${what}: ${p} and ${want[k]}`).toBeLessThanOrEqual(15)));   // (a staff space is 180)
    };
    for (const c of overs()) {
      const both = foreseeOver(c.bar, c.op, c.beside[1]);
      if (!both) continue;
      const measure = group(c.was!), next = group(c.wasNext + c.wasHalf), after = group(c.nowNext + c.nowHalf), on = c.line![1], before = measure.outerHTML;
      const got = drawBar(measure, c.bar, both[0], c.row!, "x", { others: c.others, around: [c.line![0] ? c.beside[0] : null, on ? c.beside[1] : null], after: { bar: both[1].bar, el: c.wasNext ? next : null, below: !on } });
      if (!got) { expect(measure.outerHTML, said(c)).toBe(before); continue; }
      seen += 1;
      alike(curves(measure), curves(group(c.now!)), said(c));
      expect(drawBar(next, c.beside[1]!, both[1], c.row!, "x", { previous: on ? measure : null, around: [on ? both[0].bar : null, null] }), said(c)).not.toBeNull();
      alike(curves(next), curves(after), said(c));
      alike(curves(measure), curves(group(c.now!)), said(c));
      got.undo();
      expect(measure.outerHTML, said(c)).toBe(before);
    }
    expect(seen).toBeGreaterThan(20);
    for (const { c, now } of all.filter((o) => o.c.op.op === "tie")) {
      const measure = group(c.was!);
      draw(c, now!, measure);
      alike(curves(measure), curves(group(c.now!)), said(c));
    }
  });

  it("is as it was, to the letter, when the press is taken back", () => {
    for (const { c, now } of all) {
      const measure = group(c.was!), before = measure.outerHTML;
      draw(c, now!, measure)!.undo();
      expect(measure.outerHTML, said(c)).toBe(before);
    }
  });

  it("drawn beforehand and taken back, is put in again as it would be drawn, whatever was drawn beforehand between", () => {
    const by = new Map<string, typeof all>();
    for (const one of all) by.set(one.c.was!, [...(by.get(one.c.was!) ?? []), one]);
    expect(Math.max(...[...by.values()].map((l) => l.length))).toBeGreaterThan(1);
    for (const list of by.values()) {
      const measure = group(list[0].c.was!), before = measure.outerHTML;
      // (each press on the bar drawn ahead of any: as in a quiet moment, one after another)
      const ready = list.map(({ c, now }) => { const d = draw(c, now!, measure)!; d.undo(); return d; });
      expect(measure.outerHTML).toBe(before);
      list.forEach(({ c, now }, k) => {
        const fresh = group(c.was!), plain = draw(c, now!, fresh)!;
        ready[k].again();
        expect(measure.outerHTML, said(c)).toBe(fresh.outerHTML);
        expect([...ready[k].boxes], said(c)).toEqual([...plain.boxes]);
        ready[k].undo();
        expect(measure.outerHTML, said(c)).toBe(before);
      });
    }
  });

  it("asks the browser for no place, which would lay the page out in the press", () => {
    const real = Element.prototype.getBoundingClientRect;
    Element.prototype.getBoundingClientRect = () => { throw new Error("measured"); };
    try { for (const { c, now } of all) draw(c, now!, group(c.was!)); } finally { Element.prototype.getBoundingClientRect = real; }
  });

  it("is left alone where a note in it is not on the page", () => {
    const { c, now } = all[0], measure = group(c.was!);
    measure.querySelector(`[id="${c.bar.events[0].id}"]`)!.remove();
    const before = measure.outerHTML;
    expect(draw(c, now!, measure)).toBeNull();
    expect(measure.outerHTML).toBe(before);
  });
});
