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
function closing(svg: string, from: number): number {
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
};

export function patchOf(was: string, now: string): Patch | null {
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
  return byBars(p.rest, q.rest, now, a, b, glyphs) ?? bySystems(p.rest, q.rest, now, a, b, glyphs);
}

/** Only bars put in: the frame round them the same, the same bars in the
 *  same order, and at most half of them changed (the first choice). */
function byBars(x0: string, y0: string, now: string, a: string, b: string, glyphs: string[]): Patch | null {
  const x = splitBars(x0), y = splitBars(y0);
  if (!x || !y || x.frame !== y.frame || x.bars.length !== y.bars.length) return null;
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

/** A system cut at its bars; a system with no bars is all frame. */
const barsIn = (system: string): Split | null => splitBars(system) ?? (BAR.lastIndex = 0, BAR.test(system) ? null : { frame: system, bars: [] });

/** Two systems drawn alike but for what is in their bars: the same frame
 *  and the same bars in the same order. */
const alike = (r: Split, t: Split) => r.frame === t.frame && r.bars.length === t.bars.length && r.bars.every((bar, k) => bar.id === t.bars[k].id);

const elements = (text: string) => (text.match(/<[a-zA-Z]/g) ?? []).length;

/** Where a write broke the lines again (a bar written into is given room,
 *  and the engraver breaks the lines from that bar's line on): what is
 *  round the systems the same, systems drawn alike but for their bars kept
 *  (their changed bars put in), and the others put in whole.  Systems are
 *  paired by place from the top and from the bottom; where the pages have
 *  another count of systems, all between those pairs are put in. */
function bySystems(x0: string, y0: string, now: string, a: string, b: string, glyphs: string[]): Patch | null {
  const x = splitSystems(x0), y = splitSystems(y0);
  if (!x || !y || x.head !== y.head || x.tail !== y.tail) return null;
  const n = x.systems.length, m = y.systems.length;
  // Each system cut at its bars only where it is not the same text.
  const cut = new Map<string, Split | null>();
  const bars = (s: string) => { if (!cut.has(s)) cut.set(s, barsIn(s)); return cut.get(s)!; };
  const same = (k: number, j: number) => {
    const r = x.systems[k], t = y.systems[j];
    if (r === t) return true;
    const u = bars(r), v = bars(t);
    return !!u && !!v && alike(u, v);
  };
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
  if (!runs.length) return null;                               // drawn alike throughout: for the bars to say
  const put = runs.map((r) => y.systems.slice(r.at, r.at + r.count).join(""));
  if (put.reduce((sum, text) => sum + elements(text), 0) > SYSTEMS_AT_MOST * elements(y0)) return null;
  // What is taken out and put in whole by itself, and every bar of the new drawing named once.
  if (!runs.every((r) => y.systems.slice(r.at, r.at + r.count).every(whole) && x.systems.slice(r.from, r.to).every(whole))) return null;
  const ids = new Set<string>();
  BAR.lastIndex = 0;
  for (let found = BAR.exec(y0); found; found = BAR.exec(y0)) {
    const id = /\bid="([^"]+)"/.exec(found[0])?.[1];
    if (!id || ids.has(id)) return null;
    ids.add(id);
  }
  const raw = splitSystems(now);
  if (!raw || raw.systems.length !== m) return null;
  const changed: Patch["bars"] = [];
  for (const [k, j] of pairs) {
    if (x.systems[k] === y.systems[j]) continue;
    const r = bars(x.systems[k])!, t = bars(y.systems[j])!;
    const which = t.bars.flatMap((bar, i) => (bar.text === r.bars[i].text ? [] : [i]));
    const drawn = which.length ? barsIn(raw.systems[j]) : null;
    if (which.length && (!drawn || drawn.bars.length !== t.bars.length)) return null;
    for (const i of which) changed.push({ id: drawn!.bars[i].id, text: drawn!.bars[i].text.replaceAll(b, a) });
  }
  return {
    bars: changed, glyphs, had: n,
    systems: runs.map((r) => ({ from: r.from, to: r.to, count: r.count, text: raw.systems.slice(r.at, r.at + r.count).join("").replaceAll(b, a) })),
  };
}
