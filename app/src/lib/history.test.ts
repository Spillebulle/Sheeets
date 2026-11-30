import { describe as group, expect, it } from "vitest";
import { describe, jumpPlan, ordered, position, redoTarget, replay, reversal, taken, undoTarget, type Action } from "./history";
import type { Ink, Span, Stamp, Text } from "./marks";

const anchor = { surface: "scan" as const, page: 4, x: 0.5, y: 0.5 };
const pen: Ink = { id: "pen-1", kind: "ink", layer: "mine", colour: "red", anchor, tool: "pen", width: 0.07, points: [0, 0, 0.5] };
const glow: Ink = { ...pen, id: "glow-1", tool: "highlighter" };
const accent: Stamp = { id: "acc-1", kind: "stamp", layer: "mine", colour: "red", anchor, stamp: "accent", size: 1 };
const cresc: Span = { id: "cre-1", kind: "span", layer: "mine", colour: "red", anchor, to: anchor, d: [0, 0], stamp: "cresc", size: 1 };
const note: Text = { id: "txt-1", kind: "text", layer: "mine", colour: "red", anchor, text: "watch the conductor here, he slows down", size: 1 };

const row = (id: string, seq: number | null, state: Action["state"] = "done", added: string[] = [id], removed: string[] = []): Action =>
  ({ id, seq, state, kind: "pen", label: id, surface: "scan", page: 1, at: 0, mine: true, added, removed });

group("what a row of the history is called", () => {
  it("is what was put on the page", () => {
    expect(describe([pen], [])).toEqual({ kind: "pen", label: "Pen stroke" });
    expect(describe([glow], [])).toEqual({ kind: "highlight", label: "Highlight" });
    expect(describe([accent], [])).toEqual({ kind: "stamp", label: "Stamp: accent" });
    expect(describe([cresc], []).kind).toBe("line");
    expect(describe([cresc], []).label.toLowerCase()).toContain("cresc");
    expect(describe([note], [])).toEqual({ kind: "text", label: "Text: watch the conductor here, h…" });
  });

  it("is what was done to what was there", () => {
    expect(describe([{ ...cresc, id: "cre-2" }], [cresc], "move").label).toMatch(/^Moved cresc/i);
    expect(describe([{ ...accent, id: "acc-2" }], [accent], "size")).toEqual({ kind: "size", label: "Resized accent" });
    expect(describe([{ ...accent, id: "acc-2" }], [accent], "colour")).toEqual({ kind: "colour", label: "Recoloured accent" });
    expect(describe([{ ...accent, id: "acc-2", layer: "practice" }], [accent], "layer")).toEqual({ kind: "layer", label: "Moved accent to Practice" });
    expect(describe([{ ...note, id: "txt-2", text: "slower" }], [note], "edit")).toEqual({ kind: "edit", label: "Text changed to: slower" });
    expect(describe([{ ...cresc, id: "cre-2" }], [cresc], "end").label).toMatch(/^Moved an end of cresc/i);
    expect(describe([{ ...pen, id: "pen-2" }], [pen])).toEqual({ kind: "move", label: "Moved pen stroke" });
  });

  it("is what was taken off, and how", () => {
    expect(describe([], [pen], "erase")).toEqual({ kind: "erase", label: "Erased pen stroke" });
    expect(describe([], [pen, accent, note], "erase")).toEqual({ kind: "erase", label: "Erased 3 markings" });
    expect(describe([], [pen, accent], "clear", 4)).toEqual({ kind: "clear", label: "Cleared page 4" });
    expect(describe([], [accent], "remove")).toEqual({ kind: "remove", label: "Removed accent" });
    expect(describe([], [accent], "unplaced")).toEqual({ kind: "remove", label: "Removed a marking with no bar" });
  });
});

group("the rows", () => {
  const rows = [row("c", 3, "undone"), row("local", null), row("a", 1), row("x", 2, "dropped"), row("d", 4, "undone")];

  it("are in the piece's order, the ones not yet on the server last, the dropped ones gone", () => {
    expect(ordered(rows).map((a) => a.id)).toEqual(["a", "c", "d", "local"]);
  });

  it("have a last done row to undo and a first undone row to redo", () => {
    expect(undoTarget(rows)?.id).toBe("local");
    expect(redoTarget(rows)?.id).toBe("c");
    expect(position(rows)).toBe(3);
    expect(undoTarget([row("a", 1, "undone")])).toBeNull();
    expect(redoTarget([row("a", 1)])).toBeNull();
    expect(position([row("a", 1, "undone")])).toBe(-1);
  });

  it("take in the server's newer selves, and lose the ones the server says were dropped", () => {
    const now = taken([row("a", 1), row("b", 2, "undone")], [row("b", 2, "dropped"), row("c", 3)]);
    expect(now.map((a) => `${a.id}:${a.state}`)).toEqual(["a:done", "c:done"]);
  });
});

group("taking a row back and doing it again", () => {
  const moved = row("move", 2, "done", ["new"], ["old"]);
  const on = (...ids: string[]) => (id: string) => ids.includes(id);

  it("is off with what it put on and back with what it took off, and the other way round", () => {
    expect(reversal(moved, on("new"))).toEqual({ missed: 0, ops: [
      { op: "remove", id: "new" }, { op: "restore", id: "old" }, { op: "state", id: "move", state: "undone" }] });
    expect(replay({ ...moved, state: "undone" }, on("old"))).toEqual({ missed: 0, ops: [
      { op: "remove", id: "old" }, { op: "restore", id: "new" }, { op: "state", id: "move", state: "done" }] });
  });

  it("leaves alone what something later already changed, and counts it", () => {
    // what it put on was taken off since, and what it took off is back already
    expect(reversal(moved, on("old"))).toEqual({ missed: 2, ops: [{ op: "state", id: "move", state: "undone" }] });
  });
});

group("going straight to a row", () => {
  const rows = [row("a", 1), row("b", 2), row("c", 3), row("d", 4, "undone"), row("e", 5, "undone")];
  const plan = (index: number) => jumpPlan(rows, index).map((s) => `${s.action.id}>${s.to}`);

  it("undoes every done row after it, the newest first", () => {
    expect(plan(0)).toEqual(["c>undone", "b>undone"]);
    expect(plan(-1)).toEqual(["c>undone", "b>undone", "a>undone"]);
  });

  it("does again every undone row up to it, the oldest first", () => {
    expect(plan(4)).toEqual(["d>done", "e>done"]);
    expect(plan(3)).toEqual(["d>done"]);
  });

  it("does nothing where the piece already stands there", () => {
    expect(plan(2)).toEqual([]);
  });
});
