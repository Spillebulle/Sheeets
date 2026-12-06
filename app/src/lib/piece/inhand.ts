// What the stand draws while a marking is in the hand: a stamp or a span not
// put down yet, and the box and handles round the marking picked.  Moved from
// the 0.6.2 viewer, bodies kept.
import { bounds, unitOf, type Marking, type Placed, type View } from "../marks";
import type { Picked } from "../pages";
import type { Settings } from "../viewer";

type At = { page: number; view: View };

export function stampInHand(x: number, y: number, loc: At, settings: Settings): Placed {
  const m: Marking = { id: "in-hand", kind: "stamp", layer: settings.layer, colour: settings.colour, stamp: settings.stamp,
    size: settings.stampSize, anchor: { surface: "scan", page: loc.page, x, y } };
  return { m, page: loc.page, x, y, unit: unitOf(loc.view), x2: x, y2: y };
}

export function spanInHand(x1: number, y1: number, x2: number, y2: number, loc: At, settings: Settings): Placed {
  const m: Marking = { id: "in-hand", kind: "span", layer: settings.layer, colour: settings.colour, stamp: settings.stamp,
    size: 0.8 * settings.stampSize, anchor: { surface: "scan", page: loc.page, x: x1, y: y1 },
    to: { surface: "scan", page: loc.page, x: x2, y: y2 }, d: [0, 0] };
  return { m, page: loc.page, x: x1, y: y1, unit: unitOf(loc.view), x2, y2 };
}

/** The box round a marking picked, never smaller than a finger can find, and its handles. */
export function pickBox(p: Placed): Picked {
  const b = bounds(p), least = 0.012;
  const padX = Math.max(0.004, (least - (b.x1 - b.x0)) / 2), padY = Math.max(0.004, (least - (b.y1 - b.y0)) / 2);
  const rect = { x0: b.x0 - padX, y0: b.y0 - padY, x1: b.x1 + padX, y1: b.y1 + padY };
  const handles = p.m.kind === "span"
    ? [{ x: p.x, y: p.y, kind: "start" }, { x: p.x2, y: p.y2, kind: "end" }]
    : [{ x: rect.x1, y: rect.y1, kind: "size" }];
  return { rect, handles };
}
