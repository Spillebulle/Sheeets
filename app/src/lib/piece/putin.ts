// A patch (`patch.ts`) put into the drawing laid out in the document: its
// changed bars, the glyphs it lacks, the systems put in whole and the systems
// moved.  Apart from `Page.svelte` so that it can be checked against a
// drawing laid out whole.

import { shifted, type Patch } from "./patch";

/** How far a system laid out is moved down from where its text puts it: a
 *  system moved by a patch keeps the places it was put in with and is moved
 *  as a whole (`translate(0 by)`, nothing else); null where it holds a
 *  transform of anyone else's. */
function movedOf(system: Element): number | null {
  const t = system.getAttribute("transform");
  if (t === null) return 0;
  const m = /^translate\(0 (-?\d+(?:\.\d+)?)\)$/.exec(t);
  return m ? Number(m[1]) : null;
}

/** The drawing laid out in `el` (its glyphs named `name` where the drawing
 *  names them `was`) made into what `p` says.  False, and nothing touched,
 *  where that cannot be done for certain.  What is returned turns the drawing
 *  back into what it was, and, called again, into what `p` made of it: the
 *  bars and systems taken out are kept, so neither reads or compares a page. */
export function putIn(el: Element, p: Patch, was: string, name: string): (() => void) | false {
  const doc = el.ownerDocument;
  const runs = p.systems ?? [], moves = p.moved ?? [];
  const systems = runs.length || moves.length ? [...el.querySelectorAll("g.system")] : [];
  if ((runs.length || moves.length) && (systems.length !== p.had || systems.some((s) => s.parentNode !== systems[0].parentNode))) return false;
  const bars = new Map<string, Element>(), twice = new Set<string>();
  for (const bar of el.querySelectorAll("g.measure")) { if (bars.has(bar.id)) twice.add(bar.id); bars.set(bar.id, bar); }
  const defs = el.querySelector("defs");
  if ((p.glyphs.length && !defs) || p.bars.some((b) => !bars.has(b.id) || twice.has(b.id))) return false;
  // Where each system moved stands now: as far down as it stood before, and as far again as this patch moves it.
  const by = new Map<Element, number>(), heads: { system: Element; text: string }[] = [];
  for (const { system, by: more, head } of moves) {
    const s = systems[system], had = s ? movedOf(s) : null;
    if (had === null || by.has(s)) return false;
    by.set(s, had + more);
    if (head === undefined) continue;
    // (its head: everything in it before its first bar)
    const text = shifted(head, -(had + more));
    if (!firstBar(s) || text === null) return false;
    heads.push({ system: s, text });
  }
  // A bar put in a system that stands moved is drawn where its text puts it and moved with it: its places
  // taken back by as much (the drawing's text holds the places of a whole layout).
  const texts: string[] = [];
  for (const b of p.bars) {
    const s = bars.get(b.id)!.closest("g.system");
    const at = !s ? 0 : by.has(s) ? by.get(s)! : movedOf(s);
    const text = at === null ? null : shifted(b.text, -at);
    if (text === null) return false;
    texts.push(text);
  }
  const holder = doc.createElement("div");
  const named = (t: string) => t.replaceAll(was, name);
  // (each run of systems in a group of its own, to be told apart; the group itself is not put in)
  holder.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><defs>${p.glyphs.map(named).join("")}</defs>` +
    `${texts.map(named).join("")}${runs.map((r) => `<g>${named(r.text)}</g>`).join("")}${heads.map((h) => `<g>${named(h.text)}</g>`).join("")}</svg>`;
  const made = [...holder.querySelectorAll(":scope > svg > g.measure")];
  if (made.length !== p.bars.length || made.some((bar, k) => bar.id !== p.bars[k].id)) return false;
  const groups = [...holder.querySelectorAll(":scope > svg > g:not(.measure)")];
  if (groups.length !== runs.length + heads.length || groups.some((g, k) => g.querySelectorAll(":scope > g.system").length !== (runs[k]?.count ?? 0))) return false;
  const held = new Map<Node, ChildNode[]>(), stood = new Map([...by.keys()].map((s) => [s, s.getAttribute("transform")] as const));
  const hold = (parent: Node | null) => { if (parent && !held.has(parent)) held.set(parent, [...parent.childNodes]); };
  for (const b of p.bars) hold(bars.get(b.id)!.parentNode);
  for (const h of heads) hold(h.system);
  if (runs.length) hold(systems[0]?.parentNode ?? null);
  if (p.glyphs.length) defs!.append(...holder.querySelectorAll(":scope > svg > defs > *"));
  made.forEach((bar, k) => bars.get(p.bars[k].id)!.replaceWith(bar));
  for (const [s, at] of by) { if (at) s.setAttribute("transform", `translate(0 ${at})`); else s.removeAttribute("transform"); }
  heads.forEach((h, k) => {
    const first = firstBar(h.system)!;                         // (after the bars are put in: it may be one of them)
    while (h.system.firstChild && h.system.firstChild !== first) h.system.firstChild.remove();
    h.system.insertBefore(holderPiece(groups[runs.length + k]), first);
  });
  // A run's systems out, each with what stands after it before the next
  // system (the last system alone), and the new ones in where they stood.
  runs.forEach((r, k) => {
    const first = systems[r.from] ?? null, last = systems[r.to - 1] ?? null;
    const parent = (first ?? last)!.parentNode!;
    const before = r.to < systems.length ? systems[r.to] : last!.nextSibling;
    for (let node: ChildNode | null = r.from < r.to ? first : null; node && node !== before;) { const next: ChildNode | null = node.nextSibling; node.remove(); node = next; }
    parent.insertBefore(holderPiece(groups[k]), before);
  });
  return () => {
    for (const [parent, list] of held) { held.set(parent, [...parent.childNodes]); arrange(parent, list); }
    for (const [s, at] of stood) { stood.set(s, s.getAttribute("transform")); if (at === null) s.removeAttribute("transform"); else s.setAttribute("transform", at); }
  };
}

/** A node's children made these, in this order; one that stays is not touched. */
function arrange(parent: Node, list: ChildNode[]): void {
  const wanted = new Set(list);
  for (const node of [...parent.childNodes]) if (!wanted.has(node)) node.remove();
  let at = parent.firstChild;
  for (const node of list) if (node === at) at = at.nextSibling; else parent.insertBefore(node, at);
}

const firstBar = (system: Element) => [...system.children].find((c) => c.matches("g.measure"));

/** What a group of the holder holds, out of it. */
function holderPiece(group: Element): DocumentFragment {
  const piece = group.ownerDocument.createDocumentFragment();
  piece.append(...group.childNodes);
  return piece;
}
