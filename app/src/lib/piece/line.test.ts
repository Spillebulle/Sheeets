import { beforeAll, describe, expect, it } from "vitest";
import { engraver, SCREEN, type Engraver } from "./drawings.fixture";
import { lineOf, withLine, type Line } from "./line";
import { drawingId, patchOf, splitSystems } from "./patch";

const LINES = [0, 4, 8, 12];
const BARS = 16;
let filled: Engraver, plain: Engraver;
beforeAll(async () => { filled = await engraver(SCREEN); plain = await engraver(); }, 60_000);

/** One line of a drawing as `boot.line` answers it. */
function lineFrom(svg: string, first: number): Line {
  const system = splitSystems(svg)!.systems[LINES.indexOf(first)];
  const from = system.search(/<g\b[^>]*\bclass="measure"/);
  return { svg: system.slice(from, system.lastIndexOf("</g>")), defs: /<defs>(.*?)<\/defs>/s.exec(svg)![1], id: drawingId(svg)!, first, bars: [] };
}

describe("the line of a page a press is on", () => {
  it("is the one that holds every bar pressed, with the bars of the page", () => {
    const svg = filled.shown(BARS, LINES);
    expect(lineOf(svg, [5, 6], BARS)).toEqual({ first: 4, end: 8, from: 0, through: BARS });
    expect(lineOf(svg, [13], BARS)).toEqual({ first: 12, end: BARS, from: 0, through: BARS });
  });
  it("is none where the bars are on two lines, past the page or not named", () => {
    const svg = filled.shown(BARS, LINES);
    expect([lineOf(svg, [3, 4], BARS), lineOf(svg, [BARS], BARS), lineOf(svg, [], BARS)]).toEqual([null, null, null]);
  });
});

describe("a line drawn alone put into its page", () => {
  it("makes the page as it is drawn whole, though the line stood at another height", () => {
    const written = { higher: [6], lower: [5] };
    const got = withLine(filled.shown(BARS, LINES), lineFrom(plain.shown(BARS, LINES, written), 4), { first: 4, end: 8, from: 0, through: BARS })!;
    const p = patchOf(got, filled.shown(BARS, LINES, written));
    expect(p).toEqual({ bars: [], glyphs: [] });
  });
  it("is refused where its bars do not begin where the page's line does, or its left edge is elsewhere", () => {
    const page = filled.shown(BARS, LINES), other = lineFrom(plain.shown(BARS, LINES), 8);
    expect(withLine(page, other, { first: 4, end: 8, from: 0, through: BARS })).toBeNull();
    const line = lineFrom(plain.shown(BARS, LINES), 4);
    const moved = { ...line, svg: line.svg.replace(/(class="staff"[^>]*>\s*<path d="M)(-?\d+)/, (_, a, x) => a + (Number(x) + 40)) };
    expect(withLine(page, moved, { first: 4, end: 8, from: 0, through: BARS })).toBeNull();
  });
});
