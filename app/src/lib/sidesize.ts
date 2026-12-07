// How large a sidebar is: dragged by its edge, stepped with the arrow keys,
// remembered on this device, one size for each sidebar.
//
// The way of it is Umber's side panels (`panels.rs` `width_splitter`,
// `dock.rs` `set_width`): a handle on the panel's inner edge (never over what
// the panel sits beside), a resize cursor, the width clamped to a minimum and
// a maximum and rounded to whole pixels, remembered.  What Sheeets adds: the
// real size is set once, on release (see `ResizeHandle.svelte`), and a double
// press puts the size back to the default.

export type Edge = "left" | "right" | "top";

/** A size kept inside its limits and a whole number of pixels.  A maximum
 *  below the minimum (a window too small for both) gives the minimum.  Pure. */
export function clampSide(size: number, min: number, max: number): number {
  const hi = Math.max(min, max);
  if (Number.isNaN(size)) return Math.round(min);
  return Math.round(Math.min(hi, Math.max(min, size)));
}

/** The size a drag that began at `from` makes when the pointer has moved
 *  `by` px (x for left and right edges, y for the top one).  An edge on the
 *  panel's left or top grows as the pointer goes left or up.  Pure. */
export function draggedSide(from: number, by: number, edge: Edge, min: number, max: number): number {
  return clampSide(edge === "right" ? from + by : from - by, min, max);
}

/** The step a key makes, in px (positive grows), or null where the key does
 *  nothing here.  Shift makes it four times as large.  Home and End are the
 *  extremes, asked for as `-Infinity` and `Infinity`.  Pure. */
export function keyedSide(key: string, edge: Edge, shift = false): number | null {
  const step = shift ? 64 : 16;
  if (key === "Home") return -Infinity;
  if (key === "End") return Infinity;
  const grows = edge === "right" ? "ArrowRight" : edge === "left" ? "ArrowLeft" : "ArrowUp";
  const shrinks = edge === "right" ? "ArrowLeft" : edge === "left" ? "ArrowRight" : "ArrowDown";
  if (key === grows) return step;
  if (key === shrinks) return -step;
  return null;
}

/** The size saved, where it is a number that can be a size; otherwise null
 *  (the default).  Pure. */
export function pickSide(saved: unknown): number | null {
  const n = typeof saved === "string" ? Number(saved) : NaN;
  return Number.isFinite(n) && n >= 80 && n <= 4000 ? Math.round(n) : null;
}

const KEY = "sheeets.size.";

/** The size this device last had for a sidebar.  Storage that cannot be read
 *  (a private window, blocked site data) gives null: the default. */
export function loadSide(id: string): number | null {
  try { return pickSide(localStorage.getItem(KEY + id)); } catch { return null; }
}

/** Remember a size (null: forget it, back to the default). */
export function saveSide(id: string, size: number | null): void {
  try {
    if (size === null) localStorage.removeItem(KEY + id);
    else localStorage.setItem(KEY + id, String(Math.round(size)));
  } catch { /* this visit only */ }
}

/** The limits of a panel floated over the music: at least 300 px, at most 760
 *  and never more than its room less the 8 px kept round it.  Reads the
 *  panel's room, so it is asked at the press, not before. */
export function floatLimits(panel: HTMLElement | undefined): { min: number; max: number } {
  const room = panel?.offsetParent?.getBoundingClientRect().width ?? innerWidth;
  return { min: 300, max: Math.min(760, Math.round(room - 16)) };
}
