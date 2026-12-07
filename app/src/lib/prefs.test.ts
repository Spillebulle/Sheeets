import { describe, expect, it } from "vitest";
import {
  allWords, BUILT_IN, CHOICES, clean, headPlaced, headRows, inForce, KEYS, levelOf, presetValues, printOf, resolve, rowAt, surroundOf, withLevel,
  withValue, withValues, type AllPrefs,
} from "./prefs";
import { loadPrefs, savePrefs, type Keeper } from "./prefstore";

const A4 = { ...BUILT_IN, profile: "page" as const };

describe("the three levels", () => {
  it("give the built-in value where nothing is set, and say so", () => {
    const { values, from } = resolve({});
    expect(values).toEqual(BUILT_IN);
    expect(new Set(Object.values(from))).toEqual(new Set(["built-in"]));
  });

  it("are decided setting by setting: the piece, then the set list, then common", () => {
    const { values, from } = resolve(
      { paper: "warm", animation: "slide", two: false },
      { paper: "night", card: false },
      { paper: "white" });
    expect(values.paper).toBe("white");
    expect(from.paper).toBe("piece");
    expect(values.card).toBe(false);
    expect(from.card).toBe("setlist");
    expect(values.animation).toBe("slide");
    expect(from.animation).toBe("common");
    expect(values.two).toBe(false);          // false is a value, not "unset"
    expect(from.two).toBe("common");
    expect(from.fit).toBe("built-in");
  });

  it("inherit again when a level's setting is taken away, and only that one", () => {
    const piece = withValue(withValue({}, "paper", "night"), "part", 40);
    const back = withValue(piece, "paper", undefined);
    expect(back).toEqual({ part: 40 });
    expect(resolve({ paper: "warm" }, null, back).values.paper).toBe("warm");
    expect(piece).toEqual({ paper: "night", part: 40 });     // the level given was not changed
  });

  it("leave out what is not a setting or not one of its values", () => {
    expect(clean({ paper: "sepia", part: 20, snap: "yes", surroundColour: "red", nonsense: 1, animation: "fade", part2: 3 }))
      .toEqual({ animation: "fade" });
    expect(clean({ part: 45, snap: false, surroundColour: "#1a2B3c", two: false })).toEqual({ part: 45, snap: false, surroundColour: "#1a2B3c", two: false });
    expect(clean(null)).toEqual({});
    // a value that is not one is inherited, not obeyed
    expect(resolve({ paper: "warm" }, { paper: "sepia" as never }).values.paper).toBe("warm");
  });

  it("have a built-in value for every setting, and it is one of the setting's values", () => {
    expect(Object.keys(BUILT_IN).sort()).toEqual([...KEYS].sort());
    expect(clean(BUILT_IN)).toEqual(BUILT_IN);
    expect(Object.keys(CHOICES)).toEqual(KEYS);
  });
});

describe("everything the server keeps", () => {
  const all: AllPrefs = {
    common: { paper: "warm", animation: "slide" },
    setlists: { gig: { paper: "night", card: false } },
    pieces: { march: { paper: "white" } },
  };

  it("is in force per piece, in a set list or alone", () => {
    expect(inForce(all, "gig", "march").values.paper).toBe("white");
    expect(inForce(all, "gig", "waltz").values.paper).toBe("night");
    expect(inForce(all, null, "waltz").values.paper).toBe("warm");
    expect(inForce(all, "gig", "march").values.card).toBe(false);
    expect(inForce(all, null, "march").values.card).toBe(true);    // the set list's settings are for the set list
  });

  it("has a level set and emptied without touching the others", () => {
    const more = withLevel(all, { level: "piece", id: "waltz" }, { fit: "width" });
    expect(levelOf(more, { level: "piece", id: "waltz" })).toEqual({ fit: "width" });
    expect(more.pieces.march).toBe(all.pieces.march);
    const less = withLevel(more, { level: "piece", id: "waltz" }, {});
    expect("waltz" in less.pieces).toBe(false);
    expect(levelOf(less, { level: "setlist", id: "none" })).toEqual({});
    expect(withLevel(all, { level: "common" }, {}).common).toEqual({});
  });

  it("says for a row what is in force at its level, whether it is set there, and what it would be otherwise", () => {
    // the piece's own
    expect(rowAt(all, { level: "piece", id: "march" }, "paper", { setlist: "gig" }))
      .toEqual({ value: "white", here: true, otherwise: "setlist", shadowed: null });
    expect(rowAt(all, { level: "piece", id: "march" }, "paper"))
      .toEqual({ value: "white", here: true, otherwise: "common", shadowed: null });
    // a piece with nothing of its own, in the set list and out of it
    expect(rowAt(all, { level: "piece", id: "waltz" }, "paper", { setlist: "gig" }))
      .toEqual({ value: "night", here: false, otherwise: "setlist", shadowed: null });
    expect(rowAt(all, { level: "piece", id: "waltz" }, "fit")).toEqual({ value: "page", here: false, otherwise: "built-in", shadowed: null });
    // the set list's level does not show the piece's value, and says the piece hides it
    expect(rowAt(all, { level: "setlist", id: "gig" }, "paper", { piece: "march" }))
      .toEqual({ value: "night", here: true, otherwise: "common", shadowed: "piece" });
    // common, edited while a set list with its own is being played
    expect(rowAt(all, { level: "common" }, "card", { setlist: "gig", piece: "waltz" }))
      .toEqual({ value: true, here: false, otherwise: "built-in", shadowed: "setlist" });
    expect(rowAt(all, { level: "common" }, "animation", { setlist: "gig", piece: "waltz" }).shadowed).toBeNull();
  });
});

it("the colour round the page is black, the paper's, one chosen, or the app's own", () => {
  expect(surroundOf({ surround: "theme", surroundColour: "#123456", paper: "warm" })).toBeNull();
  expect(surroundOf({ surround: "black", surroundColour: "#123456", paper: "warm" })).toBe("#000000");
  expect(surroundOf({ surround: "paper", surroundColour: "#123456", paper: "warm" })).toBe("#F4ECD8");
  expect(surroundOf({ surround: "custom", surroundColour: "#123456", paper: "warm" })).toBe("#123456");
});

describe("how the engraving is asked for", () => {
  it("is the page size alone where nothing is left off, so those pages are shared", () => {
    expect(printOf(A4)).toBe("page?instruments=lines");
    expect(printOf({ ...A4, profile: "wide" })).toBe("wide?instruments=lines");
  });

  it("the paper is a tablet's whole screen, upright, however it is held; only Dynamic follows the window", () => {
    const own = { width: 800, height: 1280 }, size = (set: object, place?: object) => printOf({ ...A4, ...set }, place as never, own).split("?")[0];
    for (const place of [{ width: 800, height: 1240 }, { width: 636, height: 800 }]) {
      expect(size({ profile: "screen" }, place)).toBe("s2100x3350");
      expect(size({ profile: BUILT_IN.profile }, place)).toBe("s2100x3350");      // 10:16, on a computer too
      expect(size({ profile: "page" }, place)).toBe("page");
      expect(size({ profile: "9x16" }, place)).toBe("s2100x3700");
    }
    expect(size({ profile: "screen", print: "large" })).toBe("s1500x2400");
    expect(size({ profile: "window" }, { width: 800, height: 1240 })).toBe("s2100x3250");
    expect(printOf({ ...A4, profile: "screen" }, { width: 1900, height: 900 }, null)).toBe("page?instruments=lines");     // a computer
  });

  it("a shape chosen when large print was a shape of its own is still that", () => {
    expect(clean({ profile: "large" })).toEqual({ profile: "page", print: "large" });
    expect(clean({ profile: "screenlarge" })).toEqual({ profile: "screen", print: "large" });
  });

  it("names what is left off in one order, and where a movement starts", () => {
    expect(printOf({ ...A4, showComposer: false, showTitle: false })).toBe("page?hide=composer,title&instruments=lines");
    expect(printOf({ ...A4, showPart: false, movements: "page", print: "large" })).toBe("large?hide=part&movements=page");
    expect(printOf({ ...A4, movements: "run" })).toBe("page?movements=run&instruments=lines");
  });

  it("names where each text of the head is put, and nothing for a text left as printed", () => {
    expect(printOf({ ...A4, atTitle: "left", sizeComposer: "small" })).toBe("page?head=title.l.p.n,composer.p.p.s&instruments=lines");
    expect(printOf({ ...A4, showPart: false, rowPart: "1", atPart: "centre", sizePart: "large" })).toBe("page?hide=part&head=part.c.1.l");
    expect(printOf({ ...A4, ...presetValues("printed") })).toBe("page?instruments=lines");
    expect(printOf({ ...A4, ...presetValues("compact") })).toBe(
      "page?head=title.c.1.s,subtitle.c.1.s,composer.r.1.s,arranger.r.1.s,part.l.1.s,movement.c.1.s&instruments=lines");
  });

  it("names the kinds of words left off, and the side the others stand on", () => {
    expect(printOf({ ...A4, ...allWords(false) })).toBe("page?hide=expression,instrument,tempo&instruments=lines");
    expect(printOf({ ...A4, ...allWords(false), ...allWords(true) })).toBe("page?instruments=lines");
    expect(printOf({ ...A4, showTempo: false, showTitle: false, texts: "above" })).toBe("page?hide=tempo,title&texts=above&instruments=lines");
    // a kind of words is not a text of the head: it has no place there
    expect(headRows({ ...BUILT_IN, showTempo: false })).toEqual(headRows(BUILT_IN));
  });

  it("asks for several instruments under each other, and for one line with the address from before", () => {
    expect(BUILT_IN.instruments).toBe("lines");
    expect(printOf({ ...A4, instruments: "comma" })).toBe("page");
    expect(printOf({ ...A4, showPart: false })).toBe("page?hide=part");
  });

  it("draws a multi-bar rest as a bar with its number, and asks for the rest signs by name", () => {
    expect(BUILT_IN.restStyle).toBe("bar");
    expect(printOf({ ...A4, instruments: "comma" })).toBe("page");
    expect(printOf({ ...A4, instruments: "comma", restStyle: "signs" })).toBe("page?reststyle=signs");
    expect(printOf({ ...A4, rests: "joined", restStyle: "signs" })).toBe("page?instruments=lines&rests=joined&reststyle=signs");
  });

  it("is the address of the index", async () => {
    // (the address of a page the server drew went with the stand's pictures, Task 9)
    const { indexPath } = await import("./pages");
    expect(indexPath("v1", "page")).toBe("/api/versions/v1/view/page");
    expect(indexPath("v1", "large?hide=part&movements=page")).toBe("/api/versions/v1/view/large?hide=part&movements=page");
  });
});

describe("the head of the first page, as the preview lays it out", () => {
  const kinds = (rows: ReturnType<typeof headRows>) => rows.map((row) => row.map((i) => `${i.kind}:${i.at}`));

  it("is the usual arrangement where nothing is placed", () => {
    expect(headPlaced(BUILT_IN)).toBe(false);
    expect(kinds(headRows(BUILT_IN))).toEqual([["title:centre"],
      ["subtitle:centre", "composer:right", "arranger:right", "part:left", "movement:centre"]]);
  });

  it("moves a text to the line and the column asked, and sizes it", () => {
    const prefs = { ...BUILT_IN, atPart: "right" as const, rowPart: "1" as const, sizeTitle: "small" as const, showArranger: false };
    expect(headPlaced(prefs)).toBe(true);
    const rows = headRows(prefs);
    expect(kinds(rows)).toEqual([["title:centre", "part:right"], ["subtitle:centre", "composer:right", "movement:centre"]]);
    expect(rows[0][0].lines).toBeCloseTo(1.4 * 0.75);
  });

  it("is one line with Compact, and a preset is taken off a level again setting by setting", () => {
    expect(headRows({ ...BUILT_IN, ...presetValues("compact") })).toHaveLength(1);
    const level = withValues({ paper: "warm" }, presetValues("classic"));
    expect(Object.keys(level)).toHaveLength(19);
    expect(withValues(level, { atTitle: undefined, paper: undefined })).not.toHaveProperty("atTitle");
  });
});

describe("the settings kept on this device for when the server is away", () => {
  function keeper(): Keeper & { held: Map<string, string> } {
    const held = new Map<string, string>();
    return { held, get: (k) => held.get(k) ?? null, set: (k, v) => { held.set(k, v); } };
  }
  const gone = () => Promise.reject(Object.assign(new Error("offline"), { status: 0 }));

  it("are the server's when it answers, with anything that is not a setting left out", async () => {
    const api = { get: async () => ({ common: { paper: "warm", junk: 1 }, setlists: { a: {} }, pieces: { p: { part: 40 } } }), put: async () => ({}) };
    expect(await loadPrefs(api as never, keeper())).toEqual({ common: { paper: "warm" }, setlists: {}, pieces: { p: { part: 40 } } });
  });

  it("are the last ones seen when it does not, with what was changed here laid over them", async () => {
    const k = keeper();
    const up = { get: async () => ({ common: { paper: "warm" }, setlists: {}, pieces: {} }), put: async () => ({}) };
    const all = await loadPrefs(up as never, k);
    const down = { get: gone, put: gone };
    const done = await savePrefs(down as never, all, { level: "piece", id: "p" }, { paper: "night" }, k);
    expect(done.sent).toBe(false);
    expect(done.all.pieces.p).toEqual({ paper: "night" });
    expect(await loadPrefs(down as never, k)).toEqual({ common: { paper: "warm" }, setlists: {}, pieces: { p: { paper: "night" } } });
  });

  it("send what waited as soon as the server answers, once", async () => {
    const k = keeper();
    const down = { get: gone, put: gone };
    await savePrefs(down as never, { common: {}, setlists: {}, pieces: {} }, { level: "common" }, { animation: "fade" }, k);
    const sent: [string, unknown][] = [];
    const up = { get: async () => ({ common: { animation: "fade" }, setlists: {}, pieces: {} }),
                 put: async (path: string, body: unknown) => { sent.push([path, body]); return {}; } };
    expect((await loadPrefs(up as never, k)).common).toEqual({ animation: "fade" });
    await loadPrefs(up as never, k);
    expect(sent).toEqual([["/api/viewer-settings/common", { animation: "fade" }]]);
  });

  it("give up a level the server refuses, and say so to the one who set it", async () => {
    const k = keeper();
    const refuses = { put: () => Promise.reject(Object.assign(new Error("There is no such piece."), { status: 404 })) };
    const all = { common: {}, setlists: {}, pieces: {} };
    const got: unknown[] = [];
    const slow = { put: async (_: string, set: { paper?: string }) => { await new Promise((r) => setTimeout(r, set.paper === "warm" ? 20 : 0)); got.push(set); return {}; } };
    await Promise.all([savePrefs(slow as never, all, { level: "common" }, { paper: "warm" }, keeper()), savePrefs(slow as never, all, { level: "common" }, { paper: "white" }, keeper())]);
    expect(got).toEqual([{ paper: "warm" }, { paper: "white" }]);      // in the order they were chosen

    await expect(savePrefs(refuses as never, all, { level: "piece", id: "gone" }, { paper: "night" }, k)).rejects.toThrow("no such piece");
    expect(JSON.parse(k.held.get("sheeets.viewerprefs")!)).toEqual(all);
  });
});
