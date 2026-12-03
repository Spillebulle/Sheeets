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

/** Two fingers on `box` make the page in it larger, round the place between
 *  them.  `zoom` is how large it is now; `began` is told when they come down. */
export function pinches(box: HTMLElement, page: () => HTMLElement | undefined, zoom: { get: () => number; set: (to: number) => void }, began: () => void = () => {}): () => void {
  let pinch: { gap: number; zoom: number; x: number; y: number } | null = null;
  const gapOf = (t: TouchList) => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  const middle = (t: TouchList) => [(t[0].clientX + t[1].clientX) / 2, (t[0].clientY + t[1].clientY) / 2];
  const start = (e: TouchEvent) => {
    const r = page()?.getBoundingClientRect();
    if (e.touches.length !== 2 || !r) return;
    began();
    const [x, y] = middle(e.touches);
    pinch = { gap: gapOf(e.touches), zoom: zoom.get(), x: (x - r.left) / r.width, y: (y - r.top) / r.height };
    e.preventDefault();
  };
  const move = (e: TouchEvent) => {
    if (!pinch || e.touches.length !== 2) return;
    e.preventDefault();
    const at = pinch, [cx, cy] = middle(e.touches);
    zoom.set(Math.min(4, Math.max(1, (at.zoom * gapOf(e.touches)) / at.gap)));
    requestAnimationFrame(() => {
      const r = page()?.getBoundingClientRect();
      if (r) { box.scrollLeft += r.left + at.x * r.width - cx; box.scrollTop += r.top + at.y * r.height - cy; }
    });
  };
  const end = (e: TouchEvent) => { if (e.touches.length < 2) pinch = null; };
  box.addEventListener("touchstart", start, { passive: false });
  box.addEventListener("touchmove", move, { passive: false });
  box.addEventListener("touchend", end); box.addEventListener("touchcancel", end);
  return () => { box.removeEventListener("touchstart", start); box.removeEventListener("touchmove", move); box.removeEventListener("touchend", end); box.removeEventListener("touchcancel", end); };
}
