import { describe, expect, it } from "vitest";
import type { Preview } from "../editor";
import { printAddress } from "../desk";
import { indexPath } from "../pages";
import { memoryStore, pageKey } from "../piece/kept";
import { NOTHING, viewOf } from "../prefs";
import { keepPages } from "./ahead";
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
});
