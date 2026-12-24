// A Verovio page drawn straight onto a canvas, in a worker.
//
// The page's picture was the SVG handed to the browser as an image and drawn
// onto a canvas: 180-300 ms of the main thread on the owner's tablet for a
// page of the stress part, in one task that cannot be cut up (the image
// document parsed, styled and laid out, then rastered), and it came after
// every turn for the page the turn brought into reach.  A worker has no SVG
// image and no DOM, so the drawing is read here and drawn with the canvas's
// own paths and text, which a worker's OffscreenCanvas has.
//
// Verovio writes a small part of SVG: groups with a translate, paths, glyphs
// used by reference, polygons, polylines, ellipses, rects and text in one
// font, and a style sheet of a few rules by class.  Anything else is refused
// (`Refused`), and the page is drawn the old way: a page drawn wrong would
// be worse than a slow one.

export class Refused extends Error {}

type Node = { tag: string; a: Record<string, string>; kids: Node[]; text?: string };

const TOKEN = /<(\/?)([A-Za-z][\w:.-]*)((?:\s+[\w:.-]+\s*=\s*"[^"]*")*)\s*(\/?)>|<!--[\s\S]*?-->|<\?[\s\S]*?\?>|<!\[CDATA\[([\s\S]*?)\]\]>|([^<]+)/g;
const ATTR = /([\w:.-]+)\s*=\s*"([^"]*)"/g;
const ENTITY = /&(?:#(\d+)|#x([0-9a-fA-F]+)|(amp|lt|gt|quot|apos));/g;
const NAMED: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };
const unescape = (s: string) => (s.includes("&") ? s.replace(ENTITY, (_, d, h, n) => (d ? String.fromCodePoint(+d) : h ? String.fromCodePoint(parseInt(h, 16)) : NAMED[n])) : s);

/** The drawing as a tree; text kept only inside text elements and styles. */
export function parse(svg: string): Node {
  const root: Node = { tag: "#root", a: {}, kids: [] };
  const stack: Node[] = [root];
  let inText = 0;
  TOKEN.lastIndex = 0;
  for (let m = TOKEN.exec(svg); m; m = TOKEN.exec(svg)) {
    const [, close, tag, attrs, self, cdata, text] = m;
    const top = stack[stack.length - 1];
    if (text !== undefined || cdata !== undefined) {
      if (inText || top.tag === "style") top.kids.push({ tag: "#text", a: {}, kids: [], text: cdata ?? unescape(text!) });
      else if (text!.trim() && top.tag !== "desc" && top.tag !== "title") throw new Refused(`text outside a text element in <${top.tag}>`);
      continue;
    }
    if (!tag) continue;                                         // a comment or a declaration
    if (close) {
      if (top.tag !== tag) throw new Refused(`</${tag}> closes <${top.tag}>`);
      stack.pop();
      if (tag === "text") inText--;
      continue;
    }
    const a: Record<string, string> = {};
    if (attrs) { ATTR.lastIndex = 0; for (let x = ATTR.exec(attrs); x; x = ATTR.exec(attrs)) a[x[1]] = unescape(x[2]); }
    const node: Node = { tag, a, kids: [] };
    top.kids.push(node);
    if (!self) { stack.push(node); if (tag === "text") inText++; }
  }
  if (stack.length !== 1) throw new Refused("the drawing does not close");
  const svgEl = root.kids.find((k) => k.tag === "svg");
  if (!svgEl) throw new Refused("no <svg>");
  return svgEl;
}

// ------------------------------------------------------------------- style

type Props = Record<string, string>;
type Rule = { tag: string | null; classes: string[]; props: Props };

/** A font a drawing carries in itself: Verovio puts its music font in a page
 *  whose text holds a music symbol (a note in a tempo mark). */
export type Face = { family: string; src: string };
const FACE = /@font-face\s*\{([^}]*)\}/g;

/** The fonts a drawing carries, to be loaded before it is drawn. */
export function facesIn(svg: string): Face[] {
  const out: Face[] = [];
  if (!svg.includes("@font-face")) return out;
  FACE.lastIndex = 0;
  for (let m = FACE.exec(svg); m; m = FACE.exec(svg)) {
    const family = /font-family\s*:\s*['"]?([^;'"]+)['"]?\s*;/.exec(m[1])?.[1]?.trim();
    const src = /src\s*:\s*(url\([^)]*\))/.exec(m[1])?.[1];
    if (!family || !src) throw new Refused("a font with no name or no source");
    out.push({ family, src });
  }
  return out;
}

const DATA = /^url\(\s*(['"]?)data:[^,;]*(?:;[^,;]*)*;base64,([A-Za-z0-9+/=\s]*)\1\s*\)$/;

/** A carried font's bytes, read out of its `url(data:…;base64,…)`.  The
 *  worker makes its FontFace from these and never from the url: a FontFace
 *  given a data: url in a worker kills the whole tab in Edge 160, before any
 *  answer or error (Chrome 158 loads it; NOTES.md, "A tab killed by a font in
 *  the worker").  Any other source is refused, and the page is drawn the old way. */
export function fontBytes(src: string): ArrayBuffer {
  const m = DATA.exec(src.trim());
  if (!m) throw new Refused("a font not carried as base64 data");
  let bin: string;
  try { bin = atob(m[2].replace(/\s+/g, "")); } catch { throw new Refused("a font whose data does not read"); }
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

/** Verovio's own style sheet: rules of `#page tag.class` selectors. */
function rules(css: string, id: string): Rule[] {
  const out: Rule[] = [];
  for (const block of css.replace(/\/\*[\s\S]*?\*\//g, "").replace(FACE, "").split("}")) {
    const [sel, body] = block.split("{");
    if (!body?.trim()) { if (sel?.trim()) throw new Refused("a style rule with no body"); continue; }
    const props: Props = {};
    for (const decl of body.split(";")) {
      const at = decl.indexOf(":");
      if (at < 0) { if (decl.trim()) throw new Refused(`style "${decl.trim()}"`); continue; }
      props[decl.slice(0, at).trim()] = decl.slice(at + 1).trim();
    }
    for (const one of sel.split(",")) {
      const parts = one.trim().split(/\s+/);
      if (parts[0] === `#${id}`) parts.shift();
      if (parts.length !== 1) throw new Refused(`selector "${one.trim()}"`);
      const m = /^([a-z]+)?((?:\.[\w-]+)*)$/.exec(parts[0]);
      if (!m) throw new Refused(`selector "${one.trim()}"`);
      out.push({ tag: m[1] ?? null, classes: m[2] ? m[2].slice(1).split(".") : [], props });
    }
  }
  return out;
}

const STYLE_PROPS = new Set(["font-weight", "font-style", "stroke", "fill", "color", "visibility", "stroke-width", "fill-opacity", "stroke-opacity", "opacity", "display"]);

/** The attributes `styled` reads: an element with none of them, and no rule, is as what it is in. */
const STYLING = new Set([...STYLE_PROPS, "style", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "font-size", "font-family", "text-anchor"]);

// ------------------------------------------------------------------ drawing

type Ctx = CanvasRenderingContext2D | OffscreenCanvasRenderingContext2D;
type State = { fill: string; stroke: string; strokeWidth: number; color: string; visible: boolean; weight: string; style: string; size: number; family: string;
  fillOpacity: number; strokeOpacity: number; cap: CanvasLineCap; join: CanvasLineJoin; anchor: string; dash: number[] | null };

const KNOWN: Record<string, Set<string>> = {
  svg: new Set(["xmlns", "xmlns:xlink", "width", "height", "version", "overflow", "id", "class", "color", "font-family", "viewBox"]),
  g: new Set(["id", "class", "transform", "data-n", "visibility", "xml:lang", "data-id", "data-related", "color", "fill", "stroke"]),
  path: new Set(["id", "class", "transform", "d", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "fill", "stroke", "style", "fill-opacity", "stroke-opacity"]),
  polygon: new Set(["id", "class", "points", "fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity", "stroke-linejoin"]),
  polyline: new Set(["id", "class", "points", "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "fill-opacity", "stroke-opacity"]),
  ellipse: new Set(["id", "class", "cx", "cy", "rx", "ry", "fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity", "transform"]),
  rect: new Set(["id", "class", "x", "y", "width", "height", "rx", "ry", "fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity", "transform"]),
  use: new Set(["xlink:href", "href", "transform", "x", "y", "width", "height", "id", "class"]),
  text: new Set(["x", "y", "text-anchor", "font-size", "font-style", "font-weight", "font-family", "id", "class", "xml:space", "fill"]),
  tspan: new Set(["id", "class", "font-size", "font-weight", "font-style", "font-family", "text-anchor", "x", "y", "fill", "xml:space"]),
  defs: new Set([]), style: new Set(["type"]), desc: new Set([]), title: new Set([]),
};

function checked(n: Node) {
  const known = KNOWN[n.tag];
  if (!known) throw new Refused(`<${n.tag}>`);
  // Never drawn, so nothing they carry can be drawn wrong (Verovio gives a title a class: 2 of 25 real pages).
  if (n.tag === "title" || n.tag === "desc") return;
  for (const k in n.a) if (!known.has(k) && !k.startsWith("data-")) throw new Refused(`<${n.tag} ${k}>`);
}

const NUM = /[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/g;
const nums = (s: string) => (s.match(NUM) ?? []).map(Number);

// (nearly every transform of a page is one of these two: read in one go)
const N = "([-+]?(?:\\d+\\.?\\d*|\\.\\d+)(?:[eE][-+]?\\d+)?)";
const PLACED = new RegExp(`^translate\\(${N}(?:,\\s*|\\s+)${N}\\)(?:\\s*scale\\(${N}(?:,\\s*|\\s+)${N}\\))?$`);

/** A transform as a matrix [a b c d e f]; only translate, scale and matrix. */
function matrix(t: string | undefined): DOMMatrix2DInit | null {
  if (!t) return null;
  const quick = PLACED.exec(t);
  if (quick) return { a: quick[3] === undefined ? 1 : +quick[3], b: 0, c: 0, d: quick[4] === undefined ? 1 : +quick[4], e: +quick[1], f: +quick[2] };
  let a = 1, b = 0, c = 0, d = 1, e = 0, f = 0;
  const one = /\s*(translate|scale|matrix|rotate)\s*\(([^)]*)\)\s*,?/y;
  let at = 0;
  for (let m = one.exec(t); m; m = one.exec(t)) {
    const v = nums(m[2]);
    let n: number[];
    if (m[1] === "translate") n = [1, 0, 0, 1, v[0] ?? 0, v[1] ?? 0];
    else if (m[1] === "scale") n = [v[0] ?? 1, 0, 0, v[1] ?? v[0] ?? 1, 0, 0];
    else if (m[1] === "rotate") {
      // rotate(a cx cy): about that point, in degrees
      const r = ((v[0] ?? 0) * Math.PI) / 180, cos = Math.cos(r), sin = Math.sin(r), cx = v[1] ?? 0, cy = v[2] ?? 0;
      n = [cos, sin, -sin, cos, cx - cos * cx + sin * cy, cy - sin * cx - cos * cy];
    }
    else { if (v.length !== 6) throw new Refused(`transform "${t}"`); n = v; }
    [a, b, c, d, e, f] = [a * n[0] + c * n[1], b * n[0] + d * n[1], a * n[2] + c * n[3], b * n[2] + d * n[3], a * n[4] + c * n[5] + e, b * n[4] + d * n[5] + f];
    at = one.lastIndex;
  }
  if (t.slice(at).trim()) throw new Refused(`transform "${t}"`);
  return { a, b, c, d, e, f };
}

const px = (v: string) => { const m = /^\s*([-+]?[\d.]+)(px)?\s*$/.exec(v); if (!m) throw new Refused(`length "${v}"`); return +m[1]; };
const FAMILY = "Times, serif";

/** Draw a Verovio page onto `ctx`, filling `width` x `height` (device px).
 *  `loaded` names, for each font the drawing carries (`facesIn`), the name
 *  it was loaded under.  Throws `Refused` for anything it does not know. */
export function drawFlat(svg: string, ctx: Ctx, width: number, height: number, loaded: Record<string, string> = {}): void {
  for (const _ of drawing(svg, ctx, width, height, loaded)) { /* to the end */ }
}

/** The same in steps, a bar each: whoever draws may do something quicker between two of them. */
export function* drawing(svg: string, ctx: Ctx, width: number, height: number, loaded: Record<string, string> = {}): Generator<void, void> {
  const root = parse(svg);
  yield;
  checked(root);
  const id = root.a.id ?? "";
  const defs = new Map<string, Node>();
  let sheet: Rule[] = [];
  const gather = (n: Node) => {
    for (const k of n.kids) {
      if (k.tag === "#text") continue;
      checked(k);
      if (k.tag === "style") sheet = sheet.concat(rules(k.kids.map((t) => t.text ?? "").join(""), id));
      if (k.a.id && n.tag === "defs") defs.set(k.a.id, k);
      gather(k);
    }
  };
  gather(root);
  for (const r of sheet) for (const p in r.props) if (!STYLE_PROPS.has(p)) throw new Refused(`style ${p}`);
  // The rules a tag can meet, and each glyph's outline read once: a page has some 2,800 elements, few of them
  // styled, and 560 glyphs of about 40 kinds (0.9.2: 87 ms of the owner's tablet before).
  const ruled = new Map<string, Rule[]>();
  const rulesOf = (tag: string) => { let of = ruled.get(tag); if (!of) ruled.set(tag, (of = sheet.filter((r) => !r.tag || r.tag === tag))); return of; };
  const outlines = new Map<string, Path2D>();
  const outline = (d: string) => { let p = outlines.get(d); if (!p) outlines.set(d, (p = new Path2D(d))); return p; };

  // The outer svg sizes the page; the inner one (Verovio's `definition-scale`) maps its view box onto it.
  const W = px(root.a.width ?? `${width}`), H = px(root.a.height ?? `${height}`);
  ctx.save();
  ctx.setTransform(width / W, 0, 0, height / H, 0, 0);
  const state: State = { fill: "black", stroke: "none", strokeWidth: 1, color: "black", visible: true, weight: "normal", style: "normal", size: 16,
    family: FAMILY, fillOpacity: 1, strokeOpacity: 1, cap: "butt", join: "miter", anchor: "start", dash: null };
  yield* inSteps(root, state);
  ctx.restore();

  /** Down to the bars, which are drawn whole. */
  function* inSteps(n: Node, s: State): Generator<void, void> {
    for (const k of n.kids) {
      if (undrawn(k)) continue;
      if (k.tag === "svg" || (k.tag === "g" && /(^|\s)(page-margin|system)(\s|$)/.test(k.a.class ?? ""))) yield* placed(k, s);
      else one(k, s);
      yield;
    }
  }
  function* placed(n: Node, parent: State): Generator<void, void> {
    const s = styled(n, parent), m = matrix(n.a.transform);
    if (m) { ctx.save(); ctx.transform(m.a!, m.b!, m.c!, m.d!, m.e!, m.f!); }
    if (n.tag === "svg") { inner(n); yield* inSteps(n, s); ctx.restore(); } else yield* inSteps(n, s);
    if (m) ctx.restore();
  }
  /** Verovio's inner svg: its view box mapped onto the page (saved: restored by who asked). */
  function inner(n: Node): void {
    if (n.a.x || n.a.y || n.a.width || n.a.height) throw new Refused("a placed inner svg");
    const vb = n.a.viewBox ? nums(n.a.viewBox) : null;
    ctx.save();
    if (!vb) return;
    if (vb.length !== 4 || vb[0] || vb[1]) throw new Refused("viewBox");
    const outer = px(root.a.width), outerH = px(root.a.height);
    if (Math.abs(outer / vb[2] - outerH / vb[3]) > 1e-6 * (outer / vb[2])) throw new Refused("a viewBox of another shape");
    ctx.scale(outer / vb[2], outerH / vb[3]);
  }

  function styled(n: Node, s: State): State {
    const own: Props = {}, met = rulesOf(n.tag);
    let any = n.a.style !== undefined;
    if (met.length) {
      const classes = n.a.class ? n.a.class.split(/\s+/) : [];
      for (const r of met) if (r.classes.every((c) => classes.includes(c))) { Object.assign(own, r.props); any = true; }
    }
    if (!any) { for (const k in n.a) if (STYLING.has(k)) { any = true; break; } if (!any) return s; }
    if (n.a.style) for (const decl of n.a.style.split(";")) {
      const at = decl.indexOf(":");
      if (at < 0) continue;
      const k = decl.slice(0, at).trim();
      if (!STYLE_PROPS.has(k)) throw new Refused(`style ${k}`);
      own[k] = decl.slice(at + 1).trim();
    }
    const get = (k: string) => own[k] ?? n.a[k];
    const t = { ...s };
    const color = get("color"); if (color) t.color = color;
    const fill = get("fill"); if (fill) t.fill = fill;
    const stroke = get("stroke"); if (stroke) t.stroke = stroke;
    const sw = get("stroke-width"); if (sw) t.strokeWidth = px(sw);
    const fo = get("fill-opacity"); if (fo) t.fillOpacity = +fo;
    const so = get("stroke-opacity"); if (so) t.strokeOpacity = +so;
    const cap = get("stroke-linecap"); if (cap) t.cap = cap as CanvasLineCap;
    const join = get("stroke-linejoin"); if (join) t.join = join as CanvasLineJoin;
    const vis = get("visibility"); if (vis) t.visible = vis !== "hidden" && vis !== "collapse";
    const fw = get("font-weight"); if (fw) t.weight = fw;
    const fs = get("font-style"); if (fs) t.style = fs;
    const size = get("font-size"); if (size) t.size = px(size);
    const family = get("font-family"); if (family) t.family = family;
    const anchor = get("text-anchor"); if (anchor) t.anchor = anchor;
    if (get("opacity") && get("opacity") !== "1") throw new Refused("opacity");
    if (get("display") === "none") t.visible = false;
    const dash = get("stroke-dasharray");
    if (dash) {
      // In user units, as the canvas's own dashes are; a list of odd length is repeated by both.
      const d = dash.trim() === "none" ? [] : nums(dash);
      if (dash.trim() !== "none" && (!d.length || d.some((v) => !(v >= 0)) || !d.some((v) => v > 0) || /%|[a-oq-z]/i.test(dash))) throw new Refused(`dashes "${dash}"`);
      t.dash = d.length ? d : null;
    }
    return t;
  }

  function paint(s: State): string | null { return paintOf(s.fill, s); }
  function paintOf(v: string, s: State): string | null {
    if (v === "none" || v === "transparent") return null;
    return v === "currentColor" ? s.color : v;
  }

  function undrawn(k: Node): boolean { return k.tag === "#text" || k.tag === "defs" || k.tag === "style" || k.tag === "desc" || k.tag === "title"; }
  function children(n: Node, s: State) {
    for (const k of n.kids) {
      if (!undrawn(k)) one(k, s);
    }
  }

  function shape(path: Path2D, s: State) {
    if (!s.visible) return;
    const f = paint(s), st = paintOf(s.stroke, s);
    if (f) { ctx.globalAlpha = s.fillOpacity; ctx.fillStyle = f; ctx.fill(path); }
    if (st && s.strokeWidth > 0) {
      ctx.globalAlpha = s.strokeOpacity; ctx.strokeStyle = st; ctx.lineWidth = s.strokeWidth; ctx.lineCap = s.cap; ctx.lineJoin = s.join;
      if (s.dash) ctx.setLineDash(s.dash);
      ctx.stroke(path);
      if (s.dash) ctx.setLineDash([]);
    }
    ctx.globalAlpha = 1;
  }

  function points(v: string, close: boolean): Path2D {
    const p = nums(v), path = new Path2D();
    for (let i = 0; i + 1 < p.length; i += 2) (i ? path.lineTo(p[i], p[i + 1]) : path.moveTo(p[i], p[i + 1]));
    if (close) path.closePath();
    return path;
  }

  function one(n: Node, parent: State) {
    const s = styled(n, parent);
    const m = matrix(n.a.transform);
    if (m) { ctx.save(); ctx.transform(m.a!, m.b!, m.c!, m.d!, m.e!, m.f!); }
    switch (n.tag) {
      case "svg": inner(n); children(n, s); ctx.restore(); break;
      case "g": children(n, s); break;
      case "path": if (n.a.d) shape(outline(n.a.d), s); break;
      case "polygon": shape(points(n.a.points ?? "", true), s); break;
      case "polyline": shape(points(n.a.points ?? "", false), s); break;
      case "ellipse": { const p = new Path2D(); p.ellipse(+(n.a.cx ?? 0), +(n.a.cy ?? 0), +(n.a.rx ?? 0), +(n.a.ry ?? 0), 0, 0, Math.PI * 2); shape(p, s); break; }
      case "rect": {
        if (n.a.rx || n.a.ry) throw new Refused("a rounded rect");
        const p = new Path2D(); p.rect(+(n.a.x ?? 0), +(n.a.y ?? 0), +(n.a.width ?? 0), +(n.a.height ?? 0)); shape(p, s); break;
      }
      case "use": {
        const ref = (n.a["xlink:href"] ?? n.a.href ?? "").replace(/^#/, "");
        const def = defs.get(ref);
        if (!def) throw new Refused(`a glyph not defined: ${ref}`);
        if (n.a.width || n.a.height) throw new Refused("a sized use");
        const x = +(n.a.x ?? 0), y = +(n.a.y ?? 0);
        if (x || y) { ctx.save(); ctx.translate(x, y); }
        one(def, s);
        if (x || y) ctx.restore();
        break;
      }
      case "text": text(n, s); break;
      default: throw new Refused(`<${n.tag}>`);
    }
    if (m) ctx.restore();
  }

  /** A text element: its runs laid end to end from x, y, whitespace
   *  collapsed as SVG does by default, placed by its anchor. */
  function text(n: Node, s: State) {
    // A tspan given its own x or y begins a chunk of its own there, placed by its own anchor.
    const chunks = [{ x: +(n.a.x ?? 0), y: +(n.a.y ?? 0), anchor: s.anchor }];
    const runs: { text: string; s: State; chunk: number; keep: boolean }[] = [];
    const spaces = (node: Node, keep: boolean) => node.a["xml:space"] === undefined ? keep : node.a["xml:space"] === "preserve";
    const walk = (node: Node, st: State, keep: boolean) => {
      for (const k of node.kids) {
        if (k.tag === "#text") runs.push({ text: k.text ?? "", s: st, chunk: chunks.length - 1, keep });
        else if (k.tag === "title" || k.tag === "desc") continue; // never drawn (Verovio names a harmony so: 10 of 60 real pages)
        else if (k.tag === "tspan") {
          const ks = styled(k, st);
          if (k.a.x !== undefined || k.a.y !== undefined) {
            const last = chunks[chunks.length - 1];
            if (/[\s,]/.test((k.a.x ?? "").trim()) || /[\s,]/.test((k.a.y ?? "").trim())) throw new Refused("a tspan placed letter by letter");
            chunks.push({ x: k.a.x !== undefined ? +k.a.x : last.x, y: k.a.y !== undefined ? +k.a.y : last.y, anchor: ks.anchor });
          }
          walk(k, ks, spaces(k, keep));
        } else throw new Refused(`<${k.tag}> in a text`);
      }
    };
    walk(n, s, spaces(n, false));
    // Collapse: newlines go, tabs are spaces, runs of spaces one, none at either end.
    // Under xml:space="preserve" (Verovio's bold tempo text) the spaces stay, none
    // collapsed or trimmed, newlines still go: as Edge lays it out (measured
    // 2026-12-11; the indentation there is at font size 0 and takes no width).
    let all = "";
    for (const r of runs) { r.text = r.text.replace(/[\r\n]/g, "").replace(/\t/g, " "); }
    for (const r of runs) {
      let t = r.text;
      if (!r.keep) {
        t = t.replace(/ {2,}/g, " ");
        if (all.endsWith(" ") || !all) t = t.replace(/^ /, "");
      }
      r.text = t; all += t;
    }
    for (let i = runs.length - 1; i >= 0; i--) { if (!runs[i].text) continue; if (runs[i].keep) break; runs[i].text = runs[i].text.replace(/ $/, ""); if (runs[i].text) break; }
    const drawn = runs.filter((r) => r.text && r.s.visible);
    if (!drawn.length) return;
    const family = (st: State) => {
      if (st.family === FAMILY) return FAMILY;
      const as = loaded[st.family.replace(/^['"]|['"]$/g, "")];
      if (!as) throw new Refused(`font ${st.family}`);
      return `"${as}"`;
    };
    const font = (st: State) => `${st.style === "italic" ? "italic " : ""}${st.weight === "bold" || +st.weight >= 600 ? "bold " : ""}${st.size}px ${family(st)}`;
    for (const r of drawn) family(r.s);
    const totals = chunks.map(() => 0);
    const widths = drawn.map((r) => { if (r.s.size <= 0) return 0; ctx.font = font(r.s); const w = ctx.measureText(r.text).width; totals[r.chunk] += w; return w; });
    const xs = chunks.map((c, k) => c.x - (c.anchor === "middle" ? totals[k] / 2 : c.anchor === "end" ? totals[k] : 0));
    drawn.forEach((r, i) => {
      if (r.s.size > 0) {
        const f = paint(r.s);
        if (f) { ctx.font = font(r.s); ctx.fillStyle = f; ctx.globalAlpha = r.s.fillOpacity; ctx.fillText(r.text, xs[r.chunk], chunks[r.chunk].y); ctx.globalAlpha = 1; }
      }
      xs[r.chunk] += widths[i];
    });
  }
}
