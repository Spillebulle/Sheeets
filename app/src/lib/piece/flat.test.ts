import { describe, expect, it, vi } from "vitest";
import { drawFlat, facesIn, fontBytes, parse, Refused } from "./flat";

// No canvas in node: a context that writes down what it is asked to draw.
class FakePath { ops: string[] = []; constructor(d?: string) { if (d) this.ops.push(`d ${d}`); }
  moveTo(x: number, y: number) { this.ops.push(`M${x},${y}`); } lineTo(x: number, y: number) { this.ops.push(`L${x},${y}`); }
  closePath() { this.ops.push("Z"); } rect(...a: number[]) { this.ops.push(`rect ${a.join(",")}`); } ellipse(...a: number[]) { this.ops.push(`ellipse ${a.slice(0, 4).join(",")}`); } }
vi.stubGlobal("Path2D", FakePath);

function recorder() {
  const log: string[] = [];
  let m = [1, 0, 0, 1, 0, 0];
  const stack: number[][] = [];
  let dash: number[] = [];
  const mul = (n: number[]) => { const [a, b, c, d, e, f] = m; m = [a * n[0] + c * n[1], b * n[0] + d * n[1], a * n[2] + c * n[3], b * n[2] + d * n[3], a * n[4] + c * n[5] + e, b * n[4] + d * n[5] + f]; };
  const at = () => m.map((v) => Math.round(v * 1000) / 1000).join(" ");
  const ctx = {
    fillStyle: "", strokeStyle: "", lineWidth: 1, lineCap: "butt", lineJoin: "miter", globalAlpha: 1, font: "",
    save() { stack.push(m); }, restore() { m = stack.pop()!; },
    setTransform(a: number, b: number, c: number, d: number, e: number, f: number) { m = [a, b, c, d, e, f]; },
    transform(a: number, b: number, c: number, d: number, e: number, f: number) { mul([a, b, c, d, e, f]); },
    translate(x: number, y: number) { mul([1, 0, 0, 1, x, y]); }, scale(x: number, y: number) { mul([x, 0, 0, y, 0, 0]); },
    fill(p: FakePath) { log.push(`fill ${ctx.fillStyle} [${at()}] ${p.ops.join(" ")}`); },
    stroke(p: FakePath) { log.push(`stroke ${ctx.strokeStyle} w${ctx.lineWidth}${dash.length ? ` dash ${dash.join(",")}` : ""} [${at()}] ${p.ops.join(" ")}`); },
    setLineDash(d: number[]) { dash = d; },
    measureText(t: string) { return { width: t.length * 10 }; },
    fillText(t: string, x: number, y: number) { log.push(`text "${t}" ${ctx.font} at ${x},${y} [${at()}]`); },
  };
  return { ctx: ctx as unknown as CanvasRenderingContext2D, log };
}

const page = (inner: string, style = "") => `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="2100px" height="3350px" version="1.1" overflow="visible" id="pg">
   <desc>Engraved by Verovio</desc>
   <defs>
      <g id="E0A4-pg">
         <path transform="scale(1,-1)" d="M0 0h10v10z" />
      </g>
   </defs>
   <style type="text/css">#pg path, #pg polygon {stroke:currentColor}#pg g.fing {font-weight:bold;}#pg g.placeholder {visibility:hidden}${style}</style>
   <svg class="definition-scale" color="black" font-family="Times, serif" viewBox="0 0 21000 33500">
      <g class="page-margin" transform="translate(500, 500)">${inner}</g>
   </svg>
</svg>`;

describe("a Verovio page drawn flat", () => {
  it("scales the page to the picture and places each glyph where its use says", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<g class="note"><use xlink:href="#E0A4-pg" transform="translate(100, 200) scale(720, 720)" /></g>`), ctx, 210, 335);
    // 210 px for 21000 units: 0.01 a unit; the margin, the use, then the glyph's own flip.
    // The page's style strokes every path, a glyph's too, as the browser does.
    expect(log).toEqual(["fill black [7.2 0 0 -7.2 6 7] d M0 0h10v10z", "stroke black w1 [7.2 0 0 -7.2 6 7] d M0 0h10v10z"]);
  });

  it("strokes shapes with the current colour, as the page's style says, at their own width", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<path d="M0 0L10 0" stroke-width="18" /><polygon points="0,0 10,0 10,10" />`), ctx, 21000, 33500);
    expect(log[0]).toBe("fill black [1 0 0 1 500 500] d M0 0L10 0");
    expect(log[1]).toBe("stroke black w18 [1 0 0 1 500 500] d M0 0L10 0");
    expect(log[3]).toBe("stroke black w1 [1 0 0 1 500 500] M0,0 L10,0 L10,10 Z");
  });

  it("leaves out what the page's style hides, and draws nothing of a polyline's fill", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<g class="sb placeholder"><path d="M1 1" /></g><polyline points="0,0 5,5" fill="none" stroke-width="2" />`), ctx, 21000, 33500);
    expect(log).toEqual([]);   // a polyline with no stroke of its own and no style giving one: nothing
  });

  it("lays text out from its anchor, its spaces collapsed, in bold where a class says so", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<g class="fing"><text x="1000" y="2000" text-anchor="middle" font-size="0px">
         <tspan class="text">
            <tspan font-size="300px">R</tspan>
         </tspan>
      </text></g>`), ctx, 21000, 33500);
    // whitespace at the text's own size (0 px) takes no room: "R" is 10 wide, so it starts 5 left of x
    expect(log).toEqual(['text "R" bold 300px Times, serif at 995,2000 [1 0 0 1 500 500]']);
  });

  it("starts a new line of text where a tspan is placed, each by its own anchor", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<text font-size="0px"><tspan x="10000" y="488" text-anchor="middle"><tspan font-size="737px">Title</tspan></tspan><tspan x="200" y="900" text-anchor="start"><tspan font-size="300px">Perc</tspan></tspan></text>`), ctx, 21000, 33500);
    expect(log).toEqual(['text "Title" 737px Times, serif at 9975,488 [1 0 0 1 500 500]', 'text "Perc" 300px Times, serif at 200,900 [1 0 0 1 500 500]']);
  });

  it("keeps the spaces of a tempo Verovio marks xml:space=\"preserve\", as Edge does", () => {
    // 0.7.4 refused this (a tempo mark's bold run) and the refusal hung the page blank in Play.
    // Edge (2026-12-11): the indentation stays but at 0 px takes no room; "Allegro " keeps its last space.
    const { ctx, log } = recorder();
    drawFlat(page(`<g class="tempo"><text x="1000" y="2000" text-anchor="middle" font-size="0px">
         <tspan class="rend" font-style="normal" font-weight="bold" xml:space="preserve">
            <tspan class="text">
               <tspan font-size="405px">Allegro </tspan>
            </tspan>
         </tspan>
      </text></g>`), ctx, 21000, 33500);
    // "Allegro " is 80 wide with its space, so it starts 40 left of x (collapsed it would be 35)
    expect(log).toEqual(['text "Allegro " bold 405px Times, serif at 960,2000 [1 0 0 1 500 500]']);
  });

  it("dashes a line as its dasharray says, and only that line", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<path d="M0 0L90 0" stroke-dasharray="36 18" stroke-width="9" /><path d="M0 9L90 9" />`), ctx, 21000, 33500);
    expect(log.filter((l) => l.startsWith("stroke"))).toEqual([
      "stroke black w9 dash 36,18 [1 0 0 1 500 500] d M0 0L90 0", "stroke black w1 [1 0 0 1 500 500] d M0 9L90 9"]);
  });

  it("draws nothing of a title, inside a text too", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<text x="0" y="0" font-size="0px"><title class="labelAttr">chord</title><tspan font-size="300px">C</tspan></text>`), ctx, 21000, 33500);
    expect(log).toEqual(['text "C" 300px Times, serif at 0,0 [1 0 0 1 500 500]']);
  });

  it("turns a mark about its point as rotate says", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<g transform="rotate(90 100,100)"><path d="M0 0" /></g>`), ctx, 21000, 33500);
    expect(log[0]).toBe("fill black [0 1 -1 0 700 500] d M0 0");
  });

  it("draws text in a font the page carries under the name it was loaded as", () => {
    const { ctx, log } = recorder();
    const svg = page(`<text x="0" y="0" font-size="0px"><tspan font-family="Leipzig" font-size="400px"></tspan></text>`, `</style><style type="text/css">@font-face {
     font-family: 'Leipzig';
     src: url(data:application/font-woff2;charset=utf-8;base64,AAAA) format("woff2");
}`);
    expect(facesIn(svg)).toEqual([{ family: "Leipzig", src: "url(data:application/font-woff2;charset=utf-8;base64,AAAA)" }]);
    drawFlat(svg, ctx, 21000, 33500, { Leipzig: "carried0" });
    expect(log).toEqual(['text "" 400px "carried0" at 0,0 [1 0 0 1 500 500]']);
    expect(() => drawFlat(svg, recorder().ctx, 21000, 33500)).toThrow(Refused);
  });

  it("hands the worker a carried font as its bytes, never as the data url that kills an Edge tab", () => {
    // Edge 160 died at `new FontFace(name, "url(data:…)")` in a worker, before any answer or error
    // (a long percussion part's first page, its tempo's note in Leipzig; 2026-12-11).  From bytes it drew.
    expect([...new Uint8Array(fontBytes("url(data:application/font-woff2;charset=utf-8;base64,AAEC/w==)"))]).toEqual([0, 1, 2, 255]);
    expect([...new Uint8Array(fontBytes(`url("data:font/woff2;base64,AA\n EC")`))]).toEqual([0, 1, 2]);
    expect(() => fontBytes("url(https://example.com/Leipzig.woff2)")).toThrow(Refused);
    expect(() => fontBytes("url(data:font/woff2,%00%01)")).toThrow(Refused);
    expect(() => fontBytes("url(data:font/woff2;base64,A)")).toThrow(Refused);
  });

  it("refuses what it does not know rather than draw it wrong", () => {
    const refuses = (inner: string) => expect(() => drawFlat(page(inner), recorder().ctx, 100, 100)).toThrow(Refused);
    refuses(`<image href="x.png" />`);
    refuses(`<path d="M0 0" filter="url(#f)" />`);
    refuses(`<g transform="skewX(10)"><path d="M0 0" /></g>`);
    refuses(`<use xlink:href="#nothing" />`);
    refuses(`<text x="0" y="0" font-family="Comic Sans" font-size="10px">a</text>`);
    refuses(`<text x="0" y="0" font-size="10px"><tspan x="1 2 3">abc</tspan></text>`);
    refuses(`<rect x="0" y="0" width="1" height="1" rx="1" />`);
    refuses(`<path d="M0 0" stroke-dasharray="10%" />`);
  });

  it("lets attributes it has no use for through: names and data", () => {
    const { ctx, log } = recorder();
    drawFlat(page(`<g id="m1" class="measure" data-n="3" data-span="x"><path d="M0 0" data-head="y" /></g>`), ctx, 21000, 33500);
    expect(log).toHaveLength(2);
    // a title is never drawn, whatever it carries (Verovio gives one a class)
    expect(() => drawFlat(page(`<g class="harm"><title class="labelAttr">G</title><path d="M0 0" /></g>`), recorder().ctx, 100, 100)).not.toThrow();
  });

  it("reads entities and keeps text only where text is drawn", () => {
    const tree = parse(`<svg width="1" height="1"><text x="0" y="0">a &amp; b &#169;</text></svg>`);
    expect(tree.kids[0].kids[0].text).toBe("a & b ©");
    expect(() => parse(`<svg><g>loose words</g></svg>`)).toThrow(Refused);
    expect(() => parse(`<svg><g></svg>`)).toThrow(Refused);
  });
});
