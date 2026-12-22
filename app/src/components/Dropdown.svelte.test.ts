// @vitest-environment jsdom
import { readFileSync, readdirSync } from "node:fs";
import { flushSync, mount, tick, unmount } from "svelte";
import { afterEach, describe, expect, it, vi } from "vitest";
import Dropdown, { FIND_OVER } from "./Dropdown.svelte";

let shown: Record<string, unknown> | null = null;
afterEach(() => { if (shown) unmount(shown); shown = null; document.body.innerHTML = ""; });

const few = ["Violin", "Viola", "Cello"].map((label) => ({ value: label.toLowerCase(), label }));
const many = Array.from({ length: FIND_OVER + 2 }, (_, k) => ({ value: k, label: `Choice ${k}`, group: k < 6 ? "Première" : "Second" }));
function show(props: Record<string, unknown>) {
  const target = document.body.appendChild(document.createElement("div"));
  shown = mount(Dropdown as never, { target, props: props as never }) as Record<string, unknown>;
  flushSync();
  const box = target.querySelector<HTMLButtonElement>("[role=combobox]")!;
  return { target, box, choices: () => [...target.querySelectorAll<HTMLButtonElement>("[role=option]")], list: () => target.querySelector<HTMLElement>("[role=listbox]"),
    open: async () => { box.click(); await tick(); flushSync(); }, key: async (key: string) => { document.activeElement!.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true })); await tick(); await tick(); flushSync(); } };
}

describe("a dropdown", () => {
  it("shows its choice, opens its list with that one marked, and closes on another being chosen", async () => {
    const onpick = vi.fn(), d = show({ value: "viola", options: few, onpick });
    expect(d.box.textContent!.trim()).toBe("Viola");
    await d.open();
    expect(d.box.getAttribute("aria-expanded")).toBe("true");
    expect(d.choices().map((c) => c.getAttribute("aria-selected"))).toEqual(["false", "true", "false"]);
    d.choices()[2].click(); flushSync();
    expect(onpick.mock.calls).toEqual([["cello"]]);
    expect(d.box.textContent!.trim()).toBe("Cello");
    expect(d.list()).toBeNull();
    expect(document.activeElement).toBe(d.box);
  });
  it("says nothing when the choice there is is chosen again", async () => {
    const onpick = vi.fn(), d = show({ value: "viola", options: few, onpick });
    await d.open(); d.choices()[1].click(); flushSync();
    expect(onpick).not.toHaveBeenCalled();
    expect(d.list()).toBeNull();
  });
  it("of things to do keeps its own words, and does the same thing twice", async () => {
    const onpick = vi.fn(), d = show({ placeholder: "Other format…", options: few, onpick });
    for (let k = 0; k < 2; k++) { await d.open(); d.choices()[0].click(); flushSync(); }
    expect(onpick.mock.calls).toEqual([["violin"], ["violin"]]);
    expect(d.box.textContent!.trim()).toBe("Other format…");
  });
  it("closes with nothing chosen by Escape and by a press beside the list, which reaches nothing behind", async () => {
    const onpick = vi.fn(), behind = vi.fn(), d = show({ value: "viola", options: few, onpick });
    d.target.addEventListener("click", behind);
    await d.open(); await d.key("Escape");
    expect(d.list()).toBeNull();
    await d.open(); behind.mockClear();          // (opening it is a press like any other)
    d.target.querySelector<HTMLElement>(".dropdown-sheet")!.click(); flushSync();
    expect(d.list()).toBeNull();
    expect(behind).not.toHaveBeenCalled();
    expect(onpick).not.toHaveBeenCalled();
  });
  it("in a dialog closes by Escape alone, and the dialog stays", async () => {
    const dialog = vi.fn(), d = show({ value: "viola", options: few });
    d.target.addEventListener("keydown", dialog);
    await d.open(); await d.key("Escape");
    expect(d.list()).toBeNull();
    expect(dialog).not.toHaveBeenCalled();
  });
  it("is worked by keys, past a choice that cannot be made, and none of them reaches the screen", async () => {
    const onpick = vi.fn(), screen = vi.fn(), d = show({ value: "violin", options: [few[0], { ...few[1], disabled: true }, few[2]], onpick });
    window.addEventListener("keydown", screen);
    d.box.focus();
    await d.key("ArrowDown");
    expect(d.list()).not.toBeNull();
    await d.key("ArrowDown"); await d.key("Enter");
    window.removeEventListener("keydown", screen);
    expect(onpick.mock.calls).toEqual([["cello"]]);
    expect(screen).not.toHaveBeenCalled();
  });
  it("goes to a choice by its first letters", async () => {
    const onpick = vi.fn(), d = show({ value: "violin", options: few, onpick });
    await d.open(); await d.key("c"); await d.key("Enter");
    expect(onpick.mock.calls).toEqual([["cello"]]);
  });
  it("has a field to find one in where there are many, by its group too and without its accents", async () => {
    const onpick = vi.fn(), d = show({ value: 0, options: many, onpick });
    await d.open();
    const find = d.target.querySelector<HTMLInputElement>("input")!;
    expect(document.activeElement).toBe(find);
    const type = (text: string) => { find.value = text; find.dispatchEvent(new Event("input", { bubbles: true })); flushSync(); };
    type("premiere"); expect(d.choices()).toHaveLength(6);
    type("nothing"); expect(d.choices()).toHaveLength(0);
    type("choice 11"); await d.key("Enter");
    expect(onpick.mock.calls).toEqual([[11]]);
  });
  it("has no such field where there are few", async () => {
    const d = show({ value: "viola", options: few });
    await d.open();
    expect(d.target.querySelector("input")).toBeNull();
  });
  it("is not opened again by its label as something in the list is pressed", async () => {
    const d = show({ value: "viola", options: few });
    const label = document.createElement("label");
    d.target.replaceWith(label); label.append(d.target);
    await d.open(); d.choices()[0].click(); await tick(); flushSync();
    expect(d.target.querySelector("[role=listbox]")).toBeNull();
  });
  it("is the only one there is: no screen uses the browser's own", () => {
    const files = readdirSync("src", { recursive: true, encoding: "utf8" }).filter((f) => f.endsWith(".svelte"));
    expect(files.filter((f) => /<select[\s>]|<datalist[\s>]/.test(readFileSync(`src/${f}`, "utf8")))).toEqual([]);
  });
});
