// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { emptyHistory, flat, push, type History, type Op } from "../editor";
import { RETRY_MS, type Unsent } from "./autosave.svelte";
import { Editing } from "./editing.svelte";
import type { Entries } from "./entries.svelte";
import { Sender, signOutWarning, unsentEdits } from "./sender.svelte";

// Edits kept on the device were sent only when that piece's screen was opened
// again: nothing else read `sheeets.unsent.*`, and closing the screen stopped
// the retries (final review, I2).

const steps: Op[][] = Array.from({ length: 6 }, (_, k) => [{ op: "move", part: "P1", measure: k }]);
function hist(n: number): History {
  let h = emptyHistory();
  for (let k = 0; k < n; k++) h = push(h, steps[k]);
  return h;
}

function moved409(moved: string) {
  return new ApiError("Another device saved this piece since.", 409, { message: "Another device saved this piece since.", moved });
}

function fakeApi() {
  let made = 0;
  const api = {
    posts: [] as { path: string; body: { ops?: Op[]; previous?: string } }[], gets: [] as string[],
    offline: false, moved: null as string | null,
    diff: { bars_old: 30, bars_new: 30, staves_old: 1, staves_new: 1, changes: [] as unknown[] },
    async get<T>(path: string): Promise<T> {
      api.gets.push(path);
      if (api.offline) throw new ApiError("The server could not be reached.", 0);
      return api.diff as T;
    },
    async post<T>(path: string, body: { ops?: Op[]; previous?: string }): Promise<T> {
      if (api.offline) throw new ApiError("The server could not be reached.", 0);
      if (api.moved && body.previous !== api.moved) throw moved409(api.moved);
      api.posts.push({ path, body });
      return { version: `v${++made}` } as T;
    },
    async put<T>(): Promise<T> { return {} as T; },
  };
  return api;
}
const fakeEntries = () => ({ list: [], batchSaved: () => {}, editsOf: null }) as unknown as Entries;

function keep(pieceId: string, n: number, extra: Partial<Unsent> = {}): void {
  const u: Unsent = { pieceId, base: "v0", previous: "v0", history: hist(n), sent: 0, at: 1000, takes: [], ...extra };
  localStorage.setItem(`sheeets.unsent.${pieceId}`, JSON.stringify(u));
}
const kept = (pieceId: string): Unsent | null => JSON.parse(localStorage.getItem(`sheeets.unsent.${pieceId}`) ?? "null");

let api: ReturnType<typeof fakeApi>;
let sender: Sender;
const screens: Editing[] = [];
beforeEach(() => { vi.useFakeTimers(); localStorage.clear(); api = fakeApi(); sender = new Sender({ api: api as never, storage: localStorage }); });
afterEach(() => { screens.splice(0).forEach((e) => e.close()); sender.close(); vi.useRealTimers(); });

function screen(pieceId = ""): Editing {
  const e = new Editing(api as never, fakeEntries(), pieceId, sender);
  screens.push(e);
  return e;
}

describe("the app's sender", () => {
  it("sends the edits kept for a piece no screen has open", async () => {
    keep("p1", 2);
    await sender.send();
    expect(api.posts).toEqual([{ path: "/api/versions/v0/edits", body: { ops: flat(hist(2)), previous: "v0", since: 0 } }]);
    expect(kept("p1")).toBeNull();
  });

  it("lets go in the app of edits kept for a piece the server no longer has, instead of posting them at every start", async () => {
    // On the owner's tablet an edit of a version that no longer exists was
    // posted, and answered 404, at every start (trace, 2026-12-11).
    const gone = { get: async () => { throw new ApiError("There is no such piece.", 404); },
      post: async () => { throw new ApiError("There is no such version.", 404); }, put: async () => ({}) };
    keep("p1", 2);
    const app = new Sender({ api: gone as never, storage: localStorage, dropsGone: true });
    await app.send();
    expect(kept("p1")).toBeNull();
    expect(unsentEdits(localStorage)).toBe(0);
    app.close();
  });

  it("keeps edits whose version is not found while the piece itself is still there, or in a browser", async () => {
    const asked: string[] = [];
    const there = { get: async (path: string) => { asked.push(path); return {}; },
      post: async () => { throw new ApiError("There is no such version.", 404); }, put: async () => ({}) };
    keep("p1", 2);
    const app = new Sender({ api: there as never, storage: localStorage, dropsGone: true });
    await app.send();
    expect(new Set(asked)).toEqual(new Set(["/api/pieces/p1"]));
    expect(kept("p1")?.history.done).toHaveLength(2);
    app.close();
    asked.length = 0;
    // a browser keeps what it has for whoever signs in next, and asks nothing
    const gone = { get: async (path: string) => { asked.push(path); throw new ApiError("There is no such piece.", 404); },
      post: async () => { throw new ApiError("There is no such version.", 404); }, put: async () => ({}) };
    const browser = new Sender({ api: gone as never, storage: localStorage });
    await browser.send();
    expect(asked).toEqual([]);
    expect(kept("p1")?.history.done).toHaveLength(2);
    browser.close();
  });

  it("keeps edits kept for a gone version where the server cannot be asked about the piece", async () => {
    const away = { get: async () => { throw new ApiError("The server could not be reached.", 0); },
      post: async () => { throw new ApiError("There is no such version.", 404); }, put: async () => ({}) };
    keep("p1", 2);
    const app = new Sender({ api: away as never, storage: localStorage, dropsGone: true });
    await app.send();
    expect(kept("p1")?.history.done).toHaveLength(2);
    app.close();
  });

  it("leaves another device's save for the piece's screen to ask about, and resolves nothing", async () => {
    keep("p1", 2);
    api.moved = "v-other";
    await sender.send();
    await vi.advanceTimersByTimeAsync(RETRY_MS * 2);
    expect(api.posts).toEqual([]);
    expect(api.gets).toEqual([]);                       // not even held against the other version
    expect([kept("p1")?.previous, kept("p1")?.history.done.length]).toEqual(["v0", 2]);
  });

  it("does not send a piece whose screen is open: the screen's autosave sends it, once", async () => {
    keep("p1", 2);
    screen("p1");
    await sender.send();
    await vi.advanceTimersByTimeAsync(0);
    expect(api.posts).toHaveLength(1);
    expect(kept("p1")).toBeNull();
  });

  it("does not send a piece a set list on screen shows, until the screen has gone", async () => {
    keep("p2", 2);
    const entries = { list: [{ pieceId: "p2" }], batchSaved: () => {}, editsOf: null } as unknown as Entries;
    const e = new Editing(api as never, entries, "", sender);
    await sender.send();
    expect(api.posts).toEqual([]);
    e.close();
    await vi.advanceTimersByTimeAsync(0);
    await sender.send();
    expect(api.posts).toHaveLength(1);
  });

  it("goes on trying after the screen closed with edits unsent", async () => {
    api.offline = true;
    const e = screen();
    const a = e.autosaveOf("p1", "v0");
    a.pressed(hist(2));
    await a.flush();
    e.close();
    await vi.advanceTimersByTimeAsync(0);
    api.offline = false;
    await vi.advanceTimersByTimeAsync(RETRY_MS);
    expect(api.posts.map((p) => p.body.ops?.length)).toEqual([2]);
    expect(kept("p1")).toBeNull();
  });

  it("hands the piece's autosave back when its screen opens again, so nothing is sent twice", async () => {
    api.offline = true;
    const first = screen();
    const a = first.autosaveOf("p1", "v0");
    a.pressed(hist(2));
    await a.flush();
    first.close();
    await vi.advanceTimersByTimeAsync(0);
    await sender.send();
    const again = screen("p1");
    expect(again.autosave("p1")).toBe(a);
    api.offline = false;
    window.dispatchEvent(new Event("online"));
    await sender.send();
    await vi.advanceTimersByTimeAsync(RETRY_MS);
    expect(api.posts).toHaveLength(1);
  });

  it("a question open when the screen closes is left for the screen, not answered", async () => {
    const e = screen();
    const a = e.autosaveOf("p1", "v0");
    a.pressed(hist(2));
    api.moved = "v-other";
    api.diff = { ...api.diff, changes: [{ part: "P1", new: 0, old: 0 }] };     // bar 1 changed there too
    void a.flush();
    await vi.advanceTimersByTimeAsync(0);
    expect(e.asking?.changes).toBe(2);
    e.close();
    await vi.advanceTimersByTimeAsync(RETRY_MS);
    expect(api.posts).toEqual([]);
    expect(kept("p1")?.previous).toBe("v0");
  });

  it("does nothing while nobody is signed in", async () => {
    keep("p1", 2);
    const out = new Sender({ api: api as never, storage: localStorage, ready: () => false });
    await out.send();
    expect(api.posts).toEqual([]);
    out.close();
  });
});

describe("what signing out would lose", () => {
  it("counts every piece's edits and choices not yet sent", () => {
    keep("p1", 2);
    keep("p2", 3, { sent: 1, takes: [{ doubt: 4 }] });
    localStorage.setItem("sheeets.unsent.broken", "{");
    expect(unsentEdits(localStorage)).toBe(2 + 2 + 1);
  });

  // In a browser signing out forgets nothing (`way.forget` does nothing there),
  // so the edits stay and go when somebody signs in again; the warning said
  // they were thrown away.
  it("says the app throws them away, and a browser keeps them for the next sign-in", () => {
    expect(signOutWarning(1, true)).toBe("One change made on this device has not been sent to the server. Signing out throws it away.");
    expect(signOutWarning(3, true)).toBe("3 changes made on this device have not been sent to the server. Signing out throws them away.");
    expect(signOutWarning(1, false)).toBe("One change made in this browser has not been sent to the server yet. It is kept in this browser and sent when you sign in here again.");
    expect(signOutWarning(2, false)).toBe("2 changes made in this browser have not been sent to the server yet. They are kept in this browser and sent when you sign in here again.");
  });
});
