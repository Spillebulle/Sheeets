// @vitest-environment node
import { expect, it } from "vitest";
import { begin } from "./begin";
import { guarded, type Guarded } from "./guard";
import { memorySafe, type Safe } from "./safe";
import { memoryShelf, type Shelf } from "./shelf";

const row = { size: 1, at: 5 }, kept = { type: "application/json", pages: null, packed: false, body: new TextEncoder().encode("[1]").buffer as ArrayBuffer };
const dead = (): Shelf => new Proxy({} as Shelf, { get: (_, name) => (name === "then" ? undefined : async () => { throw new Error("A version change transaction is running."); }) });
/** Files that hold a library and something not sent. */
async function files() {
  const safe = memorySafe(), one = await guarded(memoryShelf(), safe);
  await one.shelf.put("answers", "/api/pieces", kept);
  await one.shelf.put("listed", "/api/pieces", row);
  await one.shelf.put("queue", 1, { method: "PUT", path: "/api/x", json: {}, what: "x", tries: 0 });
  await one.copy.look(); while (await one.copy.step());
  return safe;
}
async function run(shelves: (() => Promise<Shelf>)[], safe: Safe | null) {
  let opened = 0;
  const seen = async (shelf: Shelf, got: Guarded | null) => ({ rows: (await shelf.keys("listed")).length, body: !!(await shelf.get("answers", "/api/pieces")), queue: (await shelf.keys("queue")).length, files: !!got });
  const got = await begin({ open: () => shelves[Math.min(opened++, shelves.length - 1)](), safe, rest: 0 }, seen);
  return { ...got, opened };
}
const broken = async (): Promise<Shelf> => { throw new Error("no"); };

it("one failure costs nothing: a connection that dies under the start is opened again", async () => {
  const got = await run([async () => dead(), async () => memoryShelf()], await files());
  expect(got).toMatchObject({ footing: "whole", opened: 2, made: { rows: 1, body: true, queue: 1, files: true } });
});
it("a database that cannot be opened at all: the library, and what waits, come from the files", async () => {
  for (const open of [broken, async () => dead()]) {
    const got = await run([open], await files());
    expect(got).toMatchObject({ footing: "no database", made: { rows: 1, body: true, queue: 1, files: true } });
  }
});
it("files that cannot be read do not keep the database from being used", async () => {
  const safe: Safe = { ...memorySafe(), heads: () => { throw new Error("no"); } }, db = memoryShelf();
  await db.put("listed", "/api/pieces", row);
  expect(await run([async () => db], safe)).toMatchObject({ footing: "no files", made: { rows: 1, files: false } });
});
it("neither: it starts all the same, and says that nothing is kept", async () => {
  const safe: Safe = { ...memorySafe(), heads: () => { throw new Error("no"); } };
  expect(await run([broken], safe)).toMatchObject({ footing: "nothing", made: { rows: 0, files: false } });
});
it("a start with the files alone is not written down as a loss", async () => {
  const said: string[] = [];
  (globalThis as Record<string, unknown>).localStorage = { getItem: () => null, setItem: (k: string) => { said.push(k); } };
  await run([broken], await files());
  expect(said).toEqual([]);
  await run([async () => memoryShelf()], await files());
  expect(said).toEqual(["sheeets.lost"]);
  delete (globalThis as Record<string, unknown>).localStorage;
});
