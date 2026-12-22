// A drawn page put right in place instead of laid out again (Task 21).
//
// A note written changes a bar or two of a page, but the page comes back from
// the editor whole, and putting a whole drawing into the document was most of
// a write on this thread: parse 63-79 ms and style 117-158 ms for 5,500
// elements at x6 on the PC.  So where the new drawing is the old one with
// some bars different, only those bars are put in.
//
// Verovio names what the editor does not (systems, staves, layers, stems,
// beams, barlines) afresh at every drawing, and nothing refers to those names
// (only glyphs are referred to): they are left out of the comparison, and a
// bar put in keeps its own.  A glyph the new drawing uses and the old one did
// not is added to the old one's.
//
// Where anything else differs the patch by bars is not tried: the frame
// round the bars (systems, what is printed over and under, every attribute
// of the drawing), the bars there are or their order, a bar named twice, a
// bar that cannot be told apart, or more than half the bars changed.
//
// Then a patch by systems is tried (2026-12-11): a write gives its bar room,
// and from that bar's line on the engraver breaks the lines again, so the
// first write after an undo never had the frame of the page shown (NOTES.md,
// "Writes that re-break the lines, patched by systems").  What is round the
// systems must be the same; systems drawn alike but for their bars are kept
// (their changed bars put in) and the others are put in whole, unless that
// is most of the page.  A glyph drawn differently refuses both.
//
// Pure: strings in, a decision out.  `putin.ts` puts it into the document.

/** A drawing's own name (Verovio names its glyphs after it), or null. */
export function drawingId(svg: string): string | null {
  return /<svg[^>]*\sid="([^"]+)"/.exec(svg)?.[1] ?? null;
}

/** A drawing split at its bars: the text round them, with a mark where each
 *  bar stood, and each bar's own text, in order.  Null where its bars cannot
 *  be told apart for certain. */
export type Split = { frame: string; bars: { id: string; text: string }[] };

const BAR = /<g\b[^>]*\bclass="measure"[^>]*>/g;
const TAG = /<(\/?)g\b[^>]*?(\/?)>/g;

/** Where the group opened by the tag ending at `from` is closed: the end of
 *  its </g>, counting the groups inside it; -1 where it is not. */
export function closing(svg: string, from: number): number {
  let depth = 1;
  TAG.lastIndex = from;
  for (let t = TAG.exec(svg); t; t = TAG.exec(svg)) {
    if (t[2]) continue;                                       // <g ... /> opens and closes
    depth += t[1] ? -1 : 1;
    if (depth === 0) return t.index + t[0].length;
  }
  return -1;
}

export function splitBars(svg: string): Split | null {
  const bars: Split["bars"] = [];
  let frame = "", from = 0;
  BAR.lastIndex = 0;
  for (let m = BAR.exec(svg); m; m = BAR.exec(svg)) {
    const id = /\bid="([^"]+)"/.exec(m[0])?.[1];
    if (!id || m[0].endsWith("/>")) return null;
    // Its end: the </g> that closes it, counting the groups inside it.
    const end = closing(svg, m.index + m[0].length);
    if (end < 0) return null;
    const inner = svg.slice(m.index + m[0].length, end);
    BAR.lastIndex = 0;
    if (BAR.test(inner)) return null;                         // a bar inside a bar
    frame += svg.slice(from, m.index) + `\u0000${bars.length}\u0000`;
    bars.push({ id, text: svg.slice(m.index, end) });
    from = end;
    BAR.lastIndex = end;
  }
  frame += svg.slice(from);
  return bars.length ? { frame, bars } : null;
}

/** A drawing cut at its systems: the text before the first and after the
 *  last, and each system with what stands after it before the next (an
 *  empty marker, the line end); the last system alone.  Null where it has
 *  none or the last is not closed.  Whether a piece is whole by itself is
 *  asked only of the pieces put in or taken out (`whole`): asked of every
 *  piece, it doubled what a refused patch cost. */
export type Systems = { head: string; systems: string[]; tail: string };

const SYSTEM = /<g\b[^>]*\bclass="system"[^>]*>/g;
const OPENS = /<(\/?)(g|text|svg)\b[^>]*?(\/?)>/g;

/** Whether a piece of a drawing is whole by itself: every group and text it
 *  opens closed in it, none closed that it did not open, no `<svg>` and no
 *  other system than the one it begins with. */
export function whole(piece: string): boolean {
  SYSTEM.lastIndex = 1;
  if (SYSTEM.test(piece)) return false;
  const open: string[] = [];
  OPENS.lastIndex = 0;
  for (let t = OPENS.exec(piece); t; t = OPENS.exec(piece)) {
    if (t[2] === "svg") return false;
    if (t[3]) continue;
    if (!t[1]) open.push(t[2]);
    else if (open.pop() !== t[2]) return false;
  }
  return open.length === 0;
}

export function splitSystems(svg: string): Systems | null {
  const starts: number[] = [];
  SYSTEM.lastIndex = 0;
  for (let m = SYSTEM.exec(svg); m; m = SYSTEM.exec(svg)) {
    if (m[0].endsWith("/>")) return null;
    starts.push(m.index);
  }
  if (!starts.length) return null;
  const last = starts.at(-1)!;
  const end = closing(svg, svg.indexOf(">", last) + 1);
  if (end < 0) return null;
  const systems = starts.map((at, k) => svg.slice(at, k + 1 < starts.length ? starts[k + 1] : end));
  return { head: svg.slice(0, starts[0]), systems, tail: svg.slice(end) };
}

/** The share of a page's elements at most that are put in by systems.  The
 *  rest of the page is not parsed again, but the browser styles and lays out
 *  the whole drawing again after any change to it, so past this a patch is
 *  no cheaper than laying the page out whole (measured: NOTES.md, "Writes
 *  that re-break the lines, patched by systems"). */
export const SYSTEMS_AT_MOST = 0.75;

/** The glyphs a drawing defines, by name, and its text with them taken out;
 *  null where its definitions are not all glyphs. */
export function glyphsOf(svg: string): { glyphs: Map<string, string>; rest: string } | null {
  const open = svg.indexOf("<defs>"), close = svg.indexOf("</defs>");
  if (open < 0 && close < 0) return { glyphs: new Map(), rest: svg };
  if (open < 0 || close < open) return null;
  const inside = svg.slice(open + 6, close), glyphs = new Map<string, string>();
  const one = /\s*(<g id="([^"]+)">(?:(?!<g\b)[\s\S])*?<\/g>)/y;
  let at = 0;
  for (let m = one.exec(inside); m; m = one.exec(inside)) { glyphs.set(m[2], m[1]); at = one.lastIndex; }
  if (inside.slice(at).trim()) return null;
  return { glyphs, rest: svg.slice(0, open) + "<defs></defs>" + svg.slice(close + 7) };
}

/** A drawing as compared: its own name as one mark, the names Verovio gives
 *  afresh at every drawing as none, and without the engraver's `<desc>`,
 *  which draws nothing and says which build drew it: the server's Verovio
 *  writes "6.4.1[undefined]", the device's "6.4.1-fbe8f46", and a page shown
 *  from one and a write's page from the other were never patched (measured
 *  in Edge on the stress part, 2026-12-11). */
export function compared(svg: string, id: string): string {
  return svg.replace(/<desc>[^<]*<\/desc>/, "<desc></desc>").replaceAll(id, "\u0001")
    .replace(/ id="([^"]*)"/g, (all, name: string) => (/^(?:[mn]-|E[0-9A-F]+-\u0001$)/.test(name) ? all : ' id=""'))
    .replace(/class="((?:system|page)MilestoneEnd) [^"]*"/g, 'class="$1"');
}

/** Where every y a piece of a drawing holds is read and moved by `dy`: the
 *  attributes that hold one, and those that hold none.  An attribute in
 *  neither list, a `<g>` or `<svg>` moved as a whole (`transform`), or a
 *  path drawn in a way not read here, and the piece is not moved
 *  (`shifted` is null): Verovio 6.4.1 writes staff lines, stems and bar
 *  lines as `M x y L x y` paths, glyphs as `<use transform="translate(x, y)
 *  scale(a, b)">`, text at `x`/`y` and the hidden placeholders as ellipses;
 *  the server writes where the five lines of a staff drawn with one stood
 *  as `data-span="top bottom"` (`render.off_the_page`). */
const YS = new Set(["y", "cy", "y1", "y2"]);
const NO_Y = new Set(["class", "id", "xlink:href", "href", "x", "cx", "x1", "x2", "dx", "dy", "rx", "ry", "width", "height",
  "stroke-width", "stroke", "fill", "color", "font-size", "font-family", "font-style", "font-weight", "text-anchor",
  "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-opacity", "fill-opacity", "opacity", "visibility",
  "xml:space", "data-n", "data-id", "data-related", "lang", "xml:lang"]);
const NUMBER = /^-?(?:\d+\.?\d*|\.\d+)$/;
const PLACING = ["d", "points", "transform", "data-span"];
/** An attribute in neither list. */
const UNKNOWN = new RegExp(String.raw`\s(?!(?:${[...YS, ...NO_Y, ...PLACING].join("|")})="|style="fill-rule:evenodd")[\w:-]+="`);
/** A head the desk draws itself (`render.with_odd_heads`, a triangle): an outline in units of its own, put
 *  where it stands by its transform, which alone is moved. */
const OUTLINE = String.raw`d="[^"]*"(?: style="fill-rule:evenodd")? transform`;
const OUTLINES = new RegExp(String.raw`\s${OUTLINE}="translate\([^"]*\) scale\([^"]*\)"`, "g");
/** A translate on a group or on anything that holds places of its own: they would be moved twice. */
const TWICE = /<(?:g|svg)\b[^>]*\stransform="|<[^>]*\stransform="[^>]*\s(?:d|points|x|y|cx|cy|y1|y2|data-span)="|<[^>]*\s(?:d|points|x|y|cx|cy|y1|y2|data-span)="[^>]*\stransform="/;
/** Text between tags that looks like an attribute: never in a drawing, and it would be read as one. */
const LOOKS = />[^<]*="/;
const PLACED = new RegExp(String.raw`\s(${OUTLINE}|y|cy|y1|y2|d|points|transform|data-span)="([^"]*)"`, "g");
const LINE = /^M(-?\d+) (-?\d+) L(-?\d+) (-?\d+)$/;

/** A number moved by `dy` (a whole number), written with as many decimals as it had. */
function plus(v: string, dy: number): string {
  const dot = v.indexOf(".");
  if (dot < 0) return String(Number(v) + dy);
  const r = (Number(v) + dy).toFixed(v.length - dot - 1);
  return /^-0\.?0*$/.test(r) ? r.slice(1) : r;
}

/** A path's `d` with every absolute y moved; null where it is not read. */
function pathMoved(d: string, dy: number): string | null {
  const line = LINE.exec(d);                                  // (a staff line, stem or bar line: nearly all)
  if (line) return `M${line[1]} ${Number(line[2]) + dy} L${line[3]} ${Number(line[4]) + dy}`;
  let cmd = "", k = 0, first = true, bad = false;
  const out = d.replace(/[A-Za-z]|-?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?/g, (t) => {
    if (/[A-Za-z]/.test(t)) {
      if (!"MLCSQTHVZmlcsqthvz".includes(t)) bad = true;
      first = cmd === ""; cmd = t; k = 0; return t;
    }
    if (/[eE]/.test(t) || !cmd) { bad = true; return t; }
    const at = k++;
    // (a path's first `m` moves to where it says; every other small letter is from where the pen is)
    const y = "MLCSQT".includes(cmd) ? at % 2 === 1 : cmd === "V" ? true : cmd === "m" && first ? at === 1 : false;
    return y ? plus(t, dy) : t;
  });
  return bad ? null : out;
}

/** One attribute that holds a y, moved; null where it is not read. */
function placed(name: string, v: string, dy: number): string | null {
  switch (name) {
    case "d": return pathMoved(v, dy);
    case "transform": {
      const m = /^translate\((-?[\d.]+)(,\s*|\s+)(-?[\d.]+)\)(\s+scale\([-\d., ]+\))?$/.exec(v);
      return m && NUMBER.test(m[3]) ? `translate(${m[1]}${m[2]}${plus(m[3], dy)})${m[4] ?? ""}` : null;
    }
    case "points": {
      const n = v.trim().split(/[\s,]+/);
      return n.length % 2 || !n.every((t) => NUMBER.test(t)) ? null : v.replace(/-?(?:\d*\.\d+|\d+\.?)/g, ((k) => (t: string) => (k++ % 2 ? plus(t, dy) : t))(0));
    }
    case "data-span": { const n = v.split(" "); return n.every((t) => NUMBER.test(t)) ? n.map((t) => plus(t, dy)).join(" ") : null; }
    default: return NUMBER.test(v) ? plus(v, dy) : null;    // y, cy, y1, y2
  }
}

/** A piece of a drawing with every y it holds moved down by `dy` (a whole
 *  number of units); null where anything in it is not read for certain.
 *  (Checked first by three searches over the whole piece, and only the
 *  attributes that hold a y gone through one by one: going through every
 *  tag and attribute cost a page moved 80 ms of `patchOf` at x6, 2026-12-11.) */
export function shifted(text: string, dy: number): string | null {
  if (!dy) return text;
  if (!Number.isInteger(dy) || UNKNOWN.test(text) || TWICE.test(text.replace(OUTLINES, "")) || LOOKS.test(text)) return null;
  let bad = false;
  const out = text.replace(PLACED, (all, name: string, v: string) => {
    const w = bad ? null : placed(name.startsWith("d=") ? "transform" : name, v, dy);
    if (w === null) { bad = true; return all; }
    return `${all[0]}${name}="${w}"`;
  });
  return bad ? null : out;
}

/** What to put in to make the drawing `was` into `now`: the bars that
 *  changed, by id, and the glyphs `was` lacks, all as `now` draws them and
 *  named as `was` names its glyphs; null where the page is laid out whole. */
export type Patch = {
  bars: { id: string; text: string }[]; glyphs: string[];
  /** Systems put in whole, where the lines were broken again: the drawing's
   *  systems `from` up to `to` (counting from 0, `to` not included) made
   *  into `text`, which holds `count` systems.  Only on a patch by systems. */
  systems?: { from: number; to: number; count: number; text: string }[];
  /** How many systems the drawing had: a patch by systems is for that drawing only. */
  had?: number;
  /** Systems kept that the new drawing draws lower by `by` units (higher where
   *  it is less than 0), counting from 0 in the old drawing: moved as they
   *  are (`putin.ts`), not put in again; `head`, where what stands in it
   *  before its first bar is drawn otherwise (the hidden placeholders where a
   *  line was given: a write's page gives none from the line written into
   *  on), as the new drawing draws it.  Only on a patch by systems. */
  moved?: { system: number; by: number; head?: string }[];
};

/** Patches worked out where the drawing was made: a page put together here from
 *  the one before it (`line.ts`) need not be compared with it to say what is new. */
let told: { was: string; now: string; patch: Patch }[] = [];
export function tell(was: string, now: string, patch: Patch): void { told = [...told, { was, now, patch }].slice(-4); }

export function patchOf(was: string, now: string): Patch | null {
  const known = told.find((t) => t.now === now && t.was === was);
  return known ? known.patch : comparedPatch(was, now);
}

/** `patchOf` by the two drawings alone. */
export function comparedPatch(was: string, now: string): Patch | null {
  const a = drawingId(was), b = drawingId(now);
  if (!a || !b) return null;
  const p = glyphsOf(compared(was, a)), q = glyphsOf(compared(now, b));
  if (!p || !q) return null;
  const glyphs: string[] = [];
  for (const [name, text] of q.glyphs) {
    const had = p.glyphs.get(name);
    if (had === undefined) glyphs.push(text.replaceAll("\u0001", a));
    else if (had !== text) return null;
  }
  // (each drawing cut at its bars once, for both: the systems are compared on
  // that cut, which halved what a refused patch by systems cost)
  const x = splitBars(p.rest), y = splitBars(q.rest);
  if (!x || !y) return null;
  return byBars(x, y, now, a, b, glyphs) ?? bySystems(x, y, now, a, b, glyphs);
}

/** Only bars put in: the frame round them the same, the same bars in the
 *  same order, and at most half of them changed (the first choice). */
function byBars(x: Split, y: Split, now: string, a: string, b: string, glyphs: string[]): Patch | null {
  if (x.frame !== y.frame || x.bars.length !== y.bars.length) return null;
  const ids = new Set<string>(), changed: number[] = [];
  for (let k = 0; k < x.bars.length; k++) {
    const r = x.bars[k], t = y.bars[k];
    if (r.id !== t.id || ids.has(t.id)) return null;
    ids.add(t.id);
    if (r.text !== t.text) changed.push(k);
  }
  if (changed.length > Math.max(2, x.bars.length / 2)) return null;
  if (!changed.length) return { bars: [], glyphs };
  // The bars as `now` draws them, with the names it gave them.
  const drawn = splitBars(now);
  if (!drawn || drawn.bars.length !== y.bars.length) return null;
  return { bars: changed.map((k) => ({ id: drawn.bars[k].id, text: drawn.bars[k].text.replaceAll(b, a) })), glyphs };
}

/** A drawing's frame with each bar's mark naming the bar: two systems whose
 *  pieces of it are the same are drawn alike but for what is in their bars. */
const framed = (s: Split) => s.frame.replace(/\u0000(\d+)\u0000/g, (_, k: string) => `\u0000${s.bars[Number(k)].id}\u0000`);
const barsOf = (piece: string) => [...piece.matchAll(/\u0000([^\u0000]+)\u0000/g)].map((m) => m[1]);

const elements = (text: string) => (text.match(/<[a-zA-Z]/g) ?? []).length;

/** Where the first line of a bar's staff begins. */
const lineAt = (bar: string | undefined) => (bar ? /<path d="M(-?\d+) (-?\d+) L/.exec(bar) : null);

/** How a system of the old drawing (its piece of the frame, `old`) is drawn
 *  as `now` but for its bars: how far down it was moved, and whether its
 *  head is drawn otherwise; null where it is not drawn alike.  A write that
 *  makes its line taller or shorter (a note under or over the staff) moves
 *  every other line of a page whose lines are spread over its height (the
 *  device's own, `justifyVertically`), each by its own few units, and every
 *  such system used to be put in again (NOTES.md, "Systems that only moved,
 *  kept and moved").  Measured from the first line of its first bar: the
 *  same bar must begin it, at the same x, and the rest of the piece must be
 *  the old one moved by as much. */
function movedBy(old: string, now: string, was: Map<string, string>, is: Map<string, string>): Alike | null {
  // (measured even where the pieces are the same, as a system's piece of the frame may hold no place at
  // all; where it cannot be, the same pieces are drawn alike and their bars, if they moved, put in)
  const otherwise = old === now ? { by: 0, head: false } : null;
  const p = headOf(old), q = headOf(now);
  if (!p || !q || p.first !== q.first || p.open !== q.open) return otherwise;
  const a = lineAt(was.get(p.first)), b = lineAt(is.get(p.first));
  if (!a || !b || a[1] !== b[1]) return otherwise;
  const by = Number(b[2]) - Number(a[2]);
  if (shifted(p.rest, by) !== q.rest) return otherwise;
  const head = shifted(p.head, by) !== q.head;
  return head && !whole(q.head) ? null : { by, head };
}

/** How a system of the new drawing is drawn like one of the old: moved by
 *  `by`, and with another head (what stands in it before its first bar). */
type Alike = { by: number; head: boolean };

/** A system's piece cut at its first bar: its opening tag, what stands
 *  before the first bar (the head: the hidden placeholders where a line or
 *  page was given, and the part's name), that bar's name, and the rest. */
function headOf(piece: string): { open: string; head: string; first: string; rest: string } | null {
  const close = piece.indexOf(">") + 1, mark = /\u0000([^\u0000]+)\u0000/.exec(piece);
  if (!close || !mark) return null;
  return { open: piece.slice(0, close), head: piece.slice(close, mark.index), first: mark[1], rest: piece.slice(mark.index) };
}

/** Where a write broke the lines again (a bar written into is given room,
 *  and the engraver breaks the lines from that bar's line on): what is
 *  round the systems the same, systems drawn alike but for their bars kept
 *  (their changed bars put in), and the others put in whole.  Systems are
 *  paired by place from the top and from the bottom; where the pages have
 *  another count of systems, all between those pairs are put in. */
function bySystems(x: Split, y: Split, now: string, a: string, b: string, glyphs: string[]): Patch | null {
  const fx = splitSystems(framed(x)), fy = splitSystems(framed(y));
  if (!fx || !fy || fx.head !== fy.head || fx.tail !== fy.tail) return null;
  // Every bar of each drawing named once.
  const was = new Map(x.bars.map((bar) => [bar.id, bar.text])), is = new Map(y.bars.map((bar) => [bar.id, bar.text]));
  if (was.size !== x.bars.length || is.size !== y.bars.length) return null;
  const n = fx.systems.length, m = fy.systems.length;
  // How system k of the old drawing is drawn as system j of the new but for
  // its bars (moved, another head), null where it is not (asked once a pair).
  const asked = new Map<number, Alike | null>();
  const alike = (k: number, j: number): Alike | null => {
    const key = k * 4096 + j;
    if (!asked.has(key)) asked.set(key, movedBy(fx.systems[k], fy.systems[j], was, is));
    return asked.get(key)!;
  };
  const same = (k: number, j: number) => alike(k, j) !== null;
  let lead = 0, trail = 0;
  while (lead < Math.min(n, m) && same(lead, lead)) lead++;
  while (trail < Math.min(n, m) - lead && same(n - 1 - trail, m - 1 - trail)) trail++;
  // Pairs of systems drawn alike, [old, new]; runs put in whole: old `from` up to `to`, new `at` and `count` after it.
  const pairs: [number, number][] = [], runs: { from: number; to: number; at: number; count: number }[] = [];
  for (let k = 0; k < lead; k++) pairs.push([k, k]);
  if (n === m) {
    for (let k = lead; k < n - trail; k++) {
      if (same(k, k)) pairs.push([k, k]);
      else if (runs.at(-1)?.to === k) { runs.at(-1)!.to++; runs.at(-1)!.count++; }
      else runs.push({ from: k, to: k + 1, at: k, count: 1 });
    }
  } else runs.push({ from: lead, to: n - trail, at: lead, count: m - trail - lead });
  for (let k = 0; k < trail; k++) pairs.push([n - trail + k, m - trail + k]);
  if (!runs.length && pairs.every(([k, j]) => { const s = alike(k, j)!; return !s.by && !s.head; })) return null;   // drawn alike throughout: for the bars to say
  const size = (piece: string) => elements(piece) + barsOf(piece).reduce((sum, id) => sum + elements(is.get(id)!), 0);
  const put = runs.reduce((sum, r) => sum + fy.systems.slice(r.at, r.at + r.count).reduce((t, piece) => t + size(piece), 0), 0);
  const all = elements(fy.head) + elements(fy.tail) + fy.systems.reduce((t, piece) => t + size(piece), 0);
  if (put > SYSTEMS_AT_MOST * all) return null;
  // What is taken out and put in whole by itself (a bar is: it was cut at its own end).
  if (!runs.every((r) => fy.systems.slice(r.at, r.at + r.count).every(whole) && fx.systems.slice(r.from, r.to).every(whole))) return null;
  const raw = splitSystems(now);
  if (!raw || raw.systems.length !== m) return null;
  const changed: Patch["bars"] = [], moved: NonNullable<Patch["moved"]> = [];
  for (const [k, j] of pairs) {
    const { by, head } = alike(k, j)!;
    if (by || head) {
      const opened = raw.systems[j].indexOf(">") + 1;
      BAR.lastIndex = opened;
      const bar = BAR.exec(raw.systems[j]);
      if (!bar) return null;
      moved.push({ system: k, by, ...(head ? { head: raw.systems[j].slice(opened, bar.index).replaceAll(b, a) } : {}) });
    }
    const which = barsOf(fy.systems[j]).flatMap((id, i) => ((by ? shifted(was.get(id)!, by) : was.get(id)) === is.get(id) ? [] : [i]));
    if (!which.length) continue;
    const drawn = splitBars(raw.systems[j]);
    if (!drawn || drawn.bars.length !== barsOf(fy.systems[j]).length) return null;
    for (const i of which) changed.push({ id: drawn.bars[i].id, text: drawn.bars[i].text.replaceAll(b, a) });
  }
  return {
    bars: changed, glyphs, had: n, ...(moved.length ? { moved } : {}),
    systems: runs.map((r) => ({ from: r.from, to: r.to, count: r.count, text: raw.systems.slice(r.at, r.at + r.count).join("").replaceAll(b, a) })),
  };
}
