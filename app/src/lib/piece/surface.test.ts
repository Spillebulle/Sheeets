import { describe, expect, it } from "vitest";
import { leaves } from "../viewer";
import { settledMode } from "./modes";
import { pagesIn, pagesKnown, surfaceIn } from "./surface";

const left = (over = {}) => ({ surface: "scan" as const, drawing: { pages: 0 }, counted: 0, scanPages: 4, ...over });

describe("what the stand shows of a piece", () => {
  it("is what it was left on in Play, and the reading in Check once it has a drawing", () => {
    expect([surfaceIn(left(), false), surfaceIn(left(), true), surfaceIn(left({ drawing: null }), true)]).toEqual(["scan", "score", "scan"]);
    expect([pagesIn(left({ drawing: { pages: 7 } }), false), pagesIn(left({ drawing: { pages: 7 } }), true)]).toEqual([4, 7]);
  });
  it("is a page to come in Check while the drawing does not know its pages, so that Check is not left for Play and entered again", () => {
    const e = left();
    expect(pagesKnown(e)).toBe(false);
    const leaf = leaves([pagesIn(e, true)])[0];
    expect(leaf.kind).toBe("page");
    const onStand = leaf.kind === "card" ? { card: true as const } : { scan_pages: 4, current_version_id: "v" };
    expect(settledMode("check", onStand)).toBe("check");
  });
  it("is nothing for a piece with neither reading nor original", () => {
    expect(pagesIn(left({ surface: "score", drawing: null, scanPages: 0 }), true)).toBe(0);
  });
});
