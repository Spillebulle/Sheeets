// The screen's pixel density (devicePixelRatio), kept up to date for what is
// drawn at it.  It changes with no change to anything's size in CSS px when
// the window is moved to a screen of another scaling (Windows keeps a window's
// size in points across 100 % and 150 % screens): a page picture drawn for the
// old density was then shown stretched, 1.5 times on such a move, soft
// (measured 2026-12-07, NOTES.md).

let now = $state(typeof window === "undefined" ? 1 : window.devicePixelRatio || 1);

/** Told once when the density leaves its present value, then watched again at the new one. */
function watch() {
  matchMedia(`(resolution: ${now}dppx)`).addEventListener("change", () => {
    now = window.devicePixelRatio || 1;
    watch();
  }, { once: true });
}
if (typeof window !== "undefined" && typeof matchMedia === "function") watch();

export const density = {
  /** Device pixels to a CSS px, now; read in an effect, it is woken when that changes. */
  get now(): number { return now; },
};
