// The history of a piece's markings: every thing a player did, one row each,
// kept with the piece on the server.
//
// A row names the markings it put on the page and the ones it took off.
// Undoing it takes the first off and puts the second back, under the ids
// they had; redoing does the opposite.  Nothing else about a marking can
// change, so a row can be undone after a reload, or on another device, from
// nothing but the row.  A row is done, undone (greyed, and can be redone),
// or dropped: undone, and then something new was done.
//
// Pure functions.  `markstore.ts` holds the list and the queue.
import type { Marking } from "./marks";
import { LAYERS } from "./viewer";
import { spanDef, stampDef } from "./stamps";

export type ActionKind = "pen" | "highlight" | "stamp" | "line" | "text" | "erase" | "clear" | "move" | "size"
  | "colour" | "layer" | "edit" | "remove";
export type ActionState = "done" | "undone" | "dropped";

/** What a device tells the server about a thing done. */
export type ActionRecord = {
  id: string; kind: ActionKind; label: string; surface: "score" | "scan"; page: number | null;
  added: string[]; removed: string[]; at?: number;
};
/** A row of the history.  `seq` is its place in the piece's history; a row
 *  not yet on the server has none and stands after those that have. */
export type Action = ActionRecord & { seq: number | null; at: number; state: ActionState; mine: boolean };

export type HistoryOp =
  | { op: "remove"; id: string } | { op: "restore"; id: string }
  | { op: "state"; id: string; state: ActionState };

/** Why a step was made, where that cannot be told from what it added and removed. */
export type Hint = "erase" | "clear" | "unplaced" | "remove" | "move" | "size" | "colour" | "layer" | "edit" | "end";

function nameOf(m: Marking): string {
  if (m.kind === "ink") return m.tool === "highlighter" ? "highlight" : "pen stroke";
  if (m.kind === "text") return "text";
  return (stampDef(m.stamp)?.label ?? spanDef(m.stamp)?.label ?? "stamp").toLowerCase();
}
const short = (text: string) => (text.length > 28 ? `${text.slice(0, 27).trimEnd()}…` : text);

/** A row's few words and its kind, from what a step put on and took off. */
export function describe(added: Marking[], removed: Marking[], hint?: Hint, page?: number | null): { kind: ActionKind; label: string } {
  const one = added[0] ?? removed[0];
  if (!one) return { kind: "remove", label: "Nothing" };
  if (hint === "clear") return { kind: "clear", label: page ? `Cleared page ${page}` : "Cleared the page" };
  if (hint === "unplaced") return { kind: "remove", label: removed.length === 1 ? "Removed a marking with no bar" : `Removed ${removed.length} markings with no bar` };
  if (!added.length) {
    const what = removed.length === 1 ? nameOf(removed[0]) : `${removed.length} markings`;
    return hint === "remove" ? { kind: "remove", label: `Removed ${what}` } : { kind: "erase", label: `Erased ${what}` };
  }
  if (removed.length) {
    const what = nameOf(added[0]);
    if (hint === "size") return { kind: "size", label: `Resized ${what}` };
    if (hint === "colour") return { kind: "colour", label: `Recoloured ${what}` };
    if (hint === "layer") return { kind: "layer", label: `Moved ${what} to ${LAYERS.find((l) => l.id === added[0].layer)?.label ?? "another layer"}` };
    if (hint === "edit") return { kind: "edit", label: added[0].kind === "text" ? `Text changed to: ${short(added[0].text)}` : `Changed ${what}` };
    if (hint === "end") return { kind: "move", label: `Moved an end of ${what}` };
    return { kind: "move", label: `Moved ${what}` };
  }
  if (one.kind === "ink") return one.tool === "highlighter" ? { kind: "highlight", label: "Highlight" } : { kind: "pen", label: "Pen stroke" };
  if (one.kind === "text") return { kind: "text", label: `Text: ${short(one.text)}` };
  const stamp = stampDef(one.stamp);
  if (stamp) return { kind: "stamp", label: `Stamp: ${stamp.label.toLowerCase()}` };
  return { kind: "line", label: spanDef(one.stamp)?.label ?? "Line" };
}

/** The rows in the piece's order (rows not yet on the server last, in the
 *  order they were made), without the dropped ones. */
export function ordered(actions: Action[]): Action[] {
  return actions.map((a, i) => [a, i] as const).filter(([a]) => a.state !== "dropped")
    .sort(([a, i], [b, j]) => (a.seq ?? Infinity) - (b.seq ?? Infinity) || i - j).map(([a]) => a);
}

/** The row an undo takes back: the last one that is done. */
export function undoTarget(actions: Action[]): Action | null {
  const rows = ordered(actions);
  for (let i = rows.length - 1; i >= 0; i--) if (rows[i].state === "done") return rows[i];
  return null;
}

/** The row a redo does again: the first one that is undone. */
export function redoTarget(actions: Action[]): Action | null {
  return ordered(actions).find((a) => a.state === "undone") ?? null;
}

/** Where the piece stands in its history: the place of the last done row, or -1. */
export function position(actions: Action[]): number {
  const rows = ordered(actions);
  for (let i = rows.length - 1; i >= 0; i--) if (rows[i].state === "done") return i;
  return -1;
}

/**
 * Take a row back: off with what it put on, back with what it took off.
 * Only its own effect: a marking it put on that something later already
 * took off is left off, and one it took off that is already back is left.
 * `missed` counts those, so the player can be told the row was only partly
 * there to undo.
 */
export function reversal(action: Action, live: (id: string) => boolean): { ops: HistoryOp[]; missed: number } {
  const off = action.added.filter(live), back = action.removed.filter((id) => !live(id));
  return {
    ops: [...off.map((id): HistoryOp => ({ op: "remove", id })), ...back.map((id): HistoryOp => ({ op: "restore", id })),
          { op: "state", id: action.id, state: "undone" }],
    missed: action.added.length - off.length + action.removed.length - back.length,
  };
}

/** Do a row again: off with what it took off, back with what it put on. */
export function replay(action: Action, live: (id: string) => boolean): { ops: HistoryOp[]; missed: number } {
  const off = action.removed.filter(live), back = action.added.filter((id) => !live(id));
  return {
    ops: [...off.map((id): HistoryOp => ({ op: "remove", id })), ...back.map((id): HistoryOp => ({ op: "restore", id })),
          { op: "state", id: action.id, state: "done" }],
    missed: action.added.length - back.length + action.removed.length - off.length,
  };
}

/**
 * Go to the state the piece was in just after row `index` (in `ordered`
 * order; -1: before the first row held).  Every done row after it is to be
 * undone, the newest first; every undone row up to it done again, the
 * oldest first.
 */
export function jumpPlan(actions: Action[], index: number): { action: Action; to: "done" | "undone" }[] {
  const rows = ordered(actions);
  const plan: { action: Action; to: "done" | "undone" }[] = [];
  for (let i = rows.length - 1; i > index; i--) if (rows[i].state === "done") plan.push({ action: rows[i], to: "undone" });
  for (let i = 0; i <= index && i < rows.length; i++) if (rows[i].state === "undone") plan.push({ action: rows[i], to: "done" });
  return plan;
}

/** Rows taken in from the server over the ones held: a row is replaced by
 *  its newer self, a dropped one goes. */
export function taken(held: Action[], fresh: Action[]): Action[] {
  const by = new Map(held.map((a) => [a.id, a] as const));
  for (const a of fresh) by.set(a.id, a);
  return ordered([...by.values()]);
}
