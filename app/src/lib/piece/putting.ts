// Something drawn, typed or moved on a page of Play, put in its bar.
//
// The page under the pen can change while it is down: another device's edit,
// a save.  The new drawing is known before it is on the screen, and on the
// screen before its staves are measured.  Asked then, the page said "no bar
// here", and the stroke was dropped at the lift without a word (4 of 45 on
// the owner's tablet, a typed word 7 of 16: qa, 2027-01-01).  So a press
// takes the page as it is on the screen, and what is made there is anchored
// by that page, whatever has come since; and where even that is not known it
// lies where it was drawn (`Markings.loose`) until it is.
import { describe, type Hint } from "../history";
import type { Preview } from "../editor";
import { anchored, unitOf, type Marking, type PageIndex, type Put, type View } from "../marks";
import type { Entry } from "./entries.svelte";
import type { Places } from "./places.svelte";

type Boxes = { boxes: PageIndex["boxes"]; unit: number };
/** A page as it is in the document (`Page`). */
export type Sheet = { onScreen(): Preview | null; staffBoxes(of?: string): Boxes | null } | null | undefined;

/** A page at a press.  `on`: its drawing on the screen (none on the original, or where nothing is drawn yet); `got`:
 *  its staves, where they were known or could be measured; `unit`: what shapes are drawn in. */
export type Pressed = { e: Entry; page: number; on: Preview | null; got: Boxes | null; unit: number };

const drawnOn = (e: Entry, page: number, sheet: Sheet) => (e.surface === "scan" ? null : sheet?.onScreen() ?? e.drawing?.now(page) ?? null);

/** `measured`: its staves had to be measured for this. */
export function press(places: Places, e: Entry, page: number, sheet: Sheet, measured: (on: Preview, got: Boxes) => void): Pressed {
  const on = drawnOn(e, page, sheet);
  let got = on ? places.staves(on) : null;
  if (on && !got && (got = sheet?.staffBoxes(on.svg) ?? null)) measured(on, got);
  const view = places.viewOf(e, page), known = view?.surface === "scan" || !!view?.index.boxes.length;
  return { e, page, on, got, unit: known ? unitOf(view!) : got?.unit ?? 0.03 };
}

/** What is made there is anchored by this: null where no bar is known. */
function viewAt(places: Places, at: Pressed, sheet: Sheet): View | null {
  if (at.e.surface === "scan") return { surface: "scan" };
  const on = at.on ?? drawnOn(at.e, at.page, sheet);
  return on ? places.viewOn(at.e, on, at.got ?? sheet?.staffBoxes(on.svg) ?? null) : null;
}

/** An anchor for a marking not anchored yet. */
export const nowhere = (at: Pressed, x: number, y: number) => ({ surface: "scan", page: at.page, x, y }) as const;

/** Put a marking on the page, where it was drawn or moved to.  Nothing seen on the page is dropped. */
export function put(places: Places, at: Pressed, sheet: Sheet, one: Omit<Put, "page">, removed: Marking[] = [], hint?: Hint): void {
  const whole: Put = { m: one.m, page: at.page, x: one.x, y: one.y, x2: one.x2, y2: one.y2, unit: one.unit };
  const view = viewAt(places, at, sheet), m = view && anchored(whole, view);
  const said = { ...describe([m ?? one.m], removed, hint, at.page), surface: at.e.surface, page: at.page };
  if (m) {
    if (view.surface === "score") places.stand(at.e, { ...whole, m, unit: unitOf(view) });
    at.e.marks.act({ added: [m], removed }, said);
  }
  else at.e.marks.hold({ ...whole, removed: removed.map((r) => r.id), said });
}

/** Put in its bar what lies loose on a page whose bars are known by now.  Whether there was any. */
export function settle(places: Places, e: Entry): boolean {
  let some = false;
  const d = e.drawing;
  if (d && e.surface === "score") for (const page of new Set(e.marks.loose.map((one) => one.page))) {
    const p = d.shown.get(Math.min(page, d.pages || page)), view = p && places.has(p) ? places.viewOn(e, p, null) : null;
    if (view && e.marks.settle(p!.page, p!.pages, (one) => anchored({ ...one, page: p!.page }, view))) some = true;
  }
  return some;
}
