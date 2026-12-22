// @vitest-environment jsdom
import { beforeAll, describe, expect, it } from "vitest";
import { engraver, SCREEN, type Engraver } from "./drawings.fixture";
import { compared, drawingId, patchOf, shifted, splitSystems, type Patch } from "./patch";
import { putIn, type Turn } from "./putin";
import { asOutlines, outlinesIn } from "./glyphs";
import { cut } from "./strips";

// A patch is right only if the page it leaves in the document is the page
// laid out whole: checked here on drawings made by the engraver itself
// (`drawings.fixture.ts`), the names Verovio gives afresh at every drawing
// left out of the comparison, as `patchOf` leaves them out.

/** A drawing laid out as `Page.svelte` lays it out: its name made unique. */
function laid(svg: string, name: string, signs = false): HTMLElement {
  const el = document.createElement("div"), text = svg.replaceAll(drawingId(svg)!, name), outlines = outlinesIn(text);
  el.innerHTML = signs ? asOutlines(text, (id) => outlines.get(id)) : text;
  return el;
}
/** A page in the document as compared: a glyph added is appended to the
 *  definitions, and one no longer used stays there, so only the glyphs the
 *  drawing uses are compared, in order of name (the order and the line ends
 *  between them draw nothing). */
function asLaid(el: HTMLElement, name: string): string { return asText(el.innerHTML, name); }
function asText(html: string, name: string): string {
  const text = compared(html, name);
  return text.replace(/<defs>([\s\S]*?)<\/defs>/, (_, inside: string) => `<defs>${[...inside.matchAll(/<g id="([^"]*)">[\s\S]*?<\/g>/g)]
    .filter((m) => text.includes(`"#${m[1]}"`)).map((m) => m[0]).sort().join("")}</defs>`);
}

/** The same patch put into the page as the app lays it out, cut in strips (`strips.ts`), a line of
 *  music in each, and its signs as outlines (`glyphs.ts`): what it leaves is the new page cut the same, and it turns back and on as the whole one does. */
function inStrips(pages: string[]): void {
  const el = laid(pages[0], "shown-1", true), whole = laid(pages.at(-1)!, "whole-2", true);
  expect(el.querySelector("use")).toBeNull();
  expect(cut(el)).toBe(true);
  expect(cut(whole)).toBe(true);
  const strips = () => [...el.children].map((one) => stripText(one)), had = strips().join("\n"), turns: Turn[] = [];
  for (let k = 1; k < pages.length; k++) {
    const p = patchOf(pages[k - 1], pages[k]);
    const turn = p && putIn(el, p, drawingId(pages[k - 1])!, "shown-1");
    expect(turn).toBeTruthy();
    turns.push(turn as Turn);
  }
  const now = strips();
  expect(el.querySelectorAll("svg.strip g.system")).toHaveLength(el.querySelectorAll("g.system").length);
  expect(now.slice(1).map((t) => asText(t, "shown-1"))).toEqual([...whole.children].slice(1).map((one) => asText(stripText(one), "whole-2")));
  // (what a turn would show, copied without turning, is what it then shows)
  const turned = (turn: Turn) => {
    const { out, copies } = turn.beside(), before = [...el.children], shown = strips(), stay = before.filter((one) => !out.includes(one)).map(stripText);
    const said = copies.map((make) => stripText(make()));
    expect(strips()).toEqual(shown);
    turn();
    expect([...said, ...stay].sort()).toEqual(strips().sort());
  };
  for (const turn of [...turns].reverse()) turned(turn);
  expect(strips().join("\n").replace(/<defs>[\s\S]*?<\/defs>/, "")).toBe(had.replace(/<defs>[\s\S]*?<\/defs>/, ""));
  for (const turn of turns) turned(turn);
  expect(strips()).toEqual(now);
}
/** A strip as text, its system written where a move puts it. */
function stripText(one: Element): string {
  const t = /<g\b[^>]*?class="system"[^>]*?\stransform="translate\(0 (-?[\d.]+)\)"/.exec(one.outerHTML), text = one.outerHTML.replace(/\n(?=<\/g>)/g, "")
    // (an outline as the use it was made from: `shifted` moves those, and the outline follows from its place)
    .replace(/<path data-glyph="([^"]+)" data-at="([^"]+)"[^>]*><\/path>/g, '<use xlink:href="#$1" transform="$2"></use>');
  if (!t) return text;
  const at = text.indexOf("<g", text.indexOf("page-margin")), end = text.lastIndexOf("</g></svg></svg>");
  return text.slice(0, at) + shifted(text.slice(at, end).replace(` transform="translate(0 ${t[1]})"`, ""), Number(t[1]))! + text.slice(end);
}

/** The page shown made into `now` by its patch, and the same page laid out whole. */
function both(was: string, now: string): { patch: Patch | null; patched: string; whole: string; put: boolean; el: HTMLElement } {
  const el = laid(was, "shown-1"), patch = patchOf(was, now);
  const first = flat(el, "shown-1"), turn = !!patch && putIn(el, patch, drawingId(was)!, "shown-1"), put = !!turn;
  // An undo and a redo of it: the page as it was, and as it is again, node for node.
  if (turn) {
    const now = flat(el, "shown-1"), bars = [...el.querySelectorAll("g.measure")];
    turn();
    expect(flat(el, "shown-1")).toBe(first);
    turn();
    expect(flat(el, "shown-1")).toBe(now);
    expect([...el.querySelectorAll("g.measure")].every((b, k) => b === bars[k])).toBe(true);
  }
  if (put) inStrips([was, now]);
  return { patch, put, el, patched: flat(el, "shown-1"), whole: asLaid(laid(now, "whole-2"), "whole-2") };
}

describe("a patch put into the document", () => {
  let e: Engraver;
  beforeAll(async () => { e = await engraver(); });
  const LINES = [0, 5, 10, 15, 20, 25, 30, 35];

  it("leaves the page laid out whole where systems from the line written into on were put in", () => {
    const got = both(e.shown(40, LINES), e.written(40, LINES, 25, { eighths: [27] }));
    expect(got.patch?.systems).toHaveLength(1);
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
  });

  it("leaves the page laid out whole where it has another count of systems", () => {
    const got = both(e.shown(40, LINES), e.written(40, LINES, 10, { eighths: [12] }));
    expect(got.patch?.systems?.[0]).toMatchObject({ from: 2, to: 8, count: 5 });
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
  });

  it("leaves the page laid out whole where systems were put in and the last moved up a line", () => {
    const got = both(e.shown(40, LINES), e.written(40, LINES, 0, { eighths: [2] }));
    expect(got.patch?.moved?.find((m) => m.system === 7)?.by).toBeLessThan(-1000);
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
  });

  it("leaves the page laid out whole where bars and systems were both put in", () => {
    const got = both(e.shown(40, LINES), e.written(40, LINES, 25, { eighths: [27], higher: [2] }));
    expect(got.patch?.bars.map((b) => b.id)).toEqual(["m-0-2"]);
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
  });

  it("leaves the page laid out whole where only bars were put in", () => {
    const got = both(e.written(40, LINES, 25, { eighths: [27] }), e.written(40, LINES, 25, { eighths: [27, 28] }));
    expect(got.patch?.systems).toBeUndefined();
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
  });

  it("puts systems in at the bottom and in the middle where systems are only added or taken away", () => {
    // (made by hand: the engraver re-breaks to the end of the page)
    const sys = (bars: number[]) => `<g id="s${Math.random().toString(36).slice(2, 8)}" class="system">` +
      bars.map((m) => `<g id="m-0-${m}" class="measure"><path d="M${m} 0"/></g>`).join("") + `</g>\n`;
    const page = (id: string, systems: number[][]) =>
      `<svg id="${id}" viewBox="0 0 10 10"><defs></defs><g class="page-margin">\n${systems.map(sys).join("").replace(/\n$/, "")}<g class="pgHead"/></g></svg>`;
    const cases: [number[][], number[][]][] = [
      [[[0], [1], [2]], [[0], [1], [2], [3]]],               // one more at the bottom
      [[[0], [1], [2], [3]], [[0], [1], [2]]],               // one fewer at the bottom
      [[[0], [1, 2], [3], [4], [5], [6]], [[0], [1], [2], [3], [4], [5], [6]]],     // one more in the middle
    ];
    for (const [a, b] of cases) {
      const got = both(page("aaa", a), page("bbb", b));
      expect(got.put).toBe(true);
      expect(got.patched).toBe(got.whole);
    }
  });

  it("touches nothing where the page in the document has another count of systems than the patch was made for", () => {
    const was = e.shown(40, LINES), now = e.written(40, LINES, 25, { eighths: [27] });
    const el = laid(was, "shown-1"), patch = patchOf(was, now)!;
    el.querySelector("g.system")!.remove();
    const before = el.innerHTML;
    expect(putIn(el, patch, drawingId(was)!, "shown-1")).toBe(false);
    expect(el.innerHTML).toBe(before);
  });
});

/** A page in the document as compared, every system a patch moved as a whole
 *  (`translate(0 by)`) written where that puts it: the page laid out whole
 *  has no transform, and its places are where the moved system is drawn. */
function flat(el: HTMLElement, name: string): string {
  const cut = splitSystems(el.innerHTML)!;
  return asText(cut.head + cut.systems.map((piece) => {
    const t = /^<g\b[^>]*?\stransform="translate\(0 (-?[\d.]+)\)"/.exec(piece);
    return t ? shifted(piece.replace(` transform="translate(0 ${t[1]})"`, ""), Number(t[1]))! : piece;
  }).join("") + cut.tail, name);
}

describe("a patch that moves systems kept", () => {
  // The device's page (`SCREEN`): its lines spread over its height, so a
  // line written into that grows or shrinks moves every other line.
  let e: Engraver, LINES: number[];
  const BARS = 60, all = Array.from({ length: BARS }, (_, k) => k);
  beforeAll(async () => {
    e = await engraver(SCREEN);
    const first = e.written(BARS, [], -1, { eighths: all });
    LINES = [0, ...splitSystems(first)!.systems.slice(1).map((s) => Number(/id="m-0-(\d+)"/.exec(s)![1]))];
  });
  const until = (bar: number) => Math.max(...LINES.filter((l) => l <= bar));
  const page = (lower: number[], higher: number[] = []) => e.written(BARS, LINES, until(Math.min(...lower)), { eighths: all, lower, higher });

  /** The page shown patched to each drawing in turn, and the last laid out whole. */
  function through(...pages: string[]) {
    const el = laid(pages[0], "shown-1"), patches: (Patch | null)[] = [];
    let put = true;
    for (let k = 1; k < pages.length; k++) {
      const p = patchOf(pages[k - 1], pages[k]);
      patches.push(p);
      put &&= !!p && !!putIn(el, p, drawingId(pages[k - 1])!, "shown-1");
    }
    if (put) inStrips(pages);
    return { el, patches, put, patched: flat(el, "shown-1"), whole: asLaid(laid(pages.at(-1)!, "whole-2"), "whole-2") };
  }

  it("moves every system below a bar written into early on the page, and puts none in again", () => {
    const shown = e.shown(BARS, LINES, { eighths: all });
    const got = through(shown, page([3]));
    const p = got.patches[0]!;
    expect(p.systems).toEqual([]);
    expect(p.moved!.filter((m) => m.by).length).toBeGreaterThan(10);           // every system after the first
    expect(p.bars.map((b) => b.id)).toEqual(["m-0-0", "m-0-1", "m-0-2", "m-0-3"]);
    expect(got.put).toBe(true);
    expect(got.el.querySelectorAll("g.system[transform]").length).toBeGreaterThan(10);
    expect(got.patched).toBe(got.whole);
  });

  it("moves systems up and down at once, and gives each the head the new drawing gives it", () => {
    const got = through(e.shown(BARS, LINES, { eighths: all }), page([9]));
    const by = got.patches[0]!.moved!.map((m) => m.by);
    expect(Math.min(...by)).toBeLessThan(0);
    expect(Math.max(...by)).toBeGreaterThan(0);
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
  });

  it("puts a bar into a system moved before where the new drawing puts it, not as far again", () => {
    const got = through(e.shown(BARS, LINES, { eighths: all }), page([3]), page([3], [40]));
    expect(got.patches[1]!.systems).toBeUndefined();                           // a patch by bars
    expect(got.patches[1]!.bars.map((b) => b.id)).toEqual(["m-0-40"]);
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
  });

  it("moves systems moved before again, and takes the move off where they come back", () => {
    const shown = e.shown(BARS, LINES, { eighths: all });
    const got = through(shown, page([3]), page([3, 9]), page([3]), shown);
    expect(got.patches.every((p) => p?.moved?.length)).toBe(true);
    expect(got.put).toBe(true);
    expect(got.patched).toBe(got.whole);
    expect(got.el.querySelectorAll("g.system[transform]")).toHaveLength(0);
  }, 20_000);   // (3 s alone: over the usual 5 where the PC is busy)

  it("touches nothing where a system to be moved holds a transform of anyone else's", () => {
    const shown = e.shown(BARS, LINES, { eighths: all }), now = page([3]);
    const el = laid(shown, "shown-1"), p = patchOf(shown, now)!;
    el.querySelectorAll("g.system")[5].setAttribute("transform", "scale(2)");
    const before = el.innerHTML;
    expect(putIn(el, p, drawingId(shown)!, "shown-1")).toBe(false);
    expect(el.innerHTML).toBe(before);
  });
});
