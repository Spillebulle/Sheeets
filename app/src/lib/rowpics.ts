// Small pictures of the library's rows, lying under the list (2026-12-22).
//
// A flick goes 20 px a ms on the owner's tablet, 450 px between two frames,
// and the browser paints a page in tiles it asks for at most 2000 px ahead,
// and only once the flick has got its speed.  Up to a whole screen of rows was
// empty in a third of the frames.  That was so with every row made, and tiles
// were missing just as often with nothing in the rows at all: no row is cheap
// enough.  A canvas is not painted in tiles: its picture is on the graphics
// card already.  So every row's text and icons are drawn once
// on a dozen canvases under the list.  A row that is there hides its picture;
// where one is not painted yet, or not made yet, the picture is what is seen.
//
// A picture says what a row says (`Face`, from the same functions as the row)
// and is laid out as one: sizes, fonts, colours and icons are read off rows that
// are made (`learn`), so nothing of how a row looks is written down here.

import { inSlices, whenQuiet, type Slices } from "./quiet";
import { keepRows, readRows, type Kept, type Shot } from "./rowkeep";

/** What a row says, as its picture shows it. */
export type Face = { id: string; title: string; sub: string; who: string; line: string; tag: string; acts: string[] };

type Style = { font: string; color: string };
type Line = Style & { height: number };
type Act = { left: number; width: number; height: number; ground: string; edge: string; round: number; label: string; at: number; style: Style; icon: { drawn: CanvasImageSource; x: number; size: number } | null };
export type Look = { ground: string; rule: string; width: number; height: number; share: number; text: number; end: number; gap: number; between: number; lines: { title: Line; who: Line; line: Line }; sub: string; acts: Map<string, Act> };

const PER = 14;            // rows to a picture: about a screen of the tablet, 7 MB
const MOST = 30;           // pictures at a time, those nearest what is seen: 420 rows
const REST = 300;          // ms without scrolling before anything is drawn again
const MOVING = 40;         // ms drawn between two frames while the list moves: nothing can be pressed then, and the browser scrolls
                           // it without the page.  At 12 the first pictures took 1.7 s of a flick just after the start
/** How much of the screen's sharpness the pictures of `rows` rows have.  All of it: at half the owner saw it (2026-12-23), and
 *  the frames of a flick were the same.  167 rows are 86 MB on the tablet; where they would be many more, less. */
export const shareOf = (rows: number, width: number, height: number): number => {
  const mb = Math.min(rows, PER * MOST) * width * height * devicePixelRatio ** 2 * 4 / 1e6;
  return mb <= 110 ? 1 : mb <= 220 ? .75 : .5;
};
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

/** How a row looks, off the rows of `list` that are made; null where none is.  `acts`: the buttons wanted; `rows`: how many there are to draw. */
export async function learn(list: HTMLElement, acts: Iterable<string>, rows: number): Promise<Look | null> {
  const row = list.querySelector<HTMLElement>("[data-piece]:not(.open) > .row"), title = row?.querySelector(".title"), end = row?.querySelector(".acts"), line = row?.querySelector(".grow > .meta:last-child"), who = row?.querySelector(".who");
  if (!row || !title || !end || !line || !who) return null;
  const box = row.getBoundingClientRect(), at = end.getBoundingClientRect(), text = title.getBoundingClientRect();
  const lineOf = (el: Element): Line => ({ ...styleOf(el), height: el.getBoundingClientRect().height });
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
  const high = row.parentElement!.getBoundingClientRect().height;
  const look: Look = {
    ground: getComputedStyle(row).backgroundColor, rule: getComputedStyle(row.parentElement!).borderBottomColor, width: box.width, height: high, share: shareOf(rows, box.width, high),
    text: text.left - box.left, end: box.right - at.right, gap: parseFloat(getComputedStyle(row).columnGap) || 0, between: parseFloat(getComputedStyle(end).columnGap) || 0,
    lines: { title: lineOf(title), who: lineOf(who), line: lineOf(line) },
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

/** One row with the line under it, its top at `y`. */
export function drawRow(g: CanvasRenderingContext2D, face: Face, look: Look, y: number): void {
  const inner = look.height - 1, middle = y + inner / 2;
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
  const room = x + look.between - look.gap - look.text, { title, who, line } = look.lines;
  const said: { text: string; as: Line }[] = [{ text: face.title, as: title }, { text: face.who, as: who }, { text: face.tag ? `${face.line}   ${face.tag}` : face.line, as: line }];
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

/** What pictures were drawn after: all that is one for a list, and each button their rows have. */
export type Drawn = { all: string; acts: Record<string, string> };
function drawnAfter(look: Look, faces: Face[]): Drawn {
  const acts: Record<string, string> = {};
  for (const kind of new Set(["fold", ...faces.flatMap((f) => f.acts)])) { const a = look.acts.get(kind); if (a) acts[kind] = JSON.stringify({ ...a, icon: !!a.icon }); }
  return { all: JSON.stringify({ ...look, acts: 0 }), acts };
}
/** Whether what was drawn after `was` would look the same now.  A button it has and no row made shows yet says nothing against it. */
export const stillSo = (was: Drawn, now: Drawn): boolean => was.all === now.all && Object.entries(now.acts).every(([kind, a]) => was.acts[kind] === a);

/** Some rows one under the other: what each says, and where they lie. */
type Picture = { rows: string[]; look: Drawn; canvas: HTMLCanvasElement; top: number };

/** The pictures of the library left last, and what they were drawn for: put back as it is there again.  Drawn anew, a
 *  flick just after coming back from a piece went over nothing: 51 of 134 frames, 12 rows at worst (2026-12-22). */
let kept: { pictures: Map<number, Picture>; as: string } | null = null;

/** Those of the last start (`rowkeep.ts`), asked for as the app starts: `early`. */
let stored: Promise<void> | null = null;
const WAIT = 250;          // ms the first drawing waits for them: they are there sooner than it would be done
const LATER = 4000;        // ms without a press before they are kept for the next start

/** Asked before there is a list: they are there by the time it is. */
export function early(): void {
  if (stored || kept || innerWidth <= NARROW) return;
  stored = readRows().then((found) => { if (found && !kept) kept = { as: found.as, pictures: shown(found) }; });
}
function shown(found: Kept): Map<number, Picture> {
  const all = new Map<number, Picture>();
  for (const { k, rows, look, top, css, picture } of found.shots) {
    const canvas = document.createElement("canvas");
    canvas.width = picture.width; canvas.height = picture.height; canvas.style.cssText = css;
    const g = canvas.getContext("2d", { alpha: false });
    if (!g) continue;
    g.drawImage(picture, 0, 0);
    picture.close();
    all.set(k, { rows, look, canvas, top });
    onDisk.add(canvas);
  }
  return all;
}
/** The pictures the device has already. */
const onDisk = new WeakSet<HTMLCanvasElement>(), blobs = new WeakMap<HTMLCanvasElement, Blob>();

/** The pictures under one list, in `host`: a box that lies exactly under it. */
export class RowPictures {
  private pictures = new Map<number, Picture>();
  private run: Slices | null = null;
  private wait: (() => void) | null = null;
  private due = 0;
  /** Being drawn; what is asked meanwhile is drawn after it, not begun again. */
  private busy = false;
  /** Drawn a first time, or found not to be needed: what waited for that may go on. */
  ready = false;
  private stale: "" | "later" | "now" = "";
  private over = false;

  constructor(private list: HTMLElement, private host: HTMLElement, private faces: () => Face[]) {}

  /** Drawn now, the first time: a flick may come within the second. */
  begin(): void {
    this.far = this.host.closest("main");
    this.far?.addEventListener("scrollend", this.moved);
    this.far?.addEventListener("scroll", this.moving, { passive: true });
    this.again();
    // (after the rows themselves are on the screen)
    this.busy = true;
    const draw = () => { if (!this.over) void this.draw(-Infinity); };
    const late = !this.pictures.size && stored ? Promise.race([stored, new Promise((ok) => setTimeout(ok, WAIT))]).then(() => { if (!this.over && !this.pictures.size) this.again(); }) : null;
    requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => { if (late) void late.then(draw); else draw(); }, 0)));
  }

  /** Drawn again where something changed, once nothing has been pressed or scrolled for a while; `now`, where they
   *  are other rows than before (another order, a search): the old ones would be wrong under a flick. */
  refresh(now = false): void {
    if (this.over) return;
    if (this.busy) { this.stale = now ? "now" : this.stale || "later"; return; }
    const after = now ? 0 : REST;
    if (this.wait && this.due <= performance.now() + after) return;
    this.wait?.();
    this.due = performance.now() + after;
    if (now) { const t = setTimeout(() => { this.wait = null; void this.draw(-Infinity); }, 0); this.wait = () => clearTimeout(t); return; }
    this.wait = whenQuiet(() => {
      this.wait = null;
      if (performance.now() - this.scrolled < REST) this.refresh(); else void this.draw(200);
    }, after, 200);
  }

  // (a library of more rows than there are pictures: those near where it came to rest)
  private scrolled = -Infinity;
  private moving = () => { this.scrolled = performance.now(); };
  private far: Element | null = null;
  private moved = () => { if (this.list.childElementCount > PER * MOST) this.refresh(); };

  stop(): void {
    this.over = true;
    this.far?.removeEventListener("scrollend", this.moved);
    this.far?.removeEventListener("scroll", this.moving);
    this.wait?.();
    this.wait = null;
    this.saving?.();
    this.saving = null;
    this.run?.stop();
    // (what would lie otherwise next time is not put back: `again`)
    if (this.pictures.size && this.host.dataset.whole !== undefined) { this.forget(); for (const p of this.pictures.values()) p.canvas.remove(); kept = { pictures: this.pictures, as: this.as }; this.pictures = new Map(); }
    this.clear();
  }

  private forget(): void { for (const p of kept?.pictures.values() ?? []) gone(p); kept = null; }

  /** What the places and colours of the pictures hang on, asked before any row is learned from. */
  private as = "";
  private asNow(): string {
    const s = getComputedStyle(this.list), open = this.list.querySelector<HTMLElement>(":scope > .open");
    return [this.list.clientWidth, devicePixelRatio, s.backgroundColor, s.color, open?.dataset.piece ?? ""].join(" ");
  }

  /** The pictures kept from before, where the rows say the same: those that do not are drawn with the rest. */
  private again(): void {
    const was = kept;
    if (!was || innerWidth <= NARROW || was.as !== this.asNow()) { this.forget(); return; }
    kept = null;
    this.as = was.as;
    const says = this.faces().map((f) => JSON.stringify(f)), round = getComputedStyle(this.host).borderTopLeftRadius;
    let all = says.length > 0;
    for (const [k, p] of was.pictures) {
      if (!p.rows.every((one, i) => one === says[k + i])) { gone(p); all = false; continue; }
      place(p, k === 0, k + p.rows.length >= says.length, round);
      this.host.append(p.canvas);
      this.pictures.set(k, p);
    }
    if (all) { this.host.dataset.whole = ""; this.ready = true; }
  }

  /** Kept for the next start, once nobody has pressed anything for a while; one picture at a time. */
  private saving: (() => void) | null = null;
  private save(): void {
    this.saving?.();
    this.saving = null;
    if (typeof indexedDB === "undefined" || [...this.pictures.values()].every((p) => onDisk.has(p.canvas))) return;
    const all = [...this.pictures], as = this.as, shots: Shot<Blob>[] = [];
    const next = () => {
      const one = all[shots.length];
      if (!one) { this.saving = null; void keepRows(as, shots).then(() => { for (const [, p] of all) onDisk.add(p.canvas); }); return; }
      this.saving = whenQuiet(() => {
        const [k, p] = one, had = blobs.get(p.canvas), mine = this.saving;
        const take = (picture: Blob | null) => {
          // (something was drawn since, or the screen has gone: then these are not kept)
          if (!picture || this.saving !== mine) return;
          blobs.set(p.canvas, picture);
          shots.push({ k, rows: p.rows, look: p.look, top: p.top, css: p.canvas.style.cssText, picture });
          next();
        };
        if (had) take(had); else p.canvas.toBlob(take, "image/webp", .92);
      }, shots.length ? 50 : LATER, LATER);
    };
    next();
  }

  private clear(): void { for (const p of this.pictures.values()) gone(p); this.pictures.clear(); delete this.host.dataset.whole; }

  private async draw(quiet: number): Promise<void> {
    this.busy = true;
    this.stale = "";
    const faces = this.faces();
    if (!faces.length || innerWidth <= NARROW) this.clear();
    else {
      const look = await learn(this.list, faces.flatMap((f) => f.acts), faces.length).catch(() => null);
      if (look && !this.over) {
        this.run = inSlices(this.steps(faces, look), { quiet, budget: () => (quiet >= 0 ? 6 : performance.now() - this.scrolled < 100 ? MOVING : 12) });
        if (await this.run.done) { this.host.dataset.whole = ""; this.as = this.asNow(); this.save(); }
        this.run = null;
      }
    }
    this.busy = false;
    this.ready = true;
    if (this.stale) this.refresh(this.stale === "now");
  }

  private *steps(faces: Face[], look: Look): Generator<void> {
    // Every row is as tall as any other; the one folded open is the only one with more under it.
    const list = this.list.getBoundingClientRect(), middle = innerHeight / 2 - list.top, open = this.list.querySelector<HTMLElement>(":scope > .open");
    const at = open ? faces.findIndex((f) => f.id === open.dataset.piece) : -1, more = open && at >= 0 ? open.getBoundingClientRect().height - look.height : 0;
    const topOf = (row: number) => row * look.height + (at >= 0 && row > at ? more : 0);
    const parts: { k: number; rows: Face[]; far: number }[] = [];
    // (a picture ends under the row that is open: what is below it lies further down)
    for (let from = 0; from < faces.length;) {
      const to = Math.min(faces.length, from + PER, at >= from ? at + 1 : Infinity);
      parts.push({ k: from, rows: faces.slice(from, to), far: Math.abs(topOf(from) + (to - from) * look.height / 2 - middle) });
      from = to;
    }
    parts.sort((a, b) => a.far - b.far).splice(MOST);
    // A row drawn before is put where it is now, not drawn again: a new order is a few ms.
    const size = devicePixelRatio * look.share, dots = Math.round(look.height * size), drawn = new Map<string, { canvas: HTMLCanvasElement; y: number }>();
    for (const p of this.pictures.values()) if (stillSo(p.look, drawnAfter(look, p.rows.map((r) => JSON.parse(r) as Face)))) p.rows.forEach((row, i) => drawn.set(row, { canvas: p.canvas, y: i * dots }));
    const first = !this.pictures.size, next = new Map<number, Picture>(), round = getComputedStyle(this.host).borderTopLeftRadius;
    yield;
    for (const { k, rows } of parts) {
      const says = rows.map((f) => JSON.stringify(f)), said = drawnAfter(look, rows), top = topOf(k), was = this.pictures.get(k), last = k + rows.length >= faces.length;
      let canvas = was && stillSo(was.look, said) && was.rows.length === says.length && was.rows.every((one, i) => one === says[i]) ? was.canvas : null;
      if (!canvas) {
        canvas = document.createElement("canvas");
        const g = canvas.getContext("2d", { alpha: false });
        if (!g) return;
        canvas.width = Math.ceil(look.width * size);
        canvas.height = rows.length * dots;
        canvas.style.cssText = `position:absolute;left:0;width:${look.width}px;height:${rows.length * look.height}px`;
        g.fillStyle = look.ground;
        g.fillRect(0, 0, canvas.width, canvas.height);
        for (let i = 0; i < rows.length; i++) {
          const before = drawn.get(says[i]);
          if (before) { g.setTransform(1, 0, 0, 1, 0, 0); g.drawImage(before.canvas, 0, before.y, canvas.width, dots, 0, i * dots, canvas.width, dots); continue; }
          g.setTransform(size, 0, 0, dots / look.height, 0, 0);
          drawRow(g, rows[i], look, i * look.height);
          yield;
        }
      }
      const picture: Picture = { rows: says, look: canvas === was?.canvas ? was.look : said, canvas, top };
      next.set(k, picture);
      if (first) { place(picture, k === 0, last, round); this.host.append(canvas); this.pictures.set(k, picture); }
      yield;
    }
    if (first) return;
    // All at once: half of one order and half of another is no list.
    for (const [k, p] of next) { place(p, k === 0, k + p.rows.length >= faces.length, round); if (!p.canvas.isConnected) this.host.append(p.canvas); }
    const kept = new Set([...next.values()].map((p) => p.canvas));
    for (const p of this.pictures.values()) if (!kept.has(p.canvas)) gone(p);
    this.pictures = next;
  }
}

function place({ canvas, top }: Picture, first: boolean, last: boolean, round: string): void {
  const s = canvas.style, corners = `${first ? `${round} ${round}` : "0px 0px"} ${last ? `${round} ${round}` : "0px 0px"}`;
  if (s.top !== `${top}px`) s.top = `${top}px`;
  if (s.borderRadius !== corners) s.borderRadius = corners;
}
function gone({ canvas }: Picture): void { canvas.remove(); canvas.width = 0; }
