// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { emptyHistory, flat, push, type History, type Op } from "../editor";
import type { Version } from "../types";
import { Autosave, QUIET_MS, rebaseApplies, touched, type Diff } from "./autosave.svelte";

const op = (what: string, measure = 0, extra: Record<string, unknown> = {}): Op => ({ op: what, part: "P1", measure, ...extra });

// Histories made once, so that the same press is the same object, as the editor's are.
const made = new Map<string, Op[]>();
const step = (tag: string, k: number): Op[] => {
  const key = `${tag}:${k}`;
  if (!made.has(key)) made.set(key, [op("move", k, { tag })]);
  return made.get(key)!;
};
/** `n` presses, one operation each. */
function hist(n: number, tag = "a"): History {
  let h = emptyHistory();
  for (let k = 0; k < n; k++) h = push(h, step(tag, k));
  return h;
}

const version = (id: string): Version => ({ id, piece_id: "p1", parent_id: null, created: 0, provenance: {}, doubts: [], has_preview: true,
  warnings: [], readings: {} });

type Post = { path: string; body: unknown; failed?: boolean };
function moved409(moved: string) {
  return new ApiError("Another device saved this piece since.", 409, { message: "Another device saved this piece since.", moved });
}
type Answer = (path: string, body: unknown) => unknown;
function fakeApi() {
  let made = 0;
  const api = {
    posts: [] as Post[], gets: [] as string[], puts: [] as [string, unknown][], offline: false,
    answers: [] as Answer[],          // used in turn, then the default
    current: null as string | null,   // the piece's current version, as GET /api/pieces/<id> says; null: not said
    diff: { bars_old: 30, bars_new: 30, staves_old: 1, staves_new: 1, changes: [] } as Diff,
    async get<T>(path: string): Promise<T> {
      api.gets.push(path);
      if (api.offline) throw new ApiError("The server could not be reached.", 0);
      if (path.startsWith("/api/pieces/")) return { id: "p1", current_version_id: api.current } as T;
      return api.diff as T;
    },
    async post<T>(path: string, body?: unknown): Promise<T> {
      if (api.offline) { api.posts.push({ path, body, failed: true }); throw new ApiError("The server could not be reached.", 0); }
      // A take on a piece another device saved since `previous` is refused, as the server does.
      if (path.endsWith("/take") && api.current !== null && (body as { previous?: string }).previous !== api.current) {
        api.posts.push({ path, body, failed: true }); throw moved409(api.current);
      }
      api.posts.push({ path, body });
      const answer = api.answers.shift();
      if (answer) return answer(path, body) as T;
      return { version: `v${++made}` } as T;
    },
    async put<T>(path: string, body?: unknown): Promise<T> {
      if (api.offline) throw new ApiError("The server could not be reached.", 0);
      // Make current is refused where another device saved since `previous`, as the server does.
      if (api.current !== null && (body as { previous?: string }).previous !== api.current) throw moved409(api.current);
      api.puts.push([path, body]);
      return {} as T;
    },
  };
  return api;
}

function memory() {
  const kept = new Map<string, string>();
  return {
    kept,
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
    removeItem: (k: string) => void kept.delete(k),
  };
}

let api: ReturnType<typeof fakeApi>;
let storage: ReturnType<typeof memory>;
let seen: unknown[][];
let asked: { changes: number; at: number }[];
let answer: "on-top" | "discard";
const open: Autosave[] = [];

beforeEach(() => {
  vi.useFakeTimers();
  api = fakeApi(); storage = memory(); seen = []; asked = []; answer = "discard";
});
afterEach(() => { open.splice(0).forEach((a) => a.close()); vi.useRealTimers(); });

function autosave(base = "v0"): Autosave {
  const a = new Autosave({ api, storage, pieceId: "p1", base: version(base), now: () => 1000,
    ask: async (q) => { asked.push(q); return answer; } });
  a.onversion = (...args) => { seen.push(args); };
  open.push(a);
  return a;
}

const settle = () => vi.advanceTimersByTimeAsync(0);
const refusedMoved = (moved: string) => () => { throw moved409(moved); };

describe("autosave", () => {
  it("a press is on the device at once and sent three seconds after the last", async () => {
    const a = autosave(); a.pressed(hist(1));
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).history.done).toHaveLength(1);
    vi.advanceTimersByTime(2999); expect(api.posts).toHaveLength(0);
    a.pressed(hist(2)); vi.advanceTimersByTime(QUIET_MS); await settle();
    expect(api.posts).toEqual([{ path: "/api/versions/v0/edits", body: { ops: flat(hist(2)), previous: "v0", since: 0 } }]);
    expect(seen).toEqual([["v1", hist(2), 2, false]]);
    expect(a.line).toBe("Saved");
    expect(a.changes).toBe(0);
    expect(storage.getItem("sheeets.unsent.p1")).toBeNull();
  });

  it("changing mode sends at once", async () => {
    const a = autosave(); a.pressed(hist(1)); await a.flush();
    expect(api.posts).toHaveLength(1);
  });

  it("the next batch follows the version the last one made and says how many it already holds", async () => {
    const a = autosave(); a.pressed(hist(2)); await a.flush();
    a.pressed(hist(3)); await a.flush();
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v0/edits", body: { ops: flat(hist(3)), previous: "v1", since: 2 } });
    expect(seen.at(-1)).toEqual(["v2", hist(3), 3, false]);
  });

  it("an undo back past a batch is itself a change to send", async () => {
    const a = autosave(); a.pressed(hist(2)); await a.flush();
    a.pressed(hist(1));
    expect(a.changes).toBe(1);
    await a.flush();
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v0/edits", body: { ops: flat(hist(1)), previous: "v1", since: 2 } });
  });

  it("a press made while a batch is on its way waits for the next one", async () => {
    const a = autosave();
    let release!: () => void;
    api.answers.push(() => new Promise((r) => { release = () => r({ version: "v1" }); }));
    a.pressed(hist(1)); const first = a.flush(); await settle();
    a.pressed(hist(2)); expect(a.changes).toBe(2);
    release(); await first;
    expect(a.changes).toBe(1);
    expect(a.line).toBe("Saving");
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).sent).toBe(1);
    vi.advanceTimersByTime(QUIET_MS); await settle();
    expect(api.posts.at(-1)!.body).toEqual({ ops: flat(hist(2)), previous: "v1", since: 1 });
  });

  it("edits made offline survive the app being closed and are sent once when it can", async () => {
    api.offline = true; const gone = autosave(); gone.pressed(hist(2)); await vi.advanceTimersByTimeAsync(QUIET_MS);
    expect(gone.line).toBe("Not sent yet: no connection");
    gone.close();
    const again = autosave(); expect(again.changes).toBe(2);
    await settle(); expect(again.line).toBe("Not sent yet: no connection");
    api.offline = false; again.retry(); await settle();
    expect(api.posts.filter((p) => !p.failed)).toHaveLength(1);
    expect(again.line).toBe("Saved");
  });

  it("edits kept from before are said to be saving, not offline, until a send finds no connection", async () => {
    // It said "Not sent yet: no connection" whenever kept edits were taken in, online too (final review, M1).
    const gone = autosave(); api.offline = true; gone.pressed(hist(2)); gone.close();
    api.offline = false;
    const again = autosave();
    expect(again.line).toBe("Saving");
    await settle();
    expect(again.line).toBe("Saved");
    api.offline = true; again.pressed(hist(3)); again.close();
    const third = autosave();
    expect(third.line).toBe("Saving");
    await settle();
    expect(third.line).toBe("Not sent yet: no connection");
  });

  it("offline, it tries again every fifteen seconds and when the connection is back", async () => {
    api.offline = true; const a = autosave(); a.pressed(hist(1)); await vi.advanceTimersByTimeAsync(QUIET_MS);
    const tried = api.posts.length;
    await vi.advanceTimersByTimeAsync(15000);
    expect(api.posts.length).toBe(tried + 1);
    api.offline = false; window.dispatchEvent(new Event("online")); await settle();
    expect(api.posts.filter((p) => !p.failed)).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(30000);
    expect(api.posts.filter((p) => !p.failed)).toHaveLength(1);
  });

  it("the page going away sends what is unsent and leaves it on the device", async () => {
    const a = autosave(); a.pressed(hist(1));
    storage.kept.clear();                          // as though the press's write had not happened yet
    api.offline = true;
    window.dispatchEvent(new Event("pagehide")); await settle();
    expect(api.posts).toHaveLength(1);
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).history.done).toHaveLength(1);
  });

  it("a choice taken waits for the edits before it and is made on top of them", async () => {
    const a = autosave(); a.pressed(hist(1));
    const made = await a.take(3);
    expect(api.posts.map((p) => p.path)).toEqual(["/api/versions/v0/edits", "/api/versions/v1/doubts/3/take"]);
    expect(made).toBe("v2");
    expect(a.note).toBe("Undo starts again from the choice just taken.");
  });

  it("a choice taken offline waits and is made when the edits before it are sent", async () => {
    api.offline = true; const a = autosave(); a.pressed(hist(1));
    let made: string | null | undefined;
    void a.take(3, "snare").then((v) => { made = v; });
    await settle();
    expect(made).toBeUndefined();
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).takes).toEqual([{ doubt: 3, instrument: "snare" }]);
    api.offline = false; a.retry(); await settle(); await settle();
    expect(api.posts.filter((p) => !p.failed).map((p) => [p.path, p.body])).toEqual([
      ["/api/versions/v0/edits", { ops: flat(hist(1)), previous: "v0", since: 0 }],
      ["/api/versions/v1/doubts/3/take", { previous: "v1", instrument: "snare" }]]);
    expect(made).toBe("v2");
    expect(storage.getItem("sheeets.unsent.p1")).toBeNull();
  });

  it("a text written at a bar picked is sent with the bar and the text, and kept on the device until it is", async () => {
    api.offline = true; const a = autosave();
    let made: string | null | undefined;
    void a.take(4, undefined, { part: "P1", measure: 7 }, { part: "P1", measure: 7, text: "Xyloph." }).then((v) => { made = v; });
    await settle();
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).takes).toEqual([{ doubt: 4, part: "P1", measure: 7, write: { part: "P1", measure: 7, text: "Xyloph." } }]);
    api.offline = false; a.retry(); await settle(); await settle();
    expect(api.posts.filter((p) => !p.failed).map((p) => [p.path, p.body])).toEqual([
      ["/api/versions/v0/doubts/4/take", { previous: "v0", part: "P1", measure: 7, text: "Xyloph." }]]);
    expect(made).toBe("v1");
  });

  it("after a choice taken, the next edit is made on the version the choice made", async () => {
    const a = autosave(); a.pressed(hist(1)); await a.take(3);   // the take answers {version: "v2"}
    a.pressed(hist(1, "after")); await a.flush();
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v2/edits", body: { ops: flat(hist(1, "after")), previous: "v2", since: 0 } });
    expect(seen.at(-2)).toEqual(["v2", emptyHistory(), 0, true]);
  });

  it("another device's save under bars not touched: the edits go on top, and the history will say so", async () => {
    const a = autosave(); a.pressed(hist(2));
    api.answers.push(refusedMoved("v9"), () => ({ version: "v10" }));
    await a.flush();
    expect(api.gets).toEqual(["/api/versions/v0/diff/v9"]);
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v9/edits", body: { ops: flat(hist(2)), previous: "v9", since: 0, base: "v0" } });
    expect(seen.at(-1)).toEqual(["v10", { done: hist(2).done, undone: [] }, 2, true]);
    expect(a.note).toBe("Your changes went on top of a version saved on another device; undo stops there.");
    expect(a.changes).toBe(0);
  });

  it("after a rebase the next batch follows the rebased version and sends only what is new", async () => {
    // v0 -> batch v1 (2 ops, sent 2); 3 more presses; 409 moved v9; rebase posts the 3 to v9, answer v10
    const a = autosave(); a.pressed(hist(2)); await a.flush();
    a.pressed(hist(5));
    api.answers.push(refusedMoved("v9"), () => ({ version: "v10" }));
    await a.flush();
    const rebased3 = flat(hist(5)).slice(2);
    expect(api.gets).toEqual(["/api/versions/v1/diff/v9"]);
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v9/edits", body: { ops: rebased3, previous: "v9", since: 0, base: "v1" } });
    const [, history, sent, moved] = seen.at(-1) as [string, History, number, boolean];
    expect(history.done).toEqual(hist(5).done.slice(2));
    expect([sent, moved]).toEqual([3, true]);
    const extra1 = op("move", 9, { tag: "extra" });
    a.pressed(push(history, [extra1])); await a.flush();
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v9/edits", body: { ops: [...rebased3, extra1], previous: "v10", since: 3 } });
  });

  it("another device's save in the same bars: nothing is sent, nothing is lost, the owner is asked", async () => {
    let keptWhenAsked: unknown[] = [];
    const a = new Autosave({ api, storage, pieceId: "p1", base: version("v0"), now: () => 1000, ask: async (q) => {
      asked.push(q); keptWhenAsked = JSON.parse(storage.getItem("sheeets.unsent.p1")!).history.done; return "discard";
    } });
    a.onversion = (...args) => { seen.push(args); };
    open.push(a);
    a.pressed(hist(2));
    api.diff = { ...api.diff, changes: [{ part: "P1", new: 1, old: 1 }] };
    api.answers.push(refusedMoved("v9"));
    await a.flush();
    expect(asked).toEqual([{ changes: 2, at: 1000 }]);
    expect(api.posts).toHaveLength(1);
    expect(keptWhenAsked).toHaveLength(2);
    expect(seen).toEqual([["v9", emptyHistory(), 0, true]]);     // then discarded, as answered
    expect(a.changes).toBe(0);
    expect(storage.getItem("sheeets.unsent.p1")).toBeNull();
  });

  it("asked, and answered on top: the edits are put on the other device's version", async () => {
    answer = "on-top";
    const a = autosave(); a.pressed(hist(2));
    api.diff = { ...api.diff, bars_new: 31 };
    api.answers.push(refusedMoved("v9"), () => ({ version: "v10" }));
    await a.flush();
    expect(asked).toHaveLength(1);
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v9/edits", body: { ops: flat(hist(2)), previous: "v9", since: 0, base: "v0" } });
    expect(seen.at(-1)).toEqual(["v10", { done: hist(2).done, undone: [] }, 2, true]);
  });

  it("while the owner is asked, the unsent edits stay on the device", async () => {
    const a = new Autosave({ api, storage, pieceId: "p1", base: version("v0"), now: () => 1000, ask: () => new Promise(() => {}) });
    open.push(a);
    a.pressed(hist(2));
    api.diff = { ...api.diff, changes: [{ part: "P1", new: 0, old: 0 }] };
    api.answers.push(refusedMoved("v9"));
    void a.flush(); await settle(); await settle();
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).history.done).toHaveLength(2);
    a.retry(); void a.flush(); a.pressed(hist(3));
    await vi.advanceTimersByTimeAsync(30000);
    expect(api.posts).toHaveLength(1);
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).history.done).toHaveLength(3);
  });

  it("a range over several staves is asked about when the other device changed a lower staff inside it", async () => {
    const clear: Op = { op: "clear", part: "P1", measure: 3, to_part: "P3", to_measure: 5 };
    expect(rebaseApplies({ bars_old: 9, bars_new: 9, staves_old: 3, staves_new: 3, changes: [{ part: "P2", new: 4, old: 4 }] }, [clear])).toBe(false);
    expect(rebaseApplies({ bars_old: 9, bars_new: 9, staves_old: 3, staves_new: 3, changes: [{ part: "P2", new: 7, old: 7 }] }, [clear])).toBe(true);
    const a = autosave(); a.pressed(push(emptyHistory(), [clear]));
    api.diff = { bars_old: 9, bars_new: 9, staves_old: 3, staves_new: 3, changes: [{ part: "P2", new: 4, old: 4 }] };
    api.answers.push(refusedMoved("v9"));
    await a.flush();
    expect(asked).toHaveLength(1);
    expect(api.posts).toHaveLength(1);
  });

  it("a server failing while it restarts is tried again, waiting longer each time, and the line says it is waiting", async () => {
    const down = () => { throw new ApiError("The server answered 503.", 503); };
    api.answers.push(down, down);
    const a = autosave(); a.pressed(hist(2)); await a.flush();
    expect(a.line).toBe("Not sent yet: waiting for the server");
    await vi.advanceTimersByTimeAsync(1999); expect(api.posts).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1); expect(api.posts).toHaveLength(2);      // 2 s after the first
    await vi.advanceTimersByTimeAsync(3999); expect(api.posts).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1); expect(api.posts).toHaveLength(3);      // then 4 s
    expect(a.line).toBe("Saved");
    expect(api.posts.at(-1)!.body).toEqual({ ops: flat(hist(2)), previous: "v0", since: 0 });
  });

  it("an operation the server refuses is dropped alone, the reason said, and the rest saved", async () => {
    const dropped: History[] = [];
    const a = autosave(); a.ondropped = (h) => { dropped.push(h); };
    a.pressed(hist(3));
    api.answers.push(() => { throw new ApiError("There is no note there to move.", 409, { message: "There is no note there to move.", op: 1 }); });
    await a.flush();
    const left = [...hist(3).done[0], ...hist(3).done[2]];
    expect(api.posts.at(-1)!.body).toEqual({ ops: left, previous: "v0", since: 0 });
    expect(dropped).toEqual([{ done: [hist(3).done[0], hist(3).done[2]], undone: [] }]);
    expect(a.note).toBe("There is no note there to move.");
    expect(a.line).toBe("Saved");
    a.pressed(push(dropped[0], [op("move", 7)])); await a.flush();
    expect((api.posts.at(-1)!.body as { ops: Op[] }).ops).not.toContain(hist(3).done[1][0]);
  });

  it("any other refusal keeps the edits on the device, says saving failed and why, and tries again later", async () => {
    const no = () => { throw new ApiError("This version cannot be edited.", 422); };
    api.answers.push(no, no);
    const a = autosave(); a.pressed(hist(2)); await a.flush();
    expect(a.line).toBe("Saving failed: This version cannot be edited.");
    expect(a.changes).toBe(2);
    expect(JSON.parse(storage.getItem("sheeets.unsent.p1")!).history.done).toHaveLength(2);
    a.pressed(hist(3)); await a.flush();                    // the next press tries again
    expect(api.posts).toHaveLength(2);
    expect(a.line).toBe("Saving failed: This version cannot be edited.");
    await vi.advanceTimersByTimeAsync(15000);                // and so does the timer
    expect(api.posts).toHaveLength(3);
    expect(a.line).toBe("Saved");
    expect(api.posts.at(-1)!.body).toEqual({ ops: flat(hist(3)), previous: "v0", since: 0 });
  });

  it("put on top after an undo back past a batch, the undo that cannot go with them is said", async () => {
    answer = "on-top";
    const a = autosave(); a.pressed(hist(2)); await a.flush();
    a.pressed(push(hist(1), step("b", 5)));                  // one sent change undone, one new
    api.answers.push(refusedMoved("v9"), () => ({ version: "v10" }));
    await a.flush();
    expect(asked).toHaveLength(1);
    expect(api.posts.at(-1)).toEqual({ path: "/api/versions/v9/edits", body: { ops: step("b", 5), previous: "v9", since: 0, base: "v1" } });
    expect(a.note).toBe("Your changes went on top of a version saved on another device; undo stops there. "
      + "The undo of 1 change saved before could not be carried over to the other device's version.");
  });

  it("a choice whose version another device has saved over is asked about, and dropped when answered so", async () => {
    const a = autosave(); a.pressed(hist(1)); await a.flush();          // v1
    api.current = "v9";
    api.diff = { ...api.diff, changes: [{ part: "P1", new: 4, old: 4 }] };
    const made = await a.take(3, undefined, { part: "P1", measure: 4 });
    expect(asked).toEqual([{ changes: 1, at: 1000 }]);
    expect(api.posts.some((p) => p.path.endsWith("/take") && !p.failed)).toBe(false);
    expect(made).toBeNull();
    expect(seen.at(-1)).toEqual(["v9", emptyHistory(), 0, true]);
    expect(a.note).toBe("The choice waiting to be sent was dropped, and the other device's version kept.");
    expect(storage.getItem("sheeets.unsent.p1")).toBeNull();
  });

  it("a choice says the version it was made on and asks the server nothing first: its refusal is the conflict", async () => {
    // Task 22 I: the server checks `previous`, so there is no GET before the
    // take for another device's save to slip in after.
    const a = autosave(); a.pressed(hist(1)); await a.flush();          // v1
    api.current = "v9";
    api.diff = { ...api.diff, changes: [{ part: "P1", new: 7, old: 7 }] };
    const made = await a.take(3, undefined, { part: "P1", measure: 4 });
    expect(api.gets.filter((g) => g.startsWith("/api/pieces/"))).toEqual([]);
    expect(api.posts.filter((p) => p.path.endsWith("/take")).map((p) => [p.path, p.body, !!p.failed])).toEqual([
      ["/api/versions/v1/doubts/3/take", { previous: "v1" }, true],
      ["/api/versions/v9/doubts/3/take", { previous: "v9" }, false]]);
    expect(made).toBe("v2");
  });

  it("a choice on a bar the other device did not change is made on top of its version", async () => {
    const a = autosave(); a.pressed(hist(1)); await a.flush();          // v1
    api.current = "v9";
    api.diff = { ...api.diff, changes: [{ part: "P1", new: 7, old: 7 }] };
    const made = await a.take(3, undefined, { part: "P1", measure: 4 });
    expect(asked).toEqual([]);
    expect(api.posts.at(-1)!.path).toBe("/api/versions/v9/doubts/3/take");
    expect(made).toBe("v2");
  });

  it("a choice that names no bar is asked about wherever the other device changed something", async () => {
    answer = "on-top";
    const a = autosave();
    api.current = "v9";
    api.diff = { ...api.diff, changes: [{ part: "P1", new: 7, old: 7 }] };
    const made = await a.take(3);
    expect(asked).toHaveLength(1);
    expect(api.posts.at(-1)!.path).toBe("/api/versions/v9/doubts/3/take");
    expect(made).toBe("v1");
  });

  it("a choice undone here moves the base back to the version it was made on", async () => {
    const a = autosave(); await a.take(3);                              // v1
    expect(a.setBack("v0")).toBe(true);
    expect(seen.at(-1)).toEqual(["v0", emptyHistory(), 0, true]);
    a.pressed(hist(1)); await a.flush();
    expect(api.posts.at(-1)!.path).toBe("/api/versions/v0/edits");
    expect((api.posts.at(-1)!.body as { previous: string }).previous).toBe("v0");
  });

  it("a choice is not undone here while edits on top of it are not sent", () => {
    api.offline = true;
    const a = autosave(); a.pressed(hist(1));
    expect(a.setBack("v0")).toBe(false);
    expect(a.changes).toBe(1);
  });

  it("an older version made current here moves the base to it, as an undone choice does", async () => {
    const a = autosave(); api.current = "v0";
    expect(await a.makeCurrent("v-old", "v0")).toBeNull();
    expect(api.puts).toEqual([["/api/pieces/p1", { current_version_id: "v-old", previous: "v0" }]]);
    expect(seen.at(-1)).toEqual(["v-old", emptyHistory(), 0, true]);
    a.pressed(hist(1)); await a.flush();
    expect(api.posts.at(-1)!.path).toBe("/api/versions/v-old/edits");
  });

  it("what is unsent is sent before an older version is made current", async () => {
    const a = autosave(); a.pressed(hist(1));
    api.current = "v1";                     // the batch's version, as the server says once it is made
    // (the screen showed v0: the batch's own version is not another device's)
    expect(await a.makeCurrent("v-old", "v0")).toBeNull();
    expect(api.posts.map((p) => p.path)).toEqual(["/api/versions/v0/edits"]);
    expect(api.puts).toEqual([["/api/pieces/p1", { current_version_id: "v-old", previous: "v1" }]]);
  });

  it("an older version is not made current when its own flush went on top of another device's version", async () => {
    const a = autosave(); a.pressed(hist(1));
    api.answers.push(refusedMoved("v7"));    // the batch meets the other device's v7; the diff applies, so it goes on top unasked
    api.current = "v1";                     // the batch on top of v7, as the server says
    expect(await a.makeCurrent("v-old", "v0")).toMatch(/another device/i);
    expect(api.posts.map((p) => p.path)).toEqual(["/api/versions/v0/edits", "/api/versions/v7/edits"]);
    expect(api.puts).toEqual([]);
  });

  it("an older version is not made current when the person dropped their edits for another device's version", async () => {
    answer = "discard";
    const a = autosave(); a.pressed(hist(1));
    api.answers.push(refusedMoved("v7"));
    api.diff = { ...api.diff, bars_new: 31 };   // does not apply: asked, and dropped
    api.current = "v7";
    expect(await a.makeCurrent("v-old", "v0")).toMatch(/another device/i);
    expect(asked).toHaveLength(1);
    expect(api.puts).toEqual([]);
  });

  it("an older version is not made current over edits that could not be sent", async () => {
    api.offline = true;
    const a = autosave(); a.pressed(hist(1));
    expect(await a.makeCurrent("v-old", "v0")).toMatch(/not sent yet/i);
    expect(api.puts).toEqual([]);
    expect(a.changes).toBe(1);
  });

  it("an older version is never made current over a version another device saved since", async () => {
    const a = autosave(); api.current = "v7";
    expect(await a.makeCurrent("v-old", "v0")).toMatch(/another device/i);
    expect(api.puts).toEqual([]);
    expect(seen).toEqual([]);
  });

  it("with no connection an older version is not made current, and the save line is left as it was", async () => {
    const a = autosave(); api.offline = true;
    expect(await a.makeCurrent("v-old", "v0")).toMatch(/no connection/i);
    expect(a.line).toBe("Saved");
    expect(seen).toEqual([]);
  });

  it("an operation names the bars it touches, a range all of them", () =>
    expect([...touched([{ op: "clear", part: "P1", measure: 3, to_measure: 5 }])]).toEqual(["P1:3", "P1:4", "P1:5"]));

  it("edits go on top only where the bars are the same and none they touch was changed", () => {
    const d: Diff = { bars_old: 4, bars_new: 4, staves_old: 1, staves_new: 1, changes: [{ part: "P1", new: 2, old: 2 }] };
    expect(rebaseApplies(d, [op("move", 1)])).toBe(true);
    expect(rebaseApplies(d, [op("move", 2)])).toBe(false);
    expect(rebaseApplies({ ...d, bars_new: 5 }, [op("move", 1)])).toBe(false);
    expect(rebaseApplies({ ...d, staves_new: 2 }, [op("move", 1)])).toBe(false);
    // an operation naming no bar (the piece's details) may be anywhere
    expect(rebaseApplies(d, [{ op: "detail", field: "title" }])).toBe(false);
    expect(rebaseApplies({ ...d, changes: [] }, [{ op: "detail", field: "title" }])).toBe(true);
  });

  it("a draft kept by the old editor becomes unsent edits", async () => {
    storage.setItem("sheeets.draft.v0", JSON.stringify(hist(1).done));
    const a = autosave();
    expect(a.changes).toBe(1);
    expect(a.unsent!.history.done).toEqual(hist(1).done);
    await a.flush();
    expect(api.posts.filter((p) => !p.failed).at(-1)!.body).toEqual({ ops: flat(hist(1)), previous: "v0", since: 0 });
    expect(storage.getItem("sheeets.draft.v0")).toBeNull();
  });
});
