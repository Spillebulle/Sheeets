// A long list of which only what is in sight, and a screenful either side, is
// made.  Every item has its place in the document from the start, as tall as
// such an item usually is, so the scroll bar is right and a flick goes as far
// as it is thrown; what is in an item is made once it comes near.  Once made
// it stays, wherever a new order puts it.
//
// The doubts of a piece were all made (301 rows and what is in them) and the
// library's 166 rows one after each frame, 2-3 s in which a flick stopped at
// the last row made (the owner's tablet, 2026-12-22).
import { flushSync, untrack } from "svelte";
import type { Attachment } from "svelte/attachments";
import { SvelteSet } from "svelte/reactivity";
import { inSlices, type Slices } from "./quiet";

type Options = {
  /** How long nothing must have been pressed before more is made, asked before each group; below 0 the list is on the screen (`inSlices`). */
  quiet?: () => number;
  /** How much of the box's height is made ahead, above and below. */
  ahead?: number;
  /** How long a group of items may take, ms of a frame (`inSlices`). */
  budget?: number;
};

export class InSight<K> {
  private made = new SvelteSet<K>();
  /** Near and not made yet, with how far each was from the middle of the box when it was last told. */
  private waiting = new Map<K, number>();
  private places = new Map<Element, K>();
  private put = new Map<K, Attachment>();
  private watcher: IntersectionObserver | null = null;
  private run: Slices | null = null;

  constructor(private options: Options = {}) {}

  has(key: K): boolean { return this.made.has(key); }

  /** Made now, whatever is in sight: the first screenful, or an item gone to. */
  make(keys: Iterable<K>): void {
    // (untracked: an effect that calls this does not hang on what is made)
    untrack(() => { for (const key of keys) { this.waiting.delete(key); if (!this.made.has(key)) this.made.add(key); } });
  }

  /** The box the list scrolls in: an attachment, or called from an effect. */
  readonly scroller = (box: Element): (() => void) => {
    if (typeof IntersectionObserver !== "function") return () => {};
    const watcher = this.watcher = new IntersectionObserver((seen) => this.came(seen), { root: box, rootMargin: `${Math.round(100 * (this.options.ahead ?? 1))}% 0px` });
    for (const el of this.places.keys()) watcher.observe(el);
    return () => { watcher.disconnect(); if (this.watcher === watcher) this.watcher = null; this.run?.stop(); this.run = null; this.waiting.clear(); };
  };

  /** An item's place in the document (`{@attach list.place(key)}`); without an observer (the tests) all is made. */
  place(key: K): Attachment {
    let put = this.put.get(key);
    if (!put) this.put.set(key, (put = (el) => {
      this.places.set(el, key);
      if (typeof IntersectionObserver !== "function") this.make([key]);
      this.watcher?.observe(el);
      return () => { this.places.delete(el); this.waiting.delete(key); this.put.delete(key); this.watcher?.unobserve(el); };
    }));
    return put;
  }

  private came(seen: IntersectionObserverEntry[]): void {
    for (const s of seen) {
      const key = this.places.get(s.target), r = s.boundingClientRect, box = s.rootBounds;
      if (key === undefined) continue;
      if (!s.isIntersecting) { this.waiting.delete(key); continue; }
      if (this.made.has(key)) continue;
      const middle = box ? (box.top + box.bottom) / 2 : 0;
      this.waiting.set(key, Math.max(r.top - middle, middle - r.bottom, 0));
    }
    if (this.waiting.size && !this.run) this.go();
  }

  private go(): void {
    const self = this;
    const run = inSlices((function* () {
      for (let key = self.next(); key !== undefined; key = self.next()) {
        self.waiting.delete(key);
        self.made.add(key);
        flushSync();
        yield;
      }
    })(), { quiet: () => this.options.quiet?.() ?? -1, budget: this.options.budget });
    this.run = run;
    void run.done.then(() => { if (this.run !== run) return; this.run = null; if (this.waiting.size) this.go(); });
  }

  /** The one nearest to the middle of the box: what is looked at comes first. */
  private next(): K | undefined {
    let best: K | undefined, least = Infinity;
    for (const [key, far] of this.waiting) if (far < least) { least = far; best = key; }
    return best;
  }
}
