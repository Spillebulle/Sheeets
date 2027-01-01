// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { emptyHistory, push, type History, type Op } from "../editor";
import type { Entries } from "./entries.svelte";
import { Editing } from "./editing.svelte";
import { EditSession } from "./editsession.svelte";
import type { DeskLike } from "./drawing.svelte";
import type { Version } from "../types";

const steps: Op[][] = Array.from({ length: 6 }, (_, k) => [{ op: "move", part: "P1", measure: k }]);
function hist(n: number): History {
  let h = emptyHistory();
  for (let k = 0; k < n; k++) h = push(h, steps[k]);
  return h;
}

function fakeApi() {
  let made = 0;
  const api = {
    posts: [] as { path: string; body: { ops?: Op[] } }[],
    async get<T>(): Promise<T> { return {} as T; },
    async post<T>(path: string, body: { ops?: Op[] }): Promise<T> { api.posts.push({ path, body }); return { version: `v${++made}` } as T; },
  };
  return api;
}
const fakeEntries = () => ({ list: [], batchSaved: () => {}, editsOf: null }) as unknown as Entries;

type Inside = { sessions: Map<string, unknown>; pressed(id: string, h: History): void };

let api: ReturnType<typeof fakeApi>;
let editing: Editing;
beforeEach(() => { vi.useFakeTimers(); localStorage.clear(); api = fakeApi(); });
afterEach(() => { editing?.close(); vi.useRealTimers(); });

/** An editing state with two presses passed on, and a third still in the
 *  session's queue that is done 30 ms after it is waited for. */
function withQueuedPress() {
  editing = new Editing(api as never, fakeEntries(), "");
  const a = editing.autosaveOf("p1", "v0");
  const inside = editing as unknown as Inside;
  inside.sessions.set("p1", { saved: async () => {}, idle: () => new Promise<void>((done) => setTimeout(() => { inside.pressed("p1", hist(3)); done(); }, 30)) });
  inside.pressed("p1", hist(2));
  return a;
}

describe("Ctrl+S", () => {
  it("sends a press made in the last frame, not yet passed to autosave, in the same batch", async () => {
    editing = new Editing(api as never, fakeEntries(), "");
    editing.autosaveOf("p1", "v0");
    (editing as unknown as Inside).pressed("p1", hist(2));     // waiting for its frame to be painted
    void editing.flush("p1");
    await vi.advanceTimersByTimeAsync(0);
    expect(api.posts.map((p) => p.body.ops?.length)).toEqual([2]);
  });
});

describe("another device saved the piece", () => {
  it("closing the question does what its default choice does: the edits go on top", async () => {
    editing = new Editing(api as never, fakeEntries(), "");
    const a = editing.autosaveOf("p1", "v0");
    const asked = (a as unknown as { ask: (q: { changes: number; at: number }) => Promise<string> }).ask({ changes: 2, at: 0 });
    expect(editing.asking?.changes).toBe(2);
    editing.asking!.dismiss();
    await expect(asked).resolves.toBe("on-top");
    expect(editing.asking).toBeNull();
  });
});

describe("leaving with presses still queued", () => {
  it("pagehide posts exactly one batch, holding the press still queued", async () => {
    withQueuedPress();
    window.dispatchEvent(new Event("pagehide"));
    await vi.advanceTimersByTimeAsync(200);
    expect(api.posts.map((p) => p.body.ops?.length)).toEqual([3]);
  });

  it("back (flushAll) posts exactly one batch", async () => {
    withQueuedPress();
    void editing.flushAll();
    await vi.advanceTimersByTimeAsync(200);
    expect(api.posts).toHaveLength(1);
    expect(api.posts[0].body.ops).toHaveLength(3);
  });

  it("the presses already made are on the device before anything is waited for", () => {
    withQueuedPress();
    void editing.flushAll();
    expect(localStorage.getItem("sheeets.unsent.p1")).toContain('"measure":1');
  });

  it("closing the screen closes autosave only after its batch is handed over", async () => {
    const a = withQueuedPress();
    const closed = vi.spyOn(a, "close");
    editing.close();
    await vi.advanceTimersByTimeAsync(10);
    expect(closed).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(200);
    expect(api.posts).toHaveLength(1);
    expect(api.posts[0].body.ops).toHaveLength(3);
    expect(closed).toHaveBeenCalled();
  });
});

describe("opened from the device's copy, and the server has a newer version", () => {
  const opened = () => {
    const recount = vi.fn();
    const entries = { list: [{ pieceId: "p1", versionId: "v0" }], batchSaved: vi.fn(), editsOf: null, versionMade: vi.fn(), indexOf: () => 0, recount, notice: "" } as unknown as Entries;
    editing = new Editing(api as never, entries, "");
    return { entries, recount };
  };
  it("where nothing was done here, the edits' keeper moves to it: the next edit is made on it", async () => {
    const { entries } = opened();
    entries.elsewhere("p1", "v7");
    (editing as unknown as Inside).pressed("p1", hist(1));
    await editing.flush("p1");
    await vi.advanceTimersByTimeAsync(0);
    expect(api.posts.map((p) => p.path)).toEqual(["/api/versions/v7/edits"]);
  });
  it("an edit begun before the answer stays on the version it was made on, and goes the way of any other device's", async () => {
    const { entries } = opened();
    editing.autosaveOf("p1", "v0");
    (editing as unknown as Inside).pressed("p1", hist(1));      // not yet handed on
    entries.elsewhere("p1", "v7");
    await editing.flush("p1");
    await vi.advanceTimersByTimeAsync(0);
    expect(api.posts.map((p) => [p.path, p.body.ops?.length])).toEqual([["/api/versions/v0/edits", 1]]);     // the server answers 409 where another saved
  });
  it("an edit kept unsent from last time is not moved either", async () => {
    const { entries } = opened();
    const a = editing.autosaveOf("p1", "v0");
    a.pressed(hist(2));
    entries.elsewhere("p1", "v7");
    expect(a.unsent?.base).toBe("v0");
  });
});

describe("an undo back past a save", () => {
  it("has the drawing asked with the edits that version lacks, not with those it holds once more", async () => {
    // (a bar put in and saved, something else saved, that undone: the pages beside the one shown had the bar twice)
    const entries = fakeEntries();
    editing = new Editing(api as never, entries, "");
    const desk = { saved: async () => {}, post: async () => ({}), ready: () => false, open: async () => {}, quick: async () => null };
    const [put, note] = [{ op: "insert-bar", part: "P1", measure: 6 }, { op: "pitch", part: "P1", measure: 2, notes: [0] }] as Op[];
    const s = new EditSession({ desk: desk as unknown as DeskLike, drawing: null, base: { id: "v1" } as Version, onpush: () => {} });
    (editing as unknown as Inside).sessions.set("p1", s);
    s.push([put]); await s.saved("v2", [put]);
    s.push([note]); await s.saved("v3", [put, note]);
    expect(entries.editsOf("p1")).toEqual({ on: "v3", ops: [] });
    void s.stepBack();
    expect(entries.editsOf("p1")).toEqual({ on: "v2", ops: [] });
  });
});
