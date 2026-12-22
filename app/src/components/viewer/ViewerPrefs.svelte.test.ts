// @vitest-environment jsdom
// The viewer's settings in tabs, mounted in the test's document: one tab's
// groups shown at a time, the tab remembered, a mark on the tabs that hold
// something set at this level, and the level's own line on every tab.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushSync, mount, unmount } from "svelte";
import { NOTHING, type AllPrefs, type Scope } from "../../lib/prefs";
import { PREF_TAB_KEY, PREF_TABS, TAB_KEYS, type PrefTab } from "../../lib/tabs";
import ViewerPrefs from "./ViewerPrefs.svelte";

let shown: ReturnType<typeof mount> | null = null;
beforeEach(() => localStorage.clear());
afterEach(() => { if (shown) unmount(shown); shown = null; document.body.innerHTML = ""; });

function show(all: AllPrefs, scope: Scope) {
  const target = document.createElement("div");
  document.body.append(target);
  shown = mount(ViewerPrefs, { target, props: { all, scope, onset: () => {} } });
  flushSync();
  return target;
}
/** Once every row of the tab is there: they go in a few at a time. */
const whole = async <T extends HTMLElement>(box: T): Promise<T> => { await vi.waitFor(() => { if (box.querySelector<HTMLElement>(".prefs")?.dataset.whole !== "1") throw new Error("rows to come"); }, { interval: 5 }); return box; };
const tab = (box: HTMLElement, id: PrefTab) => box.querySelector<HTMLButtonElement>(`[role=tab][data-tab="${id}"]`)!;
/** Past the frame that marks the tab pressed: its settings are made in the next. */
const nextPage = async () => { await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 5))); flushSync(); await whole(document.body); };
const keysShown = (box: HTMLElement) => [...box.querySelectorAll<HTMLElement>("[data-setting]")].map((r) => r.dataset.setting!);

describe("the viewer's settings in tabs", () => {
  it("show the first tab's groups and no other's, where no tab was chosen before", async () => {
    const box = await whole(show(NOTHING, { level: "common" }));
    expect(tab(box, "layout").getAttribute("aria-selected")).toBe("true");
    expect([...box.querySelectorAll<HTMLElement>("[data-group]")].map((g) => g.dataset.group)).toEqual(["Layout", "Paper and colours"]);
  });

  it("show, in every tab, only settings that tab holds", async () => {
    const box = show(NOTHING, { level: "common" });
    for (const t of PREF_TABS) {
      tab(box, t.id).click();
      flushSync();
      expect(tab(box, t.id).getAttribute("aria-selected")).toBe("true");      // in the first frame
      await nextPage();
      const keys = keysShown(box);
      expect(keys.length).toBeGreaterThan(0);
      for (const key of keys) expect(TAB_KEYS[t.id]).toContain(key);
    }
  });

  it("remember the tab chosen on the device, and open on it next time", async () => {
    let box = show(NOTHING, { level: "common" });
    tab(box, "turning").click();
    await nextPage();
    expect(localStorage.getItem(PREF_TAB_KEY)).toBe("turning");
    expect(keysShown(box)).toContain("keysSwap");
    unmount(shown!); shown = null; document.body.innerHTML = "";
    box = show(NOTHING, { level: "common" });
    expect(tab(box, "turning").getAttribute("aria-selected")).toBe("true");
  });

  it("mark the tabs holding something set for this piece, and no others", () => {
    const all = { ...NOTHING, common: { keys: "pages" as const }, pieces: { p: { paper: "warm" as const, awake: false } } };
    const box = show(all, { level: "piece", id: "p" });
    const marked = PREF_TABS.filter((t) => tab(box, t.id).dataset.marked === "true").map((t) => t.id);
    expect(marked).toEqual(["layout", "stand"]);
    expect(tab(box, "layout").title).toBe("Something in this tab is set for this piece.");
  });

  it("keep the level's line and its Inherit all on every tab", () => {
    const all = { ...NOTHING, setlists: { s: { paper: "warm" as const, keysSwap: true } } };
    const box = show(all, { level: "setlist", id: "s" });
    for (const t of PREF_TABS) {
      tab(box, t.id).click();
      flushSync();
      expect(box.querySelector("[data-own]")?.textContent).toContain("2 settings set for this set list.");
      expect(box.querySelector("[data-inherit-all]")).not.toBeNull();
    }
  });

  it("shows the first settings at once and the others a few at a time, and a value chosen makes none of them again", async () => {
    const box = show(NOTHING, { level: "common" }), first = keysShown(box);
    expect(first.length).toBeGreaterThan(0);
    await whole(box);
    expect(keysShown(box).length).toBeGreaterThan(first.length);
    expect(keysShown(box).slice(0, first.length)).toEqual(first);
  });

  it("move to the next tab with the arrow key", () => {
    const box = show(NOTHING, { level: "common" });
    tab(box, "layout").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    flushSync();
    expect(tab(box, "turning").getAttribute("aria-selected")).toBe("true");
  });
});

describe("the built-in value (owner, 2026-12-07)", () => {
  const row = (box: HTMLElement, key: string) => box.querySelector<HTMLElement>(`[data-setting="${key}"]`)!;

  it("has a small Reset beside Chosen at common, only on a row that is chosen, and none below", async () => {
    const all: AllPrefs = { ...NOTHING, common: { fit: "width", print: 140 }, pieces: { p: { fit: "width" } } };
    const box = await whole(show(all, { level: "common" }));
    expect(row(box, "fit").querySelector("[data-revert]")).not.toBeNull();
    expect(row(box, "margin").querySelector("[data-revert]")).toBeNull();            // never chosen
    expect(row(box, "print").querySelector("[data-source]")?.textContent).toContain("Chosen");
    unmount(shown!); shown = null; document.body.innerHTML = "";
    const lower = await whole(show(all, { level: "piece", id: "p" }));
    expect(row(lower, "fit").querySelector("[data-revert]")).toBeNull();
    expect(row(lower, "fit").querySelector("[data-inherit]")).not.toBeNull();
  });

  it("puts the setting back to the built-in value when Reset is pressed, and says so", async () => {
    const set: [string, unknown][] = [];
    const target = document.createElement("div");
    document.body.append(target);
    shown = mount(ViewerPrefs, { target, props: { all: { ...NOTHING, common: { fit: "width" } }, scope: { level: "common" }, onset: (key: string, value: unknown) => set.push([key, value]) } });
    flushSync(); await whole(target);
    row(target, "fit").querySelector<HTMLButtonElement>("[data-revert]")!.click();
    expect(set).toEqual([["fit", undefined]]);
  });

  it("reads Built-in, with no Reset, where the stored value is the built-in one", async () => {
    const box = await whole(show({ ...NOTHING, common: { print: 100 } }, { level: "common" }));
    expect(row(box, "print").querySelector("[data-source]")?.textContent).toContain("Built-in");
    expect(row(box, "print").querySelector("[data-revert]")).toBeNull();
  });

  it("marks the built-in segment with a ring and names the built-in value of a toggle that is not on it", async () => {
    const box = await whole(show({ ...NOTHING, common: { fit: "width", doubts: false } }, { level: "common" }));
    const rings = [...row(box, "fit").querySelectorAll("button")].filter((b) => b.querySelector(".ring")).map((b) => b.textContent!.trim());
    expect(rings).toEqual(["Whole page, built-in"]);
    tab(box, "stand").click();
    await nextPage();
    expect(row(box, "doubts").querySelector("[data-built-in]")?.textContent).toBe("Built-in: on");
  });

  it("shows the print size as a slider with the built-in value marked, in percent", async () => {
    const box = await whole(show({ ...NOTHING, common: { print: 120 } }, { level: "common" }));
    const range = row(box, "print").querySelector<HTMLInputElement>("input[type=range]")!;
    expect([range.min, range.max, range.step, range.value]).toEqual(["75", "200", "5", "120"]);
    expect(row(box, "print").querySelector("[data-figure]")?.textContent).toBe("120%");
    expect(row(box, "print").querySelector(".tick")?.textContent).toBe("Built-in 100%");
  });

  it("asks for nothing while the slider moves, and once when it is let go", async () => {
    const set: [string, unknown][] = [];
    const target = document.createElement("div");
    document.body.append(target);
    shown = mount(ViewerPrefs, { target, props: { all: NOTHING, scope: { level: "common" }, onset: (key: string, value: unknown) => set.push([key, value]) } });
    flushSync(); await whole(target);
    const range = row(target, "print").querySelector<HTMLInputElement>("input[type=range]")!;
    for (const v of ["105", "110", "115"]) { range.value = v; range.dispatchEvent(new Event("input", { bubbles: true })); }
    flushSync();
    expect(set).toEqual([]);
    expect(row(target, "print").querySelector("[data-figure]")?.textContent).toBe("115%");
    range.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
    range.dispatchEvent(new Event("change", { bubbles: true }));
    expect(set).toEqual([["print", 115]]);
  });
});
