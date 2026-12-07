// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { keepOut, pastLayer } from "./pastlayer";

let a: HTMLElement, b: HTMLElement, c: HTMLElement, layer: HTMLElement, other: HTMLElement;

beforeEach(() => {
  document.body.innerHTML = `
    <button id="a">a</button>
    <div id="layer" aria-hidden="true"><button id="b">b</button><input id="b2" /></div>
    <div id="other" aria-hidden="true"><button id="d">d</button></div>
    <button id="c">c</button>`;
  const by = (id: string) => document.getElementById(id)!;
  [a, b, c, layer, other] = [by("a"), by("b"), by("c"), by("layer"), by("other")];
  // jsdom lays nothing out: every element has a box here unless it is under `display: none`
  vi.spyOn(Element.prototype, "getClientRects").mockImplementation(function (this: Element) {
    return (this.closest("[style*='display: none']") ? [] : [{}]) as unknown as DOMRectList;
  });
});
afterEach(() => vi.restoreAllMocks());

describe("a resting layer kept out of the keyboard's way", () => {
  it("Tab into the resting layer goes on to the next control after it, past every resting layer", () => {
    expect(pastLayer(layer, a)).toBe(c);
  });
  it("Shift+Tab into it from after goes back to the control before it", () => {
    expect(pastLayer(layer, c)).toBe(a);
  });
  it("with nowhere it came from, focus goes forward, not to the body", () => {
    expect(pastLayer(layer, null)).toBe(c);
  });
  it("past the last control focus goes round to the first, as the document's order does", () => {
    c.remove();
    expect(pastLayer(layer, a)).toBe(a);
  });
  it("a control that is not laid out is passed over for the next one", () => {
    const hidden = document.createElement("button");
    hidden.style.display = "none";
    c.before(hidden);
    expect(pastLayer(layer, a)).toBe(c);
  });
  it("a control that refuses the focus is passed over, and with none taking it focus is let go, never left in the layer", () => {
    layer.addEventListener("focusin", (e) => keepOut(e, layer));
    c.focus = () => {};                        // (refuses, as a control in a closed <details> does)
    b.focus();
    expect(document.activeElement).toBe(a);    // round the end, the next that takes it
    a.focus = () => {};
    b.focus();
    expect(layer.contains(document.activeElement)).toBe(false);
  });
  it("focus entering the layer lands on the control after it, each Tab, never thrown back", () => {
    layer.addEventListener("focusin", (e) => keepOut(e, layer));
    a.focus();
    b.dispatchEvent(new FocusEvent("focusin", { bubbles: true, relatedTarget: a }));
    expect(document.activeElement).toBe(c);
    expect(other.contains(document.activeElement)).toBe(false);
  });
});
