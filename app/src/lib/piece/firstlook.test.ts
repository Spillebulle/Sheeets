import { describe, expect, it } from "vitest";
import { printAddress } from "../desk";
import type { Marking, PageIndex } from "../marks";
import type { Markings } from "../markstore";
import { indexPath } from "../pages";
import { inForce, NOTHING, placeOf, printOf, viewOf, type AllPrefs } from "../prefs";
import type { Bookmark } from "../viewer";
import { itemsOf, plan, targetOf, type Deps, type Plan } from "./firstlook";
import { pageKey } from "./kept";

const ROOM = { width: 800, height: 1280 };
const staves = (page: number, from: number) => [0, 1].map((k) => [page, from + k, 1, 0.1 + k * 0.4, 0.5 + k * 0.4, 0.1, 0.15]) as PageIndex["boxes"];
const stamp = (id: string, measure: number, layer = "mine"): Marking => ({ id, layer, kind: "stamp", stamp: "breath", size: 1, colour: "#000", anchor: { surface: "score", version: "v1", measure, staff: 1, fx: 0.5, sy: 0.5 } });

/** A piece of two pages, two bars each, whole on the device, and everything that can be otherwise. */
function device() {
  const values = inForce(NOTHING, null, "p").values, print = printOf(values, placeOf(values, ROOM.width, ROOM.height)), listing = indexPath("v1", print);
  const w = {
    prefs: NOTHING as AllPrefs | null, mark: null as Bookmark | null, edits: null as ReturnType<Deps["edits"]>, room: ROOM, density: 1.5,
    answers: new Map<string, { stands: object; is: unknown }>([["/api/pieces/p", { stands: {}, is: { current_version_id: "v1" } }],
      [listing, { stands: {}, is: { pages: 2, width: 800, height: 1131, unit: 0.01, boxes: [...staves(1, 0), ...staves(2, 2)], numbers: [] } satisfies PageIndex }]]),
    ids: new Map([1, 2].map((n) => [pageKey("v1", printAddress(viewOf(print)), n), `id${n}`])),
    size: "1200x1697", drawn: [staves(0, 0), staves(0, 2)], asked: 0,
    marks: { known: true, loose: [] as unknown[], live: new Map<string, Marking>(), knows: () => true, unsure: () => false, mapsTo: () => ({}), recalled: async () => {} },
  };
  const deps: Deps = {
    read: async <T>(path: string) => { w.asked++; return (w.answers.get(path)?.is ?? null) as T | null; },
    stands: (path) => w.answers.get(path)?.stands ?? null,
    said: () => JSON.stringify([w.prefs, w.mark, w.edits]), prefs: () => w.prefs, bookmark: () => w.mark, edits: () => w.edits,
    kept: async () => ({ has: (k) => w.ids.has(k), idOf: (k) => w.ids.get(k) ?? null, spanOf: () => null }),
    marks: () => w.marks as unknown as Markings,
    glances: async (ids) => ids.map((id) => ({ page: id, aspect: 1131 / 800, sizes: [w.size], staves: { unit: 0.01, boxes: w.drawn[id === "id1" ? 0 : 1] } })),
    shape: async (path) => (w.answers.get(path)?.is ?? null) as { width: number; height: number } | null,
    room: () => w.room, density: () => w.density,
  };
  return { w, deps, listing };
}

const sheet = (n: number) => `/api/pieces/p/scan/${n}.png?width=2200`;
/** It has an original of three pages, the first of which is on the device. */
function original(w: ReturnType<typeof device>["w"], version: string | null = "v1") {
  w.answers.set("/api/pieces/p", { stands: {}, is: { current_version_id: version, scan_pages: 3 } });
  w.answers.set(sheet(1), { stands: {}, is: { width: 2200, height: 3300 } });
}

describe("the page a piece opens on, known before it is opened", () => {
  it("is its first page, or the one it was left on, at the size of the picture kept", async () => {
    const { w, deps } = device(), first = (await plan(deps, { piece: "p" }))!;
    expect(first.pages.map((p) => [p.page, p.id, p.picture.width, p.left])).toEqual([[1, "id1", 1200, 0]]);
    w.mark = { surface: "score", page: 2, bar: 3, hidden: [] };
    expect((await plan(deps, { piece: "p" }))!.pages[0].page).toBe(2);
  });

  it("is not told where anything of it is not certain: the piece opens as it did", async () => {
    const wrong: Record<string, (d: ReturnType<typeof device>) => void> = {
      "edits not sent": ({ w }) => { w.edits = { on: "v1", ops: [{}] as never }; },
      "left on its original, which is not here": ({ w }) => { original(w); w.mark = { surface: "scan", page: 2, bar: null, hidden: [] }; },
      "a bar that is on another page by now": ({ w }) => { w.mark = { surface: "score", page: 1, bar: 3, hidden: [] }; },
      "no settings known": ({ w }) => { w.prefs = null; },
      "a row in doubt": ({ w }) => { w.answers.delete("/api/pieces/p"); },
      "a page not drawn": ({ w }) => { w.ids.clear(); },
      "no picture of this size": ({ w }) => { w.size = "600x848"; },
      "markings not known": ({ w }) => { w.marks.known = false; },
      "a marking that lies loose": ({ w }) => { w.marks.loose.push({}); },
      "markings on a page whose staves are not those of the picture": ({ w }) => { w.marks.live.set("m", stamp("m", 0)); w.drawn[0] = staves(0, 1); },
    };
    for (const [why, make] of Object.entries(wrong)) { const d = device(); make(d); expect(await plan(d.deps, { piece: "p" }), why).toBeNull(); }
  });

  it("holds only as long as nothing it was made from was written anew, and says so without reading", async () => {
    const changes: Record<string, (d: ReturnType<typeof device>) => void> = {
      "another version": ({ w }) => { w.answers.get("/api/pieces/p")!.stands = {}; },
      "its pages listed anew": ({ w, listing }) => { w.answers.get(listing)!.stands = {}; },
      "the page drawn anew": ({ w }) => { for (const k of w.ids.keys()) w.ids.set(k, "other"); },
      "a setting": ({ w }) => { w.prefs = { ...NOTHING, common: { paper: "warm" } }; },
      "turned another page": ({ w }) => { w.mark = { surface: "score", page: 2, bar: null, hidden: [] }; },
      "an edit": ({ w }) => { w.edits = { on: "v1", ops: [{}] as never }; },
      "the screen turned": ({ w }) => { w.room = { width: 1280, height: 800 }; },
    };
    for (const [why, make] of Object.entries(changes)) {
      const d = device(), p = (await plan(d.deps, { piece: "p" }))!, asked = d.w.asked;
      expect(p.still(), why).toBe(true);
      make(d);
      expect([p.still(), d.w.asked], why).toEqual([false, asked]);
    }
  });

  it("has every marking on it as it is at that moment, also one put on since, and none of a layer that is hidden", async () => {
    const { w, deps } = device();
    w.mark = { surface: "score", page: 1, bar: null, hidden: ["off"] };
    const p = (await plan(deps, { piece: "p" }))!, on = (q: Plan) => itemsOf(q, w.marks as unknown as Markings)?.map((l) => l.map((i) => i.m.id));
    expect(on(p)).toEqual([[]]);
    for (const m of [stamp("here", 0), stamp("next page", 3), stamp("hidden", 1, "off")]) w.marks.live.set(m.id, m);
    expect(on(p)).toEqual([["here"]]);
    w.marks.loose.push({});
    expect(on(p)).toBeUndefined();
  });

  it("is the original's where it is left on that or not read yet, with what is written on it there, edits or not", async () => {
    for (const read of [true, false]) {
      const { w, deps } = device();
      original(w, read ? "v1" : null);
      if (read) { w.mark = { surface: "scan", page: 1, bar: null, hidden: [] }; w.edits = { on: "v1", ops: [{}] as never }; w.marks.loose.push({}); }
      w.marks.live.set("s", { ...stamp("s", 0), anchor: { surface: "scan", page: 1, x: 0.5, y: 0.2 } });
      w.marks.live.set("m", stamp("m", 0));
      const p = (await plan(deps, { piece: "p" }))!;
      expect([p.surface, p.pages.map((q) => [q.page, q.id, q.picture])]).toEqual(["scan", [[1, sheet(1), { width: 1200, height: 1800 }]]]);
      expect(itemsOf(p, w.marks as unknown as Markings)!.map((l) => l.map((i) => i.m.id))).toEqual([["s"]]);
      expect(p.still()).toBe(true);
      w.answers.get(sheet(1))!.stands = {};
      expect(p.still()).toBe(false);
    }
  });

  it("is the reading's where nothing says otherwise, though it has an original", async () => {
    const { w, deps } = device();
    original(w);
    expect((await plan(deps, { piece: "p" }))!.surface).toBe("score");
  });

  it("is asked for by the address of Play alone", () => {
    expect([targetOf("#/piece/a/play"), targetOf("#/play/l/3"), targetOf("#/play/l"), targetOf("#/piece/a/edit"), targetOf("#/")]).toEqual([{ piece: "a" }, { setlist: "l", entry: 3 }, { setlist: "l", entry: 0 }, null, null]);
  });
});
