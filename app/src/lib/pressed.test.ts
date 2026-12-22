// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AFTER_LIFT, SHOWN, showPresses } from "./pressed";

let stop = () => {};
beforeEach(() => { vi.useFakeTimers(); document.body.innerHTML = `<a href="#x"><b id="in">Row</b></a><button id="off" disabled>No</button><p id="text">Text</p>`; stop = showPresses(); });
afterEach(() => { stop(); vi.useRealTimers(); });
const send = (id: string, kind: string) => document.getElementById(id)!.dispatchEvent(new MouseEvent(kind, { bubbles: true, button: 0 }));
const row = () => document.querySelector("a")!.classList.contains("pressed");

describe("a press", () => {
  it("shows on the control as it goes down, before the click has done anything", () => {
    send("in", "pointerdown");
    expect(row()).toBe(true);
  });
  it("is seen for a while however short the tap was, and then gone", () => {
    send("in", "pointerdown"); send("in", "pointerup");
    expect(row()).toBe(true);
    vi.advanceTimersByTime(SHOWN);
    expect(row()).toBe(false);
  });
  it("stays through the frame that shows what a long press did", () => {
    send("in", "pointerdown"); vi.advanceTimersByTime(2 * SHOWN); send("in", "pointerup");
    vi.advanceTimersByTime(AFTER_LIFT - 1);
    expect(row()).toBe(true);
    vi.advanceTimersByTime(1);
    expect(row()).toBe(false);
  });
  it("is taken back at once where the finger was scrolling", () => {
    send("in", "pointerdown"); send("in", "pointercancel");
    expect(row()).toBe(false);
  });
  it("is not shown on what cannot be pressed", () => {
    send("off", "pointerdown"); send("text", "pointerdown");
    expect(document.querySelector(".pressed")).toBeNull();
  });
  it("shows on fields, lists and sliders, and on the label of a tick box", () => {
    document.body.innerHTML = `<input id="field"><select id="list"><option>1</option></select><textarea id="note"></textarea>
      <input id="slider" type="range"><label id="all"><input id="tick" type="checkbox"><b id="word">Keep bars full</b></label>`;
    for (const id of ["field", "list", "note", "slider"]) {
      send(id, "pointerdown");
      expect(document.getElementById(id)!.classList.contains("pressed"), id).toBe(true);
    }
    for (const id of ["tick", "word"]) {
      send(id, "pointerdown");
      expect([...document.querySelectorAll("label.pressed, #tick.pressed")].map((e) => e.id), id).toEqual(["all"]);
      send(id, "pointercancel");
    }
  });
  it("shows on what closes when it is pressed beside, and not when what lies over it is pressed", () => {
    document.body.innerHTML = `<div id="wash" data-closes><p id="sheet">Text</p></div>`;
    send("sheet", "pointerdown");
    expect(document.querySelector(".pressed")).toBeNull();
    send("wash", "pointerdown");
    expect(document.getElementById("wash")!.classList.contains("pressed")).toBe(true);
  });
  it("is not left on the first of two controls pressed together", () => {
    document.body.innerHTML = `<button id="a">A</button><button id="b">B</button>`;
    send("a", "pointerdown"); send("b", "pointerdown"); send("b", "pointerup"); send("a", "pointerup");
    vi.advanceTimersByTime(SHOWN);
    expect(document.querySelector(".pressed")).toBeNull();
  });
  it("shows for Enter or a space on a control, and not for a space written in a field", () => {
    document.body.innerHTML = `<button id="a">A</button><input id="field"><textarea id="note"></textarea>`;
    const key = (id: string) => document.getElementById(id)!.dispatchEvent(new KeyboardEvent("keydown", { key: " ", bubbles: true }));
    key("field"); key("note");
    expect(document.querySelector(".pressed")).toBeNull();
    key("a");
    expect(document.getElementById("a")!.classList.contains("pressed")).toBe(true);
  });
});
