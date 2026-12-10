// Press and hold on a touch screen: Check's way to reach the selection up to
// the bar held, as Shift and a click is on a computer (the owner, 2026-12-10,
// in place of an "Up to…" button: "just have the user mark multiple bars").
//
// Fired while the finger is still down, after HOLD_MS without moving, so it
// does not depend on the click a browser may or may not send after a long
// press; that click, and the menu a long press opens, are kept from the page.
// A mouse never holds: on a computer Shift does it.

export const HOLD_MS = 450;
/** How far a finger may wander, in px, and still be holding. */
export const HOLD_SLOP = 10;

export function holds(el: HTMLElement, onhold: (x: number, y: number) => void, ms = HOLD_MS): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let press: { id: number; x: number; y: number } | null = null;
  let swallow = 0;            // until when the click after a hold is kept from the page
  const stop = () => { if (timer !== undefined) clearTimeout(timer); timer = undefined; press = null; };
  const down = (e: PointerEvent) => {
    // (a second finger is a pinch, not a hold)
    if (press || e.pointerType === "mouse" || !e.isPrimary) { stop(); return; }
    press = { id: e.pointerId, x: e.clientX, y: e.clientY };
    timer = setTimeout(() => {
      const at = press;
      timer = undefined; press = null;
      if (!at) return;
      swallow = performance.now() + 1000;
      try { navigator.vibrate?.(12); } catch { /* not offered */ }
      onhold(at.x, at.y);
    }, ms);
  };
  // (on the window: the box the pages scroll in may capture the pointer)
  const move = (e: PointerEvent) => {
    if (press && e.pointerId === press.id && Math.hypot(e.clientX - press.x, e.clientY - press.y) > HOLD_SLOP) stop();
  };
  const up = (e: PointerEvent) => { if (press && e.pointerId === press.id) stop(); };
  const click = (e: MouseEvent) => { if (performance.now() < swallow) { swallow = 0; e.stopPropagation(); e.preventDefault(); } };
  const menu = (e: Event) => { if (press || performance.now() < swallow) e.preventDefault(); };
  el.addEventListener("pointerdown", down);
  el.addEventListener("click", click, true);
  el.addEventListener("contextmenu", menu);
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", up);
  window.addEventListener("pointercancel", up);
  return () => {
    stop();
    el.removeEventListener("pointerdown", down);
    el.removeEventListener("click", click, true);
    el.removeEventListener("contextmenu", menu);
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", up);
    window.removeEventListener("pointercancel", up);
  };
}
