// A layer mounted ahead and moved aside while another mode shows (Edit's,
// Check's) kept out of the keyboard's way without `inert`: `inert` is
// inherited, and turning it off restyled the whole layer at the mode change
// (Check: 1.8 ms at full PC speed on 1,395 elements, Task 14 review I4; the
// editor: about 15 ms at x6, Task 12), where `aria-hidden` costs nothing.
// A resting layer is `aria-hidden="true"`; focus that Tab brings into one is
// moved on past it, in the direction it was going, never back where it came
// from (Task 14's guard sent it back, which trapped forward Tab).
const FOCUSABLE = "a[href], button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1']), [contenteditable='true']";

const after = (a: Node, b: Node) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

/** The control focus goes to instead of into `layer`: the next one after it
 *  (Tab, or nowhere known it came from), or the one before it when it came
 *  from after it (Shift+Tab), outside every resting layer, round the
 *  document's ends; null where there is none. */
export function pastLayer(layer: Element, from: Element | null): HTMLElement | null {
  const doc = layer.ownerDocument;
  const open = [...doc.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => !el.closest("[aria-hidden='true']") && !layer.contains(el));
  if (!open.length) return null;
  const back = !!from && !layer.contains(from) && after(layer, from);
  if (back) return [...open].reverse().find((el) => after(el, layer)) ?? open[open.length - 1];
  return open.find((el) => after(layer, el)) ?? open[0];
}

/** A `focusin` on a resting layer: the focus moved on past it, or let go where there is nowhere to go. */
export function keepOut(e: FocusEvent, layer: HTMLElement): void {
  const to = pastLayer(layer, e.relatedTarget as Element | null);
  if (to) to.focus({ preventScroll: true });
  else (e.target as HTMLElement | null)?.blur?.();
}
