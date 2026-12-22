// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it } from "vitest";
import { Ahead } from "./ahead";

type Move = { el: Element; frames: Keyframe[]; state: string; currentTime: number };
let moves: Move[] = [];
beforeEach(() => {
  moves = [];
  Element.prototype.animate = function (this: Element, frames: unknown) {
    const m = { el: this, frames: frames as Keyframe[], state: "running", currentTime: 0, pause() { m.state = "paused"; }, play() { m.state = "running"; }, cancel() { m.state = "gone"; } };
    moves.push(m);
    return m as unknown as Animation;
  };
});
afterEach(() => { delete (Element.prototype as Partial<Element>).animate; });
const layer = (top: number) => { const el = document.createElement("div"); el.getBoundingClientRect = () => ({ top }) as DOMRect; return el; };
const states = (el: Element) => moves.filter((m) => m.el === el).map((m) => m.state);

it("moves the layer asked for by as much as it stands away, takes the present one out, and leaves the third alone", () => {
  const play = layer(0), edit = layer(-1408), check = layer(-1408), a = new Ahead();
  a.ready([play], { edit: [edit], check: [check] });
  expect(moves.every((m) => m.state === "paused" && m.frames[0].transform === "translateY(0px)")).toBe(true);
  expect(a.show("check")).toBe(true);
  expect([states(play), states(edit), states(check)]).toEqual([["running"], ["gone"], ["running"]]);
  expect(moves.find((m) => m.el === check)!.frames[2].transform).toBe("translateY(1408px)");
  a.forget();
  expect(moves.every((m) => m.state === "gone")).toBe(true);
});

it("a mode whose layer is not made yet is changed to the ordinary way, and so is one asked for twice", () => {
  const a = new Ahead(), edit = layer(-1408);
  a.ready([layer(0)], { edit: [edit], check: [null] });
  expect(a.show("check")).toBe(false);
  expect(a.show("edit")).toBe(true);
  expect(a.show("edit")).toBe(false);
  a.forget();
  expect(a.show("edit")).toBe(false);
});
