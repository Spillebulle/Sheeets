// Work that takes a long task, run when the person has stopped pressing.
//
// `requestIdleCallback` is the wrong place for it: the browser counts the gap
// between a press and the frame that answers it as idle, so the work landed
// inside presses.  Edit's session made ahead (45-51 ms on the tablet) was in
// three of the six slowest turns on each stress piece (beta.38's full pass).
// Here it waits until at least `after` ms have gone and nothing has been
// pressed, swept or wheeled for `quiet` ms, then runs on a plain timer.

const KINDS = ["keydown", "pointerdown", "wheel"] as const;

/** Run `work` once, `after` ms from now at the soonest and only when no key,
 *  pointer or wheel has gone down for `quiet` ms; the function returned
 *  cancels it. */
export function whenQuiet(work: () => void, after: number, quiet: number): () => void {
  let last = -Infinity, timer: ReturnType<typeof setTimeout> | undefined;
  const touched = () => { last = performance.now(); };
  const opts = { capture: true, passive: true } as const;
  const stop = () => { clearTimeout(timer); for (const k of KINDS) removeEventListener(k, touched, opts); };
  const check = () => {
    const still = performance.now() - last;
    if (still >= quiet) { stop(); work(); } else timer = setTimeout(check, quiet - still + 10);
  };
  for (const k of KINDS) addEventListener(k, touched, opts);
  timer = setTimeout(check, after);
  return stop;
}
