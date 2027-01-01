// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { Api, ApiError } from "./api";
import { foretold } from "./drawn";
import { Desk, Turns, EDIT_SHOWN, ENGINE_STILL, LET_GO, printAddress, type Bench, type Lane } from "./desk";
import { way } from "./way";

const zip = new Uint8Array([0x50, 0x4b, 3, 4]);
type Answers = Record<string, (...args: unknown[]) => unknown>;

/** A desk whose workers answer with these, and a server that says "there". */
function made(answers: Answers = {}, server: (path: string) => Response = () => new Response(JSON.stringify({ by: "there" })), laying: Promise<void> | null = null) {
  const asked: string[] = [], went: string[] = [];
  const bench = (lane: Lane): Bench => {
    const one: Bench = {
      onmessage: null, onerror: null, terminate: vi.fn(),
      postMessage({ id, call, args }: { id: number; call: string; args: unknown[] }) {
        asked.push(`${lane} ${call}`);
        queueMicrotask(() => {
          let data: unknown;
          try { data = { id, answer: (answers[call] ?? (() => (call === "preview" ? '{"by":"here"}' : null)))(...args) }; }
          catch (e) { data = { id, failed: (e as Error).message }; }
          if ((data as { answer?: unknown }).answer instanceof Promise) return;       // (a worker that is not done)
          one.onmessage?.({ data } as MessageEvent);
        });
      },
    };
    return one;
  };
  const api = new Api("", () => "t", () => {}, async (path) => {
    went.push(path);
    if (path.endsWith(".zip")) return new Response(zip);
    if (path.endsWith("/edit/desk")) return new Response(JSON.stringify({ music: "<x/>", title: "A", spans: [] }));
    if (path.includes("/view/")) { await laying; return new Response("{}"); }
    return server(path);
  });
  return { desk: new Desk(api, bench), asked, went };
}
/** The workers of a server whose editor code holds several versions and draws a line first. */
const newer = { start: () => '["versions","line","warm"]', saved: () => true, line: () => '{"svg":"x"}' };
const op = { op: "move", part: "P1", measure: 1, notes: [0], steps: 1 };

describe("where the editor's work is done", () => {
  it("is the server until the device is ready, and the device then", async () => {
    const { desk, went } = made();
    expect(await desk.post("v", "preview", { ops: [], view: {} })).toEqual({ by: "there" });
    await desk.open("v", {});
    const before = went.length;
    expect(await desk.post("v", "preview", { ops: [], page: 2, view: {} })).toEqual({ by: "here" });
    expect(went.length).toBe(before);
  });
  it("asks the device's worker at once and the server only once the press's frame has come, while it asks both", async () => {
    // Task 21: asking the server in the press's frame (the request is work on
    // this thread) made that frame 82-92 ms against 55-61 at x6 on the PC.
    const { desk, asked, went } = made();
    await desk.open("v", {});
    let framed!: () => void;
    const frame = new Promise<void>((done) => (framed = done));
    const [here, there] = [asked.length, went.length];
    const answer = desk.post("v", "preview", { ops: [op], view: {} }, { after: frame });
    await new Promise((done) => setTimeout(done, 0));
    expect(asked.slice(here)).toContain("draw preview");
    expect(went.length).toBe(there);
    framed();
    await answer;
    await new Promise((done) => setTimeout(done, 0));
    expect(went.slice(there)).toEqual(["/api/versions/v/edit/preview"]);
  });
  it("is the server for another version and for a page drawn another way", async () => {
    const { desk } = made();
    await desk.open("v", {});
    expect(await desk.post("w", "preview", { ops: [], view: {} })).toEqual({ by: "there" });
    expect(await desk.post("v", "preview", { ops: [], view: { profile: "large" } })).toEqual({ by: "there" });
  });
  it("says an edit that cannot be made as the server says it", async () => {
    const { desk } = made({ preview: () => '{"refused":"There is no such note.","op":0}' }, () => new Response(
      JSON.stringify({ detail: { message: "There is no such note.", op: 0 } }), { status: 409 }));
    await desk.open("v", {});
    const error = await desk.post("v", "preview", { ops: [op], view: {} }).catch((e) => e) as ApiError & { detail: { op: number } };
    expect(error).toBeInstanceOf(ApiError);
    expect([error.message, error.status, error.detail.op]).toEqual(["There is no such note.", 409, 0]);
  });
  it("is the server where the device fails, and still goes on", async () => {
    const { desk } = made({ preview: () => { throw new Error("out of memory"); } });
    await desk.open("v", {});
    expect(await desk.post("v", "preview", { ops: [op], view: {} })).toEqual({ by: "there" });
  });
  it("is the server where the device cannot start", async () => {
    const { desk } = made({ start: () => { throw new Error("no WebAssembly"); } });
    await desk.open("v", {});
    expect(desk.ready("v")).toBe(false);
    expect(await desk.post("v", "preview", { ops: [op], view: {} })).toEqual({ by: "there" });
  });
  it("goes on with an edit when the server is out of reach", async () => {
    const { desk } = made({}, () => { throw new TypeError("offline"); });
    await desk.open("v", {});
    expect(await desk.post("v", "preview", { ops: [op], view: {} })).toEqual({ by: "here" });
  });
  it("draws a page here once it is laid out, where the server cannot be reached and an open is on its way", async () => {
    const { desk } = made({}, () => { throw new TypeError("offline"); });
    const opening = desk.open("v", {});
    expect(await desk.post("v", "preview", { ops: [], page: 3, view: {} })).toEqual({ by: "here" });
    await opening;
    // with nothing opening the version, no server is still no page
    await expect(desk.post("w", "preview", { ops: [], page: 1, view: {} })).rejects.toMatchObject({ status: 0 });
  });
  it("asks only the quicker one once both have answered a few times", async () => {
    const { desk, went } = made(newer);
    await desk.open("v", {});
    for (let k = 1; k <= 3; k++) { await desk.post("v", "preview", { ops: Array(k).fill(op), view: {} }); await new Promise((r) => setTimeout(r, 2)); }
    const before = went.length;
    await desk.post("v", "preview", { ops: Array(4).fill(op), view: {} });
    expect(went.length - before).toBeLessThan(2);
  });
  it("never leaves the page of an edit to the server alone, however much quicker it has been", async () => {
    let late = false;
    const { desk, asked } = made(newer, () => (late ? new Promise<Response>(() => {}) as unknown as Response : new Response('{"by":"there"}')));
    await desk.open("v", {});
    // (two slow answers made "twice its time" 4 s on the owner's tablet, 2026-12-22)
    (desk as unknown as { took: object }).took = { here: [2500, 2500, 2500], there: [2000, 2000, 2000] };
    late = true;
    const from = performance.now();
    expect(await desk.post("v", "preview", { ops: [op], view: {} })).toEqual({ by: "here" });
    expect(performance.now() - from).toBeLessThan(300);
    expect(asked.filter((a) => a.endsWith(" preview")).length).toBe(1);
  });
  it("asks both every time with an older server's editor code, whichever has been the quicker", async () => {
    // (neither is waited for alone: each in turn never answers)
    const never = new Promise<never>(() => {}), quick = { here: [100, 100, 100], there: [2900, 2900, 2900] };
    const slow = made({ preview: () => never });
    await slow.desk.open("v", {});
    (slow.desk as unknown as { took: object }).took = quick;
    expect(await slow.desk.post("v", "preview", { ops: [op], view: {} })).toEqual({ by: "there" });
    let gone = false;
    const lost = made({}, () => (gone ? never as unknown as Response : new Response("{}")));
    await lost.desk.open("v", {});
    gone = true;
    (lost.desk as unknown as { took: object }).took = { here: quick.there, there: quick.here };
    const from = performance.now();
    expect(await lost.desk.post("v", "preview", { ops: [op], view: {} })).toEqual({ by: "here" });
    expect(performance.now() - from).toBeLessThan(200);
  });
  it("goes on in the version it was saved as, with nothing fetched", async () => {
    const told: unknown[] = [], more = { ...op, steps: 2 };
    const { desk, went, asked } = made({ saved: () => true, quick: (body) => { told.push(JSON.parse(body as string).ops); return "{}"; } });
    await desk.open("v", {});
    const before = went.length;
    const saving = desk.saved("v", [op], "w");
    // a press meanwhile waits for the move, and is counted from "w" without the edits it was saved with
    expect(desk.ready("v", {})).toBe(true);
    const press = desk.quick("v", [op, more]);
    await new Promise((r) => setTimeout(r, 0));
    await saving;
    await press;
    expect(asked.indexOf("edit quick")).toBeGreaterThan(asked.indexOf("draw saved"));
    expect(told).toEqual([[more]]);
    expect(await desk.quick("v", [more])).toBeNull();          // (an undo past the save: not to be counted from "w")
    await desk.open("w", {});
    expect(desk.ready("w", {})).toBe(true);
    expect(went.length).toBe(before);
    expect(asked.filter((a) => a.endsWith(" saved"))).toEqual(["edit saved", "draw saved"]);
    // and each has the copy ready that the first press on it is made on
    expect(asked.filter((a) => a.endsWith(" ready_for")).slice(-2).sort()).toEqual(["draw ready_for", "edit ready_for"]);
  });
  it("takes in a version saved while the one before it is still being laid out, once it is", async () => {
    // (saved before that, neither it nor any version after it was ever drawn here: the server took 9 to 13 s for each)
    let lay: () => void = () => {};
    const laying = new Promise<void>((done) => { lay = done; });
    const { desk, asked } = made(newer, undefined, laying);
    const opening = desk.open("v", {}), saving = desk.saved("v", [op], "w");
    await new Promise((r) => setTimeout(r, 30));
    expect(asked.filter((a) => a.endsWith(" saved"))).toEqual([]);
    lay();
    await opening; await saving;
    expect(asked.indexOf("edit saved")).toBeGreaterThan(asked.indexOf("draw laid"));
    expect(desk.ready("w", {})).toBe(true);
  });
  it("does not take what lies here for a version saved after an undo past the save before it", async () => {
    // code that holds one version: "w" is "v" with an edit, and "x" is "v" without it again.  "x" was made of
    // "w" with nothing more to do, and the app drew bars from it that the file did not have.
    const told: unknown[] = [], more = { ...op, measure: 2 };
    const { desk, went } = made({ saved: (asked: unknown) => { told.push(JSON.parse(String(asked))); return true; } });
    await desk.open("v", {});
    await desk.saved("v", [op], "w");
    await desk.saved("v", [], "x");
    expect(told).toHaveLength(2);                              // ("w", by each of the two workers)
    expect(desk.ready("x", {})).toBe(false);
    expect(await desk.quick("x", [op])).toBeNull();
    // the edit made again and another with it: "w" and the other one
    await desk.saved("v", [op, more], "y");
    expect(told.slice(2)).toEqual([{ ops: [more], version: "y" }, { ops: [more], version: "y" }]);
    const before = went.filter((p) => p.endsWith("/edit/desk")).length;
    await desk.open("x", {});                                  // (its own file, from the server)
    expect(went.filter((p) => p.endsWith("/edit/desk"))).toHaveLength(before + 1);
    expect(desk.ready("x", {})).toBe(true);
  });
  it("says which edit cannot be made of all there are, while it was saved in between", async () => {
    const { desk } = made({ saved: () => true, preview: () => '{"refused":"No.","op":0}' });
    await desk.open("v", {});
    await desk.saved("v", [op, op], "w");
    const error = await desk.post("v", "preview", { ops: [op, op, { ...op }], view: {} }).catch((e) => e) as ApiError;
    expect((error.detail as { op: number }).op).toBe(2);
  });
  it("lays a version out once when it is opened twice at once", async () => {
    // the live drawing and the edit session may both open it
    const { desk, went } = made();
    await Promise.all([desk.open("v", {}), desk.open("v", {}), desk.open("v", { profile: "large" })]);
    expect(went.filter((p) => p.endsWith("/edit/desk"))).toHaveLength(1);
    expect(desk.ready("v", {}) && desk.ready("v", { profile: "large" })).toBe(true);
  });
  it("puts one score at a time in the workers, and skips one a later open overtook", async () => {
    // a set list opened every piece at once: twenty scores raced into both workers (Task 9 fix round 1)
    const { desk, went, asked } = made();
    await Promise.all([desk.open("a", {}), desk.open("b", {}), desk.open("c", {})]);
    expect(went.filter((p) => p.endsWith("/edit/desk"))).toEqual(["/api/versions/c/edit/desk"]);
    expect([desk.ready("a"), desk.ready("b"), desk.ready("c", {})]).toEqual([false, false, true]);
    // one already being put is finished first, and the next waits for it
    const first = desk.open("d", {});
    while (!went.includes("/api/versions/d/edit/desk")) await new Promise((r) => setTimeout(r, 0));
    await Promise.all([first, desk.open("e", {})]);
    const puts = asked.filter((a) => a.endsWith(" put"));
    expect(puts).toEqual(["edit put", "draw put", "edit put", "draw put", "edit put", "draw put"]);
    expect([desk.ready("d"), desk.ready("e", {})]).toEqual([false, true]);
  });
  it("is the server alone when asked for it, though the device is ready", async () => {
    // the measuring page's "Drawn by the server" switch (`off["server-draws"]`)
    const { desk, asked } = made();
    await desk.open("v", {});
    const before = asked.length;
    expect(await desk.post("v", "preview", { ops: [op], view: {} }, { server: true })).toEqual({ by: "there" });
    expect(asked.length).toBe(before);
  });
});

describe("a press answered before its page is drawn", () => {
  it("is asked of the worker that does not draw, and that one copies ahead after", async () => {
    const { desk, asked } = made({ quick: () => '{"bars":[],"select":["n-0-1-0"]}' });
    await desk.open("v", {});
    asked.length = 0;
    expect(await desk.quick("v", [op])).toEqual({ bars: [], select: ["n-0-1-0"] });
    await new Promise((r) => setTimeout(r, 0));
    expect(asked).toEqual(["edit quick", "edit ready_for"]);
  });
  it("is null until the device is ready, and where the page has to be drawn first", async () => {
    const { desk } = made({ quick: () => "null" });
    expect(await desk.quick("v", [op])).toBeNull();
    await desk.open("v", {});
    expect(await desk.quick("v", [op])).toBeNull();
  });
  it("is null where the worker fails, so that the page is drawn instead", async () => {
    const { desk } = made({ quick: () => { throw new Error("no"); } });
    await desk.open("v", {});
    expect(await desk.quick("v", [op])).toBeNull();
  });
  it("says an edit that cannot be made as the server would", async () => {
    const { desk } = made({ quick: () => '{"refused":"There is no such note.","op":0}' });
    await desk.open("v", {});
    const error = await desk.quick("v", [op]).catch((e) => e) as ApiError;
    expect([error.message, error.status]).toEqual(["There is no such note.", 409]);
  });
  it("draws in the other worker, and both are started, the drawing one with Verovio", async () => {
    const { desk, asked } = made();
    await desk.open("v", {});
    expect(asked.filter((a) => a.endsWith("start")).sort()).toEqual(["draw start", "edit start"]);
    expect(asked).toContain("draw laid");
    expect(asked).not.toContain("edit laid");
    asked.length = 0;
    await desk.post("v", "preview", { ops: [], page: 2, view: {} });
    expect(asked[0]).toBe("draw preview");
  });
});

it("asks for a page drawn as the editor draws it", () => {
  expect(printAddress({})).toBe("page");
  expect(printAddress({ profile: "s2100x3350", hide: "title,part", rests: "joined" })).toBe("s2100x3350?hide=title%2Cpart&rests=joined");
});

it("moves a note at once by the steps it will move, and back if it cannot", () => {
  document.body.innerHTML = `<div><svg><g class="staff">${[0, 180, 360, 540, 720].map((y) => `<path d="M10 ${y} L900 ${y}"/>`).join("")}
    <g class="layer"><g class="note" id="n-0-3-1"><path d="M1 1 C2 2"/></g><g class="note" id="n-0-3-2"/></g></g></svg></div>`;
  const page = document.querySelector("div")!, note = page.querySelector("#n-0-3-1")!, gone = page.querySelector<SVGGElement>("#n-0-3-2")!;
  const back = foretold(page, [{ op: "move", notes: [1], steps: 2 }, { op: "delete", notes: [2] }], (_op, n) => `n-0-3-${n}`);
  expect(note.getAttribute("transform")).toBe("translate(0 -180)");
  expect(gone.classList.contains("fading")).toBe(true);
  back();
  expect(note.hasAttribute("transform")).toBe(false);
  expect(gone.style.opacity).toBe("");
});

describe("a version this device has a copy of", () => {
  const plain = way.kept;
  afterEach(() => { way.kept = plain; });
  const copy = (by: string | undefined) => { way.kept = async (path) => (path.endsWith("/edit/desk") ? new Response(JSON.stringify({ music: "<x/>", title: "A", spans: [] }))
    : path.includes("/view/") ? new Response(JSON.stringify({ pages: 1, starts: [0], by })) : null); };
  it("is laid out from it, and the server is asked for neither", async () => {
    copy("15.9");
    const { desk, went } = made({ drawn_by: () => "15.9" });
    await desk.open("v", {});
    expect(went.filter((p) => p.startsWith("/api/"))).toEqual([]);
  });
  it("is laid out by the server's index where the copy's was drawn by other code, or does not say", async () => {
    for (const by of ["14.9", undefined]) {
      copy(by);
      const { desk, went } = made({ drawn_by: () => "15.9" });
      await desk.open("v", {});
      expect(went.filter((p) => p.startsWith("/api/")).map((p) => p.includes("/view/"))).toEqual([true]);
    }
  });
});

describe("code that holds several versions", () => {
  it("says which version each call counts from, and keeps the one saved from", async () => {
    const bodies: Record<string, unknown>[] = [];
    const { desk, went } = made({ ...newer, quick: (asked) => { bodies.push(JSON.parse(asked as string)); return "{}"; } });
    await desk.open("v", {});
    await desk.saved("v", [op], "w");
    expect([desk.ready("v", {}), desk.ready("w", {})]).toEqual([true, true]);
    const before = went.length;
    await desk.quick("v", [op]);
    await desk.quick("w", [op]);
    expect(bodies.map((b) => b.version)).toEqual(["v", "w"]);
    expect(went.length).toBe(before);                                  // an undo past the save fetches nothing
  });
  it("lets go of the one used longest ago past three", async () => {
    const { desk, asked } = made(newer);
    await desk.open("a", {});
    for (const [from, to] of [["a", "b"], ["b", "c"], ["c", "d"]]) await desk.saved(from, [], to);
    expect(["a", "b", "c", "d"].map((v) => desk.ready(v))).toEqual([false, true, true, true]);
    expect(asked.filter((one) => one.endsWith(" drop"))).toEqual(["edit drop", "draw drop"]);
  });
  it("draws a line once the worker that answers presses has an engraver, and not in code that cannot", async () => {
    const { desk, asked } = made(newer);
    await desk.open("v", {});
    expect(await desk.line("v", [], {}, {})).toBeNull();
    await desk.warm("v");
    await new Promise((done) => setTimeout(done, 0));
    expect(await desk.line("v", [], {}, {})).toEqual({ svg: "x" });
    expect(asked).toContain("edit warm");
    const older = made();
    await older.desk.open("v", {}); await older.desk.warm("v");
    expect(await older.desk.line("v", [], {}, {})).toBeNull();
    expect(older.asked).not.toContain("edit warm");
  });
  it("draws what nobody waits for after what somebody does", async () => {
    const order: unknown[] = [];
    const { desk } = made({ ...newer, preview: (asked) => { order.push(JSON.parse(asked as string).page); return '{"by":"here"}'; } });
    await desk.open("v", {});
    const ask = (page: number, later = false) => desk.post("v", "preview", { ops: [], page, view: {} }, { later });
    await Promise.all([ask(1), ask(8, true), ask(9, true), ask(2), ask(3)]);
    expect(order).toEqual([1, 2, 3, 8, 9]);
  });
});

describe("when the editor on this device is started", () => {
  // Opened to play, a piece needs none of it: its two workers took the processor in the seconds
  // the first pages and turns wanted it (the owner's tablet, battery saver on, 2026-12-21).
  afterEach(() => vi.useRealTimers());
  const settle = async () => { for (let k = 0; k < 40; k++) await Promise.resolve(); };

  it("is not when a piece is opened to play, and is once the player has long been still", async () => {
    vi.useFakeTimers();
    const { desk, asked } = made();
    desk.openSoon("v", {});
    await vi.advanceTimersByTimeAsync(ENGINE_STILL - 100);
    dispatchEvent(new Event("pointerdown"));
    await vi.advanceTimersByTimeAsync(ENGINE_STILL - 100);
    expect(asked).toEqual([]);
    await vi.advanceTimersByTimeAsync(300);
    vi.useRealTimers();
    await new Promise((done) => setTimeout(done, 20));
    expect(desk.ready("v", {})).toBe(true);
  });
  it("is not in that quiet moment where a start with this code is kept: Edit is soon enough", async () => {
    // 45 s of processor time after every start of the app on the owner's tablet, for a piece only played (2026-12-22).
    const first = made({ kept: () => true });
    first.desk.forEdit(true);
    first.desk.openSoon("v", {});
    await vi.waitFor(() => expect(localStorage.getItem("sheeets.desk-started")).toBeTruthy(), 3000);
    vi.useFakeTimers();
    const { desk, asked } = made();
    desk.openSoon("v", {});
    await vi.advanceTimersByTimeAsync(ENGINE_STILL * 3);
    vi.useRealTimers();
    await new Promise((done) => setTimeout(done, 20));
    expect(asked).toEqual([]);
    desk.forEdit(true);
    await vi.waitFor(() => expect(desk.ready("v", {})).toBe(true), 3000);
    localStorage.clear();
  });
  it("is let go some time after Edit is left, and started again when Edit is entered", async () => {
    // (the two workers held 190 to 800 MB on the tablet until the app was closed)
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance", "Date"] });
    const { desk, asked } = made(newer);
    desk.forEdit(true);
    desk.openSoon("v", {});
    await vi.advanceTimersByTimeAsync(EDIT_SHOWN + 50);
    expect(desk.ready("v", {})).toBe(true);
    await vi.advanceTimersByTimeAsync(LET_GO * 2);
    expect(desk.ready("v", {})).toBe(true);
    desk.forEdit(false);
    await vi.advanceTimersByTimeAsync(LET_GO - 1000);
    expect(desk.ready("v", {})).toBe(true);
    await vi.advanceTimersByTimeAsync(2000);
    expect(desk.ready("v", {})).toBe(false);
    const before = asked.length;
    await vi.advanceTimersByTimeAsync(LET_GO);
    expect(asked.length).toBe(before);
    desk.forEdit(true);
    await vi.advanceTimersByTimeAsync(EDIT_SHOWN + 50);
    expect(desk.ready("v", {})).toBe(true);
    expect(asked.slice(before)).toContain("draw start");
  });
  it("is once Edit is on the screen, and at once for a piece opened while it is", async () => {
    const { desk, asked } = made();
    desk.openSoon("v", {});
    await settle();
    expect(asked).toEqual([]);
    desk.forEdit(true);
    await settle();
    expect(asked).toEqual([]);
    await vi.waitFor(() => expect(desk.ready("v", {})).toBe(true), 3000);
    desk.openSoon("w", {});
    await vi.waitFor(() => expect(desk.ready("w", {})).toBe(true));
  });
  it("is not for a piece left before then", async () => {
    vi.useFakeTimers();
    const { desk, asked } = made();
    desk.openSoon("v", {})();
    await vi.advanceTimersByTimeAsync(ENGINE_STILL * 3);
    desk.forEdit(true);
    await vi.advanceTimersByTimeAsync(EDIT_SHOWN * 2);
    expect(asked).toEqual([]);
  });
  it("is not for an Edit left again at once", async () => {
    vi.useFakeTimers();
    const { desk, asked } = made();
    desk.openSoon("v", {});
    desk.forEdit(true);
    await vi.advanceTimersByTimeAsync(EDIT_SHOWN - 50);
    desk.forEdit(false);
    await vi.advanceTimersByTimeAsync(EDIT_SHOWN * 2);
    expect(asked).toEqual([]);
  });
  it("is where a page is not kept and no server answers, and draws it", async () => {
    const { desk } = made({}, () => { throw new TypeError("offline"); });
    desk.openSoon("v", {});
    expect(await desk.post("v", "preview", { ops: [], page: 3, view: {} })).toEqual({ by: "here" });
  });
  it("says how it draws once it is up, and is not started to say it", async () => {
    const { desk, asked } = made({ drawn_by: () => "code 7" });
    let said = "";
    void desk.drawnByOnceUp().then((by) => { said = by ?? "nothing"; });
    await settle();
    expect([asked, said]).toEqual([[], ""]);
    desk.forEdit(true);
    desk.openSoon("v", {});
    await vi.waitFor(() => expect(said).toBe("code 7"), 3000);
  });
});

describe("questions to one that answers slowly", () => {
  it("are put one at a time, and of those waiting only the last", async () => {
    const turns = new Turns(), begun: number[] = [], done: ((n: number) => void)[] = [];
    const ask = (n: number) => turns.run(() => { begun.push(n); return new Promise<number>((ok) => done.push(ok)); });
    const one = ask(1), two = ask(2), three = ask(3);
    await expect(two.answer).rejects.toThrow();
    expect(begun).toEqual([1]);
    done[0](1);
    expect(await one.answer).toBe(1);
    await new Promise((r) => setTimeout(r, 0));
    expect(begun).toEqual([1, 3]);
    const four = ask(4);
    four.off();
    await expect(four.answer).rejects.toThrow();
    done[1](3);
    expect(await three.answer).toBe(3);
    await new Promise((r) => setTimeout(r, 0));
    expect(begun).toEqual([1, 3]);
  });
});

describe("which version a page's bars are counted from", () => {
  const page = JSON.stringify({ svg: "<svg/>", origins: [0, 1] });
  it("is said of every page, the server's and the device's", async () => {
    const { desk } = made({ preview: () => page }, () => new Response(page));
    expect(await desk.post("v", "preview", { ops: [], view: {} })).toMatchObject({ of: "v" });
    await desk.open("v", {});
    expect(await desk.post("v", "preview", { ops: [], page: 2, view: {} })).toMatchObject({ of: "v" });
  });
  it("is the version it was moved on to, where the device holds only that one", async () => {
    const { desk } = made({ preview: () => page, saved: () => true }, () => new Response(page));
    await desk.open("v", {});
    await desk.saved("v", [op], "w");
    expect(await desk.post("v", "preview", { ops: [op], page: 2, view: {} })).toMatchObject({ of: "w" });
  });
});
