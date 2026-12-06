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
// Where anything else differs it is not tried, and the page is laid out whole
// as before: the frame round the bars (systems, what is printed over and
// under, every attribute of the drawing), a glyph drawn differently, the bars
// there are or their order, a bar named twice, a bar that cannot be told
// apart, or more than half the bars changed.
//
// Pure: strings in, a decision out.  `Page.svelte` puts it into the document.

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

export function splitBars(svg: string): Split | null {
  const bars: Split["bars"] = [];
  let frame = "", from = 0;
  BAR.lastIndex = 0;
  for (let m = BAR.exec(svg); m; m = BAR.exec(svg)) {
    const id = /\bid="([^"]+)"/.exec(m[0])?.[1];
    if (!id || m[0].endsWith("/>")) return null;
    // Its end: the </g> that closes it, counting the groups inside it.
    let depth = 1, end = -1;
    TAG.lastIndex = m.index + m[0].length;
    for (let t = TAG.exec(svg); t; t = TAG.exec(svg)) {
      if (t[2]) continue;                                     // <g ... /> opens and closes
      depth += t[1] ? -1 : 1;
      if (depth === 0) { end = t.index + t[0].length; break; }
    }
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
 *  afresh at every drawing as none. */
export function compared(svg: string, id: string): string {
  return svg.replaceAll(id, "\u0001")
    .replace(/ id="([^"]*)"/g, (all, name: string) => (/^(?:[mn]-|E[0-9A-F]+-\u0001$)/.test(name) ? all : ' id=""'))
    .replace(/class="((?:system|page)MilestoneEnd) [^"]*"/g, 'class="$1"');
}

/** What to put in to make the drawing `was` into `now`: the bars that
 *  changed, by id, and the glyphs `was` lacks, all as `now` draws them and
 *  named as `was` names its glyphs; null where the page is laid out whole. */
export type Patch = { bars: { id: string; text: string }[]; glyphs: string[] };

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
  const x = splitBars(p.rest), y = splitBars(q.rest);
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
