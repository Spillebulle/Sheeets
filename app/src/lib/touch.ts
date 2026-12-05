// Whether this is a device held or stood in front of one, with fingers on it.
//
// `(pointer: coarse)` alone does not say: Android answers for whatever it
// counts as the main way of pointing, and a tablet with a pen or a keyboard
// cover, or an emulator, can say it is a mouse. The editor then kept a
// computer's two columns on a tablet. So `html.tablet` is set here, and the
// styles ask for that.
export const tablet: boolean = typeof navigator !== "undefined"
  && (/Android|iPad|iPhone/.test(navigator.userAgent) || !!globalThis.matchMedia?.("(pointer: coarse)").matches);

if (typeof document !== "undefined") document.documentElement.classList.toggle("tablet", tablet);

/** Whether a finger that went from one place to another in a time was swept
 *  sideways, and which way the page then turns (1 on, -1 back).  Pure. */
export function sweptBy(dx: number, dy: number, ms: number): 1 | -1 | null {
  if (Math.abs(dx) < 60 || Math.abs(dx) < 1.6 * Math.abs(dy) || ms > 700) return null;
  return dx < 0 ? 1 : -1;
}

/** One finger swept sideways over `box` turns the page, where the page cannot
 *  be moved sideways (it fits the width), and the finger is not aiming a
 *  note, pulling one or selecting.  Touch events, not pointer events: a
 *  browser that takes a finger to scroll with stops sending pointer events. */
export function swipeTurns(box: HTMLElement, how: { busy: () => boolean; fits: () => boolean; turn: (by: 1 | -1) => void }): () => void {
  let from: { x: number; y: number; t: number } | null = null;
  const start = (e: TouchEvent) => { from = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY, t: e.timeStamp } : null; };
  const move = (e: TouchEvent) => { if (e.touches.length !== 1 || how.busy()) from = null; };
  const end = (e: TouchEvent) => {
    const was = from, t = e.changedTouches[0];
    from = null;
    if (!was || !t || e.touches.length || how.busy()) return;
    // (whether it fits is asked last: it lays the page out, and a tap is no sweep)
    const by = sweptBy(t.clientX - was.x, t.clientY - was.y, e.timeStamp - was.t);
    if (by && how.fits()) how.turn(by);
  };
  const cancel = () => { from = null; };
  box.addEventListener("touchstart", start, { passive: true });
  box.addEventListener("touchmove", move, { passive: true });
  box.addEventListener("touchend", end);
  box.addEventListener("touchcancel", cancel);
  return () => { box.removeEventListener("touchstart", start); box.removeEventListener("touchmove", move); box.removeEventListener("touchend", end); box.removeEventListener("touchcancel", cancel); };
}

/** How large the page is while two fingers pinch it, as a size to set once
 *  they are lifted and a scale to draw it at until then.  Pure, for the tests. */
export function pinchStep(from: number, gap0: number, gap: number, low = 1, high = 4): { zoom: number; scale: number } {
  const zoom = Math.min(high, Math.max(low, (from * gap) / Math.max(gap0, 1)));
  return { zoom, scale: zoom / from };
}

/** Two fingers on `box` make the page in it larger, round the place between
 *  them.  `zoom` is how large it is now; `began` is told when they come down.
 *
 *  While the fingers move the page is only drawn larger (a CSS scale, which
 *  the compositor does), and its size is set once, when they are lifted.
 *  Setting it at every step laid the page out and measured it again each
 *  time: 84 ms a step, 1.7 s of a 1.8 s pinch busy, with the processor slowed
 *  six times (2026-12-05). */
export function pinches(box: HTMLElement, page: () => HTMLElement | undefined, zoom: { get: () => number; set: (to: number) => void }, began: () => void = () => {}): () => void {
  let pinch: { gap: number; zoom: number; ox: number; oy: number; cx: number; cy: number; to: number; x: number; y: number } | null = null;
  const gapOf = (t: TouchList) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  const middle = (t: TouchList) => [(t[0].clientX + t[1].clientX) / 2, (t[0].clientY + t[1].clientY) / 2];
  let frame = 0;
  const start = (e: TouchEvent) => {
    const el = page(), r = el?.getBoundingClientRect();
    if (e.touches.length !== 2 || !el || !r) return;
    began();
    const [x, y] = middle(e.touches);
    pinch = { gap: gapOf(e.touches), zoom: zoom.get(), ox: x - r.left, oy: y - r.top, cx: x, cy: y, to: zoom.get(), x, y };
    el.style.transformOrigin = `${pinch.ox}px ${pinch.oy}px`;
    el.style.willChange = "transform";
    e.preventDefault();
  };
  const move = (e: TouchEvent) => {
    if (!pinch || e.touches.length !== 2) return;
    e.preventDefault();
    const at = pinch, [cx, cy] = middle(e.touches);
    const { zoom: to, scale } = pinchStep(at.zoom, at.gap, gapOf(e.touches));
    at.to = to; at.x = cx; at.y = cy;
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const el = page();
      if (el && pinch) el.style.transform = `translate(${pinch.x - pinch.cx}px, ${pinch.y - pinch.cy}px) scale(${scale})`;
    });
  };
  const end = (e: TouchEvent) => {
    if (e.touches.length >= 2 || !pinch) return;
    const at = pinch, el = page();
    pinch = null;
    cancelAnimationFrame(frame); frame = 0;
    if (!el) return;
    el.style.transform = ""; el.style.transformOrigin = ""; el.style.willChange = "";
    if (Math.abs(at.to - at.zoom) < 0.01) return;
    zoom.set(at.to);
    // Laid out once at the new size; the place that was between the fingers
    // goes back under them.
    requestAnimationFrame(() => {
      const r = page()?.getBoundingClientRect();
      if (!r) return;
      const k = at.to / at.zoom;
      box.scrollLeft += r.left + at.ox * k - at.x; box.scrollTop += r.top + at.oy * k - at.y;
    });
  };
  box.addEventListener("touchstart", start, { passive: false });
  box.addEventListener("touchmove", move, { passive: false });
  box.addEventListener("touchend", end); box.addEventListener("touchcancel", end);
  return () => { box.removeEventListener("touchstart", start); box.removeEventListener("touchmove", move); box.removeEventListener("touchend", end); box.removeEventListener("touchcancel", end); };
}
