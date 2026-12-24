import { describe, expect, it } from "vitest";
import type { Preview } from "../editor";
import { printAddress } from "../desk";
import { indexPath } from "../pages";
import { memoryStore, pageKey } from "../piece/kept";
import { BUILT_IN, NOTHING, standSize, viewOf } from "../prefs";
import { keepPages, readyPieces } from "./ahead";
import { printsOf } from "./keep";

const SHAPE = { width: 800, height: 1280 };
const print = printsOf("a", NOTHING, [], [SHAPE])[0];
const key = (version: string, page: number) => pageKey(version, printAddress(viewOf(print)), page);

/** Two pieces, `a` of three pages and `b` of four; `b` is in a set list. */
function library() {
  const answers = new Map<string, unknown>([
    ["/api/pieces", [{ id: "a", current_version_id: "va" }, { id: "b", current_version_id: "vb" }, { id: "c", current_version_id: null }]],
    ["/api/setlists", [{ id: "L", name: "Friday", items: [{ id: "e", piece_id: "b", note: "" }] }]],
    [indexPath("va", print), { pages: 3, starts: [], drawn: "d1", by: "15.9" }], [indexPath("vb", print), { pages: 4, starts: [], drawn: "d1", by: "15.9" }],
  ]);
  const facts = new Map<string, unknown>(), asked: string[] = [];
  const local = { atHand: async (path: string) => (answers.has(path) ? new Response(JSON.stringify(answers.get(path))) : null),
    fact: async (n: string) => facts.get(n), setFact: async (n: string, v: unknown) => { facts.set(n, v); } } as never;
  const desk = { ahead: async (version: string, _view: unknown, page: number) => { asked.push(`${version}/${page}`); return JSON.stringify({ page, svg: `<svg of="${version}"/>` }); } };
  return { answers, asked, local, desk };
}

describe("the library's pages kept before anybody has opened them", () => {
  it("the first two of every piece first, set lists before the rest, each once", async () => {
    const { asked, local, desk } = library(), kept = memoryStore();
    const got = await keepPages(desk, local, kept, NOTHING, SHAPE, () => false);
    expect(asked).toEqual(["vb/1", "vb/2", "va/1", "va/2", "vb/3", "vb/4", "va/3"]);
    expect(got).toEqual({ pages: 7, asked: 7, full: false });
    expect(((await kept.get(key("vb", 3))) as Preview).svg).toBe(`<svg of="vb"/>`);        // under the name the drawing asks for
    asked.length = 0;
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false);
    expect(asked).toEqual([]);
  });
  it("waits its turn before every page, and stops when told", async () => {
    const { asked, local, desk } = library();
    let turns = 0;
    await keepPages(desk, local, memoryStore(), NOTHING, SHAPE, () => turns > 2, async () => { turns++; });
    expect([turns, asked.length]).toEqual([3, 2]);
  });
  it("stops where there is no room, and lets nothing somebody read go", async () => {
    const { local, desk } = library(), kept = memoryStore(200);
    await kept.put("read|p|1", { svg: "x".repeat(100) } as Preview);
    expect((await keepPages(desk, local, kept, NOTHING, SHAPE, () => false)).full).toBe(true);
    expect(kept.has("read|p|1")).toBe(true);
  });
  it("draws a piece's again where its pages are drawn another way now, also when the index was doubtful in between", async () => {
    const { answers, asked, local, desk } = library(), kept = memoryStore();
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false);
    await kept.get(key("va", 1));                              // somebody has read it
    asked.length = 0;
    const index = answers.get(indexPath("va", print)) as object;
    answers.delete(indexPath("va", print));
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false);
    expect([asked, kept.has(key("va", 2))]).toEqual([[], true]);
    answers.set(indexPath("va", print), { ...index, drawn: "d2" });
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false);
    expect(asked).toEqual(["va/1", "va/2", "va/3"]);
  });
  it("lets go of the unread pages of a version that is not the current one any more", async () => {
    const { answers, asked, local, desk } = library(), kept = memoryStore();
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false);
    await kept.get(key("va", 1));
    answers.set("/api/pieces", [{ id: "a", current_version_id: "va2" }, { id: "b", current_version_id: "vb" }]);
    answers.set(indexPath("va2", print), { pages: 1, starts: [], drawn: "d1" });
    asked.length = 0;
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false);
    expect([kept.has(key("va", 1)), kept.has(key("va", 2)), asked]).toEqual([true, false, ["va2/1"]]);
  });
  it("a piece the server cannot draw keeps the others from nothing", async () => {
    const { asked, local, desk } = library();
    const some = { ahead: async (v: string, w: never, p: number) => { if (v === "vb") throw Object.assign(new Error("no"), { status: 500 }); return desk.ahead(v, w, p); } };
    await keepPages(some as never, local, memoryStore(), NOTHING, SHAPE, () => false);
    expect(asked).toEqual(["va/1", "va/2", "va/3"]);
  });
  it("makes each page's picture once, at the width it is shown, set lists first, and lets those of pages gone go", async () => {
    const { local, desk } = library(), kept = memoryStore(), made: string[] = [], tidied: number[] = [], widths = new Set<number>();
    const glancing = { by: "g1", made: async (key: string, _: string, width: (aspect: number) => number) => { made.push(key); widths.add(width(1.6)); return true; }, tidy: async (ids: string[]) => { tidied.push(ids.length); } };
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false, async () => {}, glancing);
    expect(made).toEqual([key("vb", 1), key("vb", 2), key("va", 1), key("va", 2), key("vb", 3), key("vb", 4), key("va", 3)]);
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false, async () => {}, glancing);
    expect([made.length, tidied, widths]).toEqual([7, [0, 7], new Set([standSize(BUILT_IN, 1.6, SHAPE, false).width])]);
    await keepPages(desk, local, kept, NOTHING, SHAPE, () => false, async () => {}, { ...glancing, by: "g2" });     // drawn by other code
    expect(made).toHaveLength(14);
  });
  it("makes the pictures of pages already here before it asks the server for any", async () => {
    const { local, desk } = library(), kept = memoryStore(), order: string[] = [];
    const glancing = { by: "g1", made: async (k: string) => { order.push(k); return true; }, tidy: async () => {} };
    await kept.putText(key("va", 1), "{}", {});
    const asks = { ahead: async (v: string, view: never, page: number) => { order.push(`${v}/${page}`); return desk.ahead(v, view, page); } };
    await keepPages(asks as never, local, kept, NOTHING, SHAPE, () => false, async () => {}, glancing);
    expect(order[0]).toBe(key("va", 1));
    expect(order[1]).toBe("vb/1");
  });
  it("a set list on the screen: every piece's first page, then the rest, and only what is lacking", async () => {
    const { answers, asked, local, desk } = library(), kept = memoryStore(), made: string[] = [];
    answers.set("/api/pieces/a", { id: "a", current_version_id: "va" }); answers.set("/api/pieces/b", { id: "b", current_version_id: "vb" });
    const go = () => readyPieces(desk, local, kept, NOTHING, SHAPE, ["b", "a", "b"], () => false, async () => {}, { by: "g1", made: async (k) => { made.push(k); return true; }, tidy: async () => {} });
    expect(await go()).toBe(7);
    expect(asked).toEqual(["vb/1", "va/1", "vb/2", "vb/3", "vb/4", "va/2", "va/3"]);
    expect([await go(), made.length]).toEqual([0, 7]);
  });
});
