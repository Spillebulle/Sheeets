// What one mode hands the next on the piece screen: where Play was, so that
// Edit opens on that page with the same music under the middle of the screen,
// and Play comes back to the bar Edit left.  Pure functions.
import type { Zoom } from "../viewer";

/** `card`: a set list's card before the entry is on the stand, not its page. */
export type PlayPlace = { entry: number; page: number; surface: "score" | "scan"; zoom: Zoom; two: boolean; card?: boolean };
type Box = { width: number; height: number };

/** The page of the reading Edit opens on.  On the reading, the page Play
 *  shows; on the original, the page of the bar last seen on the reading (a
 *  bar drawn, from 0), and the first page where none was or the drawing does
 *  not know yet where its pages begin. */
export function deskPage(place: PlayPlace, starts: number[], bookmarkBar: number | null): number {
  if (place.surface === "score") return place.page;
  if (bookmarkBar === null || !starts.length) return 1;
  let at = 0;
  for (let k = 0; k < starts.length && starts[k] <= bookmarkBar; k++) at = k;
  return at + 1;
}

/** The stored bar a drawn bar came from (`Preview.origins`), or, for a bar
 *  the edits put in, the nearest before it that has one; null where none does. */
export function storedOf(origins: (number | null)[], draft: number): number | null {
  for (let k = Math.min(draft, origins.length - 1); k >= 0; k--) {
    const o = origins[k];
    if (o !== null && o !== undefined) return o;
  }
  return null;
}

/** Play's page held closer, as the desk's size: the nearest quarter, from
 *  the page as Play shows it whole to four times that. */
export function deskZoomOf(z: Zoom): number {
  return Math.min(4, Math.max(1, Math.round(z.z * 4) / 4));
}

/** Where on the page (in fractions of it) the middle of Play's stage is.
 *  `page` is where the page stands on the stage before Play's zoom (a
 *  translate, then a scale from the top left corner) is applied. */
export function centreOf(z: Zoom, stage: Box, page: { left: number; top: number; width: number; height: number }): { fx: number; fy: number } {
  const x = (stage.width / 2 - z.x) / z.z, y = (stage.height / 2 - z.y) / z.z;
  return { fx: page.width ? (x - page.left) / page.width : 0, fy: page.height ? (y - page.top) / page.height : 0 };
}

/** How far a box showing a page of `page`'s size scrolls to have the place
 *  `at` in its middle, kept inside the page.  With the whole page shown, that
 *  is its top left corner. */
export function scrollFor(at: { fx: number; fy: number }, box: Box, page: Box): { left: number; top: number } {
  const clamp = (v: number, most: number) => Math.round(Math.max(0, Math.min(most, v)));
  return {
    left: clamp(at.fx * page.width - box.width / 2, page.width - box.width),
    top: clamp(at.fy * page.height - box.height / 2, page.height - box.height),
  };
}
