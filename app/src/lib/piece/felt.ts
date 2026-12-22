// Something to see where a finger lands on the music, in the frame after it.
//
// A page is turned when the finger is lifted (it may still become a swipe, a
// pinch or a scroll), so nothing at all showed for the 80-110 ms it is down
// (the owner's tablet, 2026-12-21: 175-210 ms from landing to the page).  The
// side that will answer says so at once: a short bar at the edge of the
// screen, over the paper's margin.  At the left or the right (or the foot,
// where the foot turns) a page will turn; at the top, the bar comes or goes.
// Where a tap picks what is under the finger (Edit, Check, a bar to listen
// from) it is a ring round the finger instead.
//
// It cannot know at landing what a touch will become, so it goes the moment
// the touch is something else: a second finger, a move past a tap's, a hold
// longer than a tap.  A hand (its wide contact, or a pen near) and a pen
// drawing get none.
//
// What it costs is one class on one small element that is always there, a
// layer of its own: nothing of the page is restyled, laid out or painted.
import { AFTER_LIFT, SHOWN } from "../pressed";
import { TAP_FAR, TAP_MS } from "../viewer";

export type Felt = "left" | "right" | "top" | "bottom" | "ring";
const PLACES: Felt[] = ["left", "right", "top", "bottom", "ring"];

/** A contact wider than this, in px, is a hand laid on the glass and no fingertip. */
export const PALM = 60;
/** A pen this lately (ms) on or over the page: a touch beside it is the hand that holds it. */
export const PEN_NEAR = 1000;

/**
 * Listens on `box`, the pages' own, and shows in `over`, an element laid over
 * it.  `what` says where a press will be answered: null shows nothing.
 */
export function feels(box: HTMLElement, over: HTMLElement, what: (e: PointerEvent) => Felt | null): () => void {
  const marks = new Map(PLACES.map((place) => {
    const el = document.createElement("i");
    el.dataset.felt = place;
    over.append(el);
    return [place, el] as const;
  }));
  const fingers = new Set<number>();
  let now: { id: number; x: number; y: number; at: number } | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined, pen = -Infinity;
  const drop = () => {
    now = null;
    clearTimeout(timer);
    for (const el of marks.values()) el.classList.remove("on");
  };
  const down = (e: PointerEvent) => {
    const touch = e.pointerType === "touch";
    if (touch) fingers.add(e.pointerId);
    if (e.pointerType === "pen") pen = performance.now();
    if (fingers.size > 1) { drop(); return; }
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (touch && (Math.max(e.width || 0, e.height || 0) > PALM || performance.now() - pen < PEN_NEAR)) return;
    const place = what(e);
    if (!place) return;
    drop();
    const el = marks.get(place)!;
    if (place === "ring") {
      const r = over.getBoundingClientRect();
      el.style.transform = `translate(${Math.round(e.clientX - r.left)}px, ${Math.round(e.clientY - r.top)}px)`;
    }
    el.classList.add("on");
    now = { id: e.pointerId, x: e.clientX, y: e.clientY, at: performance.now() };
    timer = setTimeout(drop, TAP_MS);
  };
  const move = (e: PointerEvent) => {
    if (e.pointerType === "pen") pen = performance.now();
    if (now?.id === e.pointerId && Math.hypot(e.clientX - now.x, e.clientY - now.y) >= TAP_FAR) drop();
  };
  const up = (e: PointerEvent) => {
    fingers.delete(e.pointerId);
    if (now?.id !== e.pointerId) return;
    // (seen for a while however short the tap, and gone after the frame that shows what it did)
    const left = SHOWN - (performance.now() - now.at);
    now = null;
    clearTimeout(timer);
    timer = setTimeout(drop, Math.max(AFTER_LIFT, left));
  };
  const cancel = (e: PointerEvent) => { fingers.delete(e.pointerId); if (now?.id === e.pointerId) drop(); };
  // (first: before the handlers that do what the press is for)
  const how = { capture: true, passive: true } as const;
  const events = [["pointerdown", down], ["pointermove", move], ["pointerup", up], ["pointercancel", cancel]] as const;
  for (const [name, work] of events) box.addEventListener(name, work, how);
  return () => {
    drop();
    for (const [name, work] of events) box.removeEventListener(name, work, how);
    for (const el of marks.values()) el.remove();
  };
}
