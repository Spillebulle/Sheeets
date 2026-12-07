// Steps marked for the measuring run (`measure.svelte.ts`, `trace.ts`): where
// an open, a change of mode, a write and a turn have got to.  Outside a run a
// step is one test of a flag and nothing else, so the marks cost nothing on
// the paths they mark and nothing piles up in the browser's list of marks.
// `window.__sheeetsTiming.on = true` turns them on for the walks in
// `app/tools/` too.

export const timing = { on: false };

/** A step reached: `performance.mark(name)` while a run is measuring. */
export function step(name: string): void {
  if (timing.on) performance.mark(name);
}

/** A stretch done, begun at `began` (`performance.now()`), while a run is measuring. */
export function span(name: string, began: number): void {
  if (timing.on) performance.measure(name, { start: began });
}

/** performance.now() while a run is measuring, 0 otherwise: the start for `span`. */
export function now(): number {
  return timing.on ? performance.now() : 0;
}

if (typeof window !== "undefined") (window as unknown as { __sheeetsTiming: typeof timing }).__sheeetsTiming = timing;
