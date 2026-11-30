import { describe, expect, it } from "vitest";
import { draws, gesture, inkColour, keyAction, leafOf, leaves, pageSize, screenOf, screens, turn, used, zoneAt } from "./viewer";

describe("what there is to turn through", () => {
  it("is a piece's pages, with a card before every piece after the first", () => {
    expect(leaves([2])).toEqual([{ kind: "page", entry: 0, page: 1 }, { kind: "page", entry: 0, page: 2 }]);
    expect(leaves([1, 2]).map((l) => l.kind)).toEqual(["page", "card", "page", "page"]);
  });

  it("shows a piece with no pages as its card, not as nothing", () => {
    expect(leaves([0, 1]).map((l) => `${l.kind}${l.entry}`)).toEqual(["card0", "card1", "page1"]);
  });

  it("is in pairs side by side, never across two pieces and never with a card", () => {
    const all = leaves([3, 2]);
    expect(screens(all, false)).toEqual([[0], [1], [2], [3], [4], [5]]);
    expect(screens(all, true)).toEqual([[0, 1], [2], [3], [4, 5]]);
    expect(screenOf(screens(all, true), 5)).toBe(3);
    expect(leafOf(all, 1, 2)).toBe(5);
    expect(leafOf(all, 1, 9)).toBe(3);      // a page it does not have: the piece's start
  });
});

describe("a turn", () => {
  const all = leaves([2, 2]);               // p1 p2 card p1 p2
  const one = screens(all, false);

  it("goes one screen and stops at either end", () => {
    expect(turn({ screen: 0, half: false }, 1, one, all, false)).toEqual({ screen: 1, half: false });
    expect(turn({ screen: 4, half: false }, 1, one, all, false)).toEqual({ screen: 4, half: false });
    expect(turn({ screen: 0, half: false }, -1, one, all, false)).toEqual({ screen: 0, half: false });
  });

  it("runs from the last page of one piece through the card to the first of the next", () => {
    let at = { screen: 1, half: false };
    at = turn(at, 1, one, all, false);
    expect(all[one[at.screen][0]]).toEqual({ kind: "card", entry: 1 });
    at = turn(at, 1, one, all, false);
    expect(all[one[at.screen][0]]).toEqual({ kind: "page", entry: 1, page: 1 });
  });

  it("by halves shows the top of the next page first, and back undoes exactly that", () => {
    let at = turn({ screen: 0, half: false }, 1, one, all, true);
    expect(at).toEqual({ screen: 0, half: true });
    at = turn(at, 1, one, all, true);
    expect(at).toEqual({ screen: 1, half: false });
    at = turn(at, -1, one, all, true);
    expect(at).toEqual({ screen: 0, half: true });
    at = turn(at, -1, one, all, true);
    expect(at).toEqual({ screen: 0, half: false });
  });

  it("by halves does not halve a card or a pair of pages", () => {
    expect(turn({ screen: 1, half: false }, 1, one, all, true)).toEqual({ screen: 2, half: false });
    expect(turn({ screen: 2, half: false }, 1, one, all, true)).toEqual({ screen: 3, half: false });
    const two = screens(all, true);
    expect(turn({ screen: 0, half: false }, 1, two, all, true)).toEqual({ screen: 1, half: false });
  });
});

describe("what turns the page", () => {
  it("is every key a foot pedal sends", () => {
    for (const key of ["PageDown", "ArrowRight", "ArrowDown", " ", "Enter"]) expect(keyAction(key)).toBe("next");
    for (const key of ["PageUp", "ArrowLeft", "ArrowUp", "Backspace"]) expect(keyAction(key)).toBe("previous");
    expect(keyAction(" ", true)).toBe("previous");
    expect(keyAction("Home")).toBe("first");
    expect(keyAction("End")).toBe("last");
    expect(keyAction("Escape")).toBe("close");
    expect(keyAction("q")).toBeNull();
  });

  it("is a tap at either side, and the middle is for the bar", () => {
    expect(zoneAt(100, 1000)).toBe("previous");
    expect(zoneAt(500, 1000)).toBe("middle");
    expect(zoneAt(900, 1000)).toBe("next");
    expect(zoneAt(5, 0)).toBe("middle");
  });

  it("is a swipe, and a slow press or a vertical drag is nothing", () => {
    expect(gesture(2, 3, 120)).toBe("tap");
    expect(gesture(-120, 10, 200)).toBe("next");
    expect(gesture(120, -10, 200)).toBe("previous");
    expect(gesture(20, 150, 200)).toBeNull();
    expect(gesture(3, 3, 900)).toBeNull();
  });
});

describe("who draws", () => {
  it("is the pen and the mouse always, and a finger only until a pen is seen", () => {
    expect(draws("pen", false, false, true)).toBe(true);
    expect(draws("mouse", true, false, false)).toBe(true);
    expect(draws("touch", false, false, true)).toBe(true);
    expect(draws("touch", true, false, true)).toBe(false);      // the hand beside the pen
    expect(draws("touch", false, true, true)).toBe(false);
    expect(draws("touch", false, false, false)).toBe(false);    // finger drawing turned off
  });
});

describe("the size of a page", () => {
  it("is as large as fits, or as wide as its place", () => {
    expect(pageSize(1.414, 1200, 1920, "page")).toEqual({ width: 1200, height: 1697 });
    expect(pageSize(1.414, 1920, 1200, "page")).toEqual({ width: 848, height: 1199 });
    expect(pageSize(1.414, 1920, 1200, "width")).toEqual({ width: 1920, height: 2715 });
    expect(pageSize(0, 100, 100, "page")).toEqual({ width: 0, height: 0 });
  });
});

it("a stamp just used is first among the recent ones, once", () => {
  expect(used(["a", "b", "c"], "b")).toEqual(["b", "a", "c"]);
  expect(used(["a", "b", "c"], "d", 3)).toEqual(["d", "a", "b"]);
});

it("an ink has a colour for a white page and one for a night page", () => {
  expect(inkColour("red", false)).not.toBe(inkColour("red", true));
  expect(inkColour("yellow", false, true)).toBe("#FFD400");
  expect(inkColour("no-such", false)).toBe(inkColour("red", false));
});
