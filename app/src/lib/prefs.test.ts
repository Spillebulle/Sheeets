import { describe, expect, it } from "vitest";
import {
  allWords, BUILT_IN, CHOICES, clean, headPlaced, headRows, inForce, inheritAll, KEYS, levelOf, levelRows, ownWords, presetValues, printOf, resolve,
  rowAt, shadowOf, sourceOf, surroundOf, withLevel, withValue, withValues, type AllPrefs, type Key, type Scope,
} from "./prefs";
import { keptPrefs, loadPrefs, savePrefs, type Keeper } from "./prefstore";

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

describe("what a row says about where its value comes from", () => {
  // Common sets the paper; the set list sets the paper and the card; the
  // march sets the paper and the fit.  Nothing sets the animation.
  const all: AllPrefs = {
    common: { paper: "warm" },
    setlists: { gig: { paper: "night", card: false } },
    pieces: { march: { paper: "white", fit: "width" } },
  };
  const says = (scope: Scope, key: Key, context = {}) => sourceOf(scope.level, rowAt(all, scope, key, context));
  const common: Scope = { level: "common" }, gig: Scope = { level: "setlist", id: "gig" };
  const march: Scope = { level: "piece", id: "march" }, waltz: Scope = { level: "piece", id: "waltz" };

  it("at common is a value chosen or the built-in one, and offers nothing to inherit", () => {
    expect(says(common, "paper")).toEqual({ here: true, says: "Chosen", inherit: null });
    expect(says(common, "animation")).toEqual({ here: false, says: "Built-in", inherit: null });
  });

  it("at a set list is set for it, or from common, whether or not common sets it", () => {
    expect(says(gig, "paper")).toEqual({ here: true, says: "Set for this set list", inherit: "Inherit from common" });
    expect(says(gig, "fit")).toEqual({ here: false, says: "From common", inherit: null });
    expect(says(gig, "animation")).toEqual({ here: false, says: "From common", inherit: null });
  });

  it("at a piece names the set list it is played in, and common outside it", () => {
    expect(says(march, "paper", { setlist: "gig" })).toEqual({ here: true, says: "Set for this piece", inherit: "Inherit from the set list" });
    expect(says(march, "paper")).toEqual({ here: true, says: "Set for this piece", inherit: "Inherit from common" });
    // the set list does not set the fit, so the march would take it from common
    expect(says(march, "fit", { setlist: "gig" })).toEqual({ here: true, says: "Set for this piece", inherit: "Inherit from common" });
    expect(says(waltz, "card", { setlist: "gig" })).toEqual({ here: false, says: "From the set list", inherit: null });
    expect(says(waltz, "card")).toEqual({ here: false, says: "From common", inherit: null });
    expect(says(waltz, "animation", { setlist: "gig" })).toEqual({ here: false, says: "From common", inherit: null });
  });

  it("says when a more specific level hides what is being set", () => {
    expect(shadowOf(rowAt(all, gig, "paper", { piece: "march" }).shadowed)).toBe("Not in force now: this piece has its own.");
    expect(shadowOf(rowAt(all, common, "card", { setlist: "gig", piece: "waltz" }).shadowed)).toBe("Not in force now: this set list has its own.");
    expect(shadowOf(rowAt(all, common, "animation", { setlist: "gig" }).shadowed)).toBeNull();
  });

  it("inherits at a piece by taking the piece's value away, and then shows the set list's", () => {
    const after = withLevel(all, march, withValues(levelOf(all, march), { paper: undefined }));
    expect(after.pieces.march).toEqual({ fit: "width" });
    expect(rowAt(after, march, "paper", { setlist: "gig" }).value).toBe("night");
    expect(says(march, "paper", { setlist: "gig" }).inherit).toBe("Inherit from the set list");
    expect(sourceOf("piece", rowAt(after, march, "paper", { setlist: "gig" })).says).toBe("From the set list");
    expect(rowAt(after, march, "paper").value).toBe("warm");
    expect(after.setlists).toBe(all.setlists);
  });

  it("inherits at a set list by taking the set list's value away, and then shows common's", () => {
    const after = withLevel(all, gig, withValues(levelOf(all, gig), { card: undefined }));
    expect(after.setlists.gig).toEqual({ paper: "night" });
    expect(sourceOf("setlist", rowAt(after, gig, "card"))).toEqual({ here: false, says: "From common", inherit: null });
    expect(rowAt(after, gig, "card").value).toBe(true);
    expect(after.common).toBe(all.common);
  });

  it("inherits everything at once, and says where it will all come from", () => {
    const set = levelOf(all, march);
    expect(withValues(set, inheritAll(set))).toEqual({});
    expect(withLevel(all, march, withValues(set, inheritAll(set))).pieces).toEqual({});
    const rows = levelRows(all, march, { setlist: "gig" });
    expect(ownWords("piece", rows)).toEqual({ count: 2, says: "2 settings set for this piece.", inherit: "Inherit all from the set list and common" });
    expect(ownWords("piece", levelRows(all, march))).toMatchObject({ inherit: "Inherit all from common" });
    expect(ownWords("setlist", levelRows(all, gig))).toEqual({ count: 2, says: "2 settings set for this set list.", inherit: "Inherit all from common" });
    expect(ownWords("piece", levelRows(all, waltz, { setlist: "gig" })))
      .toEqual({ count: 0, says: "Nothing is set for this piece: every setting comes from the set list or common.", inherit: null });
    expect(ownWords("piece", levelRows(all, waltz))).toMatchObject({ says: "Nothing is set for this piece: every setting comes from common." });
    expect(ownWords("setlist", levelRows(all, { level: "setlist", id: "none" })))
      .toEqual({ count: 0, says: "Nothing is set for this set list: every setting comes from common.", inherit: null });
    const one = { ...all, pieces: { march: { fit: "width" as const } } };
    // one setting has its own button on its row, and needs no second
    expect(ownWords("piece", levelRows(one, march, { setlist: "gig" }))).toEqual({ count: 1, says: "1 setting set for this piece.", inherit: null });
    expect(ownWords("common", levelRows(all, common)).inherit).toBeNull();
  });

  it("are worked out for every row at once, the same as one row at a time", () => {
    for (const [scope, context] of [[common, { setlist: "gig", piece: "march" }], [gig, { piece: "march" }], [march, { setlist: "gig" }], [waltz, {}]] as const) {
      const rows = levelRows(all, scope, context);
      for (const key of KEYS) expect(rows[key]).toEqual(rowAt(all, scope, key, context));
    }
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
    expect(size({ profile: "screen", print: 140 })).toBe("s1500x2400");
    expect(size({ profile: "window" }, { width: 800, height: 1240 })).toBe("s2100x3250");
    expect(printOf({ ...A4, profile: "screen" }, { width: 1900, height: 900 }, null)).toBe("page?instruments=lines");     // a computer
  });

  it("a shape chosen when large print was a shape of its own is still that", () => {
    expect(clean({ profile: "large" })).toEqual({ profile: "page", print: 140 });
    expect(clean({ profile: "screenlarge" })).toEqual({ profile: "screen", print: 140 });
  });

  it("names what is left off in one order, and where a movement starts", () => {
    expect(printOf({ ...A4, showComposer: false, showTitle: false })).toBe("page?hide=composer,title&instruments=lines");
    expect(printOf({ ...A4, showPart: false, movements: "page", print: 140 })).toBe("large?hide=part&movements=page");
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

  // (chosen and the app killed before the server had answered: the next start took the server's and it was gone)
  it("are among what waits from the moment they are chosen until the server has them", async () => {
    const k = keeper(), unsent = () => JSON.parse(k.get("sheeets.viewerprefs.unsent") ?? "{}"), none = { common: {}, setlists: {}, pieces: {} };
    const going: (() => void)[] = [];
    const slow = { put: () => new Promise<unknown>((r) => { going.push(() => r({})); }) };
    const first = savePrefs(slow as never, none, { level: "common" }, { paper: "warm" }, k);
    expect(unsent()).toEqual({ common: { paper: "warm" } });
    const second = savePrefs(slow as never, none, { level: "common" }, { paper: "night" }, k);
    const tick = () => new Promise((r) => setTimeout(r, 0));
    await tick(); going[0](); await first;
    expect(unsent()).toEqual({ common: { paper: "night" } });
    await tick(); going[1](); await second;
    expect(unsent()).toEqual({});
    const no = Object.assign(new Error("no"), { status: 422 });
    await expect(savePrefs({ put: () => Promise.reject(no) } as never, none, { level: "common" }, { paper: "warm" }, k)).rejects.toThrow("no");
    expect(unsent()).toEqual({});
  });

  it("one chosen while those that waited are sent is not lost with them", async () => {
    const k = keeper(), none = { common: {}, setlists: {}, pieces: {} };
    await savePrefs({ put: gone } as never, none, { level: "common" }, { paper: "warm" }, k);
    let go = () => {};
    const held = new Promise<void>((r) => { go = r; }), got: string[] = [];
    const asked = loadPrefs({ get: async () => none, put: async (path: string) => { await held; got.push(path); return {}; } } as never, k);
    await new Promise((r) => setTimeout(r, 0));
    await savePrefs({ put: gone } as never, none, { level: "piece", id: "p" }, { paper: "night" }, k);
    go(); await asked;
    expect(got).toEqual(["/api/viewer-settings/common", "/api/viewer-settings/piece/p"]);
    expect(k.get("sheeets.viewerprefs.unsent")).toBe("{}");
  });

  it("are at hand before the server is asked, with what was changed here since", async () => {
    const k = keeper();
    expect(keptPrefs(k)).toBeNull();
    await loadPrefs({ get: async () => ({ common: { paper: "warm" }, setlists: {}, pieces: {} }), put: gone } as never, k);
    await savePrefs({ put: gone } as never, keptPrefs(k)!, { level: "piece", id: "p" }, { paper: "night" }, k);
    expect(keptPrefs(k)).toEqual({ common: { paper: "warm" }, setlists: {}, pieces: { p: { paper: "night" } } });
  });

  it("chosen while the server's were on their way are not undone by them", async () => {
    const k = keeper(), server = { common: { paper: "warm" } as Record<string, unknown>, setlists: {}, pieces: {} };
    let go = () => {};
    const slow = { hold: new Promise<void>((r) => { go = r; }) as Promise<void> | null };
    const api = { get: async () => { const was = structuredClone(server); if (slow.hold) await slow.hold; return was; },
      put: async (_: string, set: Record<string, unknown>) => { server.common = set; return {}; } };
    const asked = loadPrefs(api as never, k);
    await new Promise((r) => setTimeout(r, 0));
    await savePrefs(api as never, { common: { paper: "warm" }, setlists: {}, pieces: {} }, { level: "common" }, { paper: "night" }, k);
    slow.hold = null; go();
    expect((await asked).common).toEqual({ paper: "night" });
    expect(keptPrefs(k)?.common).toEqual({ paper: "night" });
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

describe("choosing the built-in value at common (owner, 2026-12-07)", () => {
  // "I changed the print size from normal to large, then back. Somehow this
  // now shows the setting as Chosen when it's on the default."  The second
  // choice was stored, so the row counted as set.  At common the built-in
  // value and no value are the same thing, and are kept as no value.
  const common: Scope = { level: "common" }, piece: Scope = { level: "piece", id: "p" };

  it("is not kept: the setting goes back to being the built-in one", () => {
    const large = withValues({}, { print: 140 }, "common");
    expect(large).toEqual({ print: 140 });
    expect(withValues(large, { print: BUILT_IN.print }, "common")).toEqual({});
    expect(withValues({ paper: "warm" }, { paper: "white", fit: "width" }, "common")).toEqual({ fit: "width" });
  });

  it("is kept at a set list or a piece, where it is a decision to differ from what is above", () => {
    expect(withValues({}, { print: BUILT_IN.print }, "piece")).toEqual({ print: BUILT_IN.print });
    expect(withValues({}, { print: BUILT_IN.print }, "setlist")).toEqual({ print: BUILT_IN.print });
  });

  it("reads Built-in at common even where the value was stored before this was so", () => {
    const all: AllPrefs = { common: { print: 100, paper: "warm" }, setlists: {}, pieces: {} };
    expect(sourceOf("common", rowAt(all, common, "print"))).toEqual({ here: false, says: "Built-in", inherit: null });
    expect(sourceOf("common", rowAt(all, common, "paper")).says).toBe("Chosen");
    expect(ownWords("common", levelRows(all, common)).count).toBe(1);
  });

  it("does not make a piece's own value count as inherited", () => {
    const all: AllPrefs = { common: {}, setlists: {}, pieces: { p: { print: 100 } } };
    expect(sourceOf("piece", rowAt(all, piece, "print")).says).toBe("Set for this piece");
  });
});

describe("print size, in steps of five per cent", () => {
  const own = { width: 800, height: 1280 };
  const width = (print: number, set: object = {}) => printOf({ ...A4, profile: "screen", print, ...set }, undefined, own).split("?")[0];

  it("is 100 built in, and what was called normal and large are 100 and 140", () => {
    expect(BUILT_IN.print).toBe(100);
    expect(clean({ print: "normal" })).toEqual({ print: 100 });
    expect(clean({ print: "large" })).toEqual({ print: 140 });
    expect(clean({ profile: "large" })).toEqual({ profile: "page", print: 140 });
    expect(clean({ print: 105 })).toEqual({ print: 105 });
    expect(clean({ print: 102 })).toEqual({});            // not a step
    expect(clean({ print: 70 })).toEqual({});             // below the smallest
    expect(clean({ print: 205 })).toEqual({});
  });

  it("asks for a page as wide as the print is small, so the pages kept for 100 and 140 are still the ones used", () => {
    expect(width(100)).toBe("s2100x3350");
    expect(width(140)).toBe("s1500x2400");
    expect(width(105)).toBe("s2000x3200");
    expect(width(75)).toBe("s2800x4450");
    expect(width(200)).toBe("s1050x1650");
    expect(printOf({ ...A4, print: 140 })).toBe("large?instruments=lines");
    expect(printOf({ ...A4, print: 120 })).toBe("s1750x2450?instruments=lines");
    expect(printOf({ ...A4, profile: "wide", print: 100 })).toBe("wide?instruments=lines");
  });

  it("is a bounded number of prints: one a step", () => {
    const names = new Set<string>();
    for (let print = 75; print <= 200; print += 5) names.add(printOf({ ...A4, profile: "screen", print }, undefined, own));
    expect(names.size).toBe(26);
  });

  it("has CHOICES that say the range", () => {
    expect(CHOICES.print).toEqual([75, 200]);
  });
});
