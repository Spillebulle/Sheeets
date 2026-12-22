// A change of mode shown before it is made (2026-12-22).  Edit, Check and the
// bar over Play's page are in the document all the time, each a layer moved
// off the screen while another mode shows.  The move that brings each in, and
// the one that takes the present one away, are made ahead as animations that
// stand paused at their beginning: a press only starts them, which the
// browser's compositor does alone, in one frame and whatever this thread is
// doing.  What the mode really changes (the page on the desk, the stand's
// room, the bars' colours: 60 to 125 ms on the PC at x6) comes after that
// frame, under them.
//
// A `transform` and never `translate`: at rest it moves nothing, so whatever
// the layer's own classes say of `translate` holds, and an animation left
// over hides nothing.
const HELD = 1000;

export class Ahead {
  #ways = new Map<string, Animation[]>();
  #shown: Animation[] | null = null;

  /** `away` is what the present mode shows and the others hide; `come` what each other mode would bring in. */
  ready(away: (Element | null | undefined)[], come: Record<string, (Element | null | undefined)[]>): void {
    this.forget();
    const move = (el: Element, y: number) => {
      const m = el.animate([{ transform: "translateY(0px)", offset: 0 }, { transform: `translateY(${y}px)`, offset: 0.0001 }, { transform: `translateY(${y}px)`, offset: 1 }], { duration: HELD, fill: "both" });
      m.pause();
      return m;
    };
    const there = (list: (Element | null | undefined)[]) => list.filter((el): el is Element => !!el && typeof el.animate === "function");
    const high = typeof innerHeight === "number" ? innerHeight : 0;
    // (one move serves every way out)
    const out = there(away).map((el) => move(el, -2 * high));
    for (const [to, list] of Object.entries(come)) {
      const coming = there(list);
      if (coming.length !== list.length) continue;       // (not all of it is made yet: the ordinary way)
      this.#ways.set(to, [...out, ...coming.map((el) => move(el, -Math.round(el.getBoundingClientRect().top - (el.parentElement?.getBoundingClientRect().top ?? 0))))]);
    }
    if (!this.#ways.size) for (const m of out) m.cancel();
  }
  /** Show that mode, at once.  False where it is not made ready: make the change. */
  show(to: string): boolean {
    const way = this.#ways.get(to);
    if (!way) return false;
    for (const [k, moves] of this.#ways) if (k !== to) for (const m of moves) if (!way.includes(m)) m.cancel();
    this.#ways.clear();
    for (const m of way) { m.currentTime = HELD / 2; m.play(); }
    this.#shown = way;
    return true;
  }
  /** Everything let go: the mode has been changed, or what was made is of a mode that has gone. */
  forget(): void {
    for (const moves of this.#ways.values()) for (const m of moves) m.cancel();
    this.#ways.clear();
    for (const m of this.#shown ?? []) m.cancel();
    this.#shown = null;
  }
}
