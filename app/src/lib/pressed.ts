// Something to see for every press by the next frame (the owner, 2026-12-21:
// "I want every action to show some kind of reaction within 15ms, or 2 90hz
// frames").  What a press leads to can take longer: a piece's screen is one
// task of over 100 ms on the tablet, and nothing is painted before it ends.
// So the control itself answers as it goes down, before anything it does
// has begun, and what follows may take its time.
//
// `:active` will not do: a finger on something that scrolls gets it only once
// the browser knows it is no scroll, about 100 ms in, and a short tap may get
// it for no frame at all.  One listener and one class on one element: no
// style of anything else is looked at.
//
// Everything that answers a press is in it: fields, lists and sliders as well
// as buttons and links.  A tick box or a round one is shown by the label it is
// in; what closes when it is pressed beside (`data-closes`: a dialog's
// backdrop, the wash behind a sheet) by itself, and only where the press is on
// it and not on what lies over it.  Not here, and answered by their own
// handlers as the pointer goes down: the music (`piece/felt.ts`), the
// instruments' keys and pads, the handles that size a sidebar.
const CONTROL = "a[href], button, [role=button], summary, label.btn, select, textarea, input, label:has(input[type=checkbox], input[type=radio])";
const TICKED = "input[type=checkbox], input[type=radio]";
function controlAt(target: EventTarget | null): Element | null {
  if (!(target instanceof Element)) return null;
  if (target.matches("[data-closes]")) return target;
  const el = target.closest(CONTROL);
  return el?.matches(TICKED) ? el.closest("label") ?? el : el;
}

/** A key pressed there is a letter written, or the browser's own list opened. */
const writes = (target: EventTarget | null) => target instanceof Element && target.matches("textarea, select, input:not([type=checkbox], [type=radio], [type=range], [type=color])");

/** A tap shorter than this is shown as long as this. */
export const SHOWN = 120;
/** And it goes this long after the lift at the soonest: taken away at once, it
 *  was painted in the frame that shows what the press did, 2 ms of the 4 that
 *  frame has (the owner's tablet at 45 Hz, 2026-12-22). */
export const AFTER_LIFT = 50;

export function showPresses(on: Document | HTMLElement = document): () => void {
  let held: Element | null = null, at = 0;
  const off = new Map<Element, ReturnType<typeof setTimeout>>();
  const down = (target: EventTarget | null) => {
    const el = controlAt(target);
    if (!el || (el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true") return;
    up();                                    // (another finger's: it is let go of, not left looking pressed)
    clearTimeout(off.get(el));
    off.delete(el);
    held = el; at = performance.now();
    el.classList.add("pressed");
  };
  const up = () => {
    const el = held;
    held = null;
    if (!el) return;
    off.set(el, setTimeout(() => { off.delete(el); el.classList.remove("pressed"); }, Math.max(AFTER_LIFT, SHOWN - (performance.now() - at))));
  };
  /** The browser took the finger to scroll with: it was no press. */
  const cancel = () => { held?.classList.remove("pressed"); held = null; };
  const events: [string, (e: Event) => void][] = [
    ["pointerdown", (e) => { if ((e as PointerEvent).button === 0) down(e.target); }], ["pointerup", up], ["pointercancel", cancel],
    ["keydown", (e) => { const key = (e as KeyboardEvent).key; if ((key === "Enter" || key === " ") && !(e as KeyboardEvent).repeat && !writes(e.target)) down(e.target); }], ["keyup", up],
  ];
  const how = { capture: true, passive: true } as const;
  for (const [name, work] of events) on.addEventListener(name, work, how);
  return () => { for (const [name, work] of events) on.removeEventListener(name, work, how); for (const t of off.values()) clearTimeout(t); };
}
