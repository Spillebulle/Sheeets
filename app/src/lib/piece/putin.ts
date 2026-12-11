// A patch (`patch.ts`) put into the drawing laid out in the document: its
// changed bars, the glyphs it lacks and the systems put in whole.  Apart from
// `Page.svelte` so that it can be checked against a drawing laid out whole.

import type { Patch } from "./patch";

/** The drawing laid out in `el` (its glyphs named `name` where the drawing
 *  names them `was`) made into what `p` says.  False, and nothing touched,
 *  where that cannot be done for certain. */
export function putIn(el: Element, p: Patch, was: string, name: string): boolean {
  const doc = el.ownerDocument;
  const runs = p.systems ?? [];
  const systems = runs.length ? [...el.querySelectorAll("g.system")] : [];
  if (runs.length && (systems.length !== p.had || systems.some((s) => s.parentNode !== systems[0].parentNode))) return false;
  const bars = new Map<string, Element>(), twice = new Set<string>();
  for (const bar of el.querySelectorAll("g.measure")) { if (bars.has(bar.id)) twice.add(bar.id); bars.set(bar.id, bar); }
  const defs = el.querySelector("defs");
  if ((p.glyphs.length && !defs) || p.bars.some((b) => !bars.has(b.id) || twice.has(b.id))) return false;
  const holder = doc.createElement("div");
  const named = (t: string) => t.replaceAll(was, name);
  // (each run of systems in a group of its own, to be told apart; the group itself is not put in)
  holder.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"><defs>${p.glyphs.map(named).join("")}</defs>` +
    `${p.bars.map((b) => named(b.text)).join("")}${runs.map((r) => `<g>${named(r.text)}</g>`).join("")}</svg>`;
  const made = [...holder.querySelectorAll(":scope > svg > g.measure")];
  if (made.length !== p.bars.length || made.some((bar, k) => bar.id !== p.bars[k].id)) return false;
  const groups = [...holder.querySelectorAll(":scope > svg > g:not(.measure)")];
  if (groups.length !== runs.length || groups.some((g, k) => g.querySelectorAll(":scope > g.system").length !== runs[k].count)) return false;
  if (p.glyphs.length) defs!.append(...holder.querySelectorAll(":scope > svg > defs > *"));
  made.forEach((bar, k) => bars.get(p.bars[k].id)!.replaceWith(bar));
  // A run's systems out, each with what stands after it before the next
  // system (the last system alone), and the new ones in where they stood.
  runs.forEach((r, k) => {
    const first = systems[r.from] ?? null, last = systems[r.to - 1] ?? null;
    const parent = (first ?? last)!.parentNode!;
    const before = r.to < systems.length ? systems[r.to] : last!.nextSibling;
    for (let node: ChildNode | null = r.from < r.to ? first : null; node && node !== before;) { const next: ChildNode | null = node.nextSibling; node.remove(); node = next; }
    const piece = doc.createDocumentFragment();
    piece.append(...groups[k].childNodes);
    parent.insertBefore(piece, before);
  });
  return true;
}
