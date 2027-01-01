// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { way } from "../way";
import { Entries, LIST_CHANGED, PIECE_GONE, type Entry } from "./entries.svelte";

// A piece twice in a set list shares one drawing and one edit session
// (`shared.ts`): a version made by either copy is both copies' version.
const api = { get: () => new Promise(() => {}) } as never;
const marks = { sync: () => {} } as unknown as Entry["marks"];
const drawing = { name: "the one drawing of p1" } as unknown as Entry["drawing"];
const entry = (n: number, pieceId: string, versionId: string): Entry => ({
  key: `${n}:${pieceId}`, n, pieceId, title: "", note: "", piece: { id: pieceId, current_version_id: versionId } as Entry["piece"], versionId,
  version: null, drawing: pieceId === "p1" ? drawing : null, doubts: [], scanPages: 0, counted: 0, surface: "score", marks, rev: 0, problem: "", hidden: [],
});

describe("a piece twice in a set list", () => {
  it("a batch saved from one copy moves every copy of the piece to the new version", () => {
    const entries = new Entries(api, { setlistId: "s1" });
    entries.list = [entry(0, "p1", "v1"), entry(1, "p2", "w1"), entry(2, "p1", "v1")];
    entries.batchSaved("p1", "v2");
    expect(entries.list.map((e) => e.versionId)).toEqual(["v2", "w1", "v2"]);
    expect(entries.list[2].piece?.current_version_id).toBe("v2");
  });
});

describe("an older version opened from the history", () => {
  it("is drawn as it is: the edits not sent yet are not put on it, and the current version still has them", () => {
    localStorage.setItem("sheeets.unsent.p1", JSON.stringify({ pieceId: "p1", base: "v9", previous: "v9", history: { done: [[{ op: "move", part: "P1", measure: 0 }]], undone: [] },
      sent: 0, at: 0, takes: [] }));
    try {
      const current = new Entries(api, { pieceId: "p1" });
      expect([current.older, current.editsOf("p1")?.on]).toEqual([false, "v9"]);
      const older = new Entries(api, { pieceId: "p1", versionId: "v3" });
      expect([older.older, older.editsOf("p1")]).toEqual([true, null]);
    } finally { localStorage.removeItem("sheeets.unsent.p1"); }
  });
});

describe("an older version left while it opens", () => {
  it("lets go of the drawing it was making once the screen has gone", async () => {
    const { Drawing } = await import("./drawing.svelte");
    const closed = vi.spyOn(Drawing.prototype, "close");
    let give: (p: unknown) => void = () => {};
    const coming = new Promise((done) => { give = done; });
    const slow = {
      get: (path: string) => (path === "/api/pieces/p1" ? coming : path === "/api/viewer-settings" ? Promise.resolve({}) : new Promise(() => {})),
      put: () => Promise.resolve({}), post: () => new Promise(() => {}),
    } as never;
    const older = new Entries(slow, { pieceId: "p1", versionId: "v3" });
    const opening = older.open(() => ({ width: 800, height: 1280 }), async () => {}, 0);
    await new Promise((r) => setTimeout(r, 0));
    older.close();                                   // "Back" before page 1 came
    give({ id: "p1", title: "", created: 0, current_version_id: "v9", scan_pages: 0, uploads: [], versions: [], job: null });
    await opening;
    expect(closed).toHaveBeenCalledTimes(1);
    expect(older.list[0]?.drawing ?? null).toBeNull();
    closed.mockRestore();
  });
});

describe("a piece never seen on this device", () => {
  const row = (id: string) => ({ id, title: "", created: 0, current_version_id: null, scan_pages: 2, uploads: [], versions: [], job: null });
  const server = (id: string, written: () => Promise<unknown>) => ({
    get: (path: string) => (path === `/api/pieces/${id}` ? Promise.resolve(row(id)) : path === "/api/viewer-settings" ? Promise.resolve({}) : path.includes("/annotations") ? written() : new Promise(() => {})),
    put: () => Promise.resolve({}), post: () => new Promise(() => {}),
  }) as never;
  const ink = { id: "a1", kind: "ink", layer: "mine", anchor: { surface: "scan", page: 1, x: 0, y: 0 } };
  it("is put on the stand with what is written on it, not before", async () => {
    // (the page first and its markings after it: the owner, 2027-01-01)
    let give: (p: unknown) => void = () => {};
    const entries = new Entries(server("new1", () => new Promise((done) => { give = done; })), { pieceId: "new1" });
    const opening = entries.open(() => ({ width: 800, height: 1280 }), async () => {}, 0);
    await new Promise((r) => setTimeout(r, 50));
    expect([entries.loading, entries.list[0].piece]).toEqual([true, null]);
    give({ added: [ink], removed: [], cursor: 1 });
    await opening;
    expect([...entries.list[0].marks.live.keys()]).toEqual(["a1"]);
    entries.close();
  });
  it("is not kept back by a server that says nothing of it", async () => {
    const entries = new Entries(server("new2", () => new Promise(() => {})), { pieceId: "new2" });
    await entries.open(() => ({ width: 800, height: 1280 }), async () => {}, 0);
    expect(entries.list[0].piece?.id).toBe("new2");
    entries.close();
  });
});

describe("a piece that opens on its original", () => {
  it("is shown without waiting for its reading to be drawn", async () => {
    // A 90-page part whose reading the server could not draw kept its
    // original white for 15-19 s on the owner's tablet (2026-12-11).
    const BOOKMARK = "sheeets.view.";               // (viewer.ts)
    localStorage.setItem(BOOKMARK + "p1", JSON.stringify({ surface: "scan", page: 3, bar: null }));
    const asked: string[] = [];
    const never = {
      get: (path: string) => {
        asked.push(path);
        if (path === "/api/pieces/p1") return Promise.resolve({ id: "p1", title: "", created: 0, current_version_id: "v9", scan_pages: 90, uploads: [], versions: [], job: null });
        if (path === "/api/viewer-settings") return Promise.resolve({});
        return new Promise(() => {});           // the reading: never drawn
      },
      put: () => Promise.resolve({}), post: () => new Promise(() => {}),
    } as never;
    try {
      const entries = new Entries(never, { pieceId: "p1" });
      const shown = await Promise.race([entries.open(() => ({ width: 800, height: 1280 }), async () => {}, 0),
        new Promise((r) => setTimeout(() => r("still waiting"), 500))]);
      expect(shown).toEqual({ entry: 0, page: 3 });
      expect([entries.list[0].surface, entries.list[0].scanPages, entries.list[0].problem]).toEqual(["scan", 90, ""]);
      entries.close();
    } finally { localStorage.removeItem(BOOKMARK + "p1"); }
  });
});

describe("a piece this device has a copy of", () => {
  const plain = way.kept;
  let entries: Entries | null = null;
  afterEach(() => { way.kept = plain; entries?.close(); entries = null; localStorage.clear(); });
  const row = (over: object = {}) => ({ id: "p1", title: "Invented March", created: 0, current_version_id: "v1", scan_pages: 0, uploads: [], versions: [], job: null, ...over });
  const version = (id: string) => ({ id, piece_id: "p1", doubts: [] });
  const pages = { 1: { pages: 2, page: 1, svg: "<svg/>", starts: [0, 10], origins: [], measures: 20 } };

  /** A device with a copy of these, and a server that answers with `server`
   *  (nothing there: it never answers). */
  function device(kept: Record<string, unknown>, server: Record<string, unknown> = {}) {
    const asked: string[] = [];
    way.kept = async (path) => (path in kept ? new Response(JSON.stringify(kept[path])) : null);
    const answer = (path: string) => {
      asked.push(path);
      if (!(path in server)) return new Promise<never>(() => {});
      const got = server[path];
      return got instanceof Error ? Promise.reject(got) : Promise.resolve(got);
    };
    const api = { get: answer, request: async (_: string, path: string) => new Response(JSON.stringify(await answer(path))),
      put: () => Promise.resolve({}), post: async () => pages[1] } as never;
    return { api, asked };
  }
  const open = (e: Entries) => Promise.race([e.open(() => ({ width: 800, height: 1280 }), async () => {}, 0),
    new Promise((r) => setTimeout(() => r("still waiting"), 800))]);
  const soon = () => new Promise((r) => setTimeout(r, 20));
  const here = { "/api/pieces/p1": row(), "/api/versions/v1": version("v1") };
  /** The drawing is the desk's, which these tests have none of: page 1 as given. */
  async function drawn() {
    const { Drawing } = await import("./drawing.svelte");
    const spies = [vi.spyOn(Drawing.prototype, "want").mockImplementation(async function (this: { pages: number }) { this.pages = 2; return pages[1] as never; }), vi.spyOn(Drawing.prototype, "reload").mockResolvedValue(undefined as never)];
    return { reload: spies[1], end: () => spies.forEach((s) => s.mockRestore()) };
  }

  it("opens with a server that never answers", async () => {
    const d = await drawn();
    const { api } = device(here);
    entries = new Entries(api, { pieceId: "p1" });
    entries.prefsHere = () => ({ common: { paper: "warm" }, setlists: {}, pieces: {} });
    expect(await open(entries)).toEqual({ entry: 0, page: 1 });
    expect([entries.list[0].versionId, entries.list[0].title, entries.effs[0].paper, entries.loading]).toEqual(["v1", "Invented March", "warm", false]);
    d.end();
  });
  it("a set list is on the stand with its first piece, and the others come behind it, together", async () => {
    const d = await drawn(), ids = Array.from({ length: 12 }, (_, k) => `s${k}`), kept: Record<string, unknown> = { "/api/setlists/L": { id: "L", name: "Friday", items: ids.map((id) => ({ id, piece_id: id, note: "", title: id })) } };
    for (const id of ids) { kept[`/api/pieces/${id}`] = row({ id, current_version_id: `v-${id}` }); kept[`/api/versions/v-${id}`] = version(`v-${id}`); }
    const { api } = device(kept), slow = way.kept;
    let first = true;
    way.kept = async (path) => { if (/pieces\/s/.test(path) && !path.endsWith("/s0")) await new Promise((r) => setTimeout(r, 40)); if (/\/view\//.test(path)) return new Response(JSON.stringify({ pages: 3 })); return slow(path); };
    entries = new Entries(api, { setlistId: "L" });
    entries.prefsHere = () => ({ common: {}, setlists: {}, pieces: {} });
    let changes = 0, was: unknown = null;
    expect(await open(entries)).toEqual({ entry: 0, page: 1 });
    expect([entries.list.length, entries.list[0].versionId, entries.list[1].versionId]).toEqual([12, "v-s0", null]);      // nobody waited for the others
    for (let k = 0; k < 60; k++) { if (entries.list !== was) { if (!first) changes++; first = false; was = entries.list; } await new Promise((r) => setTimeout(r, 10)); }
    expect(entries.list.slice(1).every((e) => e.counted === 3 && e.versionId === `v-${e.pieceId}` && e.version?.id === e.versionId)).toBe(true);
    expect(changes).toBeLessThan(8);
    d.end();
  });
  it("goes over to the version another device saved, once the server says so", async () => {
    const d = await drawn();
    const { api } = device(here, { "/api/pieces/p1": row({ current_version_id: "v2", title: "Invented March, second" }), "/api/versions/v1": version("v1"), "/api/versions/v2": version("v2") });
    entries = new Entries(api, { pieceId: "p1" });
    entries.prefsHere = () => ({ common: {}, setlists: {}, pieces: {} });
    await open(entries); await soon();
    expect([entries.list[0].versionId, entries.list[0].title, entries.list[0].version?.id]).toEqual(["v2", "Invented March, second", "v2"]);
    expect(d.reload).toHaveBeenCalledWith("v2");
    d.end();
  });
  it("leaves what moves it to its edits' keeper, where there is one", async () => {
    const d = await drawn();
    const { api } = device(here, { "/api/pieces/p1": row({ current_version_id: "v2" }), "/api/versions/v1": version("v1") });
    entries = new Entries(api, { pieceId: "p1" });
    entries.prefsHere = () => ({ common: {}, setlists: {}, pieces: {} });
    const told = vi.fn(); entries.elsewhere = told;
    await open(entries); await soon();
    expect(told).toHaveBeenCalledWith("p1", "v2");
    expect([entries.list[0].versionId, entries.list[0].piece?.current_version_id]).toEqual(["v1", "v1"]);
    d.end();
  });
  it("says so when it was deleted on another device, and stays open", async () => {
    const d = await drawn();
    const { api } = device(here, { "/api/pieces/p1": Object.assign(new Error("There is no such piece."), { status: 404 }), "/api/versions/v1": version("v1") });
    entries = new Entries(api, { pieceId: "p1" });
    entries.prefsHere = () => ({ common: {}, setlists: {}, pieces: {} });
    await open(entries); await soon();
    expect([entries.away, entries.fatal, entries.list[0].versionId]).toEqual([PIECE_GONE, "", "v1"]);
    d.end();
  });
  it("takes in other settings when they come, keeping what was changed here meanwhile", async () => {
    const d = await drawn();
    let give: (v: unknown) => void = () => {};
    const { api } = device(here, { "/api/viewer-settings": new Promise((r) => { give = r; }) });
    entries = new Entries(api, { pieceId: "p1" });
    const was = { common: { paper: "warm" as const }, setlists: {}, pieces: {} };
    entries.prefsHere = () => was;
    await open(entries);
    // the owner changes a common setting before the server has said what else is set there
    const next = { ...was, common: { paper: "warm" as const, two: false } };
    entries.prefsAll = next;
    const sending = entries.prefsToSend(was, { level: "common" }, { two: false }, next.common);
    give({ common: { paper: "night", card: false }, setlists: {}, pieces: {} });
    expect((await sending).set).toEqual({ paper: "night", card: false, two: false });       // the other device's are not undone
    expect(entries.prefsAll.common).toEqual({ paper: "night", card: false, two: false });
    d.end();
  });
  it("a set list changed elsewhere is said, and what is being played stays", async () => {
    const d = await drawn();
    const list = (...ids: string[]) => ({ id: "s", name: "Friday", items: ids.map((id, k) => ({ id: `e${k}`, piece_id: id, title: id, note: "" })) });
    const { api } = device({ ...here, "/api/setlists/s": list("p1") }, { "/api/setlists/s": list("p1", "p1") });
    entries = new Entries(api, { setlistId: "s" });
    entries.prefsHere = () => ({ common: {}, setlists: {}, pieces: {} });
    await open(entries); await soon();
    expect([entries.list.length, entries.away]).toEqual([1, LIST_CHANGED]);
    d.end();
  });
});

describe("a set list's pages the device lacks", () => {
  it("are fetched the piece played first, then the next, the one before and the rest; none it has, and none of a piece with edits not sent", async () => {
    const { memoryStore, pageKey } = await import("./kept");
    const { printAddress } = await import("../desk");
    const { viewOf } = await import("../prefs");
    const entries = new Entries(api, { setlistId: "s1" }), kept = memoryStore(), given = new Set<string>();
    entries.list = ["a", "b", "c", "d", "e"].map((p, n) => ({ ...entry(n, p, `v-${p}`), counted: 2 }));
    entries.editsOf = (p) => (p === "e" ? { on: "v-e", ops: [{ op: "move", part: "P1", measure: 0 }] } : null);
    Object.assign(entries, { playing: 1 });
    await kept.putText(pageKey("v-c", printAddress(viewOf(entries.prof(entries.list[2]))), 1), "{}");
    const lacking = () => (entries as unknown as { lacking(k: typeof kept, g: typeof given): { version: string; print: string; page: number } | null }).lacking(kept, given);
    const order: string[] = [];
    for (let next = lacking(); next; next = lacking()) { order.push(`${next.version}/${next.page}`); given.add(`${next.version}|${next.print}|${next.page}`); }
    expect(order).toEqual(["v-b/1", "v-b/2", "v-c/2", "v-a/1", "v-a/2", "v-d/1", "v-d/2"]);
  });
});
