// @vitest-environment jsdom
import { beforeAll, describe, expect, it } from "vitest";
import { engraver, type Engraver } from "./drawings.fixture";
import { compared, drawingId, patchOf, type Patch } from "./patch";
import { putIn } from "./putin";

// A patch is right only if the page it leaves in the document is the page
// laid out whole: checked here on drawings made by the engraver itself
// (`drawings.fixture.ts`), the names Verovio gives afresh at every drawing
// left out of the comparison, as `patchOf` leaves them out.

/** A drawing laid out as `Page.svelte` lays it out: its name made unique. */
function laid(svg: string, name: string): HTMLElement {
  const el = document.createElement("div");
  el.innerHTML = svg.replaceAll(drawingId(svg)!, name);
  return el;
}
/** A page in the document as compared: a glyph added is appended to the
 *  definitions, and one no longer used stays there, so only the glyphs the
 *  drawing uses are compared, in order of name (the order and the line ends
 *  between them draw nothing). */
function asLaid(el: HTMLElement, name: string): string {
  const text = compared(el.innerHTML, name);
  return text.replace(/<defs>([\s\S]*?)<\/defs>/, (_, inside: string) => `<defs>${[...inside.matchAll(/<g id="([^"]*)">[\s\S]*?<\/g>/g)]
    .filter((m) => text.includes(`"#${m[1]}"`)).map((m) => m[0]).sort().join("")}</defs>`);
}

/** The page shown made into `now` by its patch, and the same page laid out whole. */
function both(was: string, now: string): { patch: Patch | null; patched: string; whole: string; put: boolean } {
  const el = laid(was, "shown-1"), patch = patchOf(was, now);
  const put = !!patch && putIn(el, patch, drawingId(was)!, "shown-1");
  return { patch, put, patched: asLaid(el, "shown-1"), whole: asLaid(laid(now, "whole-2"), "whole-2") };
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
