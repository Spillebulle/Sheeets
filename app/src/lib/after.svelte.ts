// The first frame after a press shows that it was taken, with all that can be
// shown in it; what does not fit one frame (22 ms on the owner's tablet in
// battery saver, 2026-12-22: "it should all be withing 1 frame") comes in the
// next.  A tab is marked in the first and its page is made in the second.
import { untrack } from "svelte";

/** Run `work` once the next frame has been drawn; the function returned calls it off. */
export function afterFrame(work: () => void): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  if (typeof requestAnimationFrame !== "function") { timer = setTimeout(work, 16); return () => clearTimeout(timer); }
  const frame = requestAnimationFrame(() => { timer = setTimeout(work, 0); });
  return () => { cancelAnimationFrame(frame); clearTimeout(timer); };
}

/** What `value` says, a frame later than it says it; at first at once.
 *  Changed again before that, only the last is ever taken.  In a component's
 *  script (it is an effect of its own). */
export function following<T>(value: () => T): { readonly now: T } {
  let now = $state.raw(untrack(value));
  $effect(() => {
    const to = value();
    if (to === untrack(() => now)) return;
    return afterFrame(() => { now = to; });
  });
  return { get now() { return now; } };
}
