import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { emptyHistory, flat, push, type History, type Op, type Preview } from "../editor";
import type { Version } from "../types";
import { Drawing, type DeskLike } from "./drawing.svelte";
import { EditSession, UNREACHABLE } from "./editsession.svelte";
import { foresee } from "./foresee";
import { besideOf, cases, voiceOf } from "./foresee.cases";
import { memoryStore, stateKey } from "./kept";
import { printAddress } from "../desk";

const op = (what: string, extra: Record<string, unknown> = {}): Op => ({ op: what, part: "P1", measure: 0, ...extra });

function pageOf(n = 1, select: string[] = []): Preview {
  return {
    pages: 3, page: n, svg: `<svg data-page="${n}"/>`, bars: [], measures: 30, parts: ["P1"], numbers: [],
    origins: Array.from({ length: 30 }, (_, k) => k), flags: [], said: [], through: n * 10, names: [], shorts: [],
    scan_pages: [], starts: [0, 10, 20], select,
  };
}

const version = (id: string): Version => ({ id, piece_id: "p1", parent_id: null, created: 0, provenance: {}, doubts: [], has_preview: true,
  warnings: [], readings: {} });

type Posted = { version: string; ops: unknown[]; body: Record<string, unknown> };
function fakeDesk() {
  const desk = {
    posts: [] as Posted[], saves: [] as { from: string; ops: unknown[]; to: string }[], opened: 0,
    failPost: null as Error | null, failQuick: null as Error | null, isReady: false,
    async open() { desk.opened += 1; },
    ready: () => desk.isReady,
    async quick() { if (desk.failQuick) throw desk.failQuick; return null; },
    async saved(from: string, ops: unknown[], to: string) { desk.saves.push({ from, ops, to }); },
    async post(version: string, _work: string, body: Record<string, unknown>) {
      desk.posts.push({ version, ops: body.ops as unknown[], body });
      if (desk.failPost) throw desk.failPost;
      return pageOf((body.page as number | undefined) ?? 1);
    },
  };
  return desk;
}

/** What the session tells the drawing, and nothing drawn by it. */
function fakeDrawing() {
  const d = {
    reloaded: [] as string[], edits: [] as { page: number; local: boolean }[], savedAs: [] as string[],
    edited(got: Preview, opts: { local?: boolean } = {}) { d.edits.push({ page: got.page, local: !!opts.local }); },
    async reload(id: string) { d.reloaded.push(id); },
    async saved(id: string) { d.savedAs.push(id); },
    state: "",
  };
  return d;
}

let desk: ReturnType<typeof fakeDesk>;
let drawing: ReturnType<typeof fakeDrawing>;
beforeEach(() => { desk = fakeDesk(); drawing = fakeDrawing(); });
const made: Drawing[] = [];
afterEach(() => { made.splice(0).forEach((d) => d.close()); });

function session(deps: { onpush?: (h: History) => void; history?: History; drawing?: unknown } = {}) {
  return new EditSession({ desk: desk as unknown as DeskLike, drawing: (deps.drawing ?? drawing) as Drawing, base: version("v1"),
    history: deps.history, onpush: deps.onpush ?? (() => {}) });
}
const settle = () => new Promise((done) => setTimeout(done, 0));

describe("the edit session", () => {
  it("a press is handed on at once with the history it makes", () => {
    const seen: History[] = [];
    const s = session({ onpush: (h) => seen.push(h) });
    s.push([op("write")]);
    expect(seen[0].done).toEqual([[op("write")]]);
  });

  it("presses queued before the surface goes are still done", async () => {
    const s = session();
    void s.queue(async () => { s.push([op("write")]); await s.quickly(); });
    // the surface unmounts here: nothing of it is asked again
    await s.idle();
    expect(s.history.done).toHaveLength(1);
  });

  it("undo shows a state drawn before with no trip", async () => {
    const s = session();
    s.push([op("write")]); await s.refresh(null, true);
    s.push([op("move")]); await s.refresh(null, true);
    const got = await s.stepBack();
    expect(desk.posts).toHaveLength(2);
    expect(got).not.toBeNull();
    expect(s.history.done).toEqual([[op("write")]]);
  });

  it("an edit the version refuses is dropped and said", async () => {
    const seen: History[] = [];
    const s = session({ onpush: (h) => seen.push(h) });
    await s.refresh({ page: 1 });
    desk.isReady = true;
    desk.failQuick = new ApiError("There is no note there.", 409, { op: 0 });
    s.push([op("write")]);
    expect(await s.quickly()).toBe(false);
    expect([s.history.done, s.note, seen.at(-1)?.done]).toEqual([[], "There is no note there.", []]);
  });

  it("with nothing reachable, entering editing says so and nothing else breaks", async () => {
    desk.failPost = new ApiError("Failed to fetch", 0);
    const s = session();
    expect(await s.refresh({ page: 1 })).toBeNull();
    expect([s.error, s.busy, s.preview]).toEqual([UNREACHABLE, false, null]);
    s.push([op("write")]);
    expect(s.history.done).toHaveLength(1);
  });

  it("a moved base is taken by its id with no fetch, and the version row only when it lands", async () => {
    const s = session();
    s.rebased("v7", emptyHistory());
    expect([s.baseId, desk.posts.length, drawing.reloaded]).toEqual(["v7", 0, ["v7"]]);
    s.setBase(version("v6")); expect(s.base.id).not.toBe("v6");
    s.setBase(version("v7")); expect(s.base.id).toBe("v7");
  });

  it("after a moved base, undo cannot reach a state of the old one", async () => {
    const s = session();
    s.push([op("write")]); await s.refresh(null, true);
    s.rebased("v7", push(emptyHistory(), [op("move")]));
    await s.stepBack();
    // drawn again for the new base: the snapshot of the old base's empty state is not shown
    expect(desk.posts.at(-1)).toMatchObject({ version: "v7", ops: [] });
  });

  it("the page a press drew goes to the drawing, local where the press changed notes inside their bar", async () => {
    const s = session();
    await s.refresh({ page: 1 });
    desk.isReady = true;
    s.push([op("write", { staff: 1, onset: "0" })]);
    s.drawSoon(); await settle();
    s.push([op("time", { beats: 3, beat_type: 4 })]);
    s.drawSoon(); await settle();
    s.push([op("clear", { measure: 3, to_measure: 12 })]);
    s.drawSoon(); await settle();
    expect(drawing.edits.map((e) => e.local)).toEqual([true, false, false]);
  });

  it("a press's page and bars are asked for at the press and taken only once its frame has come", async () => {
    // Task 21: posted only after the frame, the workers sat idle through it
    // (posted at 60-90 ms at x6); taken before it, the answer held the frame back.
    const s = session();
    await s.refresh({ page: 1 });
    desk.isReady = true;
    let asked = 0;
    desk.quick = async () => { asked += 1; return { bars: [], said: [], select: ["n1"], flags: [], measures: 30 } as never; };
    s.push([op("write", { staff: 1, onset: "0" })]);
    let framed!: () => void;
    const frame = new Promise<void>((done) => (framed = done));
    const posted = desk.posts.length;
    s.drawSoon(frame);
    let told: unknown = "not yet";
    void s.quickly(frame).then((got) => (told = got));
    await settle(); await settle();
    expect([desk.posts.length - posted, asked]).toEqual([1, 1]);        // both asked at the press
    expect([drawing.edits.length, told]).toEqual([0, "not yet"]);         // neither taken before the frame
    framed(); await settle(); await settle();
    expect(drawing.edits).toHaveLength(1);
    expect((told as Preview).select).toEqual(["n1"]);
  });

  it("an undo shown from a page drawn before goes to the drawing too, as the step it took away", async () => {
    const s = session();
    s.push([op("key", { fifths: 2 })]); await s.refresh(null, true);
    s.push([op("move", { notes: [0], steps: 1 })]); await s.refresh(null, true);
    drawing.edits = [];
    await s.stepBack();
    s.drawSoon(); await settle();
    expect(drawing.edits).toEqual([{ page: 1, local: true }]);
  });

  it("a batch saved renames the drawing to the state of what is still unsent", async () => {
    // Task 7's carried minor: the drawing's state after `saved` was named with
    // every operation, the ones the new version already holds among them.
    let s: EditSession | null = null;
    const real = new Drawing({ desk: desk as unknown as DeskLike, kept: memoryStore(), version: "v1", unsent: () => s?.unsent() ?? [], view: {}, opens: false });
    made.push(real);
    s = session({ drawing: real });
    s.push([op("write")]); s.push([op("move")]);
    const inBatch = flat(s.history);
    s.push([op("dot")]);
    await s.saved("v2", inBatch);
    expect(s.unsent()).toEqual([op("dot")]);
    expect(real.state).toBe(stateKey("v2", [op("dot")]));
    expect(desk.saves).toEqual([{ from: "v1", ops: inBatch, to: "v2" }]);
  });

  it("after a batch, pages are drawn on the version it made with only what is new", async () => {
    const s = session();
    s.push([op("write")]);
    await s.saved("v2", flat(s.history));
    s.push([op("move")]);
    await s.refresh(null, true);
    expect(desk.posts.at(-1)).toMatchObject({ version: "v2", ops: [op("move")] });
  });

  it("after a batch, the step refused is the one counted from the batch, not from the base", async () => {
    const s = session();
    await s.refresh({ page: 1 });
    s.push([op("write")]);
    await s.saved("v2", flat(s.history));
    desk.isReady = true;
    desk.failQuick = new ApiError("There is no note there.", 409, { op: 0 });
    s.push([op("move")]);
    expect(await s.quickly()).toBe(false);
    expect(s.history.done).toEqual([[op("write")]]);
  });

  it("an undo while a batch is on its way leaves the batch as it was posted", async () => {
    const s = session();
    s.push([op("write")]); s.push([op("move")]);
    const posted = flat(s.history);
    let land!: () => void;
    desk.saved = (from: string, ops: unknown[], to: string) => { desk.saves.push({ from, ops, to }); return new Promise<void>((done) => { land = done; }); };
    const saving = s.saved("v2", posted);
    await s.stepBack();                            // during the trip
    land(); await saving;
    expect(desk.saves[0]).toEqual({ from: "v1", ops: posted, to: "v2" });
    expect([s.target(), s.unsent()]).toEqual([{ version: "v1", ops: [op("write")], from: 0 }, [op("write")]]);
  });

  it("a page asked for before the base moved is neither shown nor kept", async () => {
    const s = session();
    await s.refresh({ page: 1 });
    const shown = s.preview;
    s.push([op("write")]);
    let land!: (p: Preview) => void;
    desk.post = async () => new Promise<Preview>((done) => { land = done; });
    const asking = s.refresh(null, true);
    s.rebased("v7", s.history);                    // a take kept the step on top: the same step array
    land({ ...pageOf(1), svg: "<svg data-old/>" });
    expect(await asking).toBeNull();
    expect(s.preview).toBe(shown);
    desk.post = async () => pageOf(2);
    await s.stepBack(); await s.stepAgain();       // no snapshot of the old base comes back
    expect(s.preview?.svg).not.toBe("<svg data-old/>");
  });

  it("bars told before the base moved are not shown", async () => {
    const s = session();
    await s.refresh({ page: 1 });
    const shown = s.preview;
    desk.isReady = true;
    let land!: (v: unknown) => void;
    desk.quick = (async () => new Promise<unknown>((done) => { land = done; })) as unknown as typeof desk.quick;
    s.push([op("write")]);
    const telling = s.quickly();
    s.rebased("v7", emptyHistory());
    land({ bars: [], said: [], select: ["x"], flags: [], measures: 30 });
    expect(await telling).toBeNull();
    expect(s.preview).toBe(shown);
  });

  it("idle waits for work queued while it waits", async () => {
    const s = session(); const done: string[] = [];
    void s.queue(async () => { done.push("first"); void s.queue(async () => { await settle(); done.push("second"); }); });
    await s.idle();
    expect(done).toEqual(["first", "second"]);
  });

  it("an undo past a batch draws on the base with every operation left", async () => {
    const s = session();
    s.push([op("write")]); s.push([op("move")]);
    await s.saved("v2", flat(s.history));
    await s.stepBack();
    expect(desk.posts.at(-1)).toMatchObject({ version: "v1", ops: [op("write")] });
  });

  it("a page the drawing has for the history as it is is shown with no trip", () => {
    const view = { pageWidth: "2100" };
    const d = { ...fakeDrawing(), state: stateKey("v1", []), printed: "" };
    const s = session({ drawing: d });
    s.view = view;
    d.printed = printAddress(view);
    expect(s.seen(pageOf(2))).toBe(true);
    expect(s.preview?.page).toBe(2);
    expect(desk.posts).toHaveLength(0);
  });

  it("a page of the drawing from before the last press is not shown as this one", () => {
    const d = { ...fakeDrawing(), state: stateKey("v1", []), printed: printAddress({}) };
    const s = session({ drawing: d });
    s.push([op("write")]);
    expect(s.seen(pageOf(2))).toBe(false);
    expect(s.preview).toBeNull();
  });

  it("Edit is entered on the page it has, whatever the drawing says, until the page is of another state", async () => {
    // On the tablet the first key after entering waited 1.3 s for a page that was on the screen: an undo past a save
    // has the drawing drawn again under another name (2026-12-22).
    const s = session();
    expect(s.standing(1)).toBe(false);
    await s.refresh({ page: 1 });
    s.push([op("write")]);
    expect(s.standing(1)).toBe(false);
    await s.refresh(null, true);
    await s.saved("v2", flat(s.history));
    await s.stepBack();
    drawing.state = "another";
    expect(s.seen(pageOf(1))).toBe(false);
    expect([s.standing(1), s.standing(2)]).toEqual([true, false]);
    s.view = { scale: "50" };
    expect(s.standing(1)).toBe(false);
    s.view = {};
    s.rebased("v9", emptyHistory());
    expect(s.standing(1)).toBe(false);
  });

  it("an operation the server refused is gone from the history, and the page is drawn without it", async () => {
    const seen: History[] = [];
    const s = session({ onpush: (h) => seen.push(h) });
    s.push([op("write")]); s.push([op("move")]);
    await s.dropped(push(emptyHistory(), [op("move")]));
    expect(flat(s.history)).toEqual([op("move")]);
    expect(desk.posts.at(-1)!.ops).toEqual([op("move")]);
    expect(seen.at(-1)!.done).toEqual([[op("move")]]);
  });
});

describe("the line pressed, shown before its page", () => {
  const bar = (m: number, x: string) => `<g id="m-0-${m}" class="measure"><g class="staff"><path d="M0 100 L900 100" stroke-width="13"/>${x}</g></g>`;
  const drawn = (id: string, ...bars: string[]) => `<svg id="${id}"><defs></defs><g class="system" id="s">${bars.join("")}</g></svg>`;
  function lined() {
    const answers: ((line: unknown) => void)[] = [];
    const pages: ((page: Preview) => void)[] = [];
    Object.assign(desk, { isReady: true, line: () => new Promise((done) => answers.push(done)),
      post: () => new Promise((done) => pages.push(done as (page: Preview) => void)) });
    const s = session();
    s.seen = () => true;
    s.preview = { ...pageOf(1), svg: drawn("aaa", bar(0, "<a/>"), bar(1, "<b/>")), through: 2 };
    return { s, answers, pages };
  }
  const line = { svg: bar(0, "<c/>") + bar(1, "<b/>"), defs: "", id: "bbb", first: 0, bars: [] };

  it("is put into the page shown, and handed on to nothing", async () => {
    const { s, answers } = lined();
    s.push([op("write")]); s.drawSoon();
    answers[0](line); await settle();
    expect(s.preview!.svg).toBe(drawn("aaa", bar(0, "<c/>"), bar(1, "<b/>")));
    expect(drawing.edits).toEqual([]);
  });
  it("is not shown once its page is, or another press was made", async () => {
    const { s, answers, pages } = lined();
    s.push([op("write")]); s.drawSoon();
    const page = { ...pageOf(1), svg: drawn("ccc", bar(0, "<d/>"), bar(1, "<b/>")), through: 2 };
    pages[0](page); await settle();
    answers[0](line); await settle();
    expect(s.preview!.svg).toBe(page.svg);
    s.push([op("write")]); s.drawSoon();
    s.push([op("move")]); s.drawSoon();
    answers[1](line); await settle();
    expect(s.preview!.svg).toBe(page.svg);
    expect(answers).toHaveLength(3);                 // asked again, for the last press
  });
  it("is not asked for where a press was made that no line alone can show", async () => {
    const { s, answers } = lined();
    s.push([op("key", { fifths: 2 })]); s.drawSoon(); await settle();
    expect(answers).toHaveLength(0);
  });
});

describe("a page known from the line pressed", () => {
  beforeAll(() => { vi.stubGlobal("addEventListener", () => {}); vi.stubGlobal("removeEventListener", () => {}); });
  afterAll(() => { vi.unstubAllGlobals(); });
  const bar = (m: number, y: number, x = "") => `<g id="m-0-${m}" class="measure"><g class="staff"><path d="M0 ${y} L900 ${y}" stroke-width="13"/>${x}</g></g>`;
  const system = (...bars: string[]) => `<g class="system" id="s">${bars.join("")}</g>`;
  const drawn = (id: string, ...systems: string[]) => `<svg id="${id}"><defs></defs>${systems.join("")}</svg>`;
  const first = { ...pageOf(1), svg: drawn("aaa", system(bar(0, 100), bar(1, 100)), system(bar(2, 500))), through: 3, frame: { lines: [0, 2] } };
  const line = { svg: bar(0, 40, "<c/>") + bar(1, 40), defs: "", id: "bbb", first: 0, bars: [] };
  const after = drawn("aaa", system(bar(0, 110, "<c/>"), bar(1, 110)), system(bar(2, 530)));
  function told(page: unknown, then?: unknown) {
    const asked: { call: string; where: Record<string, unknown> }[] = [], pages: ((page: Preview) => void)[] = [];
    Object.assign(desk, { isReady: true, settles: true, quick: async () => ({ bars: [], said: ["here"], select: [], flags: [], measures: 30 }),
      line: async (_v: string, _o: unknown, _w: unknown, where: Record<string, unknown>) => { asked.push({ call: "line", where }); return { ...line, page }; },
      settle: async (_v: string, _o: unknown, _w: unknown, where: Record<string, unknown>) => { asked.push({ call: "settle", where }); return then; },
      post: () => new Promise((done) => { asked.push({ call: "page", where: {} }); pages.push(done as (page: Preview) => void); }) });
    const s = session();
    s.view = {};
    drawing.state = stateKey("v1", []); Object.assign(drawing, { printed: printAddress({}) });
    expect(s.seen(first)).toBe(true);
    return { s, asked, pages };
  }
  it("is taken as the page, and none is drawn", async () => {
    const { s, asked } = told({ tops: [110, 530], frame: { lines: [0, 2], loose: [0] } });
    s.push([op("write")]); s.drawSoon(); await settle();
    expect(s.preview!.svg).toBe(after);
    expect(s.preview!.lined).toBeUndefined();
    expect(asked).toEqual([{ call: "line", where: { first: 0, end: 2, from: 0, through: 3, was: 0, lines: [0, 2], tops: [100, 500], frame: { lines: [0, 2] } } }]);
    expect(drawing.edits).toHaveLength(1);
    expect(s.standing(1)).toBe(true);
    // and the next press is counted from it
    s.push([op("move")]); s.drawSoon(); await settle();
    expect(asked.at(-1)!.where).toMatchObject({ was: 1, tops: [110, 530], frame: { lines: [0, 2], loose: [0] } });
    // an undo shows it again with nothing asked
    const before = asked.length;
    expect((await s.stepBack())!.svg).toBe(after);
    expect(asked).toHaveLength(before);
  });
  it("is told once the line as it was is drawn too, where that is needed", async () => {
    const { s, asked } = told({ need: "was" }, { tops: [110, 530], frame: {} });
    s.push([op("write")]); s.drawSoon(); await settle();
    expect(s.preview!.svg).toBe(after);
    expect(asked.map((a) => a.call)).toEqual(["line", "settle"]);
  });
  it("is drawn where the device cannot be certain, the line shown meanwhile", async () => {
    const { s, asked, pages } = told({ need: "page" });
    s.push([op("write")]); s.drawSoon(); await settle();
    expect(asked.map((a) => a.call)).toEqual(["line", "page"]);
    expect(s.preview!.lined).toBe(true);
    pages[0]({ ...first, svg: drawn("ccc", system(bar(0, 100))) }); await settle();
    expect(s.preview!.svg).toBe(drawn("ccc", system(bar(0, 100))));
  });
  it("is told after a save from the page as the version saved is laid out, asked for in the pause", async () => {
    const { s, asked, pages } = told({ tops: [110, 530], frame: {} });
    s.push([op("write")]); s.drawSoon(); await settle();
    await s.saved("v2", flat(s.history));
    await new Promise((done) => setTimeout(done, 400));
    expect(asked.map((a) => a.call)).toEqual(["line", "page"]);
    // (spaced otherwise: what is shown stays, the next press is counted from this one)
    pages[0]({ ...first, svg: drawn("ddd", system(bar(0, 105, "<c/>"), bar(1, 105)), system(bar(2, 520))), frame: { lines: [0, 2], new: 1 } }); await settle();
    expect(s.preview!.svg).toBe(after);
    s.push([op("move")]); s.drawSoon(); await settle();
    expect(asked.at(-1)).toMatchObject({ call: "line", where: { was: 0, tops: [105, 520], frame: { new: 1 } } });
    expect(s.preview!.svg).toContain('id="ddd"');
  });
  it("is not taken once another press was made", async () => {
    const { s, asked } = told({ tops: [110, 530], frame: {} });
    s.push([op("write")]); s.drawSoon();
    s.push([op("move", { measure: 2 })]); s.drawSoon(); await settle();
    expect(s.preview!.svg).toBe(first.svg);          // (on two lines now: the page has to be drawn)
    expect(asked.map((a) => a.call)).toEqual(["line", "page"]);
  });
});

describe("an undo back past a save", () => {
  it("is drawn from the version saved before, not from the base again", async () => {
    const s = session();
    const [a, b, c] = [op("write", { onset: "0" }), op("write", { onset: "1" }), op("write", { onset: "2" })];
    s.push([a]); await s.saved("v2", [a]);
    s.push([b]); await s.saved("v3", [a, b]);
    s.push([c]);
    expect(s.target()).toMatchObject({ version: "v3", from: 2 });
    await s.stepBack(); await s.stepBack();
    expect(s.target()).toEqual({ version: "v2", ops: [], from: 1 });
    expect(desk.saves.map((one) => [one.from, one.ops.length, one.to])).toEqual([["v1", 1, "v2"], ["v2", 1, "v3"]]);
  });
});

// Code that holds one version only has to be given an earlier one again, which the server first lays out:
// 10 s for a version made a moment ago (the owner's tablet, 2026-12-22).  The base it has long laid out.
describe("an undo back past a save, with an older server", () => {
  it("is drawn from the base", async () => {
    const s = session();
    (desk as { versions?: boolean }).versions = false;
    const [a, b] = [op("write", { onset: "0" }), op("write", { onset: "1" })];
    s.push([a]); await s.saved("v2", [a]);
    s.push([b]); await s.saved("v3", [a, b]);
    await s.stepBack();
    expect(s.target()).toEqual({ version: "v1", ops: [a], from: 0 });
  });
});

// Presses worked out here before the desk answers (`foresee.ts`): the bar is
// drawn in the press's frame, and the desk's word is taken when it comes.
describe("presses taken ahead of the desk", () => {
  const c = cases().find((one) => one.op.op === "pitch" && foresee(one.bar, one.op, voiceOf(one), besideOf(one)))!;
  const id = c.bar.id;
  const up = (alter: number): Op => ({ ...c.op, by: alter });
  const refuse = new ApiError("There is no note there.", 409, { op: 0 });
  type Told = { bars: unknown[]; said: string[]; select: string[]; flags: never[]; measures: number };
  let asked: { ops: Op[]; answer: (got: Told | null) => void; refuse: (e: Error) => void }[];

  function entered() {
    asked = [];
    desk.isReady = true;
    const page = { ...pageOf(1), bars: [c.bar] };
    desk.post = async (version, _work, body) => { desk.posts.push({ version, ops: body.ops as unknown[], body }); return page; };
    (desk as { quick: unknown }).quick = (_v: string, ops: Op[]) => new Promise((answer, no) => { asked.push({ ops, answer: answer as never, refuse: no }); });
    const s = session();
    return s.refresh({ page: 1 }).then(() => s);
  }
  const press = (s: EditSession, step: Op[]) => {
    const list = s.foreseen(step);
    expect(list).not.toBeNull();
    s.push(step);
    return s.ahead(list!);
  };

  it("stack on each other with no answer from the desk between them", async () => {
    const s = await entered();
    const first = press(s, [c.op]), was = s.known.get(id);
    const second = s.foreseen([c.op]);
    expect(first.bars[0]).toEqual(was);
    // the second is worked out from the bar the first made, not from the page's
    expect(second?.[0].was).toBe(was);
    expect(asked).toHaveLength(0);
    expect(s.history.done).toHaveLength(1);
  });

  it("ask the desk one question at a time, and the last for every press", async () => {
    const s = await entered();
    press(s, [c.op]);
    const one = s.told();
    await settle();
    s.push([up(0)]);
    const two = s.told();
    await settle();
    expect(asked).toHaveLength(1);
    asked[0].answer(null);                          // for a history there is no longer
    await settle();
    expect(asked.map((q) => q.ops.length)).toEqual([1, 2]);
    asked[1].answer({ bars: [], said: [], select: [], flags: [], measures: 30 });
    expect(await Promise.all([one, two])).toEqual([true, true]);
  });

  it("drawn and not yet in the history, a page of the presses before it is not shown over it, and nothing of it is lost", async () => {
    const s = await entered();
    let land: (got: Preview) => void = () => {}, framed: () => void = () => {};
    desk.post = () => new Promise((done) => { land = done; });
    press(s, [c.op]);
    s.drawSoon();
    const frame = new Promise<void>((done) => { framed = done; });
    const second = s.queue(async () => { await s.held(frame); s.push([up(0)]); });
    await settle();
    const shown = s.preview;
    land({ ...pageOf(1), svg: "<svg first/>", bars: [c.bar] });
    await settle();
    expect(s.preview).toBe(shown);                  // (it would take the second press off the screen)
    framed();
    await second;
    expect(s.history.done).toEqual([[c.op], [up(0)]]);
  });

  it("the page of the step before, and of the step after, are found without taking either", async () => {
    const s = await entered();
    expect(s.snapBeside(-1)).toBeNull();
    const svgs = ["<svg one/>"];
    desk.post = async () => ({ ...pageOf(1), svg: svgs[0], bars: [c.bar] });
    const was = s.preview;
    s.push([c.op]);
    await s.refresh(null, true);
    expect(s.snapBeside(-1)).toBe(was);
    expect(s.history.done).toHaveLength(1);
    const made = s.preview;
    await s.stepBack();
    expect([s.snapBeside(-1), s.snapBeside(1)]).toEqual([null, made]);
    s.again();
    expect([s.history.done, s.history.undone]).toEqual([[[c.op]], []]);
  });

  it("is not asked again and again where only the page can tell it", async () => {
    const s = await entered();
    let land: (got: Preview) => void = () => {};
    desk.post = () => new Promise((done) => { land = done; });
    press(s, [c.op]);
    s.drawSoon();
    const told = s.told();
    await settle();
    asked[0].answer(null);
    await new Promise((done) => setTimeout(done, 120));
    expect(asked).toHaveLength(1);
    land({ ...pageOf(1), bars: [c.bar] });
    expect(await told).toBe(true);
    expect(asked).toHaveLength(1);
  });

  it("an answer for a history there is no longer changes nothing on the screen", async () => {
    const s = await entered();
    press(s, [c.op]);
    void s.told();
    await settle();
    s.push([up(0)]);
    const shown = s.preview;
    asked[0].answer({ bars: [c.bar], said: ["old"], select: ["old"], flags: [], measures: 30 });
    await settle();
    expect(s.preview).toBe(shown);
  });

  it("one the desk refuses is out of the history, and the page is to be put back", async () => {
    const s = await entered();
    press(s, [c.op]);
    const told = s.told();
    await settle();
    asked[0].refuse(refuse);
    expect(await told).toBe(false);
    expect([s.history.done, s.note]).toEqual([[], "There is no note there."]);
  });

  it("undone before its page is drawn, the bar is the one before it with no page asked for", async () => {
    const s = await entered();
    const before = s.known.get(id), posts = desk.posts.length;
    press(s, [c.op]);
    expect(s.known.get(id)).not.toEqual(before);
    await s.stepBack(null, true);
    expect(s.known.get(id)).toEqual(before);
    expect(desk.posts.filter((p) => p.ops.length)).toHaveLength(0);
    expect(desk.posts.length - posts).toBeLessThanOrEqual(1);   // (the page behind it, never waited for)
  });

  it("a press that names a note by its number waits where a press before it moved the numbers", async () => {
    const w = cases().find((one) => { const f = foresee(one.bar, one.op, voiceOf(one), besideOf(one)); return f?.counted && one.op.op === "write"; })!;
    const s = await entered();
    s.known = new Map([[w.bar.id, w.bar]]);
    s.preview = { ...s.preview!, bars: [w.bar], measures: 1 + w.bar.measure };
    const list = s.foreseen([w.op]);
    if (!list) return expect(list).not.toBeNull();
    s.push([w.op]); s.ahead(list);
    void s.told();
    expect(s.unsettled).toBe(true);
    let through = false;
    void s.settled().then(() => { through = true; });
    await settle();
    expect(through).toBe(false);
    asked[0].answer({ bars: [list[0].now.bar], said: [], select: [], flags: [], measures: 30 });
    await settle(); await settle();
    expect([through, s.unsettled]).toEqual([true, false]);
  });

  describe("while this device's editor is not up yet", () => {
    type Trip = { ops: Op[]; answer: (got: Preview) => void; refuse: (e: Error) => void };
    async function early() {
      const s = await entered(), trips: Trip[] = [];
      desk.isReady = false;
      (desk as { quick: unknown }).quick = async () => null;
      desk.post = (_v, _w, body) => new Promise((answer, no) => { trips.push({ ops: body.ops as Op[], answer, refuse: no }); });
      return { s, trips };
    }

    it("go on from what was worked out here, and the server's page is taken only for the last", async () => {
      const { s, trips } = await early();
      press(s, [c.op]);
      const one = s.told(undefined, false);
      await settle();
      press(s, [{ ...c.op }]);
      const two = s.told(undefined, false), shown = s.preview;
      trips[0].answer({ ...pageOf(1), svg: "<svg>old</svg>", bars: [c.bar] });
      await settle(); await settle();
      expect(s.preview).toBe(shown);                 // a page without the last press is not shown
      expect(trips.map((t) => t.ops.length)).toEqual([1, 2]);
      trips[1].answer({ ...pageOf(1), svg: "<svg>new</svg>", bars: [c.after] });
      expect(await Promise.all([one, two])).toEqual([true, true]);
      expect(s.preview?.svg).toBe("<svg>new</svg>");
    });

    it("one the server refuses is out, and the page is to be put back", async () => {
      const { s, trips } = await early();
      press(s, [c.op]);
      const told = s.told(undefined, false);
      await settle();
      trips[0].refuse(refuse);
      expect(await told).toBe(false);
      expect([s.history.done, s.note]).toEqual([[], "There is no note there."]);
    });

    it("have their page drawn here once it is", async () => {
      const { s, trips } = await early();
      press(s, [c.op]);
      desk.isReady = true;
      (desk as { quick: unknown }).quick = async () => ({ bars: [], said: [], select: [], flags: [], measures: 30 });
      expect(await s.told(undefined, false)).toBe(true);
      expect(trips).toHaveLength(1);
    });
  });
});

describe("a save while a press is not drawn yet", () => {
  const drawn = (state: string) => { const asked: [string, boolean][] = []; drawing.state = state; drawing.saved = async (id: string, behind?: boolean) => { asked.push([id, !!behind]); }; return asked; };
  it("is the drawing's where every press is on it", async () => {
    const s = session(), put = op("insert-bar");
    s.push([put]);
    const asked = drawn(stateKey("v1", [put]));
    await s.saved("v2", [put]);
    expect([asked, drawing.reloaded]).toEqual([[["v2", false]], []]);
  });
  it("has the pages asked for again where none is on its way", async () => {
    const s = session(), put = op("insert-bar");
    s.push([put]);
    const asked = drawn("v1");
    await s.saved("v2", [put]);
    expect([asked, drawing.reloaded]).toEqual([[], ["v2"]]);
  });
  it("leaves it to the page on its way where there is one", async () => {
    const s = session(), put = op("insert-bar");
    desk.post = () => new Promise(() => {});
    s.push([put]);
    void s.refresh(null, true);
    const asked = drawn("v1");
    await s.saved("v2", [put]);
    expect([asked, drawing.reloaded]).toEqual([[["v2", true]], []]);
  });
});
