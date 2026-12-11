// A Verovio page cut at its systems, so that the desk's page can be put into
// the document a system at a time behind Play instead of in one long task.
// On the tablet the whole page was a 160 ms task (its parse 87) and a 179 ms
// frame (style 93, layout 47) a second after a piece opened (2026-12-11).
//
// The systems are siblings in the page's margin group, and what stands
// between two of them (a section's or an ending's empty marker) belongs with
// the system before.  A cut is used only where every piece but the last is
// whole by itself: its groups and texts closed inside it and no `<svg>` in it.
// The last piece carries the page's end (the margin group and both `<svg>`s
// closed), so the head and the last piece make a whole drawing by themselves,
// and each earlier piece is put in before the last system, in order.

const SYSTEM = /<g\b[^>]*\bclass="system"/g;

export type InParts = {
  /** The head of the drawing and its last system with the end: a whole drawing. */
  first: string;
  /** The systems before the last, each with what stands after it, in order. */
  rest: string[];
  /** How many bars (`g.measure`) the whole drawing has: what the built page is checked against. */
  measures: number;
};

const count = (text: string, re: RegExp) => (text.match(re) ?? []).length;

/** Groups (or texts) a piece opens and leaves open: `<g …/>` closes itself
 *  (Verovio writes its empty markers so). */
const open = (piece: string, tag: string) =>
  count(piece, new RegExp(`<${tag}\\b[^>]*>`, "g")) - count(piece, new RegExp(`<${tag}\\b[^>]*/>`, "g")) - count(piece, new RegExp(`</${tag}>`, "g"));

/** Whether a piece is whole by itself: everything it opens is closed in it. */
function whole(piece: string): boolean {
  return open(piece, "g") === 0 && open(piece, "text") === 0 && !/<\/?svg\b/.test(piece);
}

/** The drawing cut at its systems, or null where it has fewer than `least`
 *  or a piece is not whole by itself (then it is put in in one go). */
export function inParts(svg: string, least = 3): InParts | null {
  const starts = [...svg.matchAll(SYSTEM)].map((m) => m.index!);
  if (starts.length < least) return null;
  const rest: string[] = [];
  for (let k = 0; k + 1 < starts.length; k++) {
    const piece = svg.slice(starts[k], starts[k + 1]);
    if (!whole(piece)) return null;
    rest.push(piece);
  }
  return { first: svg.slice(0, starts[0]) + svg.slice(starts.at(-1)!), rest, measures: count(svg, /<g\b[^>]*\bclass="measure"/g) };
}
