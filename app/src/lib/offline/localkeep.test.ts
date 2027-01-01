// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it } from "vitest";
import { followLocal, localBack } from "./localkeep";
import { keepList, leftOf } from "../listkeep";
import { losses, memorySafe, nameOf, type Head } from "./safe";

const proto = Object.getPrototypeOf(localStorage) as Storage, own = { setItem: proto.setItem, removeItem: proto.removeItem };
beforeEach(() => localStorage.clear());
const letGo = () => { Object.assign(proto, own); };
afterEach(letGo);
const all = () => Object.fromEntries(Array.from({ length: localStorage.length }, (_, i) => [localStorage.key(i)!, localStorage.getItem(localStorage.key(i)!)!]));
/** The app killed: what localStorage had reached the disk with is what is there at the next start. */
const killed = (disk: Record<string, string>) => { letGo(); localStorage.clear(); for (const [k, v] of Object.entries(disk)) localStorage.setItem(k, v); };
const settle = (ms = 10) => new Promise((r) => setTimeout(r, ms));
const KEY = "sheeets.unsent.p";
/** As `Autosave.keep` writes them. */
const edits = (n: number, sent = 0, undone = 0) => {
  const step = (i: number) => [{ op: "note", part: "P1", measure: i % 180, staff: 1, onset: [i % 4, 4], step: "C", octave: 4 }];
  const steps = Array.from({ length: n }, (_, i) => step(i));
  return JSON.stringify({ history: { done: steps.slice(0, n - undone), undone: steps.slice(n - undone).reverse() }, pieceId: "p", base: "v1", previous: `v${sent}`, sent, at: 1e12 + n * 977 + undone, takes: [] });
};

it("who is signed in and the edits not sent come back when localStorage is lost", async () => {
  const safe = memorySafe();
  localStorage.setItem("sheeets.server", "https://s");
  expect(await localBack(safe)).toBe(false);
  const follow = followLocal(safe);
  localStorage.setItem("sheeets.token", "t");
  localStorage.setItem("sheeets.unsent.v1", "[1]");
  localStorage.setItem("sheeets.unsent.v2", "[2]");
  localStorage.removeItem("sheeets.unsent.v2");
  localStorage.setItem("sheeets.theme", "dark");
  localStorage.setItem("sheeets.pictures.drawing", "3");
  localStorage.setItem("other", "x");
  await follow.flush();
  killed({});
  expect(await localBack(safe)).toBe(true);
  expect(all()).toMatchObject({ "sheeets.server": "https://s", "sheeets.token": "t", "sheeets.unsent.v1": "[1]", "sheeets.theme": "dark" });
  expect([localStorage.getItem("sheeets.unsent.v2"), localStorage.getItem("sheeets.pictures.drawing")]).toEqual([null, null]);
  expect(losses().map((l) => l.what)).toEqual(["local"]);
  // Once: the page is started again after it, and is not to be for ever.
  expect(await localBack(safe)).toBe(false);
});

it("somebody signed out is not signed in again by it", async () => {
  const safe = memorySafe();
  await localBack(safe);
  const follow = followLocal(safe);
  localStorage.setItem("sheeets.token", "t");
  await follow.flush();
  localStorage.removeItem("sheeets.token");
  await follow.flush();
  killed({});
  await localBack(safe);
  expect(localStorage.getItem("sheeets.token")).toBeNull();
});

it("an edit is in the files at once, and is there after a kill localStorage did not live to write", async () => {
  const safe = memorySafe();
  await localBack(safe);
  followLocal(safe);
  localStorage.setItem("sheeets.token", "t");
  localStorage.setItem(KEY, edits(1));
  const disk = all();                                      // the last that reached the disk
  localStorage.setItem(KEY, edits(2));
  await settle();                                          // (0.4 s and more until 2027-01-01)
  killed(disk);
  expect(await localBack(safe)).toBe(true);
  expect(localStorage.getItem(KEY)).toBe(edits(2));
  expect(losses()).toEqual([]);                            // nothing of the system's was lost
  expect(await localBack(safe)).toBe(false);
});

it("so is what was done to a set list (`listkeep.ts`)", async () => {
  const safe = memorySafe();
  await localBack(safe); followLocal(safe);
  const disk = all(), was = { id: "s1", name: "Friday", created: 0, updated: 0, revision: 1, items: [] };
  keepList(was, { ...was, name: "Sunday" });
  await settle();
  killed(disk);
  await localBack(safe);
  expect(leftOf("s1")?.mine.name).toBe("Sunday");
});

it("edits sent just before a kill are not there again to be sent twice", async () => {
  for (const n of [2, 400]) {
    const safe = memorySafe();
    localStorage.clear();
    await localBack(safe);
    followLocal(safe);
    localStorage.setItem("sheeets.token", "t");
    localStorage.setItem(KEY, edits(n));
    const disk = all();
    localStorage.removeItem(KEY);
    await settle();
    killed(disk);
    await localBack(safe);
    expect(localStorage.getItem(KEY)).toBeNull();
  }
});

it("what localStorage has and the files did not get is not put back to how it was", async () => {
  const safe = memorySafe();
  await localBack(safe);
  const follow = followLocal(safe);
  localStorage.setItem(KEY, edits(1));
  await follow.flush();
  const put = safe.put;
  safe.put = async () => { throw new Error("no room"); };
  localStorage.setItem(KEY, edits(2));
  await settle();
  safe.put = put;
  killed(all());
  expect(await localBack(safe)).toBe(false);
  expect(localStorage.getItem(KEY)).toBe(edits(2));
  const again = followLocal(safe);
  await again.flush();
  killed({});
  await localBack(safe);
  expect(localStorage.getItem(KEY)).toBe(edits(2));
});

it("of a long history only what is new is written, and all of it comes back", async () => {
  const safe = memorySafe(), put = safe.put;
  let written: number[] = [];
  safe.put = (space, name, head, body, sure) => { if (space === "dear") written.push(JSON.stringify(head).length); return put(space, name, head, body, sure); };
  await localBack(safe);
  const follow = followLocal(safe);
  localStorage.setItem("sheeets.token", "t");
  localStorage.setItem(KEY, edits(1000));
  await settle();
  written = [];
  let last = "";
  // presses, undos, a batch sent (gone from the device, then the next press with another version before it)
  for (const [n, sent, undone] of [[1001, 0, 0], [1002, 0, 0], [1002, 0, 1], [1002, 0, 2], [1003, 0, 0], [0, 0, 0], [1004, 1003, 0], [1005, 1003, 0]]) {
    last = edits(n, sent, undone);
    if (n) localStorage.setItem(KEY, last); else localStorage.removeItem(KEY);
    await settle(2);
  }
  expect(written).toHaveLength(8);
  expect(Math.max(...written)).toBeLessThan(1500);
  killed({});
  await localBack(safe);
  expect(localStorage.getItem(KEY)).toBe(last);
  // and goes on from there in the next run, past the most pieces a history is kept in
  followLocal(safe);
  for (let n = 1006; n < 1260; n++) { localStorage.setItem(KEY, last = edits(n, 1003)); await settle(0); }
  await settle();
  killed({});
  await localBack(safe);
  expect(localStorage.getItem(KEY)).toBe(last);
  await follow.flush();
});

it("a piece missing in the middle gives what was there before it, never a mixture", async () => {
  const safe = memorySafe();
  await localBack(safe);
  followLocal(safe);
  localStorage.setItem(KEY, edits(500));
  await settle();
  for (const n of [501, 502, 503]) { localStorage.setItem(KEY, edits(n)); await settle(2); }
  safe.held.get("dear")!.delete(`${nameOf(KEY)}-2`);
  killed({});
  await localBack(safe);
  expect(localStorage.getItem(KEY)).toBe(edits(501));
  const follow = followLocal(safe);
  localStorage.setItem(KEY, edits(504));
  await settle();
  killed({});
  await localBack(safe);
  expect(localStorage.getItem(KEY)).toBe(edits(504));
  await follow.flush();
});

it("signing out leaves nothing of the edits in the files, sent ones neither", async () => {
  const safe = memorySafe();
  await localBack(safe);
  followLocal(safe);
  localStorage.setItem("sheeets.token", "t");
  localStorage.setItem(KEY, edits(500));
  await settle();
  localStorage.setItem(KEY, edits(501));
  await settle();
  localStorage.removeItem(KEY);                            // sent
  localStorage.setItem("sheeets.unsent.q", edits(300));    // not sent
  await settle();
  localStorage.removeItem("sheeets.token");
  localStorage.removeItem("sheeets.unsent.q");
  await settle();
  const texts = [...safe.held.get("dear")!.values()].map((r) => JSON.stringify(r.head));
  expect(texts.filter((t) => t.includes("octave"))).toEqual([]);
});

it("what 0.9.3's trial versions kept with the settings is read, and let go of once it is among the edits", async () => {
  const safe = memorySafe(), old = (k: string, v: string) => safe.put("local", nameOf(k), { k, v } as Head);
  await old("sheeets.token", "t"); await old(KEY, edits(3)); await old("sheeets.theme", "dark");
  expect(await localBack(safe)).toBe(true);
  expect(all()).toMatchObject({ "sheeets.token": "t", [KEY]: edits(3), "sheeets.theme": "dark" });
  await followLocal(safe).flush();
  expect([...safe.held.get("local")!.values()].map((r) => r.head.k)).not.toContain(KEY);
  expect([...safe.held.get("local")!.values()].map((r) => r.head.k)).toEqual(["sheeets.theme", "sheeets.lost"]);
  expect(safe.held.get("dear")!.size).toBe(2);
});

it("an edit localStorage has no room for is in the files all the same, for as many starts as it takes", async () => {
  const safe = memorySafe(), full = () => { proto.setItem = function (k, v) { if (k === KEY) throw new Error("full"); own.setItem.call(this, k, v); }; };
  await localBack(safe);
  full();
  let follow = followLocal(safe);
  expect(() => localStorage.setItem(KEY, edits(2))).toThrow("full");
  for (let start = 0; start < 2; start++) {
    localStorage.setItem("sheeets.token", `t${start}`);
    await follow.flush();
    killed(all());
    full();
    expect(await localBack(safe)).toBe(false);
    follow = followLocal(safe);
  }
  await follow.flush();
  killed(all());
  expect(await localBack(safe)).toBe(true);
  expect(localStorage.getItem(KEY)).toBe(edits(2));
});

it("letting go of what is not there writes nothing", async () => {
  const safe = memorySafe();
  await localBack(safe);
  await followLocal(safe).flush();
  for (let i = 0; i < 5; i++) localStorage.removeItem(KEY);
  await settle();
  expect(safe.held.get("dear")?.size ?? 0).toBe(0);
});
