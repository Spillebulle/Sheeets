import { describe, expect, it } from "vitest";
import type { Marking, PageIndex } from "./marks";
import { fontAttrs, marksSvg, SvgContext } from "./marksvg";
import { playPaper, printBody } from "./printpdf";
import type { AllPrefs } from "./prefs";
import { PAPERS } from "./viewer";

const anchor = { surface: "score", version: "v1", measure: 0, staff: 0, fx: 0.5, sy: 0 } as const;
const pen = (id: string, colour: string, layer = "mine"): Marking =>
  ({ id, layer, colour, anchor, kind: "ink", tool: "pen", width: 0.1, points: [0, 0, 0.5, 1, 1, 0.5] }) as Marking;
// One bar on page 2, from 0.1 to 0.5 of the width, its staff from 0.2 down to 0.25.
const index: PageIndex = { pages: 2, width: 2100, height: 2970, unit: 0.05, boxes: [[2, 0, 0, 0.1, 0.5, 0.2, 0.25]], numbers: ["1"] };
const all = (paper: "white" | "warm" | "night" = "white"): AllPrefs => ({ common: { paper }, setlists: {}, pieces: {} });
const body = (markings: Marking[], o: { paper?: "white" | "play"; hidden?: string[]; prefs?: AllPrefs } = {}) => printBody({
  all: o.prefs ?? all(), piece: "p", version: "v1", ask: { surface: "score", paper: o.paper ?? "white" }, markings,
  maps: {}, hidden: o.hidden ?? [], index, print: "page", fonts: { ui: "Archivo" } });

describe("a piece printed as Play shows it", () => {
  it("draws each marking on its page, where Play's overlay has it, in K units across", () => {
    const asked = body([pen("a", "blue")]);
    expect(Object.keys(asked.marks)).toEqual(["2"]);
    // translate(0.3 K, 0.2 K) scale(0.05 K): the middle of the bar, the staff's top line
    expect(asked.marks["2"]).toContain('transform="matrix(50 0 0 50 300 200)"');
    expect(asked.marks["2"]).toContain('stroke="#1B4FBF"');
    expect(asked).toMatchObject({ version: "v1", surface: "score", print: "page", paper: "white", k: 1000 });
  });

  it("puts the highlighter's strokes apart, to go under the music", () => {
    const glow = { ...pen("h", "yellow"), tool: "highlighter" } as Marking;
    const asked = body([glow, pen("a", "blue")]);
    expect(asked.under["2"]).toContain('opacity="0.4"');
    expect(asked.under["2"]).not.toContain("#1B4FBF");
    expect(asked.marks["2"]).toContain("#1B4FBF");
  });

  it("takes the set list's settings where Play has the piece in one", () => {
    const prefs: AllPrefs = { common: { paper: "white" }, setlists: { s1: { paper: "night" } }, pieces: {} };
    expect(playPaper(prefs, "p", "s1")).toBe("night");
    expect(printBody({ all: prefs, piece: "p", version: "v1", ask: { surface: "score", paper: "play", setlist: "s1" }, markings: [],
      maps: {}, hidden: [], index, print: "page", fonts: { ui: "Archivo" } }).paper).toBe("night");
  });

  it("leaves out the layers hidden on this device", () => {
    expect(body([pen("a", "blue", "practice")], { hidden: ["practice"] }).marks).toEqual({});
  });

  it("prints on white unless Play's paper is asked for, and a covering ink takes the paper's colour", () => {
    const warm = all("warm");
    expect(playPaper(warm, "p")).toBe("warm");
    expect(body([pen("w", "white")], { prefs: warm }).marks["2"]).toContain(`stroke="${PAPERS.white}"`);
    const onWarm = body([pen("w", "white")], { prefs: warm, paper: "play" });
    expect(onWarm.paper).toBe("warm");
    expect(onWarm.marks["2"]).toContain(`stroke="${PAPERS.warm}"`);
    const night = body([pen("a", "blue")], { prefs: all("night"), paper: "play" });
    expect(night.paper).toBe("night");
    expect(night.marks["2"]).toContain('stroke="#7FA8FF"');
  });

  it("writes a stamp's glyphs and words as paths and text", () => {
    const stamp = { id: "s", layer: "mine", colour: "red", anchor, kind: "stamp", stamp: "pp", size: 1 } as Marking;
    const words = { id: "t", layer: "mine", colour: "red", anchor, kind: "text", text: "a tempo\nslow", size: 0.5 } as Marking;
    const { over: svg } = marksSvg([{ m: stamp, page: 1, x: 0.3, y: 0.2, unit: 0.05, x2: 0.3, y2: 0.2 },
      { m: words, page: 1, x: 0.3, y: 0.2, unit: 0.05, x2: 0.3, y2: 0.2 }], { K: 1000, paper: "white", fonts: { ui: "Archivo" } });
    expect(svg.match(/<path /g)?.length).toBeGreaterThan(0);
    expect(svg).toContain(">a tempo</text>");
    expect(svg).toContain(">slow</text>");
  });

  it("keeps the transform a canvas keeps, saved and restored", () => {
    const ctx = new SvgContext();
    ctx.translate(10, 20); ctx.save(); ctx.scale(2, 3); ctx.fill("M0 0h1");
    ctx.restore(); ctx.stroke("M0 0v1");
    expect(ctx.out[0]).toContain("matrix(2 0 0 3 10 20)");
    expect(ctx.out[1]).toContain("matrix(1 0 0 1 10 20)");
    expect(fontAttrs('italic 700 12px Georgia, "Times New Roman", serif'))
      .toBe('font-family="Georgia, &quot;Times New Roman&quot;, serif" font-size="12" font-weight="700" font-style="italic"');
  });
});
