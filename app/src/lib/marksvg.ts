// A page's markings as SVG, painted by the code that paints them in Play
// (`markcanvas.paintMarks`) into a context that writes elements instead of
// pixels: what a PDF of the piece lays over each page (`printpdf.ts`, the
// server's `printing.py`).  One drawing code, so the printed markings are
// Play's: the same places, sizes, colours and the paper's colour for a
// covering ink.
//
// The units are Play's overlay's: K across the page, y down in the same
// units.  Only groups, paths and text are written (the server keeps nothing
// else).
import { paintMarks, type Fonts, type Paint2D } from "./markcanvas";
import type { Placed } from "./marks";
import type { Paper } from "./viewer";

type M = [number, number, number, number, number, number];

const num = (v: number) => (Math.abs(v) < 1e-9 ? "0" : String(Math.round(v * 10000) / 10000));
const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function times(t: M, u: M): M {
  return [t[0] * u[0] + t[2] * u[1], t[1] * u[0] + t[3] * u[1], t[0] * u[2] + t[2] * u[3], t[1] * u[2] + t[3] * u[3],
    t[0] * u[4] + t[2] * u[5] + t[4], t[1] * u[4] + t[3] * u[5] + t[5]];
}

/** A CSS font as SVG's attributes: `italic 700 12px Georgia, serif`. */
export function fontAttrs(font: string): string {
  const found = /^\s*(italic\s+)?(\d{3}\s+)?([\d.]+)px\s+(.*)$/.exec(font);
  if (!found) return `font-size="10"`;
  const [, italic, weight, size, family] = found;
  return `font-family="${esc(family.trim())}" font-size="${num(Number(size))}"`
    + (weight ? ` font-weight="${weight.trim()}"` : "") + (italic ? ` font-style="italic"` : "");
}

/** A 2D context that writes SVG elements. */
export class SvgContext {
  fillStyle: string | CanvasGradient | CanvasPattern = "#000";
  strokeStyle: string | CanvasGradient | CanvasPattern = "#000";
  lineWidth = 1;
  lineCap: CanvasLineCap = "butt";
  lineJoin: CanvasLineJoin = "miter";
  globalAlpha = 1;
  font = "10px sans-serif";
  textAlign: CanvasTextAlign = "start";
  textBaseline: CanvasTextBaseline = "alphabetic";
  out: string[] = [];
  private t: M = [1, 0, 0, 1, 0, 0];
  private stack: M[] = [];
  private dash: number[] = [];

  save() { this.stack.push([...this.t] as M); }
  restore() { this.t = this.stack.pop() ?? [1, 0, 0, 1, 0, 0]; }
  setTransform(a: number, b: number, c: number, d: number, e: number, f: number) { this.t = [a, b, c, d, e, f]; }
  getTransform() { const [a, b, c, d, e, f] = this.t; return { a, b, c, d, e, f } as DOMMatrix; }
  translate(x: number, y: number) { this.t = times(this.t, [1, 0, 0, 1, x, y]); }
  scale(x: number, y: number) { this.t = times(this.t, [x, 0, 0, y, 0, 0]); }
  setLineDash(d: number[]) { this.dash = [...d]; }

  private head(): string {
    const alpha = this.globalAlpha < 1 ? ` opacity="${num(this.globalAlpha)}"` : "";
    return `transform="matrix(${this.t.map(num).join(" ")})"${alpha}`;
  }
  fill(p: Path2D | string) {
    this.out.push(`<path ${this.head()} d="${esc(String(p))}" fill="${esc(String(this.fillStyle))}"/>`);
  }
  stroke(p: Path2D | string) {
    const dash = this.dash.length ? ` stroke-dasharray="${this.dash.map(num).join(" ")}"` : "";
    this.out.push(`<path ${this.head()} d="${esc(String(p))}" fill="none" stroke="${esc(String(this.strokeStyle))}" `
      + `stroke-width="${num(this.lineWidth)}" stroke-linecap="${this.lineCap}" stroke-linejoin="${this.lineJoin}"${dash}/>`);
  }
  fillText(s: string, x: number, y: number) {
    const size = Number(/([\d.]+)px/.exec(this.font)?.[1] ?? 10);
    const anchor = this.textAlign === "center" ? "middle" : this.textAlign === "right" || this.textAlign === "end" ? "end" : "start";
    // (no baseline but the alphabetic one is read by every renderer: a line set
    // in the middle is moved down by about a third of its size)
    const down = this.textBaseline === "middle" ? 0.35 * size : this.textBaseline === "top" || this.textBaseline === "hanging" ? 0.8 * size : 0;
    this.out.push(`<text ${this.head()} x="${num(x)}" y="${num(y + down)}" ${fontAttrs(this.font)} text-anchor="${anchor}" `
      + `fill="${esc(String(this.fillStyle))}">${esc(s)}</text>`);
  }
}

/** One page's markings as SVG elements in units K across: the highlighter's
 *  strokes (`under`) apart from the rest (`over`).  Play blends them with the
 *  page (multiply), so the music stays black through them; a PDF gets the
 *  same by laying them under the music. */
export function marksSvg(items: Placed[], o: { K: number; paper: Paper; fonts: Fonts }): { under: string; over: string } {
  const night = o.paper === "night";
  const drawn = (pass: "highlight" | "ink") => {
    const ctx = new SvgContext();
    paintMarks(ctx as unknown as Paint2D, items, { K: o.K, sx: 1, sy: 1, night, pass, paper: o.paper, fonts: o.fonts, path: (d) => d as unknown as Path2D });
    return ctx.out.join("");
  };
  return { under: drawn("highlight"), over: drawn("ink") };
}
