// Controls for a computer with a mouse and a keyboard: Ctrl and the wheel, or
// Ctrl and plus, minus and nought, make the piece larger or smaller instead
// of the whole app (the owner, 2026-12-07).  The pure parts here; the stand
// (Play) and the page stack (Edit) do the zooming.

type Keyed = Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey">;

/** 1 larger, -1 smaller, 0 back to the size it is played from, or null. */
export function zoomKey(e: Keyed): 1 | -1 | 0 | null {
  if (!(e.ctrlKey || e.metaKey) || e.altKey) return null;
  if (e.key === "=" || e.key === "+") return 1;
  if (e.key === "-" || e.key === "_") return -1;
  if (e.key === "0") return 0;
  return null;
}

/** How many times larger one wheel event makes the piece: towards you
 *  smaller, a step at most halving or doubling it.  One notch of a mouse
 *  wheel (120 px) is about 1.16 times, near a browser's own zoom steps; at
 *  1.35 four notches made a page more than three times its size. */
export function wheelTimes(deltaY: number, deltaMode: number): number {
  const px = deltaMode === 1 ? deltaY * 16 : deltaMode === 2 ? deltaY * 800 : deltaY;
  return Math.min(2, Math.max(0.5, Math.exp(-px / 800)));
}

/**
 * Ctrl and the wheel over `box` make the page in it larger or smaller round
 * the pointer, between `low` and `high`, as two fingers do (`touch.pinches`):
 * drawn scaled while the wheel turns, its size set once it has rested a
 * moment, then scrolled so the place under the pointer stays there.
 */
export function wheelZooms(box: HTMLElement, page: () => HTMLElement | undefined, zoom: { get: () => number; set: (to: number) => void },
  low = 1, high = 4, rest = 160): () => void {
  let at: { from: number; to: number; ox: number; oy: number; x: number; y: number } | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const settle = () => {
    const was = at, el = page();
    at = null;
    if (!was || !el) return;
    el.style.transform = ""; el.style.transformOrigin = ""; el.style.willChange = "";
    if (Math.abs(was.to - was.from) < 0.01) return;
    zoom.set(was.to);
    requestAnimationFrame(() => {
      const r = page()?.getBoundingClientRect();
      if (!r) return;
      const k = was.to / was.from;
      box.scrollLeft += r.left + was.ox * k - was.x; box.scrollTop += r.top + was.oy * k - was.y;
    });
  };
  const wheel = (e: WheelEvent) => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    const el = page(), r = el?.getBoundingClientRect();
    if (!el || !r) return;
    if (!at) {
      at = { from: zoom.get(), to: zoom.get(), ox: e.clientX - r.left, oy: e.clientY - r.top, x: e.clientX, y: e.clientY };
      el.style.transformOrigin = `${at.ox}px ${at.oy}px`;
      el.style.willChange = "transform";
    }
    at.to = Math.min(high, Math.max(low, at.to * wheelTimes(e.deltaY, e.deltaMode)));
    el.style.transform = `scale(${at.to / at.from})`;
    clearTimeout(timer);
    timer = setTimeout(settle, rest);
  };
  box.addEventListener("wheel", wheel, { passive: false });
  return () => { clearTimeout(timer); box.removeEventListener("wheel", wheel); };
}

/**
 * While a piece is open, Ctrl and the wheel anywhere on its screen never zoom
 * the whole app (over a bar or a sidebar as much as over the page), and the
 * zoom keys are given to the piece.  Returns how to stop.
 */
export function keepZoomForThePiece(onkey: (dir: 1 | -1 | 0) => void): () => void {
  const wheel = (e: WheelEvent) => { if (e.ctrlKey || e.metaKey) e.preventDefault(); };
  const key = (e: KeyboardEvent) => {
    const dir = zoomKey(e);
    if (dir === null) return;
    e.preventDefault();
    onkey(dir);
  };
  addEventListener("wheel", wheel, { passive: false });
  addEventListener("keydown", key);
  return () => { removeEventListener("wheel", wheel); removeEventListener("keydown", key); };
}
