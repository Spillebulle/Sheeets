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
const CONTROL = "a[href], button, [role=button], summary, label.btn";
/** A tap shorter than this is shown as long as this. */
export const SHOWN = 120;

export function showPresses(on: Document | HTMLElement = document): () => void {
  let held: Element | null = null, at = 0;
  const off = new Map<Element, ReturnType<typeof setTimeout>>();
  const down = (target: EventTarget | null) => {
    const el = target instanceof Element ? target.closest(CONTROL) : null;
    if (!el || (el as HTMLButtonElement).disabled || el.getAttribute("aria-disabled") === "true") return;
    clearTimeout(off.get(el));
    off.delete(el);
    held = el; at = performance.now();
    el.classList.add("pressed");
  };
  const up = () => {
    const el = held;
    held = null;
    if (!el) return;
    off.set(el, setTimeout(() => { off.delete(el); el.classList.remove("pressed"); }, Math.max(0, SHOWN - (performance.now() - at))));
  };
  /** The browser took the finger to scroll with: it was no press. */
  const cancel = () => { held?.classList.remove("pressed"); held = null; };
  const events: [string, (e: Event) => void][] = [
    ["pointerdown", (e) => { if ((e as PointerEvent).button === 0) down(e.target); }], ["pointerup", up], ["pointercancel", cancel],
    ["keydown", (e) => { const key = (e as KeyboardEvent).key; if ((key === "Enter" || key === " ") && !(e as KeyboardEvent).repeat) down(e.target); }], ["keyup", up],
  ];
  const how = { capture: true, passive: true } as const;
  for (const [name, work] of events) on.addEventListener(name, work, how);
  return () => { for (const [name, work] of events) on.removeEventListener(name, work, how); for (const t of off.values()) clearTimeout(t); };
}
