import { describe, expect, it } from "vitest";
import { drawingId, patchOf, splitBars } from "./patch";

// Shaped as the editor's drawings are (Verovio 6.4): glyphs named after the
// drawing in <defs>, bars as `g.measure` with the version's ids, notes with
// the editor's, and everything else named afresh at every drawing.
let fresh = 0;
const any = () => `r${(fresh++).toString(36).padStart(6, "0")}`;
const bar = (id: string, x: number, notes = 1, glyph = "E0A4") =>
  `<g id="${id}" class="measure"><g id="${any()}" class="staff"><path d="M${x} 0"/></g><g id="${any()}" class="layer">` +
  Array.from({ length: notes }, (_, k) => `<g id="n-${id}-${k}" class="note"><use xlink:href="#${glyph}-ID" x="${x + k}"/><g id="${any()}" class="stem"/></g>`).join("") + `</g></g>`;
const glyph = (name: string, id: string, d = "M0 0") => `<g id="${name}-${id}"><path d="${d}"/></g>`;
const page = (id: string, systems: string[][], extra = "", glyphs = ["E0A4"]) =>
  `<svg id="${id}" viewBox="0 0 2100 2970"><defs>${glyphs.map((g) => glyph(g, id)).join("")}</defs>${extra}<g id="${any()}" class="mdiv pageMilestone"/>` +
  systems.map((s) => `<g class="system" id="${any()}">${s.join("")}</g>`).join("") + `<g id="${any()}" class="pageMilestoneEnd ${any()}"/></svg>`;
const named = (svg: string) => svg.replaceAll("E0A4-ID", `E0A4-${drawingId(svg)}`);
const drawn = (id: string, systems: string[][], extra = "", glyphs?: string[]) => named(page(id, systems, extra, glyphs));

describe("a drawing put right in place", () => {
  it("puts in only the bars that changed, named as the page in the document names its glyphs", () => {
    const was = drawn("aaa", [[bar("m-0-0", 10), bar("m-0-1", 20)], [bar("m-0-2", 10), bar("m-0-3", 20)]]);
    const now = drawn("bbb", [[bar("m-0-0", 10), bar("m-0-1", 20, 2)], [bar("m-0-2", 10), bar("m-0-3", 20)]]);
    const p = patchOf(was, now)!;
    expect(p.bars.map((b) => b.id)).toEqual(["m-0-1"]);
    expect(p.bars[0].text).toContain("#E0A4-aaa");
    expect(p.bars[0].text).not.toContain("bbb");
  });

  it("keeps every bar where the drawing is the same but for its name", () => {
    const systems = [[bar("m-0-0", 10), bar("m-0-1", 20)]];
    expect(patchOf(drawn("aaa", systems), drawn("bbb", systems))).toEqual({ bars: [], glyphs: [] });
  });

  it("does not count the names Verovio gives afresh at every drawing, and a bar put in keeps its own", () => {
    const was = drawn("aaa", [[bar("m-0-0", 10), bar("m-0-1", 20)]]);
    const now = drawn("bbb", [[bar("m-0-0", 10), bar("m-0-1", 20, 2)]]);
    expect(was).not.toBe(now.replaceAll("bbb", "aaa"));          // every staff, layer, stem and system named anew
    const p = patchOf(was, now)!;
    expect(p.bars.map((b) => b.id)).toEqual(["m-0-1"]);
    const put = /id="(r[0-9a-z]{6})" class="staff"/.exec(p.bars[0].text)![1];
    expect(now).toContain(put);
  });

  it("adds a glyph the new drawing uses, and lays the page out whole where a glyph is drawn differently", () => {
    const was = drawn("aaa", [[bar("m-0-0", 10), bar("m-0-1", 20)]]);
    const now = drawn("bbb", [[bar("m-0-0", 10), bar("m-0-1", 20, 1, "E4E3")]], "", ["E0A4", "E4E3"]);
    expect(patchOf(was, now)).toEqual({ bars: [expect.objectContaining({ id: "m-0-1" })], glyphs: [glyph("E4E3", "aaa")] });
    const redrawn = now.replace('<path d="M0 0"/>', '<path d="M1 1"/>');
    expect(patchOf(was, redrawn)).toBeNull();
  });

  it("lays the page out whole where a bar moved to another system", () => {
    const was = drawn("aaa", [[bar("m-0-0", 10), bar("m-0-1", 20)], [bar("m-0-2", 10), bar("m-0-3", 20)]]);
    const now = drawn("bbb", [[bar("m-0-0", 10)], [bar("m-0-1", 10), bar("m-0-2", 20), bar("m-0-3", 30)]]);
    expect(patchOf(was, now)).toBeNull();
  });

  it("lays the page out whole where the bars are not the same bars", () => {
    const was = drawn("aaa", [[bar("m-0-0", 10), bar("m-0-1", 20)]]);
    expect(patchOf(was, drawn("bbb", [[bar("m-0-0", 10), bar("m-0-2", 20)]]))).toBeNull();     // another id
    expect(patchOf(was, drawn("bbb", [[bar("m-0-1", 20), bar("m-0-0", 10)]]))).toBeNull();     // another order
    expect(patchOf(was, drawn("bbb", [[bar("m-0-0", 10), bar("m-0-0", 20)]]))).toBeNull();     // one named twice
    expect(patchOf(was, drawn("bbb", [[bar("m-0-0", 10), bar("m-0-1", 20), bar("m-0-2", 30)]]))).toBeNull();
  });

  it("lays the page out whole where anything round the bars differs", () => {
    const systems = [[bar("m-0-0", 10), bar("m-0-1", 20)]];
    expect(patchOf(drawn("aaa", systems), drawn("bbb", systems, '<g class="pgHead"><text>2</text></g>'))).toBeNull();
    expect(patchOf(drawn("aaa", systems), drawn("bbb", systems).replace('viewBox="0 0 2100 2970"', 'viewBox="0 0 2100 3000"'))).toBeNull();
  });

  it("lays the page out whole where most of its bars changed, or it cannot tell its bars apart", () => {
    const was = drawn("aaa", [[bar("m-0-0", 10), bar("m-0-1", 20), bar("m-0-2", 30), bar("m-0-3", 40), bar("m-0-4", 50)]]);
    const now = drawn("bbb", [[bar("m-0-0", 11), bar("m-0-1", 21), bar("m-0-2", 31), bar("m-0-3", 40), bar("m-0-4", 50)]]);
    expect(patchOf(was, now)).toBeNull();
    expect(patchOf(was, was.replace("</svg>", ""))).toBeNull();                                // a bar never closed
    expect(patchOf(was.replace(/ id="aaa"/, ""), now)).toBeNull();                             // no name
    expect(splitBars('<svg id="a"><g class="measure"><g/></g></svg>')).toBeNull();            // a bar with no id
  });

  it("counts the groups inside a bar, those that close themselves too", () => {
    const one = `<g id="m-0-0" class="measure"><g class="a"><g class="b"/></g><g class="c"></g></g>`;
    const s = splitBars(`<svg id="x">${one}<g id="m-0-1" class="measure"></g></svg>`)!;
    expect(splitBars(`<svg id="x"><g id="m-0-0" class="measure"><g id="m-0-1" class="measure"></g></g></svg>`)).toBeNull();
    expect(s.bars.map((b) => b.text)).toEqual([one, `<g id="m-0-1" class="measure"></g>`]);
    expect(s.frame).toBe('<svg id="x">\u00000\u0000\u00001\u0000</svg>');
  });
});
