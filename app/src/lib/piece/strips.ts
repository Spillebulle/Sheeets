// The page laid out as a stack of drawings, one for each line of music, each
// over the whole page and seen through (2026-12-22).
//
// Verovio's page is one `<svg>` of about 4,000 elements.  Chromium goes
// through all of them to paint any of them, and hands the whole over again:
// on the owner's tablet that was 16 ms of painting and 13 of handing over in
// the frame of every press, however little of the page had changed.  An
// `<svg>` that stands in the page by itself is painted by itself: with each
// line of music in one of its own the same frame paints in 2 ms.
//
// Every strip has the page's size, its view box and its margin, so nothing in
// it moves and a line may reach as far up and down as it likes.  The glyphs,
// the heading and all that is no line of music stay in the first drawing,
// which is the one the strips are made from.

/** What of a drawing is over a system: the outer `<svg>`, the inner one, the margin. */
function overOf(system: Element): Element[] | null {
  const margin = system.parentElement, over: Element[] = [];
  for (let el = margin; el; el = el.parentElement) {
    over.unshift(el);
    if (el.tagName.toLowerCase() === "svg" && el.parentElement?.tagName.toLowerCase() !== "svg") return margin === el ? null : over;
  }
  return null;
}

/** What stands in the stack for a system: its strip, or itself in a drawing not cut. */
export const standing = (system: Element): Element => system.closest("svg.strip") ?? system;

/** A clear sheet the size of the page at the bottom of a strip, so that the
 *  strip reaches as far whatever is drawn in it, and begins with the same thing.
 *  Without it a note that was the highest or the first of its line, moved or
 *  taken away, had Chromium work out every layer of the page again: 3 to 7 ms
 *  of the frame of a delete, a length or a dot on the owner's tablet
 *  (2026-12-22).  Nothing is painted for it. */
function sheetOf(system: Element): Element | null {
  const box = overOf(system)![1]?.getAttribute("viewBox")?.trim().split(/[\s,]+/).map(Number);
  if (box?.length !== 4 || box.some((n) => !Number.isFinite(n))) return null;
  const sheet = system.ownerDocument.createElementNS("http://www.w3.org/2000/svg", "rect");
  sheet.setAttribute("class", "sheet");
  ["x", "y", "width", "height"].forEach((name, k) => sheet.setAttribute(name, String(box[k])));
  sheet.setAttribute("style", "fill:transparent;stroke:none;pointer-events:none");
  return sheet;
}

/** A strip like those of a system's drawing, with these nodes in it. */
export function stripOf(system: Element, nodes: Iterable<Node>): Element {
  let at: Element | null = null, out: Element | null = null;
  for (const el of overOf(system)!) {
    const copy = el.cloneNode(false) as Element;
    copy.removeAttribute("id");
    if (at) at.append(copy); else out = copy;
    at = copy;
  }
  const sheet = sheetOf(system);
  if (sheet) at!.append(sheet);
  at!.append(...nodes);
  out!.classList.add("strip");
  return out!;
}

/** Each system of the drawing `el` holds put in a strip of its own, with what
 *  stands between it and the next.  False, and nothing touched, where the
 *  page is not one drawing with its systems side by side. */
export function cut(el: Element): boolean {
  const systems = [...el.querySelectorAll("g.system")], margin = systems[0]?.parentElement;
  if (!margin || el.children.length !== 1 || systems.some((s) => s.parentElement !== margin) || !overOf(systems[0])) return false;
  const pieces = systems.map((s, k) => {
    const nodes: Node[] = [s];
    // (what comes after the last one is the page's, not the line's)
    for (let n = s.nextSibling; k + 1 < systems.length && n && n !== systems[k + 1]; n = n.nextSibling) nodes.push(n);
    return nodes;
  });
  el.append(...pieces.map((nodes) => stripOf(systems[0], nodes)));
  return true;
}
