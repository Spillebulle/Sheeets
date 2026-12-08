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
  it("puts the readings to choose between above what it is about and above the original's bar", () => {
    const at = shown(doubt(), { index: 0, choices: [card("file"), card("second")], scan: null, places: [place([0.1, 0.2, 0.3, 0.3])] });
    const answers = at.querySelector("[data-answers]")!, why = at.querySelector("[data-why]")!, picture = at.querySelector("[data-place]")!;
    expect(at.querySelectorAll("[data-choice]")).toHaveLength(2);
    expect(before(answers, why)).toBe(true);
    expect(before(why, picture)).toBe(true);
    expect(at.querySelector("[data-place] [role=img]")).not.toBeNull();
  });

  it("puts the answers above the picture where the readings agree too", () => {
    const at = shown(doubt({ kind: "bar-length" }), { index: 0, choices: [], scan: null, places: [place([0.1, 0.2, 0.3, 0.3])] });
    expect(before(at.querySelector("[data-answer=right]")!, at.querySelector("[data-place]")!)).toBe(true);
  });

  it("shows no whole page where no closer place is known, but says the page and offers to show it", () => {
    let asked = 0;
    const at = shown(doubt({ measure: null, kind: "bar-count" }), { index: 0, choices: [], scan: null, places: [place([0, 0, 1, 1])] },
      { onoriginal: () => { asked += 1; } });
    expect(at.querySelector("[data-place] [role=img]")).toBeNull();
    expect(at.querySelector("[data-whole-page]")?.textContent).toContain("page 1");
    at.querySelector<HTMLButtonElement>("[data-show-page]")!.click();
    expect(asked).toBe(1);
  });

  it("shows the whole page in the larger view, where there is room for it", () => {
    const at = shown(doubt({ measure: null, kind: "bar-count" }), { index: 0, choices: [], scan: null, places: [place([0, 0, 1, 1])] }, { large: true });
    expect(at.querySelector("[data-place] [role=img]")).not.toBeNull();
  });
});
