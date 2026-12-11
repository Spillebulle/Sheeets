import { beforeAll, describe, expect, it } from "vitest";
import { engraver, SCREEN, type Engraver } from "./drawings.fixture";
import { drawingId, patchOf, shifted, splitBars, splitSystems, SYSTEMS_AT_MOST } from "./patch";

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

  it("lays the page out whole where every system was broken again", () => {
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

// Drawn by the engraver itself (`drawings.fixture.ts`): forty bars, a line
// every five, and a write that gives its bar room re-breaking the lines from
// that bar's line on, as the desk does (`viewer.Print.page`).  On the
// measuring run's stress part every first write after an undo was such a
// page and was laid out whole: one frame of 340-470 ms on the tablet.
describe("a page whose lines were broken again", () => {
  let e: Engraver;
  beforeAll(async () => { e = await engraver(); });
  const LINES = [0, 5, 10, 15, 20, 25, 30, 35];
  const count = (svg: string) => splitSystems(svg)!.systems.length;

  it("puts in whole the systems from the line written into on, and keeps the systems before it", () => {
    const was = e.shown(40, LINES), now = e.written(40, LINES, 25, { eighths: [27] });
    expect([count(was), count(now)]).toEqual([8, 8]);
    const p = patchOf(was, now)!;
    expect(p.systems!.map(({ from, to, count }) => ({ from, to, count }))).toEqual([{ from: 5, to: 8, count: 3 }]);
    expect(p.had).toBe(8);
    expect(p.bars).toEqual([]);
    // as the page in the document names its glyphs, with the bars it put in
    const a = drawingId(was)!, b = drawingId(now)!;
    expect(p.systems![0].text).not.toContain(b);
    expect(p.systems![0].text).toContain(`#E0A4-${a}`);
    expect(p.systems![0].text.match(/class="measure"/g)!.length).toBe(15);
    expect(p.systems![0].text).toContain('id="m-0-25"');
  });

  it("puts in the systems between where the page has another count of systems", () => {
    const was = e.shown(40, LINES), now = e.written(40, LINES, 10, { eighths: [12] });
    expect([count(was), count(now)]).toEqual([8, 7]);
    const p = patchOf(was, now)!;
    expect(p.systems!.map(({ from, to, count }) => ({ from, to, count }))).toEqual([{ from: 2, to: 8, count: 5 }]);
  });

  it("puts in the bars changed in a system drawn alike beside the systems put in whole", () => {
    const was = e.shown(40, LINES), now = e.written(40, LINES, 25, { eighths: [27], higher: [2] });
    const p = patchOf(was, now)!;
    expect(p.systems!.map((s) => s.from)).toEqual([5]);
    expect(p.bars.map((b) => b.id)).toEqual(["m-0-2"]);
  });

  it("patches a page the server drew with one the device drew: the engraver's description says which build drew it, and draws nothing", () => {
    // (the server's Verovio writes "6.4.1[undefined]", the device's "6.4.1-fbe8f46"; a write's page comes
    // from either, and none was patched where the two met: measured in Edge on the stress part)
    const server = (svg: string) => svg.replace(/<desc>[^<]*<\/desc>/, "<desc>Engraved by Verovio 6.4.1[undefined]</desc>");
    const was = server(e.shown(40, LINES)), now = e.written(40, LINES, 25, { eighths: [27] });
    expect(now).toContain("<desc>Engraved by Verovio 6.4.1-");
    expect(patchOf(was, now)?.systems).toHaveLength(1);
    const then = e.written(40, LINES, 25, { eighths: [27, 28] });
    expect(patchOf(server(now), then)?.bars.map((b) => b.id)).toContain("m-0-28");
  });

  it("keeps the patch by bars first where the lines are the same", () => {
    const was = e.written(40, LINES, 25, { eighths: [27] }), now = e.written(40, LINES, 25, { eighths: [27, 28] });
    const p = patchOf(was, now)!;
    expect(p.systems).toBeUndefined();
    expect(p.bars.map((b) => b.id)).toContain("m-0-28");
  });

  it("lays the page out whole where the systems put in would be most of it", () => {
    // From the first line on: every system.  (Measured in Edge at x6 on the
    // stress part's page: 188 ms laid out whole, 6 + about 22 ms a system of
    // eight put in again, 135 for six, 196 for seven.)
    // (every line written into from the first on: the lines all fall elsewhere.  One bar of eighths in the
    // first line alone leaves the last line drawn alike a line higher, and it is moved, not put in)
    const was = e.shown(40, LINES), now = e.written(40, LINES, 0, { eighths: [2, 3, 7, 8, 12, 13, 17, 18, 22, 23, 27, 28, 32, 33, 37, 38] });
    expect(patchOf(was, now)).toBeNull();
    expect(SYSTEMS_AT_MOST).toBeLessThan(7 / 8);
  });

  it("lays the page out whole where anything outside the systems differs", () => {
    const was = e.shown(40, LINES), now = e.written(40, LINES, 25, { eighths: [27] });
    expect(patchOf(was, now.replace('class="page-margin"', 'class="page-margin" data-x="1"'))).toBeNull();
    expect(patchOf(was, now.replace(/(<\/svg>\s*<\/svg>\s*)$/, '<g class="pgFoot"></g>$1'))).toBeNull();
  });

  it("lays the page out whole where a bar is named twice or a system is not whole by itself", () => {
    const was = e.shown(40, LINES), now = e.written(40, LINES, 25, { eighths: [27] });
    expect(patchOf(was, now.replace('id="m-0-26"', 'id="m-0-3"'))).toBeNull();
    // a system put in that leaves a text open
    const sixth = [...now.matchAll(/class="system"/g)][5].index!, cut = now.indexOf("<g ", sixth);
    expect(patchOf(was, now)).not.toBeNull();
    expect(patchOf(was, now.slice(0, cut) + "<text>" + now.slice(cut))).toBeNull();
  });
});

describe("a piece of a drawing moved down", () => {
  it("moves every y Verovio writes, and no x", () => {
    expect(shifted('<path d="M1195 540 L6724 540" stroke-width="13" />', 33)).toBe('<path d="M1195 573 L6724 573" stroke-width="13" />');
    expect(shifted('<use xlink:href="#E0A4-a" transform="translate(1285, 1080) scale(0.72, 0.72)" />', -20)).toBe('<use xlink:href="#E0A4-a" transform="translate(1285, 1060) scale(0.72, 0.72)" />');
    expect(shifted('<text x="1015" y="990" font-size="0px"><tspan font-size="405px">Flute</tspan></text>', 10)).toBe('<text x="1015" y="1000" font-size="0px"><tspan font-size="405px">Flute</tspan></text>');
    expect(shifted('<ellipse cx="1195" cy="-810" rx="90" ry="90" />', 10)).toBe('<ellipse cx="1195" cy="-800" rx="90" ry="90" />');
    expect(shifted('<polygon points="10,20 30,40.5" />', 1)).toBe('<polygon points="10,21 30,41.5" />');
    expect(shifted('<path d="M10 20 C11 21 12 22 13 23 V30 H5 l1 1 Z" />', 100)).toBe('<path d="M10 120 C11 121 12 122 13 123 V130 H5 l1 1 Z" />');
    // (where the five lines of a staff drawn with one stood: `render.off_the_page`, the stress part's kit)
    expect(shifted('<g class="staff" data-span="24083 24803.5">', 11)).toBe('<g class="staff" data-span="24094 24814.5">');
  });

  it("moves nothing it cannot read for certain", () => {
    expect(shifted('<g transform="translate(0, 10)"><path d="M0 0 L1 1" /></g>', 5)).toBeNull();      // a group moved as a whole
    expect(shifted('<use x="5" transform="translate(1, 2)" />', 5)).toBeNull();                        // places twice over
    expect(shifted('<use transform="rotate(90)" />', 5)).toBeNull();
    expect(shifted('<path d="M0 0 A5 5 0 0 1 10 10" />', 5)).toBeNull();                                 // an arc
    expect(shifted('<rect x="0" y="0" data-y="4" />', 5)).toBeNull();                                    // an attribute not known
    expect(shifted('<text x="0" y="0">a y="4"</text>', 5)).toBeNull();                                    // text that reads as one
    expect(shifted('<text x="0" y="0">a</text>', 0.5)).toBeNull();                                        // not a whole number of units
  });
});

// The device's own page (`SCREEN`, `viewer.FILLED`): its lines spread over
// its height.  A bar written into that makes its line taller moves every
// other line, each by its own few units (the 200-bar part of eighths: every
// first write after the undos laid out whole, 572-609 ms on the tablet).
describe("a page whose lines are spread over it", () => {
  let e: Engraver;
  beforeAll(async () => { e = await engraver(SCREEN); });

  it("moves the systems that are drawn alike but lower or higher, and puts none in again", () => {
    const all = Array.from({ length: 60 }, (_, k) => k), lines = [0, 4, 9, 14, 19, 24, 29, 34, 39, 44, 49, 54, 59];
    const was = e.shown(60, lines, { eighths: all }), now = e.written(60, lines, 0, { eighths: all, lower: [3] });
    const tops = (svg: string) => splitSystems(svg)!.systems.map((s) => Number(/<path d="M\d+ (\d+) L/.exec(s)![1]));
    const moved = tops(now).map((y, k) => y - tops(was)[k]);
    expect(moved.filter((by) => by).length).toBe(12);                                 // every line but the first
    const p = patchOf(was, now)!;
    expect(p.systems).toEqual([]);
    expect(p.moved!.map((m) => m.by)).toEqual(moved);
    expect(p.bars.map((b) => b.id)).toEqual(["m-0-0", "m-0-1", "m-0-2", "m-0-3"]);   // the line written into
    // (the hidden placeholders of the lines given are not on the page written: each line's head put in)
    expect(p.moved!.every((m) => m.head !== undefined)).toBe(true);
  });
});
