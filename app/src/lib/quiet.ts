// Work that takes a long task, run when the person has stopped pressing.
//
// `requestIdleCallback` is the wrong place for it: the browser counts the gap
// between a press and the frame that answers it as idle, so the work landed
// inside presses.  Edit's session made ahead (45-51 ms on the tablet) was in
// three of the six slowest turns on each stress piece (beta.38's full pass).
// Here it waits until at least `after` ms have gone and nothing has been
// pressed, swept or wheeled for `quiet` ms, then runs on a plain timer.  (In
// the tablet's WebView an idle callback fires almost only on its timeout:
// gaps of 230-390 ms with a timeout of 300 while the thread was idle,
// 2026-12-11.)
//
// It also waits while a picture of a page is being made (`pictureMaking`):
// that is a turn's own work, the page turned to or the one a turn will reach
// next, and on the tablet one picture is about 200 ms of this thread.  Work
// that would be a long task anyway is better done in slices that give way
// (`inSlices`): a press waits for one slice at most (2026-12-11, "The first
// seconds of a piece" in NOTES.md).

const KINDS = ["keydown", "pointerdown", "wheel"] as const;

/** How long work behind Play waits after the last key, touch or wheel: the
 *  turn's own frames and its next page's picture come first, and a second
 *  turn is likeliest within it.  At 400-600 ms the slices fell inside the
 *  1.5 s after a turn on the PC at x6 (frames 81 -> 26 in it, 2026-12-11). */
export const AFTER_PRESS = 1000;
const opts = { capture: true, passive: true } as const;

/** Pictures of pages being made now (the stand's own work). */
let making = 0;
/** When a key, a finger or the wheel last went down, on any screen. */
let lastPress = -Infinity;
/** The fingers (or the mouse's button) down now: nothing behind the screen is
 *  begun while one is, whatever the work is for.  Forgotten after a while, for
 *  one whose lifting was never told. */
const down = new Map<number, number>();
const HELD = 3000;
const held = () => { for (const [id, at] of down) if (at <= performance.now() && performance.now() - at < HELD) return true; else down.delete(id); return false; };
let listening = false;
function listen() {
  if (listening || typeof addEventListener !== "function") return;
  listening = true;
  for (const k of KINDS) addEventListener(k, () => { lastPress = performance.now(); }, opts);
  addEventListener("pointerdown", (e) => { down.set((e as PointerEvent).pointerId ?? 0, performance.now()); }, opts);
  for (const k of ["pointerup", "pointercancel"] as const) addEventListener(k, (e) => { down.delete((e as PointerEvent).pointerId ?? 0); }, opts);
}

/** A picture of a page is being made: work run here waits for it.  Call
 *  what is returned when it is done (more than once does nothing). */
export function pictureMaking(): () => void {
  making += 1;
  let done = false;
  return () => { if (!done) { done = true; making = Math.max(0, making - 1); } };
}

/** How many pictures are being made (for the tests and the measuring tools). */
export function picturesMaking(): number { return making; }

/** How long nothing has been pressed, on any screen: endless before the first press. */
export function sincePress(): number { listen(); return held() ? 0 : performance.now() - lastPress; }

/** Before the next of several things done one after another since `began`: at
 *  once, but after a press only when nothing has been pressed for `quiet` ms;
 *  the first `after` ms from now.  `stop` ends the wait at once. */
export function between(quiet: number, began: number, after = 0): { still: Promise<void>; stop: () => void } {
  const since = sincePress(), left = since < performance.now() - began ? quiet - since : 0;
  if (Math.max(after, left) <= 0) return { still: Promise.resolve(), stop() {} };
  let stop = () => {};
  const still = new Promise<void>((done) => { const off = whenQuiet(done, Math.max(after, left), quiet); stop = () => { off(); done(); }; });
  return { still, stop };
}

/** Run `work` once, `after` ms from now at the soonest and only when no key,
 *  pointer or wheel has gone down for `quiet` ms and no picture of a page is
 *  being made; the function returned cancels it. */
export function whenQuiet(work: () => void, after: number, quiet: number): () => void {
  listen();
  let last = -Infinity, timer: ReturnType<typeof setTimeout> | undefined;
  const touched = () => { last = performance.now(); };
  const stop = () => { clearTimeout(timer); for (const k of KINDS) removeEventListener(k, touched, opts); };
  const check = () => {
    const still = performance.now() - last;
    if (still < quiet) timer = setTimeout(check, quiet - still + 10);
    else if (making > 0 || held()) timer = setTimeout(check, 50);
    else { stop(); work(); }
  };
  for (const k of KINDS) addEventListener(k, touched, opts);
  timer = setTimeout(check, after);
  return stop;
}

export type Slices = {
  /** Every step left run now, in this task: the work is wanted at once. */
  finish(): void;
  /** No more steps. */
  stop(): void;
  /** Whether it ran to the end (false: stopped). */
  done: Promise<boolean>;
};

/**
 * The steps of `steps` (each `next()` one step) run a few at a time, each
 * group in a task of its own, as many as fit in `budget` ms, and a group begun
 * only when nothing has been pressed for `quiet` ms and no picture of a page
 * is being made.  A press therefore waits for one group at most, and the
 * stand's pictures go first.  A step that changes Svelte state should
 * `flushSync()` itself, so that what it costs is counted in the budget.
 * (`quiet` a function: asked before each group, for work that is wanted
 * sooner once its page is turned to.  Below 0 it is on the page in sight:
 * it waits for no press and for no picture of another page either; at
 * -Infinity not even for a finger that is down: one that drags what is made.)
 */
export function inSlices(steps: Iterator<unknown>, { quiet = 400, budget = 6 }: { quiet?: number | (() => number); budget?: number | (() => number) } = {}): Slices {
  listen();
  let over = false, timer: ReturnType<typeof setTimeout> | undefined, frame = 0, settle: (ran: boolean) => void = () => {};
  const done = new Promise<boolean>((resolve) => { settle = resolve; });
  const halt = () => { clearTimeout(timer); if (frame) cancelAnimationFrame(frame); frame = 0; };
  const end = (ran: boolean) => { if (over) return; over = true; halt(); settle(ran); };
  // One group a frame: groups run back to back kept the frames waiting (on
  // the PC at x6, frames of 60-200 ms made of three or four 10-30 ms groups).
  const afterFrame = () => {
    if (typeof requestAnimationFrame !== "function") { timer = setTimeout(group, 0); return; }
    frame = requestAnimationFrame(() => { frame = 0; timer = setTimeout(group, 0); });
  };
  const step = (): boolean => {
    if (over) return false;
    if (steps.next().done) { end(true); return false; }
    return true;
  };
  const group = () => {
    if (over) return;
    const still = performance.now() - lastPress;
    const rest = typeof quiet === "number" ? quiet : quiet();
    if (rest !== -Infinity && held()) { timer = setTimeout(group, 30); return; }
    if (still >= 0 && still < rest) { timer = setTimeout(group, typeof quiet === "number" ? rest - still + 10 : Math.min(100, rest - still + 10)); return; }
    if (making > 0 && rest >= 0) { timer = setTimeout(group, 50); return; }
    const began = performance.now(), room = typeof budget === "number" ? budget : budget();
    while (step() && performance.now() - began < room) { /* another step fits */ }
    if (!over) afterFrame();
  };
  timer = setTimeout(group, 0);
  return {
    finish() { halt(); while (step()) { /* all of it, now */ } },
    stop() { end(false); },
    done,
  };
}
