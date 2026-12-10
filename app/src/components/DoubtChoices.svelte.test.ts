// @vitest-environment jsdom
// One doubt's work in Check's sidebar, mounted.  The owner (2026-12-08) asked
// for the answers to be the top of the sidebar: before this, a doubt showed a
// whole page of the original (about 400 px) above its readings, and on the
// tablet upright nothing to answer with was in sight.
import { afterEach, describe, expect, it } from "vitest";
import { flushSync, mount, unmount } from "svelte";
import type { Choice, Look, Place } from "../lib/choices";
import type { Doubt } from "../lib/doubts";
import DoubtChoices from "./DoubtChoices.svelte";

const doubt = (more: Partial<Doubt> = {}): Doubt => ({
  index: 0, kind: "engines-differ", detail: "the engines read bar 3 differently", page: 1, part: "P1", staff: null,
  measure: 2, number: "3", suggestions: [], resolved: "", state: "open", ...more,
});
const card = (id: string): Choice => ({ id, label: id === "file" ? "As read" : "Second engine", doubt: 0, take: id !== "file",
  answer: id === "file" ? "right" : "taken", svg: "<svg></svg>", note: "", differs: 1 });
const place = (box: Place["box"]): Place => ({ label: "Bar 3", page: 1, box, mark: null, text: null, svg: "", again: null, agree: false });

let made: ReturnType<typeof mount> | null = null;
afterEach(() => { if (made) unmount(made); made = null; document.body.innerHTML = ""; });

function shown(d: Doubt, look: Look, more: Record<string, unknown> = {}) {
  const target = document.createElement("div");
  document.body.append(target);
  made = mount(DoubtChoices, { target, props: { doubt: d, look, scanUrl: "blob:page", why: "Two programs read this bar.",
    onchoose: () => {}, onstate: () => {}, oninstrument: () => {}, onlarger: () => {}, ...more } });
  flushSync();
  return target;
}
const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);

describe("a doubt's work in the sidebar", () => {
  it("puts the original above the readings to choose between, the question first (2026-12-10)", () => {
    // The owner: "Can we always have the original on top, and readings below?"
    const at = shown(doubt(), { index: 0, choices: [card("file"), card("second")], scan: null, places: [place([0.1, 0.2, 0.3, 0.3])] });
    const ask = at.querySelector(".ask")!, picture = at.querySelector("[data-place]")!, answers = at.querySelector("[data-answers]")!;
    expect(at.querySelectorAll("[data-choice]")).toHaveLength(2);
    expect(ask.textContent).toContain("Which reading matches the original?");
    expect(before(ask, picture)).toBe(true);
    expect(before(picture, answers)).toBe(true);
    expect(at.querySelector("[data-place] [role=img]")).not.toBeNull();
  });

  it("puts the reading and the second reading under the original, side by side", () => {
    const p = { ...place([0.1, 0.2, 0.3, 0.3]), svg: '<svg viewBox="0 0 200 100"></svg>', again: { svg: '<svg viewBox="0 0 180 100"></svg>', differs: 1 } };
    const at = shown(doubt({ kind: "bar-length" }), { index: 0, choices: [], scan: null, places: [p] });
    const crop = at.querySelector("[data-place] [role=img]")!, both = at.querySelector(".readings.two")!;
    expect(both.querySelectorAll("[data-version]")).toHaveLength(2);
    expect(before(crop, both)).toBe(true);
  });

  it("offers to correct from either reading once both are said to be wrong", () => {
    const fixed: (string | null)[] = [];
    const at = shown(doubt({ state: "wrong" }), { index: 0, choices: [card("file"), card("second")], scan: null, places: [] },
      { onfix: (from: Choice | null) => fixed.push(from?.id ?? null) });
    const buttons = [...at.querySelectorAll<HTMLButtonElement>("[data-fix-from] [data-fix]")];
    expect(buttons.map((b) => b.textContent?.trim())).toEqual(["Correct from reading 1", "Correct from reading 2"]);
    buttons.forEach((b) => b.click());
    expect(fixed).toEqual([null, "second"]);
  });

  it("puts the answers above the picture where the readings agree too", () => {
    const at = shown(doubt({ kind: "bar-length" }), { index: 0, choices: [], scan: null, places: [place([0.1, 0.2, 0.3, 0.3])] });
    expect(before(at.querySelector("[data-answer=right]")!, at.querySelector("[data-place]")!)).toBe(true);
  });

  it("shows the whole page where no closer place is known, in the sidebar too (2026-12-10)", () => {
    // The owner, on a page the engine could not read: the picture of the page
    // was not shown in the sidebar, "so I can answer quickly".
    const at = shown(doubt({ measure: null, kind: "page-failed" }), { index: 0, choices: [], scan: null, places: [place([0, 0, 1, 1])] });
    expect(at.querySelector("[data-place] [role=img]")).not.toBeNull();
    expect(before(at.querySelector("[data-answer=right]")!, at.querySelector("[data-place]")!)).toBe(true);
  });

  it("shows the whole page in the larger view, where there is room for it", () => {
    const at = shown(doubt({ measure: null, kind: "bar-count" }), { index: 0, choices: [], scan: null, places: [place([0, 0, 1, 1])] }, { large: true });
    expect(at.querySelector("[data-place] [role=img]")).not.toBeNull();
  });
});
