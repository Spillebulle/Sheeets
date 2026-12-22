// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { dropCaret, noStrayCaret } from "./caret";

const text = () => document.querySelector("p")!.firstChild!;
const count = () => getSelection()!.rangeCount;
const soon = () => new Promise((r) => setTimeout(r, 5));
let stop = () => {};

describe("a text caret left in the page", () => {
  beforeEach(() => { document.body.innerHTML = "<p>some words</p><input value='typed'><div contenteditable='true' tabindex='0'>a note</div>"; getSelection()!.removeAllRanges(); });
  afterEach(() => stop());

  it("is let go, for the browser finds its place again after every change: 50 ms a press in Edit", () => {
    getSelection()!.collapse(text(), 3);
    expect(dropCaret()).toBe(true);
    expect(count()).toBe(0);
    expect(dropCaret()).toBe(false);
  });
  it("is kept in a field, and a stretch of selected text is left alone", () => {
    getSelection()!.setBaseAndExtent(text(), 0, text(), 4);
    expect(dropCaret()).toBe(false);
    expect(String(getSelection())).toBe("some");
    const field = document.querySelector<HTMLElement>("[contenteditable]")!;
    getSelection()!.collapse(field.firstChild!, 2);
    expect(dropCaret()).toBe(false);
    expect(count()).toBe(1);
    getSelection()!.collapse(text(), 1);
    document.querySelector("input")!.focus();
    expect(dropCaret()).toBe(false);
  });
  it("goes when the pointer is lifted, never while it is down: a stretch of text begins as one", async () => {
    stop = noStrayCaret();
    document.dispatchEvent(new Event("pointerdown"));
    getSelection()!.collapse(text(), 2);
    document.dispatchEvent(new Event("selectionchange"));
    await soon();
    expect(count()).toBe(1);
    document.dispatchEvent(new Event("pointerup"));
    await soon();
    expect(count()).toBe(0);
    getSelection()!.collapse(text(), 2);
    document.dispatchEvent(new Event("selectionchange"));
    expect(count()).toBe(0);
  });
});
