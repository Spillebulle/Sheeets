// What a press will show, laid over the page while the finger is still down
// (2026-12-22).
//
// Sorting the library took the owner's tablet 106 ms from the finger lifting
// to the rows in their new order: 38 of them moving 166 rows, 48 styling and
// painting the sixteen that come into sight.  None of it can be skipped, but
// a finger is down for 60 to 150 ms before it lifts, and where it is down
// says what it will ask for.  So the rows it would show are copied onto a
// sheet over the list then, unseen (`opacity: 0`), and the lift only shows
// the sheet, which the compositor does by itself; the list is sorted under it
// in the frames that follow, and the sheet goes.
//
// A finger that lifts before the sheet is whole, or slides off, costs nothing
// but the sheet: the press is then answered as before.

export type Sheet = {
  /** Shown, in the next frame there is.  False where it is not whole: nothing is shown. */
  show(): boolean;
  /** Taken away. */
  drop(): void;
};

const HOLD_MS = 1000;
type Options = {
  /** The row the sheet begins at, where that is not the first: the rows above it stay as they are. */
  from?: HTMLElement;
  /** How many rows are put on in one frame, where not all at once.  Few at a
   *  time took longer: each group had the page styled, laid out and painted
   *  again, 25 ms of the owner's tablet, and a tap of 110 ms was over first. */
  group?: number;
};

/** A sheet over `list` (its nearest box with a position) with copies of `rows`, a few a frame. */
export function sheetOver(list: HTMLElement, rows: (() => Node | null)[], { from, group = Infinity }: Options = {}): Sheet {
  const el = document.createElement("div"), left = [...rows];
  // (measured, not `offsetTop`: a row begins at a fraction of a pixel, and all under it would move by that)
  const room = (list.offsetParent ?? list).getBoundingClientRect(), box = list.getBoundingClientRect(), top = (from ?? list).getBoundingClientRect().top - room.top;
  el.className = `${list.className} ahead`;
  el.setAttribute("aria-hidden", "true");
  el.inert = true;
  el.style.cssText = `position:absolute;margin:0;left:${box.left - room.left}px;top:${top}px;width:${box.width}px;opacity:0;will-change:opacity;pointer-events:none;z-index:1`
    + (from ? ";border-top:0;border-top-left-radius:0;border-top-right-radius:0" : "");
  let whole = false, gone = false, frame = 0, timer: ReturnType<typeof setTimeout> | undefined, move: Animation | null = null;
  const soon = (work: () => void) => { frame = requestAnimationFrame(() => { timer = setTimeout(work, 0); }); };
  const put = () => {
    for (const row of left.splice(0, group)) {
      const node = row();
      // (a row that cannot be copied: no sheet, rather than one with a row missing)
      if (!node) { drop(); return; }
      if (node instanceof Element) for (const n of [node, ...node.querySelectorAll("[id]")]) n.removeAttribute("id");
      el.append(node);
    }
    if (!el.isConnected) list.after(el);
    if (left.length) { soon(put); return; }
    if (typeof el.animate === "function") {
      move = el.animate([{ opacity: 0, offset: 0 }, { opacity: 1, offset: 0.0001 }, { opacity: 1, offset: 1 }], { duration: HOLD_MS, fill: "both" });
      move.pause();
    }
    // (from this frame on: nothing can come between a frame's beginning and its being painted)
    frame = requestAnimationFrame(() => { whole = !gone && covers(el, list); });
  };
  const drop = () => { gone = true; whole = false; cancelAnimationFrame(frame); clearTimeout(timer); move?.cancel(); el.remove(); };
  soon(put);
  return {
    show() {
      if (!whole || gone) return false;
      if (move) { move.currentTime = HOLD_MS / 2; move.play(); } else el.style.opacity = "1";
      return true;
    },
    drop,
  };
}

/** Whether the sheet hides all of the list that can be seen under it. */
function covers(el: HTMLElement, list: HTMLElement): boolean {
  const end = list.getBoundingClientRect().bottom;
  return el.getBoundingClientRect().bottom >= Math.min(end, innerHeight) - 1;
}
