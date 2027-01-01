import { beforeEach, describe, expect, it } from "vitest";
import { ApiError } from "../api";
import type { Doubt } from "../doubts";
import type { PieceFeedback, Remark } from "../feedback";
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
    late: new Map<string, Promise<void>>(),     // a GET of these choices waits for its promise
    cards: new Map<string, unknown[]>(),        // the choices a path answers (none otherwise)
    current: null as string | null,             // the piece's current version, where another device moved it
    async get<T>(path: string): Promise<T> {
      api.gets.push(path);
      if (path.endsWith("/choices")) {
        const late = api.late.get(path);
        if (late) await late;
        return { index: Number(path.split("/").at(-2)), choices: api.cards.get(path) ?? [], scan: null } as T;
      }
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
    // The next doubt's choices are asked for as after any answer, and which bars now differ
    // from the reading (`/feedback`); the version is not.
    const gets = () => api.gets.filter((p) => !p.endsWith("/choices") && !p.endsWith("/feedback")).length, before = gets();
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
    expect(api.gets.filter((p) => !p.endsWith("/choices") && !p.endsWith("/feedback"))).toEqual([]);
  });

  it("undoing a choice reads again which bars differ from the reading", async () => {
    // The owner, 2026-12-11: after undoing "Correct from reading 2" the bar went on
    // counting as corrected, and "Correct from reading N" was not offered again.
    // The host does not `follow` a version Checking set itself, so nothing asked.
    const c = checking();
    await c.take(3);
    await c.idle();
    const before = api.gets.filter((p) => p.endsWith("/feedback")).length;
    await c.undo();
    expect(api.gets.filter((p) => p.endsWith("/feedback")).length).toBe(before + 1);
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
  it("\"Reading is wrong\" stays on the doubt, to correct it; \"Reading is correct\" goes on to the next", async () => {
    // The owner, 2026-12-10: "When marking a bar wrong it should not immediately
    // move to the next doubt, it should let the user do the correct if they want".
    const c = checking();
    await c.pick(byIndex(c, 1));
    c.answer(byIndex(c, 1), "wrong");
    await Promise.resolve();
    expect(c.selected).toBe(1);
    c.answer(byIndex(c, 1), "suggestion");
    await Promise.resolve();
    expect(c.selected).toBe(1);
    c.answer(byIndex(c, 1), "right");
    await Promise.resolve();
    expect(c.selected).toBe(2);
  });

  it("a card of the other reading is taken naming it, and correcting from it stays on the doubt", async () => {
    const takes: unknown[][] = [];
    const auto = { ...fakeAutosaveOf(), take: (...a: unknown[]) => { takes.push(a); return Promise.resolve("v5"); } };
    const c = checking({ autosave: auto as unknown as ReturnType<typeof fakeAutosaveOf> });
    await c.pick(byIndex(c, 1));
    const card = { id: "second-reading-bar", label: "Second reading", doubt: 1, take: true, answer: "taken" as const, svg: "", note: "", differs: 1 };
    expect(await c.startCorrecting(byIndex(c, 1), card)).toBe(true);
    expect(takes[0][0]).toBe(1);
    expect(takes[0][4]).toBe("second-reading-bar");
    expect([c.selected, c.correcting]).toEqual([1, { doubt: 1, bar: { part: "P1", measure: 2, upTo: 2 } }]);
  });

  it("correcting from another doubt's reading leaves both doubts to fix, not handled, and one undo takes it back", async () => {
    // The owner, 2026-12-11: the doubt whose reading was put in was "marked as handled
    // with second reading and complete, instead of some pending correction status".
    const c = checking();
    await c.pick(byIndex(c, 1));
    const card = { id: "second-reading-bar", label: "Second reading", doubt: 3, take: true, answer: "taken" as const, svg: "", note: "", differs: 1 };
    expect(await c.startCorrecting(byIndex(c, 1), card)).toBe(true);
    await c.idle();
    expect([byIndex(c, 1).state, byIndex(c, 3).state, c.done.length, c.selected]).toEqual(["wrong", "wrong", 1, 1]);
    expect(api.puts).toEqual([["/api/versions/v5/doubts/3", { state: "wrong" }], ["/api/versions/v5/doubts/1", { state: "wrong" }]]);
    // "Done" then settles both (`doneCorrecting`); undo instead goes back to the version before the take
    await c.undo();
    expect([c.versionId, c.done.length]).toEqual(["v4", 0]);
  });

  it("undoing a choice of another doubt's offer on the same bar stays on the doubt shown", async () => {
    const ds = [doubt(1, { measure: 8 }), doubt(2, { measure: 8, can_take: true, take: "second-engine-bar" }), doubt(3)];
    const c = new Checking({ api, piece, version: version("v4", ds), autosave: fakeAutosave as unknown as Autosave, onversion: () => {} });
    await c.pick(c.version.doubts[0]);
    const card = { id: "second-reading-bar", label: "Second reading", doubt: 2, take: true, answer: "taken" as const, svg: "", note: "", differs: 1 };
    await c.startCorrecting(c.version.doubts[0], card);
    await c.idle();
    await c.undo();
    c.setVersion(version("v4", ds));
    await Promise.resolve();
    expect(c.selected).toBe(1);
  });

  it("choices asked of a version left since are asked again of the one shown, not shown", async () => {
    // The owner, 2026-12-11: after undoing "Correct from reading 2" the bar offered no reading
    // to correct from. The take's version (where the bar is the other reading, so nothing
    // differs) answered last, and its choices were shown on the version undone to.
    const c = checking();
    await c.pick(byIndex(c, 1));
    const card = { id: "second-reading-bar", label: "Second reading", doubt: 1, take: true, answer: "taken" as const, svg: "", note: "", differs: 1 };
    api.cards.set("/api/versions/v4/doubts/1/choices", [card]);
    let release!: () => void;
    api.late.set("/api/versions/v5/doubts/1/choices", new Promise((r) => { release = r; }));
    await c.startCorrecting(byIndex(c, 1), card);
    await c.idle();
    c.follow("v5");                     // the host hands the take's version on: its choices are asked for
    c.follow("v4");                     // ...and the take is undone before they come
    release();
    for (let i = 0; i < 10; i++) await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
    expect(c.look?.choices.map((x) => x.id)).toEqual(["second-reading-bar"]);
  });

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

describe("several bars at once, and the three answers (2026-12-08)", () => {
  // 24 bars, numbered from 1, so that a mark covers bars on the screen at once.
  const counted = { ...feedback, bars: [{ part: "P1", staves: 1, numbers: Array.from({ length: 24 }, (_, i) => String(i + 1)) }] } as PieceFeedback;
  async function loaded(fb: PieceFeedback = counted): Promise<{ c: Checking }> {
    const get = api.get.bind(api);
    api.get = (async (path: string) => (path.endsWith("/feedback") ? fb : get(path))) as typeof api.get;
    const c = checking();
    await c.load();
    return { c };
  }

  it("a tap selects one bar, Shift and a tap reach the selection up to the bar tapped, as in Edit", async () => {
    const { c } = await loaded();
    c.tapBar({ part: "P1", measure: 2, upTo: 2 });
    expect(c.bar).toEqual({ part: "P1", measure: 2, upTo: 2 });
    c.tapBar({ part: "P1", measure: 6, upTo: 6 }, true);
    expect(c.bar).toEqual({ part: "P1", measure: 2, upTo: 6, wide: true });
    // backwards too, and a plain tap is one bar again
    c.tapBar({ part: "P1", measure: 0, upTo: 0 }, true);
    expect(c.bar).toEqual({ part: "P1", measure: 0, upTo: 6, wide: true });
    c.tapBar({ part: "P1", measure: 9, upTo: 9 });
    expect(c.bar).toEqual({ part: "P1", measure: 9, upTo: 9 });
  });


  it("\"Reading is correct\" on several bars marks every one and answers their open doubts", async () => {
    const { c } = await loaded();
    c.tapBar({ part: "P1", measure: 2, upTo: 2 });
    c.tapBar({ part: "P1", measure: 12, upTo: 12 }, true);
    c.sayBars("right");
    // doubts 1, 2, 3 (bars 2, 4, 6) and 7 (every part, bar 12); 4 was answered already, 5 is another part's
    expect([1, 2, 3, 4, 5, 7].map((i) => byIndex(c, i).state)).toEqual(["right", "right", "right", "right", "open", "right"]);
    expect(c.barsState()).toBe("right");
    await c.idle();
    expect(api.posts).toContain("/api/versions/v4/proofread");
    expect(api.puts.map(([p]) => p).sort()).toEqual(["/api/versions/v4/doubts/1", "/api/versions/v4/doubts/2", "/api/versions/v4/doubts/3", "/api/versions/v4/doubts/7"]);
    // the selection stays where it was: nothing moved on by itself
    expect(c.bar).toEqual({ part: "P1", measure: 2, upTo: 12, wide: true });
  });

  it("said again it is taken back, and the doubts it answered are open again", async () => {
    const { c } = await loaded();
    c.tapBar({ part: "P1", measure: 2, upTo: 4, wide: true });
    c.sayBars("right");
    c.sayBars("right");
    expect([byIndex(c, 1).state, byIndex(c, 2).state, c.barsState()]).toEqual(["open", "open", null]);
  });

  it("\"Reading is wrong\" says each bar is wrong and answers their open doubts wrong", async () => {
    const { c } = await loaded();
    c.tapBar({ part: "P1", measure: 3, upTo: 5, wide: true });
    c.sayBars("wrong");
    expect(c.feedback!.remarks.map((r: Remark) => [r.kind, r.measure, r.number])).toEqual([["wrong", 3, "4"], ["wrong", 4, "5"], ["wrong", 5, "6"]]);
    expect(byIndex(c, 2).state).toBe("wrong");
    expect(c.barsState()).toBe("wrong");
  });

  it("\"I have corrected the reading\" puts right a bar said wrong and answers its doubt corrected", async () => {
    // bar 4 (index 4) changed since the reading: the owner corrected it in Edit
    const edited = { ...counted, changes: [{ part: "P1", staff: 1, old: 4, new: 4, old_number: "5", new_number: "5", what: ["notes"], was: "", now: "" }] } as PieceFeedback;
    const { c } = await loaded(edited);
    c.tapBar({ part: "P1", measure: 4, upTo: 4 });
    expect(c.edited(c.bar!)).toBe(true);
    c.sayBars("wrong");
    expect(byIndex(c, 2).state).toBe("wrong");
    c.sayBars("corrected");
    expect([byIndex(c, 2).state, c.feedback!.remarks.length, c.barsState()]).toEqual(["corrected", 0, "corrected"]);
  });

  it("\"Done\" after correcting says the bar corrected, settles its doubt and goes on", async () => {
    // (bar 4 differs from the reading in the version the edits made: the refresh brings it)
    const edited = { ...counted, changes: [{ part: "P1", staff: 1, old: 4, new: 4, old_number: "5", new_number: "5", what: ["notes"], was: "", now: "" }] } as PieceFeedback;
    const { c } = await loaded();
    await c.pick(byIndex(c, 2));
    c.sayBars("wrong");
    expect(await c.startCorrecting(byIndex(c, 2))).toBe(true);
    const get = api.get.bind(api);
    api.get = (async (path: string) => (path.endsWith("/feedback") ? { ...edited, remarks: c.feedback!.remarks } : get(path))) as typeof api.get;
    await c.doneCorrecting();
    expect([byIndex(c, 2).state, c.correcting, c.barsState({ part: "P1", measure: 4, upTo: 4 })]).toEqual(["corrected", null, "corrected"]);
    expect(c.selected).not.toBe(2);
  });

  it("\"Done\" with nothing changed says the bar right", async () => {
    const { c } = await loaded();
    await c.pick(byIndex(c, 2));
    c.sayBars("wrong");
    await c.startCorrecting(byIndex(c, 2));
    await c.doneCorrecting();
    expect([byIndex(c, 2).state, c.barsState({ part: "P1", measure: 4, upTo: 4 })]).toEqual(["right", "right"]);
  });

  it("a bar nobody changed is not corrected", async () => {
    const { c } = await loaded();
    c.tapBar({ part: "P1", measure: 4, upTo: 4 });
    expect(c.edited(c.bar!)).toBe(false);
  });
});

describe("a text with no bar, written at the bar tapped", () => {
  const texts = () => [...doubts(), doubt(9, { kind: "staff-text", part: null, measure: null, number: null, write: ["Xyloph."] })];

  it("the next bar tapped is where it is written, as a choice taken, and then nothing waits", async () => {
    const takes: unknown[][] = [];
    const autosave = { ...fakeAutosaveOf(), take: (...args: unknown[]) => { takes.push(args); return Promise.resolve("v5"); } };
    const c = new Checking({ api, piece, version: version("v4", texts()), autosave: autosave as unknown as Autosave, onversion: () => {} });
    c.startWrite(byIndex(c, 9), "Xyloph.");
    expect(c.writing).toEqual({ doubt: 9, text: "Xyloph." });
    c.tapBar({ part: "P1", measure: 7, upTo: 7 });
    await c.idle();
    expect(takes).toEqual([[9, undefined, { part: "P1", measure: 7 }, { part: "P1", measure: 7, text: "Xyloph." }, undefined]]);
    // the tap wrote, it did not select bar 7; on to the next doubt, as after any choice
    expect([c.writing, c.bar?.measure, byIndex(c, 9).state, c.done.at(-1)?.kind]).toEqual([null, 2, "taken", "take"]);
  });

  it("only a text the doubt names waits, and it can be called off", () => {
    const c = new Checking({ api, piece, version: version("v4", texts()), autosave: fakeAutosave as unknown as Autosave, onversion: () => {} });
    c.startWrite(byIndex(c, 9), "Glockenspiel");
    expect(c.writing).toBeNull();
    c.startWrite(byIndex(c, 9), "Xyloph.");
    c.cancelWrite();
    c.tapBar({ part: "P1", measure: 7, upTo: 7 });
    expect([c.writing, c.bar, fakeAutosave.takes]).toEqual([null, { part: "P1", measure: 7, upTo: 7 }, []]);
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

describe("one doubt about many bars", () => {
  it("stays while its bars are gone through, round at the ends, and one answer is given", async () => {
    const c = checking(), d = { ...byIndex(c, 7), part: "P1", measure: 2, bars: [2, 5, 9] };
    c.version = { ...c.version, doubts: c.version.doubts.map((x) => (x.index === 7 ? d : x)) };
    await c.pick(d);
    const at: (number | undefined)[] = [c.bar?.measure];
    for (const by of [1, 1, 1, -1] as const) { c.step(by); at.push(c.bar?.measure); }
    expect([at, c.selected]).toEqual([[2, 5, 9, 2, 9], 7]);
    c.answer(byIndex(c, 7), "right");
    await c.idle();
    expect(api.puts).toEqual([["/api/versions/v4/doubts/7", { state: "right" }]]);
  });
});
