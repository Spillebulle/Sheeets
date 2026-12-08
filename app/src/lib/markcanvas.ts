// Markings painted onto a canvas: the same drawing `MarkArt` makes as SVG,
// for a page that is only looked at.  Hundreds of SVG elements were painted,
// layerized and committed again in the frame of every page turn: on the
// tablet's stress part (239 markings a page) about 10 ms of a turn's 25 ms of
// rendering, where a canvas is one picture (traced 2026-12-08).  `MarkArt`
// stays for a page being marked, where elements are moved one by one.
import { GLYPHS } from "./glyphs";
import { storedStroke } from "./ink";
import type { Placed } from "./marks";
import { spanPath, stampDef, UNKNOWN, type Part } from "./stamps";
import { inkColour, type Paper } from "./viewer";

/** What of a canvas's 2D context is used here (a test hands in a recorder). */
export type Paint2D = Pick<CanvasRenderingContext2D,
  "save" | "restore" | "translate" | "scale" | "setTransform" | "getTransform" | "fill" | "stroke" | "fillText" | "setLineDash"
  | "fillStyle" | "strokeStyle" | "lineWidth" | "lineCap" | "lineJoin" | "globalAlpha" | "font" | "textAlign" | "textBaseline">;

export type Fonts = { ui: string };

/** Which markings a pass paints: the highlighter's strokes go on a canvas of
 *  their own, blended with the page under it as `MarkArt`'s are. */
export type Pass = "ink" | "highlight";

export const isHighlight = (p: Placed) => p.m.kind === "ink" && p.m.tool === "highlighter";

/** A stamp's part's font, as StampArt's classes set it. */
export function partFont(style: "word" | "italic" | "digit", px: number, fonts: Fonts): string {
  if (style === "italic") return `italic 700 ${px}px Georgia, "Times New Roman", serif`;
  return `${style === "digit" ? 800 : 700} ${px}px ${fonts.ui}`;
}

/** Text at the current origin, its size given in the current units: drawn at
 *  the size it will have on the canvas, not as a tiny font scaled up. */
function text(ctx: Paint2D, t: string, x: number, y: number, size: number, font: (px: number) => string) {
  const s = ctx.getTransform().a || 1;
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(1 / s, 1 / s);
  ctx.font = font(size * s);
  ctx.fillText(t, 0, 0);
  ctx.restore();
}

function part(ctx: Paint2D, pt: Part, colour: string, fonts: Fonts, path: (d: string) => Path2D) {
  if ("g" in pt) {
    const glyph = GLYPHS[pt.g];
    if (!glyph) return;
    ctx.save();
    ctx.translate(pt.x, pt.y);
    ctx.scale((pt.turned ? -1 : 1) * pt.s / 1000, (pt.turned ? 1 : -1) * pt.s / 1000);
    ctx.fillStyle = colour;
    ctx.fill(path(glyph.d));
    ctx.restore();
  } else if ("t" in pt) {
    ctx.fillStyle = colour;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    text(ctx, pt.t, pt.x, pt.y, pt.size, (px) => partFont(pt.style, px, fonts));
  } else if (pt.fill) {
    ctx.fillStyle = colour;
    ctx.fill(path(pt.d));
  } else {
    ctx.strokeStyle = colour;
    ctx.lineWidth = pt.sw ?? 0.06;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.stroke(path(pt.d));
  }
}

/**
 * Paint `items` in the page's units (K across, as `MarkArt`'s viewBox), the
 * canvas being `sx` device pixels to a unit across and `sy` down.  `pass`
 * picks the highlighter's strokes or everything else; `hide` leaves some out.
 */
export function paintMarks(ctx: Paint2D, items: Placed[], o: { K: number; sx: number; sy: number; night: boolean; pass: Pass;
  paper?: Paper; hide?: Set<string> | null; fonts: Fonts; path?: (d: string) => Path2D }) {
  const { K, night, fonts } = o, path = o.path ?? ((d: string) => new Path2D(d));
  const ink = (colour: string, highlighter = false) => inkColour(colour, night, highlighter, o.paper);
  for (const p of items) {
    const m = p.m;
    if (o.hide?.has(m.id) || (o.pass === "highlight") !== isHighlight(p)) continue;
    ctx.setTransform(o.sx, 0, 0, o.sy, 0, 0);
    ctx.globalAlpha = 1;
    ctx.setLineDash([]);
    if (m.kind === "ink") {
      const drawn = storedStroke(m.points, m.width);
      const colour = ink(m.colour, m.tool === "highlighter");
      if (m.tool === "highlighter") ctx.globalAlpha = night ? 0.45 : 0.4;
      ctx.translate(p.x * K, p.y * K);
      ctx.scale(p.unit * K, p.unit * K);
      if (drawn.fill) { ctx.fillStyle = colour; ctx.fill(path(drawn.d)); }
      else {
        ctx.strokeStyle = colour; ctx.lineWidth = m.width; ctx.lineCap = "round"; ctx.lineJoin = "round";
        ctx.stroke(path(drawn.d));
      }
    } else if (m.kind === "stamp") {
      const colour = ink(m.colour);
      ctx.translate(p.x * K, p.y * K);
      ctx.scale(p.unit * K * m.size, p.unit * K * m.size);
      for (const pt of (stampDef(m.stamp) ?? UNKNOWN).parts) part(ctx, pt, colour, fonts, path);
    } else if (m.kind === "span") {
      const drawn = spanPath(m.stamp, p.x * K, p.y * K, p.x2 * K, p.y2 * K, m.size * p.unit * K);
      ctx.strokeStyle = ink(m.colour);
      ctx.lineWidth = 0.055 * p.unit * K;
      ctx.lineCap = "round"; ctx.lineJoin = "round";
      if (drawn.dashed) ctx.setLineDash([0.25 * p.unit * K, 0.2 * p.unit * K]);
      ctx.stroke(path(drawn.d));
    } else {
      ctx.fillStyle = ink(m.colour);
      ctx.textAlign = "start";
      ctx.textBaseline = "alphabetic";
      const size = m.size * p.unit * K;
      m.text.split("\n").forEach((line, i) =>
        text(ctx, line, p.x * K, (p.y + (i * 1.25 + 0.95) * m.size * p.unit) * K, size, (px) => `600 ${px}px ${fonts.ui}`));
    }
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalAlpha = 1;
}
