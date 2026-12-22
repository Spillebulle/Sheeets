// What of a piece the stand shows, and how many pages that is.  In Play what
// the piece was left on; in Check always the reading, once it has a drawing.
type Shown = { surface: "score" | "scan"; drawing: { pages: number } | null; counted: number; scanPages: number };

export const surfaceIn = (e: Shown, check: boolean): "score" | "scan" => (check && e.drawing ? "score" : e.surface);

/** Whether it is known how many pages of the reading there are. */
export const pagesKnown = (e: Shown): boolean => (e.drawing?.pages || e.counted) > 0;

/** How many pages an entry has on the stand.  A piece left on its original
 *  has its drawing made after it is shown, and for a moment that drawing does
 *  not know its pages: in Check that is one page to come, never none.  None
 *  is a card, which is only played: Check was left for Play, whose page is the
 *  original's, so Check was entered again, 500 times over until Svelte gave
 *  up (3-4 s of the owner's tablet at every opening, 2026-12-22). */
export function pagesIn(e: Shown, check: boolean): number {
  if (surfaceIn(e, check) === "scan") return e.scanPages;
  return e.drawing?.pages || e.counted || (check && e.drawing ? 1 : 0);
}
