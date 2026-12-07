// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { KEYS, levelRows, NOTHING, type AllPrefs } from "./prefs";
import { GROUP_KEYS, loadTab, PAGE_TABS, pickTab, PREF_TABS, saveTab, TAB_KEYS, tabOf, tabsSetHere } from "./tabs";

describe("the viewer's settings in tabs", () => {
  it("are four tabs, so that they fit one line of the sheet over the music", () => {
    expect(PREF_TABS.map((t) => t.name)).toEqual(["Layout", "Turning", "The reading", "On the stand"]);
  });

  it("put every setting in exactly one tab", () => {
    const seen = PREF_TABS.flatMap((t) => TAB_KEYS[t.id]);
    expect([...seen].sort()).toEqual([...KEYS].sort());
    expect(new Set(seen).size).toBe(seen.length);
  });

  it("keep the eight groups as they were, each inside one tab, the most used first", () => {
    expect(PREF_TABS.flatMap((t) => t.groups)).toEqual([
      "Layout", "Paper and colours", "Turning the page", "Pedal and keys",
      "Headings", "Words beside the music", "Rests and movements", "On the stand",
    ]);
    for (const group of Object.keys(GROUP_KEYS)) expect(PREF_TABS.some((t) => t.groups.includes(group))).toBe(true);
  });

  it("say which tab a setting is in", () => {
    expect(tabOf("paper")).toBe("layout");
    expect(tabOf("keysSwap")).toBe("turning");
    expect(tabOf("sizeComposer")).toBe("reading");
    expect(tabOf("instruments")).toBe("reading");
    expect(tabOf("awake")).toBe("stand");
  });
});

describe("which tabs carry a mark", () => {
  const all = (over: Partial<AllPrefs>): AllPrefs => ({ ...NOTHING, ...over });

  it("is none where nothing is set at this level", () => {
    expect(tabsSetHere(levelRows(NOTHING, { level: "piece", id: "p" }))).toEqual([]);
  });

  it("is the tabs holding a setting set at this level, in the tabs' order", () => {
    const set = all({ pieces: { p: { awake: false, paper: "warm", sizeTitle: "large" } } });
    expect(tabsSetHere(levelRows(set, { level: "piece", id: "p" }))).toEqual(["layout", "reading", "stand"]);
  });

  it("is not a tab whose setting comes from a level above", () => {
    const set = all({ common: { keys: "pages" }, setlists: { s: { paper: "night" } } });
    expect(tabsSetHere(levelRows(set, { level: "piece", id: "p" }, { setlist: "s" }))).toEqual([]);
    expect(tabsSetHere(levelRows(set, { level: "setlist", id: "s" }))).toEqual(["layout"]);
  });

  it("at common is what was chosen there", () => {
    const set = all({ common: { keysSwap: true } });
    expect(tabsSetHere(levelRows(set, { level: "common" }))).toEqual(["turning"]);
  });
});

describe("the tab chosen", () => {
  const ids = ["a", "b", "c"] as const;

  it("is the one saved where it is still a tab", () => {
    expect(pickTab(ids, "b", "a")).toBe("b");
  });

  it("is the first where nothing, or something that is no tab, was saved", () => {
    expect(pickTab(ids, null, "a")).toBe("a");
    expect(pickTab(ids, "headings", "a")).toBe("a");
    expect(pickTab(ids, 3, "a")).toBe("a");
  });

  afterEach(() => localStorage.clear());

  it("is remembered on the device", () => {
    saveTab("sheeets.test.tab", "c");
    expect(loadTab("sheeets.test.tab", ids, "a")).toBe("c");
  });

  it("is the first where the device's storage cannot be read or written", () => {
    const get = Storage.prototype.getItem, set = Storage.prototype.setItem;
    Storage.prototype.getItem = () => { throw new Error("blocked"); };
    Storage.prototype.setItem = () => { throw new Error("blocked"); };
    try {
      expect(() => saveTab("sheeets.test.tab", "b")).not.toThrow();
      expect(loadTab("sheeets.test.tab", ids, "a")).toBe("a");
    } finally {
      Storage.prototype.getItem = get; Storage.prototype.setItem = set;
    }
  });
});

describe("the Settings page in tabs", () => {
  it("are the viewer first, then this device, signed-in devices and about", () => {
    expect(PAGE_TABS.map((t) => t.name)).toEqual(["Viewer", "This device", "Signed in", "About"]);
  });
});
