import { describe, expect, it } from "vitest";
import { draws, dragTurns, penPicksUp, gesture, inkColour, PAPERS, keyAction, leafOf, leaves, pageSize, screenOf, screens, turn, used, zoneAt, zoomed } from "./viewer";

describe("a page held closer", () => {
  const box = { width: 800, height: 1200, tall: 1200, scroll: 0 };
  const whole = { z: 1, x: 0, y: 0 };

  it("keeps the same music between the two fingers", () => {
    const at = zoomed(whole, { x: 400, y: 300 }, { x: 420, y: 310 }, 2, box);
    // what was at 400, 300 is at 420, 310
    expect([at.z, at.x + 2 * 400, at.y + 2 * 300]).toEqual([2, 420, 310]);
  });

  it("is never smaller than the whole page, nor past its edges", () => {
    expect(zoomed(whole, { x: 10, y: 10 }, { x: 10, y: 10 }, 0.3, box)).toEqual(whole);
    const at = zoomed({ z: 2, x: 0, y: 0 }, { x: 0, y: 0 }, { x: 500, y: 500 }, 1, box);
    expect([at.x, at.y]).toEqual([0, 0]);
    const far = zoomed({ z: 2, x: 0, y: 0 }, { x: 0, y: 0 }, { x: -5000, y: -5000 }, 1, box);
    expect([far.x, far.y]).toEqual([-800, -1200]);
  });
});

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

  it("leaves the card out where a setting says so, but never for a piece with nothing to show", () => {
    expect(leaves([1, 2, 0, 1], [true, false, false, true]).map((l) => `${l.kind}${l.entry}`))
      .toEqual(["page0", "page1", "page1", "card2", "card3", "page3"]);
  });

  it("side by side but one page a turn, shows 1 and 2, then 2 and 3, and the last page is not shown alone", () => {
    const all = leaves([4, 1, 2]);            // p1 p2 p3 p4 | card p1 | card p1 p2
    const list = screens(all, true, true);
    expect(list).toEqual([[0, 1], [1, 2], [2, 3], [4], [5], [6], [7, 8]]);
    // a page that is on two screens is found on the one it is first on
    expect(screenOf(list, 1)).toBe(1);
    expect(screenOf(list, 3)).toBe(2);
    expect(turn({ screen: 0, half: false }, 1, list, all, false)).toEqual({ screen: 1, half: false });
    // one page to a screen, the setting changes nothing
    expect(screens(all, false, true)).toEqual(screens(all, false));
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

  it("is only the pair of keys chosen, where one is, and the other keys do nothing", () => {
    expect(keyAction("PageDown", false, "pages")).toBe("next");
    expect(keyAction("PageUp", false, "pages")).toBe("previous");
    for (const key of ["ArrowRight", "ArrowDown", " ", "Enter", "Backspace"]) expect(keyAction(key, false, "pages")).toBeNull();
    expect(keyAction("ArrowRight", false, "sideways")).toBe("next");
    expect(keyAction("ArrowDown", false, "sideways")).toBeNull();
    expect(keyAction("ArrowUp", false, "updown")).toBe("previous");
    expect(keyAction(" ", false, "space")).toBe("next");
    expect(keyAction(" ", true, "space")).toBe("previous");
    expect(keyAction("Backspace", false, "space")).toBe("previous");
    // what is not a pedal's works whatever the pair
    expect(keyAction("Home", false, "pages")).toBe("first");
    expect(keyAction("Escape", false, "updown")).toBe("close");
  });

  it("is the pair the other way round for a pedal that stands the other way", () => {
    expect(keyAction("PageDown", false, "all", true)).toBe("previous");
    expect(keyAction("ArrowLeft", false, "sideways", true)).toBe("next");
    expect(keyAction(" ", true, "all", true)).toBe("next");
    expect(keyAction("End", false, "all", true)).toBe("last");
  });

  it("is a tap at either side, and the middle is for the bar", () => {
    expect(zoneAt(100, 500, 1000, 1000)).toBe("previous");
    expect(zoneAt(500, 500, 1000, 1000)).toBe("middle");
    expect(zoneAt(900, 500, 1000, 1000)).toBe("next");
    expect(zoneAt(5, 5, 0, 100)).toBe("middle");
  });

  it("is the whole right half where that is chosen, with the left edge to go back", () => {
    expect(zoneAt(510, 20, 1000, 1000, "right")).toBe("next");
    expect(zoneAt(400, 500, 1000, 1000, "right")).toBe("middle");
    expect(zoneAt(150, 500, 1000, 1000, "right")).toBe("previous");
  });

  it("is the bottom of the screen where that is chosen, and the left side above it goes back", () => {
    expect(zoneAt(100, 900, 1000, 1000, "bottom")).toBe("next");     // even at the left
    expect(zoneAt(900, 700, 1000, 1000, "bottom")).toBe("next");
    expect(zoneAt(100, 300, 1000, 1000, "bottom")).toBe("previous");
    expect(zoneAt(900, 300, 1000, 1000, "bottom")).toBe("middle");
  });

  it("is a page dragged a quarter of the way or flicked, and let go sooner it goes back", () => {
    expect(dragTurns(-300, 1000, 900)).toBe(1);
    expect(dragTurns(300, 1000, 900)).toBe(-1);
    expect(dragTurns(-120, 1000, 900)).toBe(0);
    expect(dragTurns(-120, 1000, 150)).toBe(1);       // a flick
    expect(dragTurns(-30, 1000, 100)).toBe(0);
    expect(dragTurns(-300, 0, 100)).toBe(0);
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

describe("a pen taken out in Play", () => {
  // The owner on beta.5: "if I take out my stylus and start drawing on the
  // page, it should immediately switch to the drawing mode automatically and
  // start drawing."
  it("picks up the pen from its first touch, where nothing is chosen and the page can be drawn on", () => {
    expect(penPicksUp("pen", "none", true)).toBe(true);
  });
  it("leaves a finger and a mouse to turn, scroll and pinch as before", () => {
    expect(penPicksUp("touch", "none", true)).toBe(false);
    expect(penPicksUp("mouse", "none", true)).toBe(false);
  });
  it("changes nothing while a tool is already in the hand", () => {
    expect(penPicksUp("pen", "highlighter", true)).toBe(false);
    expect(penPicksUp("pen", "eraser", true)).toBe(false);
  });
  it("does not where nothing may be drawn (a set list played as it is, a card)", () => {
    expect(penPicksUp("pen", "none", false)).toBe(false);
  });
  it("and then the pen draws and the hand beside it does not", () => {
    expect(draws("pen", true, false, true)).toBe(true);
    expect(draws("touch", true, false, true)).toBe(false);
  });
});

describe("the size of a page", () => {
  it("is as large as fits, or as wide as its place", () => {
    expect(pageSize(1.414, 1200, 1920, "page")).toEqual({ width: 1200, height: 1697 });
    expect(pageSize(1.414, 1920, 1200, "page")).toEqual({ width: 848, height: 1199 });
    expect(pageSize(1.414, 1920, 1200, "width")).toEqual({ width: 1920, height: 2715 });
    expect(pageSize(0, 100, 100, "page")).toEqual({ width: 0, height: 0 });
    // a margin is kept clear all round a whole page, and at the sides of one as wide as the screen
    expect(pageSize(1.414, 1200, 1920, "page", 32)).toEqual({ width: 1136, height: 1606 });
    expect(pageSize(1.414, 1920, 1200, "page", 32)).toEqual({ width: 803, height: 1135 });
    expect(pageSize(1.414, 1920, 1200, "width", 12)).toEqual({ width: 1896, height: 2681 });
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

it("a correction pen is the paper's own colour, warm paper too, and only a cover follows the paper", () => {
  // The owner's MobileSheets library holds 379 white strokes laid over printed
  // marks; on warm paper a pure white one shows as a patch (the owner, 2026-12-08:
  // "White correction pen should match the paper in the read version").
  expect(inkColour("white", false, false, "warm")).toBe(PAPERS.warm);
  expect(inkColour("white", false, false, "white")).toBe(PAPERS.white);
  expect(inkColour("white", true, false, "night")).toBe(PAPERS.night);
  expect(inkColour("white", true)).toBe(PAPERS.night);
  expect(inkColour("red", false, false, "warm")).toBe(inkColour("red", false));
});
