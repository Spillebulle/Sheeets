// Small pictures of the library's rows, lying under the list (2026-12-22).
//
// A flick goes 20 px a ms on the owner's tablet, 450 px between two frames,
// and the browser paints a page in tiles it asks for at most 2000 px ahead,
// and only once the flick has got its speed.  Up to a whole screen of rows was
// empty in a third of the frames.  That was so with every row made, and tiles
// were missing just as often with nothing in the rows at all: no row is cheap
// enough.  A canvas is not painted in tiles: its picture is on the graphics
// card already.  So every row's text and icons are drawn once, at half size,
// on a dozen canvases under the list.  A row that is there hides its picture;
// where one is not painted yet, or not made yet, the picture is what is seen.
//
// A picture says what a row says (`Face`, from the same functions as the row)
// and is laid out as one: sizes, fonts, colours and icons are read off rows that
// are made (`learn`), so nothing of how a row looks is written down here.

import { inSlices, whenQuiet, type Slices } from "./quiet";

/** What a row says, as its picture shows it. */
export type Face = { id: string; title: string; sub: string; who: string; offer: string; line: string; tag: string; acts: string[] };

type Style = { font: string; color: string };
type Line = Style & { height: number };
type Act = { left: number; width: number; height: number; ground: string; edge: string; round: number; label: string; at: number; style: Style; icon: { drawn: CanvasImageSource; x: number; size: number } | null };
export type Look = { ground: string; rule: string; width: number; text: number; end: number; gap: number; between: number; lines: { title: Line; who: Line | null; offer: Line | null; line: Line }; sub: string; acts: Map<string, Act> };

const PER = 14;            // rows to a picture: about a screen of the tablet, 1.2 MB
const MOST = 30;           // pictures at a time, those nearest what is seen: 420 rows
const REST = 300;          // ms without scrolling before anything is drawn again
const NARROW = 700;        // (below it a row's buttons go under its text: no pictures)
const CLEAR = /^(transparent|rgba\(.*, 0\))$/;

const styleOf = (el: Element): Style => { const s = getComputedStyle(el); return { font: `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`, color: s.color }; };

const drawings = new Map<string, Promise<CanvasImageSource | null>>();
/** An icon as a picture, in the colour it has: in dots, as an SVG is worked out again each time it is put on (128 of the 220 ms all the rows took). */
function iconOf(svg: Element, color: string): Promise<CanvasImageSource | null> {
  const key = color + svg.innerHTML;
  let drawn = drawings.get(key);
  if (!drawn) {
    const one = svg.cloneNode(true) as Element;
    one.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    one.setAttribute("stroke", color);
    for (const side of ["width", "height"]) one.setAttribute(side, "36");
    const img = new Image();
    img.src = `data:image/svg+xml,${encodeURIComponent(one.outerHTML)}`;
    drawings.set(key, (drawn = img.decode().then(() => {
      const dots = document.createElement("canvas");
      dots.width = dots.height = 36;
      dots.getContext("2d")!.drawImage(img, 0, 0, 36, 36);
      return dots;
    }).catch(() => null)));
  }
  return drawn;
}

/** How a row looks, off the rows of `list` that are made; null where none is.  `acts`: the buttons wanted. */
export async function learn(list: HTMLElement, acts: Iterable<string>): Promise<Look | null> {
  const row = list.querySelector<HTMLElement>("[data-piece]:not(.open) > .row"), title = row?.querySelector(".title"), end = row?.querySelector(".acts"), line = row?.querySelector(".grow > .meta:last-child");
  if (!row || !title || !end || !line) return null;
  const box = row.getBoundingClientRect(), at = end.getBoundingClientRect(), text = title.getBoundingClientRect();
  const lineOf = (el: Element | null | undefined): Line | null => (el ? { ...styleOf(el), height: el.getBoundingClientRect().height } : null);
  const sub = list.querySelector(".sub");
  const icons: Promise<void>[] = [], found = new Map<string, Act>();
  for (const kind of new Set(["fold", ...acts])) {
    const el = list.querySelector<HTMLElement>(`.piece:not(.open) [data-act="${kind}"]`);
    if (!el) continue;
    const r = el.getBoundingClientRect(), s = getComputedStyle(el), svg = el.querySelector("svg"), label = [...el.childNodes].find((n) => n instanceof Text && n.data.trim()) as Text | undefined;
    const range = document.createRange();
    if (label) range.selectNodeContents(label);
    const act: Act = { left: r.left - box.left, width: r.width, height: r.height, ground: CLEAR.test(s.backgroundColor) ? "" : s.backgroundColor, edge: CLEAR.test(s.borderTopColor) ? "" : s.borderTopColor,
      round: parseFloat(s.borderTopLeftRadius) || 0, label: label?.data.trim() ?? "", at: label ? range.getBoundingClientRect().left - r.left : 0, style: styleOf(el), icon: null };
    found.set(kind, act);
    if (svg) {
      const i = svg.getBoundingClientRect();
      icons.push(iconOf(svg, s.color).then((drawn) => { if (drawn) act.icon = { drawn, x: i.left - r.left, size: i.width }; }));
    }
  }
  const look: Look = {
    ground: getComputedStyle(row).backgroundColor, rule: getComputedStyle(row.parentElement!).borderBottomColor, width: box.width,
    text: text.left - box.left, end: box.right - at.right, gap: parseFloat(getComputedStyle(row).columnGap) || 0, between: parseFloat(getComputedStyle(end).columnGap) || 0,
    lines: { title: lineOf(title)!, who: lineOf(list.querySelector(".who")), offer: lineOf(list.querySelector(".offer")), line: lineOf(line)! },
    sub: sub ? getComputedStyle(sub).color : getComputedStyle(line).color, acts: found,
  };
  await Promise.all(icons);
  return look;
}

/** `text` as much of it as fits, with a sign that there is more.  What fits whatever its letters are is not measured. */
export function fitting(g: Pick<CanvasRenderingContext2D, "measureText" | "font">, text: string, width: number): string {
  if (width <= 0) return "";
  if (text.length * (parseFloat(g.font.split(/ (?=[\d.]+px)/).pop()!) || Infinity) <= width) return text;
  if (g.measureText(text).width <= width) return text;
  let least = 0, most = text.length;
  while (least < most) { const mid = (least + most + 1) >> 1; if (g.measureText(text.slice(0, mid) + "…").width <= width) least = mid; else most = mid - 1; }
  return least ? text.slice(0, least).trimEnd() + "…" : "";
}

/** One row, `height` tall with the line under it, its top at `y`. */
export function drawRow(g: CanvasRenderingContext2D, face: Face, look: Look, y: number, height: number): void {
  const inner = height - 1, middle = y + inner / 2;
  g.fillStyle = look.rule;
  g.fillRect(0, y + inner, look.width, 1);
  const button = (act: Act, x: number) => {
    const top = middle - act.height / 2;
    if (act.ground || act.edge) {
      g.beginPath();
      g.roundRect(x + .5, top + .5, act.width - 1, act.height - 1, act.round);
      if (act.ground) { g.fillStyle = act.ground; g.fill(); }
      if (act.edge) { g.strokeStyle = act.edge; g.stroke(); }
    }
    if (act.icon) g.drawImage(act.icon.drawn, x + act.icon.x, middle - act.icon.size / 2, act.icon.size, act.icon.size);
    if (act.label) { g.font = act.style.font; g.fillStyle = act.style.color; g.fillText(act.label, x + act.at, middle); }
  };
  g.textBaseline = "middle";
  const fold = look.acts.get("fold");
  if (fold) button(fold, fold.left);
  let x = look.width - look.end;
  for (const kind of [...face.acts].reverse()) { const act = look.acts.get(kind); if (!act) continue; x -= act.width; button(act, x); x -= look.between; }
  const room = x + look.between - look.gap - look.text, { title, who, offer, line } = look.lines;
  const said: { text: string; as: Line }[] = [{ text: face.title, as: title }];
  if (face.who) said.push({ text: face.who, as: who ?? line });
  if (face.offer) said.push({ text: face.offer, as: offer ?? line });
  said.push({ text: face.tag ? `${face.line}   ${face.tag}` : face.line, as: line });
  let top = middle - said.reduce((sum, s) => sum + s.as.height, 0) / 2;
  for (const { text, as } of said) {
    g.font = as.font;
    g.fillStyle = as.color;
    const at = top + as.height / 2, shown = fitting(g, text, room);
    g.fillText(shown, look.text, at);
    if (as === title && face.sub && shown === text) {
      const after = g.measureText(shown).width;
      g.fillStyle = look.sub;
      g.fillText(fitting(g, ` · ${face.sub}`, room - after), look.text + after, at);
    }
    top += as.height;
  }
}

type Row = { face: Face; top: number; height: number };
type Picture = { said: string; rows: Row[]; canvas: HTMLCanvasElement; top: number };

/** The pictures under one list, in `host`: a box that lies exactly under it. */
export class RowPictures {
  private pictures = new Map<number, Picture>();
  private run: Slices | null = null;
  private wait: (() => void) | null = null;
  private due = 0;
  /** Being drawn; what is asked meanwhile is drawn after it, not begun again. */
  private busy = false;
  private stale = false;
  private over = false;

  constructor(private list: HTMLElement, private host: HTMLElement, private faces: () => Face[]) {}

  /** Drawn now, the first time: a flick may come within the second. */
  begin(): void {
    this.far = this.host.closest("main");
    this.far?.addEventListener("scrollend", this.moved);
    this.far?.addEventListener("scroll", this.moving, { passive: true });
    // (after the rows themselves are on the screen)
    this.busy = true;
    requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => { if (!this.over) void this.draw(-1); }, 0)));
  }

  /** Drawn again where something changed, once nothing has been pressed for a while. */
  refresh(after = 300): void {
    if (this.over) return;
    if (this.busy) { this.stale = true; return; }
    if (this.wait && this.due <= performance.now() + after) return;
    this.wait?.();
    this.due = performance.now() + after;
    this.wait = whenQuiet(() => {
      this.wait = null;
      // (not in the flick the pictures are for)
      if (performance.now() - this.scrolled < REST) this.refresh(REST); else void this.draw(200);
    }, after, 200);
  }

  // (a library of more rows than there are pictures: those near where it came to rest)
  private scrolled = -Infinity;
  private moving = () => { this.scrolled = performance.now(); };
  private far: Element | null = null;
  private moved = () => { if (this.list.childElementCount > PER * MOST) this.refresh(100); };

  stop(): void { this.over = true; this.far?.removeEventListener("scrollend", this.moved); this.far?.removeEventListener("scroll", this.moving); this.wait?.(); this.wait = null; this.run?.stop(); this.clear(); }

  private clear(): void { for (const k of [...this.pictures.keys()]) this.drop(k); delete this.host.dataset.whole; }
  private drop(k: number): void { const p = this.pictures.get(k); if (!p) return; this.pictures.delete(k); p.canvas.remove(); p.canvas.width = 0; }

  private async draw(quiet: number): Promise<void> {
    this.busy = true;
    this.stale = false;
    const faces = this.faces();
    if (!faces.length || innerWidth <= NARROW) this.clear();
    else {
      const look = await learn(this.list, faces.flatMap((f) => f.acts)).catch(() => null);
      if (look && !this.over) {
        this.run = inSlices(this.steps(faces, look), { quiet, budget: 6 });
        if (await this.run.done) this.host.dataset.whole = "";
        this.run = null;
      }
    }
    this.busy = false;
    if (this.stale) this.refresh();
  }

  private *steps(faces: Face[], look: Look): Generator<void> {
    const list = this.list.getBoundingClientRect(), from = list.top + this.list.clientTop, middle = innerHeight / 2;
    // (each row where it is: one folded open, or not laid out yet, has a height of its own)
    const box = new Map([...this.list.children].map((el) => { const r = el.getBoundingClientRect(); return [(el as HTMLElement).dataset.piece, { top: r.top - from, height: r.height }] as const; }));
    const parts: { k: number; rows: Row[]; far: number }[] = [];
    for (let k = 0; k * PER < faces.length; k++) {
      const rows = faces.slice(k * PER, (k + 1) * PER).flatMap((face) => { const b = box.get(face.id); return b ? [{ face, ...b }] : []; });
      if (rows.length) parts.push({ k, rows, far: Math.abs(from + rows[rows.length >> 1].top - middle) });
    }
    parts.sort((a, b) => a.far - b.far).splice(MOST);
    for (const k of [...this.pictures.keys()]) if (!parts.some((p) => p.k === k)) this.drop(k);
    const plain = JSON.stringify({ ...look, acts: [...look.acts].map(([k, a]) => [k, { ...a, icon: !!a.icon }]) });
    const size = devicePixelRatio / 2;
    yield;
    for (const { k, rows } of parts) {
      const top = rows[0].top, last = rows[rows.length - 1], tall = last.top + last.height - top;
      const said = plain + ((k + 1) * PER >= faces.length) + JSON.stringify(rows.map((r) => r.face)), was = this.pictures.get(k);
      // (a row laid out is a hundredth of a px off what it was thought to be)
      if (was?.said === said && rows.every((r, i) => Math.abs(r.top - top - (was.rows[i].top - was.rows[0].top)) < 1.5 && Math.abs(r.height - was.rows[i].height) < 1.5)) { if (Math.abs(was.top - top) > .3) { was.top = top; was.canvas.style.top = `${top}px`; } continue; }
      const canvas = document.createElement("canvas"), g = canvas.getContext("2d", { alpha: false });
      if (!g) return;
      canvas.width = Math.ceil(look.width * size);
      canvas.height = Math.ceil(tall * size);
      canvas.style.cssText = `position:absolute;left:0;top:${top}px;width:${look.width}px;height:${tall}px`;
      const round = getComputedStyle(this.host).borderTopLeftRadius;
      if (k === 0) canvas.style.borderTopLeftRadius = canvas.style.borderTopRightRadius = round;
      if ((k + 1) * PER >= faces.length) canvas.style.borderBottomLeftRadius = canvas.style.borderBottomRightRadius = round;
      g.scale(size, size);
      g.fillStyle = look.ground;
      g.fillRect(0, 0, look.width, tall);
      for (const r of rows) { drawRow(g, r.face, look, r.top - top, r.height); yield; }
      this.drop(k);
      this.host.append(canvas);
      this.pictures.set(k, { said, rows, canvas, top });
      yield;
    }
  }
}
