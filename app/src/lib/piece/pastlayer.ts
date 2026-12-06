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

/** The controls focus may go to instead of into `layer`, best first: those
 *  after it (Tab, or nowhere known it came from), or before it, nearest first,
 *  when it came from after it (Shift+Tab); then on round the document's ends.
 *  Only controls outside every resting layer that are laid out (a control
 *  under `display: none` has no box and cannot take the focus). */
export function pastCandidates(layer: Element, from: Element | null): HTMLElement[] {
  const doc = layer.ownerDocument;
  const open = [...doc.querySelectorAll<HTMLElement>(FOCUSABLE)]
    .filter((el) => !el.closest("[aria-hidden='true']") && !layer.contains(el) && el.getClientRects().length > 0);
  const back = !!from && !layer.contains(from) && after(layer, from);
  const ordered = back ? [...open].reverse() : open;
  const k = ordered.findIndex((el) => (back ? after(el, layer) : after(layer, el)));
  return k < 0 ? ordered : [...ordered.slice(k), ...ordered.slice(0, k)];
}

/** The control focus goes to instead of into `layer`; null where there is none. */
export function pastLayer(layer: Element, from: Element | null): HTMLElement | null {
  return pastCandidates(layer, from)[0] ?? null;
}

/** A `focusin` on a resting layer: the focus moved on past it to the first
 *  control that takes it, or let go where none does (it must never be left
 *  inside the layer). */
export function keepOut(e: FocusEvent, layer: HTMLElement): void {
  const doc = layer.ownerDocument;
  for (const to of pastCandidates(layer, e.relatedTarget as Element | null)) {
    to.focus({ preventScroll: true });
    if (doc.activeElement === to) return;
  }
  (e.target as HTMLElement | null)?.blur?.();
  if (layer.contains(doc.activeElement)) (doc.activeElement as HTMLElement | null)?.blur?.();
}
