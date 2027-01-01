// @vitest-environment jsdom
// The page stack mounted in the test's document.  jsdom lays nothing out, so
// what is tested is which pages exist, which are seen and which are the same
// elements after a change: that a change of arrangement mounts and draws
// nothing is the point of the stack (a mode change took 536 ms on the owner's
// tablet when it drew its page, 2026-12-05).
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { flushSync, mount, unmount } from "svelte";
import type { Preview } from "../../lib/editor";
import { off } from "../../lib/measure.svelte";
import type { Drawing } from "../../lib/piece/drawing.svelte";
import type { Arrangement } from "../../lib/piece/stack";
import { forgetPictures, keepBitmap } from "../../lib/piece/pictures";
import { pictureSize } from "../../lib/pages";
import { aspectOf } from "../../lib/piece/stack";
import { leaves, screens, WHOLE } from "../../lib/viewer";
import PageStack, { type DeskPage, type PageExtras } from "./PageStack.svelte";

beforeAll(() => {
  // what jsdom has not: the stage's size is watched, a flat picture is decoded
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;
  URL.createObjectURL ??= () => "blob:page";
  URL.revokeObjectURL ??= () => {};
  globalThis.CSS ??= { escape: (s: string) => s.replace(/([^\w-])/g, "\\$1") } as unknown as typeof CSS;
  CSS.escape ??= (s: string) => s;
  HTMLImageElement.prototype.decode = never;
});
const never = () => new Promise<void>(() => {});

/** Pictures being decoded, to be finished by hand in the order a test wants. */
let decodes: (() => void)[] = [];
const decodedByHand = () => { decodes = []; HTMLImageElement.prototype.decode = () => new Promise<void>((done) => decodes.push(done)); };
const settled = () => new Promise((done) => setTimeout(done, 0));
/** Past the frame that shows a turn and the one after it: the pages either side are built then. */
const afterTurn = async () => { await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 5)))); flushSync(); };

// One bar of one staff, which the page can measure (jsdom puts it all at 0,0).
const oneBar = `<g class="measure" id="m-0-0"><g class="staff"><path d="M0 0 L1 0"/><path d="M0 1 L1 1"/></g></g>`;
let music = "";

const preview = (page: number): Preview => ({
  pages: 30, page, svg: `<svg viewBox="0 0 700 990"><g class="music" data-of="${page}"/>${music}</svg>`, bars: [], measures: 300, parts: ["P1"],
  numbers: [], origins: [], flags: [], said: [], through: page * 10, names: [], shorts: [], starts: [], select: [], scan_pages: [],
});

function fakeDrawing() {
  const asked: number[][] = [];
  // as `Drawing.now`: the page held, the same object every time it is asked
  const held = new Map<number, Preview>();
  const now = (page: number) => { if (!held.has(page)) held.set(page, preview(page)); return held.get(page)!; };
  // a class's object, as a real drawing is: a plain one in the test's $state
  // would be proxied, and the stand's and the desk's would be two objects
  const drawing = new (class { now = now; keyOf = (p: number) => `fake|${p}`; keepReady = (pages: number[]) => { asked.push(pages); }; })();
  return { drawing: drawing as unknown as Drawing, asked };
}

const all = leaves([30]);
const list = screens(all, false);
let made: ReturnType<typeof mount> | null = null;

const plain = (): PageExtras => ({ size: () => ({ width: 700, height: 990 }), paper: "white" as const });

/** A drawing written on: each edit gives every page a new drawing, a longer one. */
function writtenDrawing() {
  const state = $state({ edits: 0 });
  const held = new Map<string, Preview>();
  const now = (page: number) => {
    const key = `${page}/${state.edits}`;
    if (!held.has(key)) { const p = preview(page); held.set(key, { ...p, svg: p.svg.replace("<g ", `<g data-edit="${"x".repeat(state.edits)}" `) }); }
    return held.get(key)!;
  };
  const drawing = new (class { now = now; keyOf = (p: number) => `fake|${p}`; keepReady = () => {}; })();
  return { drawing: drawing as unknown as Drawing, edit: () => { state.edits += 1; } };
}

/** A drawing that shows these drawings of every page in turn, as `go` says. */
function drawingsOf(svgs: string[], lined?: number) {
  const state = $state({ at: 0 });
  const held = new Map<string, Preview>();
  const now = (page: number) => {
    const key = `${page}/${state.at}`;
    if (!held.has(key)) held.set(key, { ...preview(page), svg: svgs[state.at], ...(state.at === lined ? { lined: true } : {}) });
    return held.get(key)!;
  };
  const drawing = new (class { now = now; keyOf = (p: number) => `fake|${p}`; keepReady = () => {}; })();
  return { drawing: drawing as unknown as Drawing, go: (at: number) => { state.at = at; } };
}
// Drawn as the editor draws (`patch.test.ts`): glyphs named after the drawing, Verovio's own names fresh each time.
let named = 0;
const vbar = (id: string, y: number, extra = "") => `<g id="${id}" class="measure"><g id="q${named++}xyzw" class="staff"><path d="M0 ${y} L1 ${y}"/><path d="M0 ${y + 1} L1 ${y + 1}"/></g>${extra}</g>`;
const vpage = (id: string, systems: string[][]) => `<svg id="${id}" viewBox="0 0 700 990"><defs><g id="E0A4-${id}"><path d="M0 0"/></g></defs>` +
  systems.map((sy) => `<g id="q${named++}xyzw" class="system">${sy.join("")}</g>`).join("") + `</svg>`;

function stack(start: { screen?: number; arrangement?: Arrangement; perPage?: (leaf: number) => PageExtras; desk?: number; drawing?: Drawing; deskExtras?: PageExtras } = {}) {
  const fake = fakeDrawing(), drawing = start.drawing ?? fake.drawing, asked = fake.asked;
  const desk: DeskPage | null = start.desk ? { page: start.desk, drawing, preview: null, extras: start.deskExtras ?? plain() } : null;
  const target = document.createElement("div");
  document.body.append(target);
  const props = $state({
    drawing, arrangement: start.arrangement ?? "stand" as Arrangement, leaves: all, list, screen: start.screen ?? 4, half: false,
    fold: null as number | null, zoom: WHOLE,
    perPage: start.perPage ?? plain, desk,
  });
  made = mount(PageStack, { target, props });
  flushSync();
  const pages = () => [...target.querySelectorAll<HTMLElement>(".spot:not(.desk-row) .page")];
  const deskEl = () => target.querySelector<HTMLElement>(".spot.desk-row .page");
  const seen = () => [...target.querySelectorAll<HTMLElement>(".spot.seen:not(.desk-row)")].map((el) => Number(el.dataset.leaf));
  return { target, props, asked, pages, seen, deskEl };
}

afterEach(() => {
  if (made) unmount(made);
  made = null;
  document.body.innerHTML = "";
  for (const id of Object.keys(off) as (keyof typeof off)[]) off[id] = false;
  HTMLImageElement.prototype.decode = never;
  music = "";
});

describe("the page stack", () => {
  // (first: the pictures other tests leave undecoded hold back what waits for a quiet moment)
  it("an undo is shown from a copy laid over the page beforehand, and the lines themselves change places after its frame", async () => {
    HTMLImageElement.prototype.decode = () => Promise.reject(new Error("no picture"));   // (one being made holds the quiet work back)
    // On the owner's tablet a line of music put back into the page was 20-35 ms of a 22 ms frame (2026-12-22).
    const note = (id: string, y: number) => `<g id="${id}" class="note"><path d="M0 ${y}"/></g>`;
    // (as the engraver has it: the systems in a margin of an inner drawing)
    const inner = (svg: string) => svg.replace("</defs>", '</defs><svg class="definition-scale" viewBox="0 0 700 990"><g class="page-margin">').replace("</svg>", "</g></svg></svg>");
    const svgs = [
      inner(vpage("ffffff", [[vbar("m-0-0", 10), vbar("m-0-1", 20, note("n-0-1-0", 1))], [vbar("m-0-2", 40)]])),
      inner(vpage("gggggg", [[vbar("m-0-0", 10), vbar("m-0-1", 20, note("n-0-1-0", 2))], [vbar("m-0-2", 40)]])),
    ];
    const drawings = drawingsOf(svgs);
    const edit = { selection: [], range: null, sign: null, caret: null, short: [], doubts: [], writing: false, ontap: () => {}, onrange: () => {} };
    const s = stack({ arrangement: "desk", desk: 5, drawing: drawings.drawing, deskExtras: { ...plain(), edit } });
    const deskPage = () => s.deskEl()!, copy = () => deskPage().querySelector<HTMLElement>(".ink.copy"), ink = () => deskPage().querySelector<HTMLElement>(".ink:not(.off, .copy)")!;
    const page = (made as unknown as { deskSheetOf: () => { turnTo: (p: Preview) => boolean; landed: () => void } }).deskSheetOf();
    drawings.go(1); flushSync();
    expect(copy()).toBeNull();                                    // not in the way of the press
    const bar = ink().querySelector("#m-0-1");
    const quiet = () => new Promise((done) => setTimeout(done, 900));
    await quiet();
    expect(ink().querySelector<SVGElement>("svg.strip")!.style.willChange).toBe("opacity");
    expect(copy()!.querySelectorAll("svg.strip")).toHaveLength(1);           // the one line that differs
    expect(copy()!.querySelector("[id]")).toBeNull();
    expect(copy()!.querySelector(".note path")!.getAttribute("d")).toBe("M0 1");
    expect(page.turnTo({ ...preview(5), svg: svgs[0] })).toBe(true);
    expect([copy()!.style.opacity, ink().querySelector<SVGElement>("svg.strip")!.style.opacity]).toEqual(["1", "0"]);
    expect(ink().querySelector("#m-0-1")).toBe(bar);
    page.landed();
    expect(ink().querySelector("#m-0-1 .note path")!.getAttribute("d")).toBe("M0 1");
    expect(ink().querySelector<SVGElement>("svg.strip")!.style.opacity).toBe("");
    drawings.go(0); flushSync();
    await afterTurn();
    await quiet();
    expect(copy()!.querySelector(".note path")!.getAttribute("d")).toBe("M0 2");   // the redo's, now
  });

  it("one step back from a page is the page before the press, not the line drawn ahead of it, laid out whole or not", async () => {
    HTMLImageElement.prototype.decode = () => Promise.reject(new Error("no picture"));
    const note = (y: number) => `<g id="n-0-1-0" class="note"><path d="M0 ${y}"/></g>`;
    const inner = (svg: string, box = "0 0 700 990") => svg.replace("</defs>", `</defs><svg class="definition-scale" viewBox="${box}"><g class="page-margin">`).replace("</svg>", "</g></svg></svg>");
    const page = (id: string, y: number, more: string[] = [], box?: string) => inner(vpage(id, [[vbar("m-0-0", 10), vbar("m-0-1", 20, note(y))], [vbar("m-0-2", 40), ...more]]), box);
    const quiet = () => new Promise((done) => setTimeout(done, 900));
    const edit = { selection: [], range: null, sign: null, caret: null, short: [], doubts: [], writing: false, ontap: () => {}, onrange: () => {} };
    // (the second drawn for a page of another size: laid out whole, 2026-12-22 on the owner's tablet a delete that broke the lines anew)
    for (const [last, kept] of [[page("hhhhhh", 3), ".ink.copy"], [page("hhhhhh", 3, [], "0 0 700 995"), ".ink.near"]]) {
      const svgs = [page("ffffff", 1), page("gggggg", 2), last], drawings = drawingsOf(svgs, 1);
      const s = stack({ arrangement: "desk", desk: 5, drawing: drawings.drawing, deskExtras: { ...plain(), edit } });
      drawings.go(1); flushSync();
      drawings.go(2); flushSync();
      expect(s.deskEl()!.querySelector(".ink:not(.off, .copy, .near) .note path")!.getAttribute("d")).toBe("M0 3");
      await quiet();
      expect(s.deskEl()!.querySelector(`${kept} .note path`)?.getAttribute("d")).toBe("M0 1");
      const sheet = (made as unknown as { deskSheetOf: () => { turnTo: (p: Preview) => boolean; landed: () => void } }).deskSheetOf();
      expect(sheet.turnTo({ ...preview(5), svg: svgs[0] })).toBe(true);
      sheet.landed();
      drawings.go(0); flushSync();
      expect(s.deskEl()!.querySelector(".ink:not(.off, .copy, .near) .note path")!.getAttribute("d")).toBe("M0 1");
      unmount(made!); made = null; document.body.innerHTML = "";
    }
  });

  it("keeps in the document only the page shown and the pages a turn reaches, and asks the drawing for those, the shown first and the next before the one behind", async () => {
    const s = stack();
    expect(s.asked.at(-1)).toEqual([5, 6, 4]);
    expect(s.seen()).toEqual([4]);
    // the page shown at once, the pages either side after its frame (Task 9)
    expect(s.pages().map((el) => Number(el.dataset.page))).toEqual([5]);
    await afterTurn();
    expect(s.pages().map((el) => Number(el.dataset.page))).toEqual([4, 5, 6]);
  });

  it("a page turned to whose music is not here yet says which page it is, not white alone", () => {
    const s = stack({ drawing: { now: () => null, keepReady: () => {}, keyOf: (p: number) => `none|${p}` } as unknown as Drawing });
    expect(s.target.querySelector(".spot.seen .paper.waiting")?.textContent?.trim()).toBe("Page 5");
  });

  it("a page flicked past is only its picture, whole, and is built once the flicking stops", async () => {
    const whole = { width: 700, height: 990, close() {} } as ImageBitmap;
    const drawing = { now: preview, keepReady: () => {}, pictureId: (p: number) => `i${p}` } as unknown as Drawing;
    const s = stack({ drawing });
    await afterTurn();
    const { width, height } = pictureSize(parseInt(s.target.querySelector<HTMLElement>(".spot.seen")!.style.width), aspectOf(preview(5)!.svg) ?? 1.414, 1);
    for (const p of [6, 7, 8]) keepBitmap(`#i${p}`, width, height, whole);
    s.props.screen += 1; flushSync();                        // built ahead: the page itself
    expect(s.target.querySelector(".spot.seen .page")).not.toBeNull();
    s.props.screen += 1; flushSync();                        // at once again: not built yet
    const seen = () => s.target.querySelector<HTMLElement>(".spot.seen")!;
    expect([seen().querySelector(".page"), seen().querySelector<HTMLElement>(".paper")?.dataset.music]).toEqual([null, "whole"]);
    await new Promise((done) => setTimeout(done, 400)); flushSync();
    expect(seen().querySelector(".page")).not.toBeNull();
    forgetPictures();
  });

  it("a page flicked past has its markings on it, in the frame it is shown in", async () => {
    // (they came 200 ms after the last turn, with the page itself: the owner, 2027-01-01)
    const ctx = new Proxy({}, { get: (_, n) => (n === "getTransform" ? () => ({ a: 1 }) : n === "transferFromImageBitmap" ? undefined : () => {}), set: () => true });
    vi.stubGlobal("Path2D", class {});
    const get = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(ctx as never);
    const whole = { width: 700, height: 990, close() {} } as ImageBitmap;
    const drawing = { now: preview, keepReady: () => {}, pictureId: (p: number) => `i${p}` } as unknown as Drawing;
    const pen = { m: { id: "a", kind: "ink", tool: "pen", layer: "mine", colour: "blue", width: 0.1, points: [0, 0, 0.5, 1, 1, 0.5] }, page: 1, x: 0.1, y: 0.1, unit: 0.02, x2: 0.1, y2: 0.1 };
    const marks = { items: Array(40).fill(pen), hide: null, ghost: [], live: null, picked: null } as unknown as PageExtras["marks"];
    const s = stack({ drawing, perPage: () => ({ ...plain(), marks }) });
    await afterTurn();
    const { width, height } = pictureSize(parseInt(s.target.querySelector<HTMLElement>(".spot.seen")!.style.width), aspectOf(preview(5)!.svg) ?? 1.414, 1);
    for (const p of [6, 7, 8]) keepBitmap(`#i${p}`, width, height, whole);
    s.props.screen += 1; flushSync();
    s.props.screen += 1; flushSync();
    await null;
    const paper = s.target.querySelector<HTMLElement>(".spot.seen .paper.waiting")!;
    expect([paper.dataset.music, paper.querySelector<HTMLElement>(".drawn")?.dataset.whole, paper.hasAttribute("data-bare")]).toEqual(["whole", "1", false]);
    forgetPictures(); get.mockRestore(); vi.unstubAllGlobals();
  });

  it("changing to the desk and back mounts nothing and draws nothing", async () => {
    const s = stack({ desk: 5 });
    await afterTurn();                                      // the neighbours are built two frames on
    expect(s.pages().map((el) => Number(el.dataset.page))).toEqual([4, 5, 6]);
    const before = s.pages(), drawn = before.map((el) => el.dataset.drawn), inks = before.map((el) => el.querySelector(".ink"));
    const desk = s.deskEl(), deskInk = desk?.querySelector(".ink");
    expect(desk).not.toBeNull();
    s.props.arrangement = "desk";
    flushSync();
    expect(s.pages()).toEqual(before);
    expect(s.pages().every((el, k) => el === before[k] && el.dataset.drawn === drawn[k] && el.querySelector(".ink") === inks[k])).toBe(true);
    // the desk's page was laid out on the stand already, and is the one seen now
    expect(s.deskEl()).toBe(desk);
    expect(s.deskEl()?.querySelector(".ink")).toBe(deskInk);
    expect(s.seen()).toEqual([]);
    expect(s.target.querySelector(".spot.desk-row")?.classList.contains("seen")).toBe(true);
    s.props.arrangement = "stand";
    flushSync();
    expect(s.pages().every((el, k) => el === before[k] && el.dataset.drawn === drawn[k])).toBe(true);
    expect(s.deskEl()).toBe(desk);
  });

  it("a piece opened on the desk keeps its stand's pages as first drawn while it is written on, and draws them again back on the stand", async () => {
    // Task 21: nothing was held when the desk came, so nothing was kept, and
    // the stand's page was drawn again as a picture at every write (~160 ms
    // of this thread at x6 on the PC).
    const written = writtenDrawing();
    const s = stack({ arrangement: "desk", desk: 5, drawing: written.drawing });
    await afterTurn();
    const inks = () => s.pages().map((el) => el.dataset.ink);
    const first = inks();
    expect(first.length).toBeGreaterThan(0);
    const desk = Number(s.deskEl()?.dataset.ink);
    written.edit();
    flushSync();
    expect(inks()).toEqual(first);
    expect(Number(s.deskEl()?.dataset.ink)).toBe(desk + 1);
    s.props.arrangement = "stand";
    flushSync();
    expect(inks().every((ink, k) => Number(ink) === Number(first[k]) + 1)).toBe(true);
  });

  it("another page on the desk goes in a system at a time, shown by its picture until it is whole", async () => {
    // Put in in one go, a page turned in Edit was a frame of 280 ms at x6 on the PC (2026-12-22).
    const many = (id: string, from = 0) => vpage(id, [0, 1, 2, 3, 4].map((k) => [vbar(`m-0-${from + k}`, k * 10)]));
    const pages = new Map([[5, many("aaaaaa")], [6, many("bbbbbb", 5)]].map(([n, svg]) => [n as number, { ...preview(n as number), svg: svg as string }]));
    const drawing = new (class { now = (page: number) => pages.get(page) ?? preview(page); keyOf = (p: number) => `fake|${p}`; keepReady = () => {}; })() as unknown as Drawing;
    const edit = { selection: ["m-0-6"], range: null, sign: null, caret: null, short: [], doubts: [], writing: false, ontap: () => {}, onrange: () => {} };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage: () => {} } as never);
    keepBitmap(pages.get(6)!.svg, 700, 990, { width: 700, height: 990, close: () => {} } as unknown as ImageBitmap);
    const s = stack({ arrangement: "desk", desk: 5, drawing, deskExtras: { ...plain(), edit } });
    await new Promise((done) => setTimeout(done, 400));
    s.props.desk = { ...s.props.desk!, page: 6 };
    flushSync();
    const layer = [...s.deskEl()!.querySelectorAll<HTMLElement>("div.ink")].at(-1)!;
    expect(layer.querySelectorAll("g.system").length).toBe(1);             // the first frame's: one system and the picture
    expect(layer.classList.contains("under")).toBe(true);
    expect(s.deskEl()!.querySelector("canvas.ink")).not.toBeNull();
    await new Promise((done) => setTimeout(done, 400));
    expect([...layer.querySelectorAll("g.measure")].map((m) => m.id)).toEqual(["m-0-5", "m-0-6", "m-0-7", "m-0-8", "m-0-9"]);
    expect(layer.classList.contains("under")).toBe(false);
    expect(s.deskEl()!.querySelector("canvas.ink")).toBeNull();
    expect(layer.querySelector("#m-0-6")!.classList.contains("sel")).toBe(true);   // the selection marked on the whole page
    // and whole at once for anything that has to know where things are
    pages.set(7, { ...preview(7), svg: many("cccccc", 10) });
    s.props.desk = { ...s.props.desk!, page: 7 };
    flushSync();
    expect((made as unknown as { deskSheetOf: () => { geometry: () => unknown } }).deskSheetOf().geometry()).not.toBeNull();
    expect([...s.deskEl()!.querySelectorAll<HTMLElement>("div.ink")].at(-1)!.querySelectorAll("g.system").length).toBe(5);
    vi.mocked(HTMLCanvasElement.prototype.getContext).mockRestore();
    forgetPictures();
  });

  it("under Play the desk's page follows a turn only once nothing is pressed, and at once when Edit is entered", async () => {
    const s = stack({ desk: 5 });
    const of = () => s.deskEl()!.querySelector(".ink:not(.off) .music")?.getAttribute("data-of");
    expect(of()).toBe("5");
    s.props.desk = { ...s.props.desk!, page: 6 };
    flushSync();
    expect(of()).toBe("5");                                  // nothing of it in the turn's own frame
    const edit = { selection: [], range: null, sign: null, caret: null, short: [], doubts: [], writing: false, ontap: () => {}, onrange: () => {} };
    s.props.arrangement = "desk";
    s.props.desk = { ...s.props.desk!, extras: { ...plain(), edit } };
    flushSync();
    expect(of()).toBe("6");
  });

  it("a new drawing of the desk's page is measured after its frame, and at once by anything that reads it first", async () => {
    // Task 21: measured as it went in, its style and layout were forced in
    // the task that put it in, ahead of the frame that shows it.
    music = oneBar;
    const measures = vi.spyOn(performance, "measure");
    const count = () => measures.mock.calls.filter((c) => c[0] === "page measured").length;
    const edit = { selection: [], range: null, sign: null, caret: null, short: [], doubts: [], writing: false, ontap: () => {}, onrange: () => {} };
    const written = writtenDrawing();
    stack({ arrangement: "desk", desk: 5, drawing: written.drawing, deskExtras: { ...plain(), edit } });
    const first = count();
    expect(first).toBe(1);                                   // the first drawing: nothing before it to stand in
    written.edit(); flushSync();
    expect(count()).toBe(first);                             // not in the task that put it in
    await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 5)));
    expect(count()).toBe(first + 1);                         // after its frame
    written.edit(); flushSync();
    const page = (made as unknown as { deskSheetOf: () => { geometry: () => unknown } }).deskSheetOf();
    expect(page.geometry()).not.toBeNull();
    expect(count()).toBe(first + 2);                         // read first: measured then
    await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 5)));
    expect(count()).toBe(first + 2);                         // and not again
    measures.mockRestore();
  });

  it("a write that changes some bars of the desk's page puts in only those, and undo puts them back; one that moves a system lays the page out whole", () => {
    const head = (id: string) => `<g id="n-0-1-0" class="note"><use xlink:href="#E0A4-${id}"/></g>`;
    const svgs = [
      vpage("aaaaaa", [[vbar("m-0-0", 10), vbar("m-0-1", 20)], [vbar("m-0-2", 40)]]),
      vpage("bbbbbb", [[vbar("m-0-0", 10), vbar("m-0-1", 20, head("bbbbbb"))], [vbar("m-0-2", 40)]]),
      vpage("cccccc", [[vbar("m-0-0", 10)], [vbar("m-0-1", 20), vbar("m-0-2", 40)]]),
    ];
    const drawings = drawingsOf(svgs);
    const edit = { selection: [], range: null, sign: null, caret: null, short: [], doubts: [], writing: false, ontap: () => {}, onrange: () => {} };
    const s = stack({ arrangement: "desk", desk: 5, drawing: drawings.drawing, deskExtras: { ...plain(), edit } });
    const ink = () => s.deskEl()!.querySelector<HTMLElement>(".ink:not(.off)")!;
    const bar = (id: string) => ink().querySelector(`g.measure#${id}`)!;
    const layer = ink(), [first, second, third] = ["m-0-0", "m-0-1", "m-0-2"].map(bar);
    drawings.go(1); flushSync();
    expect(ink()).toBe(layer);                                    // the same drawing in the document
    expect([bar("m-0-0"), bar("m-0-2")]).toEqual([first, third]); // its unchanged bars the same elements
    expect(bar("m-0-1")).not.toBe(second);
    const use = bar("m-0-1").querySelector("use")!;
    expect(use.getAttribute("xlink:href") ?? use.getAttribute("href")).toMatch(/^#E0A4-aaaaaa-[0-9]+$/);   // the glyph as this page names it
    drawings.go(0); flushSync();                                  // undone: put back the same way
    expect(ink()).toBe(layer);
    expect(bar("m-0-1").querySelector("use")).toBeNull();
    expect(bar("m-0-0")).toBe(first);
    drawings.go(2); flushSync();                                  // a bar moved to the next system
    expect(ink()).not.toBe(layer);
    expect(ink().querySelectorAll("g.system")[1].querySelectorAll("g.measure")).toHaveLength(2);
  });

  it("a write's mark taken back after its page was patched leaves alone what a later write marked", () => {
    // Task 21 review: a patch keeps the drawing shown the same object, so a
    // press that failed after its page was patched ran its take-back a second
    // time, on the patched page, and undid what the next press had marked.
    const note = `<g id="n-0-0-0" class="note"><path d="M0 0"/></g>`;
    const svgs = [
      vpage("dddddd", [[vbar("m-0-0", 10, note), vbar("m-0-1", 20)]]),
      vpage("eeeeee", [[vbar("m-0-0", 10, note), vbar("m-0-1", 20, `<g id="n-0-1-0" class="note"><path d="M0 1"/></g>`)]]),
    ];
    const drawings = drawingsOf(svgs);
    const edit = { selection: [], range: null, sign: null, caret: null, short: [], doubts: [], writing: false, ontap: () => {}, onrange: () => {} };
    const s = stack({ arrangement: "desk", desk: 5, drawing: drawings.drawing, deskExtras: { ...plain(), edit } });
    const ink = () => s.deskEl()!.querySelector<HTMLElement>(".ink:not(.off)")!;
    const page = (made as unknown as { deskSheetOf: () => { foretell: (ops: unknown[]) => () => void } }).deskSheetOf();
    const op = { op: "type", part: "P1", measure: 0, notes: [0] };
    const layer = ink();
    const first = page.foretell([op]);
    const marked = () => ink().querySelector("#n-0-0-0")!.classList.contains("waiting");
    expect(marked()).toBe(true);
    drawings.go(1); flushSync();                                  // the first write's page, patched in
    expect(ink()).toBe(layer);
    expect(marked()).toBe(false);                                 // what it foretold taken down with it
    page.foretell([op]);                                          // the next write, still in flight
    expect(marked()).toBe(true);
    first();                                                      // the first press failing after all
    expect(marked()).toBe(true);
  });

  it("the desk's page is laid out as music in both arrangements, and asked for after the stand's on the stand and first on the desk", () => {
    const s = stack({ desk: 9 });
    expect(s.deskEl()?.querySelector(".ink svg g.music")?.getAttribute("data-of")).toBe("9");
    expect(s.asked.at(-1)).toEqual([5, 6, 4, 9]);
    s.props.arrangement = "desk";
    flushSync();
    expect(s.asked.at(-1)).toEqual([9, 5, 6, 4]);
  });

  it("the desk's box scrolls and the stand's does not", () => {
    const s = stack();
    const box = s.target.querySelector<HTMLElement>("[data-scroll-box]")!;
    expect(box.classList.contains("desk")).toBe(false);
    s.props.arrangement = "desk";
    flushSync();
    expect(box.classList.contains("desk")).toBe(true);
    expect(s.target.querySelector("[data-scroll-box]")).toBe(box);
  });

  it("a turn mounts only the page it brings into reach and keeps the others as they were", async () => {
    const s = stack();
    await afterTurn();
    const [four, five, six] = s.pages();
    s.props.screen = 5;
    flushSync();
    // The turn's own frame only changes which page is seen: nothing is put in,
    // taken out or moved.  Measured (Task 9, turn-latency x6 upright): pages
    // put in or moved in the turn made its frame 226 ms; 0.6.2's was 14.
    expect(s.pages()).toEqual([four, five, six]);
    expect(s.seen()).toEqual([5]);
    expect(s.asked.at(-1)).toEqual([6, 7, 5]);
    await afterTurn();
    const now = s.pages();
    expect(now.map((el) => Number(el.dataset.page))).toEqual([5, 6, 7]);
    expect(now[0]).toBe(five);
    expect(now[1]).toBe(six);
  });

  it("with only the page shown switched on, nothing either side is in the document or asked for", () => {
    off["no-neighbours"] = true;
    const s = stack();
    expect(s.pages().map((el) => Number(el.dataset.page))).toEqual([5]);
    expect(s.asked.at(-1)).toEqual([5]);
  });

  it("a page on the stand is drawn into a canvas and not laid out as music", () => {
    const s = stack();
    const page = s.pages()[0];
    expect(page.querySelector("canvas.ink")).not.toBeNull();
    expect(page.querySelector("div.ink")).toBeNull();
  });

  it("with pages laid out switched on, a page on the stand holds its drawing as music", () => {
    off["laid-out"] = true;
    const s = stack();
    expect(s.pages()[0].querySelector(".ink svg g.music")?.getAttribute("data-of")).toBe("5");
  });

  it("a flat picture is drawn at the size last asked for when two sizes are drawn at once", async () => {
    decodedByHand();
    const wide = $state({ px: 700 });
    const s = stack({ perPage: () => ({ size: () => ({ width: wide.px, height: Math.round(wide.px * 1.414) }), paper: "white" as const }) });
    for (const done of decodes.splice(0)) done();
    await settled();
    const canvas = () => s.pages()[0].querySelector<HTMLCanvasElement>("canvas.ink")!;
    expect(canvas().width).toBe(700);
    wide.px = 800; flushSync();
    const first = decodes.splice(0);
    wide.px = 900; flushSync();
    const second = decodes.splice(0);
    // the second size's pictures are decoded first, the first size's last
    for (const done of [...second, ...first]) done();
    await settled();
    expect(canvas().width).toBe(900);
  });

  it("a picture decoded after its page is gone draws nothing and says nothing", async () => {
    decodedByHand();
    let told = 0;
    stack({ perPage: () => ({ ...plain(), onpresented: () => { told += 1; } }) });
    unmount(made!); made = null;
    for (const done of decodes.splice(0)) done();
    await settled();
    expect(told).toBe(0);
  });

  it("a turn gives the pages that stay what they had, so nothing on them is worked out again", () => {
    // (flat pictures, as Check shows them: their bars are read off the drawing's text, `svgBoxes`)
    music = `<svg class="definition-scale" viewBox="0 0 700 990">${oneBar}</svg>`;
    const looked = new Map<number, number>(), tones = new Map<number, NonNullable<PageExtras["tones"]>>();
    const tonesOf = (leaf: number) => {
      if (!tones.has(leaf)) tones.set(leaf, { chosen: null,
        look: () => { looked.set(leaf, (looked.get(leaf) ?? 0) + 1); return { tone: "good" as const }; } });
      return tones.get(leaf)!;
    };
    const s = stack({ perPage: (leaf) => ({ ...plain(), tones: tonesOf(leaf) }) });
    const before = looked.get(4);
    expect(before).toBeGreaterThan(0);
    s.props.screen = 5;
    flushSync();
    expect(looked.get(4)).toBe(before);
  });

  it("its staves are those of the drawing asked about, and none while the one before is still on the screen", () => {
    music = `<svg class="definition-scale" viewBox="0 0 700 990">${oneBar}</svg>`;
    stack();
    type Measured = { staffBoxes(of?: string): { boxes: unknown[] } | null };
    const leaf = all.findIndex((l) => l.kind === "page" && l.page === 5), page = (made as unknown as { sheet(leaf: number): Measured }).sheet(leaf);
    expect(page.staffBoxes(preview(5).svg)?.boxes).toHaveLength(1);
    expect(page.staffBoxes(`${preview(5).svg} `)).toBeNull();
  });

  it("another drawing in its place is asked for the pages, and the one before lets its pages go", () => {
    const s = stack();
    const other = fakeDrawing();
    s.props.drawing = other.drawing;
    flushSync();
    expect(other.asked.at(-1)).toEqual([5, 6, 4]);
    expect(s.asked.at(-1)).toEqual([]);
  });

  describe("a turn made ready", () => {
    // jsdom has no sizes and no animations: a stage 800 wide, and moves that note what is done to them
    type Move = { el: Element; frames: Keyframe[]; state: "paused" | "running" | "gone"; currentTime: number; end: () => void };
    let moves: Move[] = [];
    beforeEach(() => {
      moves = [];
      vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(800);
      vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(1200);
      Element.prototype.animate = function (this: Element, frames: unknown) {
        let end = () => {};
        const finished = new Promise<void>((done) => { end = done; });
        const m = { el: this, frames: frames as Keyframe[], state: "running" as Move["state"], currentTime: 0, end, finished,
          pause() { m.state = "paused"; }, play() { m.state = "running"; }, cancel() { m.state = "gone"; } };
        moves.push(m);
        return m as unknown as Animation;
      };
    });
    afterEach(() => { vi.restoreAllMocks(); delete (Element.prototype as Partial<Element>).animate; });
    type Turning = { prepareTurns(kind: string): boolean; turnAhead(from: number, to: number, way: 1 | -1, done: () => void): boolean; turned(): void; follow(dx: number, to: number | null): void };
    const turning = () => made as unknown as Turning;
    /** The stand with its pages drawn (no picture is made here: the sign that one is waited for is taken away). */
    function drawn(screen = 4) {
      const s = stack({ screen });
      for (const el of s.target.querySelectorAll(".waiting")) el.classList.remove("waiting");
      return s;
    }
    const leafOf = (m: Move) => Number(m.el.closest<HTMLElement>(".spot")!.dataset.leaf);
    const live = (state: Move["state"]) => moves.filter((m) => m.state === state).map(leafOf).sort();

    it("stands paused until it is asked for, then only the two pages of that turn move, and all is let go when it is shown", () => {
      drawn();
      expect(turning().prepareTurns("none")).toBe(true);
      expect(live("paused")).toEqual([3, 4, 4, 5]);
      const done = vi.fn();
      expect(turning().turnAhead(4, 5, 1, done)).toBe(true);
      expect(live("running")).toEqual([4, 5]);
      expect(done).not.toHaveBeenCalled();
      turning().turned();
      expect(live("gone")).toEqual([3, 4, 4, 5]);
      expect(done).toHaveBeenCalledOnce();
    });

    it("a slide is held until it has run, not let go by the stand's change", async () => {
      drawn();
      turning().prepareTurns("slide");
      const done = vi.fn();
      turning().turnAhead(4, 3, -1, done);
      turning().turned();
      expect(live("running")).toEqual([3, 4]);
      for (const m of moves) m.end();
      await settled();
      expect(live("gone")).toHaveLength(4);
      expect(done).toHaveBeenCalledOnce();
    });

    it("a page that will fade in stays beside the stand until it is turned to, so it takes no taps from the page shown", () => {
      drawn();
      turning().prepareTurns("fade");
      const others = moves.filter((m) => leafOf(m) !== 4);
      expect(others.map(leafOf).sort()).toEqual([3, 5]);
      for (const m of others) expect(Math.abs(parseInt(String(m.frames[0].translate)))).toBeGreaterThan(800);
      expect(moves.filter((m) => leafOf(m) === 4)).toHaveLength(1);      // (one fading out, whichever way)
      turning().turnAhead(4, 3, -1, () => {});
      expect(live("running")).toEqual([3, 4]);
    });

    it("is refused for another page, for a screen that has changed, and where the page is not drawn yet", () => {
      const s = drawn();
      turning().prepareTurns("none");
      expect(turning().turnAhead(4, 9, 1, () => {})).toBe(false);
      expect(turning().turnAhead(5, 6, 1, () => {})).toBe(false);
      s.target.querySelector('.spot[data-leaf="5"] .paper')!.classList.add("waiting");
      expect(turning().turnAhead(4, 5, 1, () => {})).toBe(false);
      expect(turning().prepareTurns("none")).toBe(false);          // (ask again)
      expect(turning().turnAhead(4, 3, -1, () => {})).toBe(true);  // (the other way is ready all the same)
    });

    it("is forgotten when a finger drags the page and when the desk is shown, and none is made on the desk", () => {
      const s = drawn();
      turning().prepareTurns("none");
      turning().follow(-20, 5);
      expect(live("paused")).toEqual([]);
      expect(turning().turnAhead(4, 5, 1, () => {})).toBe(false);
      turning().prepareTurns("none");
      expect(live("paused")).toHaveLength(4);
      s.props.arrangement = "desk"; flushSync();
      expect(live("paused")).toEqual([]);
      turning().prepareTurns("none");
      expect(live("paused")).toEqual([]);
    });

    it("a page whose picture is not in its canvas yet is not turned to this way", () => {
      const s = drawn();
      s.target.querySelector('.spot[data-leaf="5"]')!.insertAdjacentHTML("beforeend", '<div class="page" data-drawn="0"></div>');
      expect(turning().prepareTurns("none")).toBe(false);
      expect(turning().turnAhead(4, 5, 1, () => {})).toBe(false);
    });

    it("at the first and the last page there is one way only", () => {
      drawn(0);
      expect(turning().prepareTurns("none")).toBe(true);
      expect(turning().turnAhead(0, -1, -1, () => {})).toBe(false);
      expect(turning().turnAhead(0, 1, 1, () => {})).toBe(true);
    });
  });
});
