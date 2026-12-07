import { beforeEach, describe, expect, it } from "vitest";
import { ApiError } from "../api";
import type { Doubt } from "../doubts";
import type { PieceFeedback } from "../feedback";
import type { Piece, Version } from "../types";
import { CURRENT_MOVED, type Autosave } from "./autosave.svelte";
import { Checking, UNDO_WAITS } from "./checking.svelte";

const doubt = (index: number, extra: Partial<Doubt> = {}): Doubt => ({
  index, kind: "engines-differ", detail: "", page: 1, part: "P1", staff: 0, measure: index * 2, number: String(index * 2 + 1),
  suggestions: [], resolved: "", state: "open", rank: index, ...extra,
});

/** Doubt 3 offers a bar in place; doubt 6 puts a bar in, which moves the bars after it. */
const doubts = (): Doubt[] => [
  doubt(1), doubt(2),
  doubt(3, { can_take: true, take: "second-engine-bar" }),
  doubt(4, { measure: 12, state: "right" }), doubt(5, { part: "P2", measure: 12 }),
  doubt(6, { kind: "missing-bars", can_take: true, take: "put-bar-in", measure: 20 }),
  doubt(7, { part: null, measure: 12 }),
];
const version = (id: string, ds = doubts()): Version => ({ id, piece_id: "p1", parent_id: null, created: 0, provenance: {}, doubts: ds,
  has_preview: true, warnings: [], readings: {} });
const piece = { id: "p1", title: "", created: 0, current_version_id: "v4", uploads: [], versions: [], job: null } as Piece;
const feedback = { piece_id: "p1", version_id: "v4", reading_id: null, versions: [], remarks: [], proofread: [],
  truth: { right: [], wrong: [], unclear: [] }, bars: [{ part: "P1", staves: 1, numbers: [] }], changes: [], sent: [], unsent: false } as PieceFeedback;

function fakeApi() {
  const api = {
    gets: [] as string[], puts: [] as [string, unknown][], posts: [] as string[], dels: [] as string[],
    hold: null as Promise<void> | null,         // the next PUT waits for this
    current: null as string | null,             // the piece's current version, where another device moved it
    async get<T>(path: string): Promise<T> {
      api.gets.push(path);
      if (path.endsWith("/choices")) return { index: Number(path.split("/").at(-2)), choices: [], scan: null } as T;
      if (path.endsWith("/feedback")) return feedback as T;
      return version(path.split("/").at(-1)!) as T;
    },
    async put<T>(path: string, body?: unknown): Promise<T> {
      const wait = api.hold; api.hold = null;
      if (wait) await wait;
      if (api.current !== null && (body as { previous?: string }).previous !== api.current) {
        throw new ApiError("Another device saved this piece since.", 409, { message: "Another device saved this piece since.", moved: api.current });
      }
      api.puts.push([path, body]);
      return {} as T;
    },
    async post<T>(path: string): Promise<T> { api.posts.push(path); return { id: "r1" } as T; },
    async del(path: string): Promise<void> { api.dels.push(path); },
  };
  return api;
}

function fakeAutosaveOf() {
  const f = {
    takes: [] as { doubt: number; instrument?: string }[], backs: [] as string[],
    offline: false, answer: "v5" as string | null, unsent: null as unknown, note: "", backs_ok: true,
    take(doubt: number, instrument?: string): Promise<string | null> {
      f.takes.push(instrument ? { doubt, instrument } : { doubt });
      return f.offline ? new Promise(() => {}) : Promise.resolve(f.answer);
    },
    setBack(id: string): boolean { f.backs.push(id); return f.backs_ok; },
  };
  return f;
}

let api: ReturnType<typeof fakeApi>;
let fakeAutosave: ReturnType<typeof fakeAutosaveOf>;
beforeEach(() => { api = fakeApi(); fakeAutosave = fakeAutosaveOf(); });

function checking(deps: { autosave?: ReturnType<typeof fakeAutosaveOf>; onversion?: (id: string) => void } = {}): Checking {
  return new Checking({ api, piece, version: version("v4"), autosave: (deps.autosave ?? fakeAutosave) as unknown as Autosave,
    onversion: deps.onversion ?? (() => {}) });
}
const byIndex = (c: Checking, i: number) => c.version.doubts.find((d) => d.index === i)!;

describe("choices", () => {
  it("a choice is made after the edits not yet sent, on top of them", async () => {
    const c = checking({ autosave: fakeAutosave });
    await c.take(3);
    expect(fakeAutosave.takes).toEqual([{ doubt: 3 }]);
    expect(api.posts.some((p) => p.endsWith("/take"))).toBe(false);
  });

  it("a choice made offline waits and says so", async () => {
    fakeAutosave.offline = true;
    const c = checking();
    void c.take(3);
    expect(c.waiting).toEqual([3]);
  });

  it("a choice taken hands on the new version's id and fetches nothing itself", async () => {
    const ids: string[] = [];
    const c = checking({ autosave: fakeAutosave, onversion: (id) => ids.push(id) });   // the take answers "v5"
    // The next doubt's choices are asked for as after any answer; the version is not.
    const gets = () => api.gets.filter((p) => !p.endsWith("/choices")).length, before = gets();
    await c.take(3);
    expect([ids, c.versionId, gets()]).toEqual([["v5"], "v5", before]);
    expect(c.waiting).toEqual([]);
  });

  it("an answer given after a choice goes to the version the choice made", async () => {
    const c = checking();
    void c.take(3);                     // in place: on to doubt 7 at once
    c.answer(byIndex(c, 7), "right");
    await c.idle();
    expect(api.puts.map(([p]) => p)).toEqual(["/api/versions/v5/doubts/7"]);
  });

  it("a choice that moves bars holds the list until the host has the new version", async () => {
    const c = checking();
    await c.take(6);
    expect(c.busy).toBe(true);
    c.setVersion(version("v3"));        // not the version the choice made: ignored
    expect([c.busy, c.version.id]).toEqual([true, "v4"]);
    c.setVersion(version("v5", doubts().map((d) => (d.index === 6 ? { ...d, state: "taken" } : d))));
    expect([c.busy, c.version.id, c.selected]).toEqual([false, "v5", 7]);
  });

  it("a choice the server refused is open again and the reason said", async () => {
    fakeAutosave.answer = null; fakeAutosave.note = "The file is no longer as the doubt found it.";
    const c = checking();
    await c.take(3);
    expect([byIndex(c, 3).state, c.error, c.done, c.versionId]).toEqual(["open", "The file is no longer as the doubt found it.", [], "v4"]);
  });

  it("undoing a choice sets the piece back, moves the edits' base there and hands on its id", async () => {
    const ids: string[] = [];
    const c = checking({ onversion: (id) => ids.push(id) });
    await c.take(3);
    await c.undo();
    expect(api.puts).toEqual([["/api/pieces/p1", { current_version_id: "v4", previous: "v5" }]]);
    expect([fakeAutosave.backs, ids, c.versionId]).toEqual([["v4"], ["v5", "v4"], "v4"]);
    expect(api.gets.filter((p) => !p.endsWith("/choices"))).toEqual([]);
  });
});

describe("undoing a choice, held against other devices and edits", () => {
  // Undo PUT the parent with no `previous`, so another device's newer version
  // was put aside unseen, and it ignored setBack's answer (final review, I3).
  it("is refused where another device saved since, and nothing here moves", async () => {
    const ids: string[] = [];
    const c = checking({ onversion: (id) => ids.push(id) });
    await c.take(3);
    api.current = "v-other";
    await c.undo();
    expect([c.error, c.versionId, c.done.length, fakeAutosave.backs, ids]).toEqual([CURRENT_MOVED, "v5", 1, [], ["v5"]]);
  });

  it("is not sent where an edit became unsent while the answers before it were going out", async () => {
    const c = checking();
    await c.take(3);
    let release!: () => void;
    api.hold = new Promise((r) => { release = r; });
    c.answer(byIndex(c, 7), "right");                 // an answer on its way: undo waits for it
    const undo = c.undo();
    fakeAutosave.unsent = { pieceId: "p1" };           // a press in Check's editing meanwhile
    release(); await undo;
    // (the answer's PUT went out; the undo's did not)
    expect(api.puts.filter(([path]) => path === "/api/pieces/p1")).toEqual([]);
    expect([c.note, c.versionId]).toEqual([UNDO_WAITS, "v5"]);
  });

  it("stops where autosave cannot move its base, and does not hand the old version on", async () => {
    const ids: string[] = [];
    const c = checking({ onversion: (id) => ids.push(id) });
    await c.take(3);
    fakeAutosave.backs_ok = false;
    await c.undo();
    expect([c.versionId, c.done.length, ids]).toEqual(["v5", 1, ["v5"]]);
  });
});

describe("choices waiting or refused", () => {
  it("undo while a choice waits offline says it waits, and answers still go out", async () => {
    fakeAutosave.offline = true;
    const c = checking();
    void c.take(3);
    await c.undo();
    expect([c.note, c.busy]).toEqual([UNDO_WAITS, false]);
    const before = c.done.length;
    c.answer(byIndex(c, 7), "right");
    expect([c.done.length, byIndex(c, 7).state]).toEqual([before + 1, "right"]);
  });

  it("after a refused choice, an answer given after the next choice goes to the version that one made", async () => {
    const answers: (string | null)[] = [null, "v6"];
    const auto = { ...fakeAutosaveOf(), note: "Refused.", take: () => Promise.resolve(answers.shift()!) };
    const c = checking({ autosave: auto as unknown as ReturnType<typeof fakeAutosaveOf> });
    void c.take(3);
    void c.take(2);                     // both in place, so the answer is given at once
    c.answer(byIndex(c, 7), "right");
    await c.idle();
    expect(c.done.map((x) => [x.kind, x.version])).toEqual([["take", "v6"], ["answer", "v6"]]);
    expect(api.puts.map(([p]) => p)).toEqual(["/api/versions/v6/doubts/7"]);
  });
});

describe("answers", () => {
  it("answers go out in the order they were given", async () => {
    const c = checking();
    let release = () => {};
    api.hold = new Promise((done) => { release = done; });
    c.answer(byIndex(c, 1), "right");
    c.answer(byIndex(c, 2), "wrong");
    await Promise.resolve();
    expect(api.puts).toEqual([]);
    release();
    await c.idle();
    expect(api.puts).toEqual([["/api/versions/v4/doubts/1", { state: "right" }], ["/api/versions/v4/doubts/2", { state: "wrong" }]]);
    expect([byIndex(c, 1).state, byIndex(c, 2).state, c.left]).toEqual(["right", "wrong", 4]);
  });

  it("an answer not yet sent stays on the screen when the host's version lands", async () => {
    const c = checking();
    api.hold = new Promise(() => {});
    c.answer(byIndex(c, 1), "right");
    c.setVersion(version("v4"));
    expect(byIndex(c, 1).state).toBe("right");
  });
});

describe("selecting", () => {
  it("picking a doubt selects its bar, and picking a bar selects its first doubt to answer", async () => {
    const c = checking();
    await c.pick(byIndex(c, 2));
    expect([c.selected, c.bar]).toEqual([2, { part: "P1", measure: 4, upTo: 4 }]);
    c.pickBar({ part: "P1", measure: 12, upTo: 12 });   // doubt 4 is answered, 7 (no part) is not
    expect([c.selected, c.bar]).toEqual([7, { part: "P1", measure: 12, upTo: 12 }]);
  });

  it("a bar with no doubt is selected with none", () => {
    const c = checking();
    c.pickBar({ part: "P1", measure: 30, upTo: 30 });
    expect([c.selected, c.look, c.bar]).toEqual([null, null, { part: "P1", measure: 30, upTo: 30 }]);
  });

  it("only load fetches the doubts and the proofreading, and only when called", async () => {
    const c = checking();
    expect(api.gets).toEqual([]);
    await c.load();
    expect(api.gets.sort()).toEqual(["/api/pieces/p1/feedback", "/api/versions/v4"]);
    expect(c.feedback).toEqual(feedback);
  });
});

describe("proofreading", () => {
  it("a remark pinned to the original is on the screen at once and sent to the version shown", async () => {
    const c = checking();
    await c.load();
    c.say("missing", "dynamic", { page: 2, x: 0.5, y: 0.25, text: "" });
    expect(c.feedback!.remarks).toHaveLength(1);
    await c.idle();
    expect(api.posts).toEqual(["/api/versions/v4/remarks"]);
  });
});

describe("versions made elsewhere (Task 14)", () => {
  it("a version made during a choice that moves bars still lets the list go once its row lands", async () => {
    const c = checking();
    await c.take(6);                    // makes v5, holds the list
    c.follow("v7");                     // an edit batch on top of it, before the row of v5 was here
    c.setVersion(version("v7"));
    expect([c.busy, c.version.id, c.selected]).toEqual([false, "v7", 7]);
  });

  it("the row of the version a choice made lets the list go even after a later version was followed", async () => {
    const c = checking();
    await c.take(6);
    c.follow("v7");
    c.setVersion(version("v5"));        // the later row may never come: the choice's own does
    expect([c.busy, c.versionId]).toEqual([false, "v7"]);
  });

  it("a version followed asks again for the choices of the doubt shown, which an edit may have changed", async () => {
    const c = checking();
    await c.pick(byIndex(c, 2));
    const asked = () => api.gets.filter((p) => p.endsWith("/doubts/2/choices"));
    expect(asked()).toEqual(["/api/versions/v4/doubts/2/choices"]);
    c.follow("v7");
    await Promise.resolve(); await Promise.resolve();
    expect(asked()).toEqual(["/api/versions/v4/doubts/2/choices", "/api/versions/v7/doubts/2/choices"]);
  });

  it("the doubts load though the proofreading could not be fetched", async () => {
    const c = checking();
    const get = api.get.bind(api);
    api.get = (async (path: string) => { if (path.endsWith("/feedback")) throw new Error("No connection."); return get(path); }) as typeof api.get;
    c.follow("v9");
    await c.load();
    expect([c.version.id, c.feedback, c.error]).toEqual(["v9", null, "No connection."]);
  });

  it("undoing the second of two choices made in quick succession goes back to the first one's version", async () => {
    // press-latency, server held back 3 s: four takes pressed before the first
    // was made all kept the first version as their parent, and Z went back
    // past all four (to the reading) though the screen said one was undone.
    const answers = ["v5", "v6"];
    const autosave = { ...fakeAutosaveOf(), take: () => Promise.resolve(answers.shift() ?? null) };
    const c = new Checking({ api, piece, version: version("v4", [...doubts(), doubt(8, { can_take: true, take: "second-engine-bar", measure: 30 })]),
      autosave: autosave as unknown as Autosave, onversion: () => {} });
    const both = Promise.all([c.take(3), c.take(8)]);
    await both;
    expect(c.versionId).toBe("v6");
    await c.undo();
    expect(api.puts).toEqual([["/api/pieces/p1", { current_version_id: "v5", previous: "v6" }]]);
  });

  it("an undone choice still says so after the host hands back the version it went to", async () => {
    // doubts-walk: the version now comes back later, through the entry, and
    // selecting the doubt again then wiped "Undone: ...".
    const c = checking();
    await c.take(3);
    c.setVersion(version("v5"));
    await c.undo();
    expect(c.note).toMatch(/^Undone: /);
    c.setVersion(version("v4"));
    expect([c.selected, c.note.startsWith("Undone: ")]).toEqual([3, true]);
  });
});
