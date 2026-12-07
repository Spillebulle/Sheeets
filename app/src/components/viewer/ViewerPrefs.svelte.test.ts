// @vitest-environment jsdom
// The viewer's settings in tabs, mounted in the test's document: one tab's
// groups shown at a time, the tab remembered, a mark on the tabs that hold
// something set at this level, and the level's own line on every tab.
import { afterEach, beforeEach, describe, expect, it } from "vitest";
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
const tab = (box: HTMLElement, id: PrefTab) => box.querySelector<HTMLButtonElement>(`[role=tab][data-tab="${id}"]`)!;
const keysShown = (box: HTMLElement) => [...box.querySelectorAll<HTMLElement>("[data-setting]")].map((r) => r.dataset.setting!);

describe("the viewer's settings in tabs", () => {
  it("show the first tab's groups and no other's, where no tab was chosen before", () => {
    const box = show(NOTHING, { level: "common" });
    expect(tab(box, "layout").getAttribute("aria-selected")).toBe("true");
    expect([...box.querySelectorAll<HTMLElement>("[data-group]")].map((g) => g.dataset.group)).toEqual(["Layout", "Paper and colours"]);
  });

  it("show, in every tab, only settings that tab holds", () => {
    const box = show(NOTHING, { level: "common" });
    for (const t of PREF_TABS) {
      tab(box, t.id).click();
      flushSync();
      const keys = keysShown(box);
      expect(keys.length).toBeGreaterThan(0);
      for (const key of keys) expect(TAB_KEYS[t.id]).toContain(key);
    }
  });

  it("remember the tab chosen on the device, and open on it next time", () => {
    let box = show(NOTHING, { level: "common" });
    tab(box, "turning").click();
    flushSync();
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

  it("move to the next tab with the arrow key", () => {
    const box = show(NOTHING, { level: "common" });
    tab(box, "layout").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }));
    flushSync();
    expect(tab(box, "turning").getAttribute("aria-selected")).toBe("true");
  });
});
