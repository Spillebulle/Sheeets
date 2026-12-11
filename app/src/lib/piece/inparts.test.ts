import { describe, expect, it } from "vitest";
import { inParts } from "./inparts";

/** A page shaped as Verovio writes one: a head with the glyphs, the page's
 *  margin group, systems with empty markers between them, a page head after
 *  the last, and both `<svg>`s closed at the end. */
function page(systems: number, between = '<g id="s1" class="section placeholder systemMilestone" />') {
  const system = (k: number) => `<g id="sy${k}" class="system"><g id="m${k}" class="measure"><g class="staff"><path d="M0 0" /></g><text x="1"><tspan>${k + 1}</tspan></text></g></g>`;
  const body = Array.from({ length: systems }, (_, k) => system(k)).join(between);
  return `<svg xmlns="http://www.w3.org/2000/svg" id="d1"><defs><g id="E0A4-d1"><path d="M1 1" /></g></defs>`
    + `<svg class="definition-scale" viewBox="0 0 100 100"><g class="page-margin"><g class="mdiv pageMilestone"></g>${body}`
    + `<g class="pgHead"><text>Title</text></g></g></svg></svg>`;
}

describe("a page cut at its systems, to be put in a system at a time", () => {
  it("the head and the last system make a whole drawing, and the others come in order", () => {
    const svg = page(4), parts = inParts(svg)!;
    expect(parts.rest).toHaveLength(3);
    expect(parts.rest[0].startsWith('<g id="sy0" class="system">')).toBe(true);
    expect(parts.rest[2].startsWith('<g id="sy2" class="system">')).toBe(true);
    expect(parts.first).toContain('id="sy3"');
    expect(parts.first).not.toContain('id="sy0"');
    expect(parts.first.endsWith("</svg></svg>")).toBe(true);
    // Put back together in order, the pieces are the drawing.
    const at = parts.first.indexOf('<g id="sy3"');
    expect(parts.first.slice(0, at) + parts.rest.join("") + parts.first.slice(at)).toBe(svg);
  });

  it("counts the drawing's bars, which the page put in is checked against", () => expect(inParts(page(5))!.measures).toBe(5));

  it("an empty marker between systems that closes itself is part of the system before it", () => {
    const parts = inParts(page(3))!;
    expect(parts.rest[0].endsWith('<g id="s1" class="section placeholder systemMilestone" />')).toBe(true);
  });

  it("a page of fewer than three systems is put in in one go", () => expect(inParts(page(2))).toBeNull());

  it("a piece that leaves a group open is not cut at all: the page goes in whole", () =>
    expect(inParts(page(4, '<g class="ending systemMilestone">'))).toBeNull());

  it("a piece holding an svg of its own is not cut", () => expect(inParts(page(4, '<svg class="inner"></svg>'))).toBeNull());
});
