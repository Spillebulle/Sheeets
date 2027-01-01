// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { storedBars, type Op, type Preview } from "../editor";
import { off } from "../measure.svelte";
import { Drawing, IN_MEMORY, type DeskLike } from "./drawing.svelte";
import { memoryStore, pageKey, stateKey, type KeptStore } from "./kept";

// Thirty pages of ten bars each.
const BARS = 300;
const evenStarts = Array.from({ length: 30 }, (_, k) => k * 10);
const identity = Array.from({ length: BARS }, (_, k) => k);

function pageOf(n: number, starts = evenStarts, origins: (number | null)[] = identity): Preview {
  return {
    pages: starts.length, page: n, svg: `<svg data-page="${n}" data-first="${starts[n - 1]}"/>`, bars: [],
    measures: origins.length, parts: ["P1"], numbers: [], origins, flags: [], said: [],
    through: starts[n] ?? origins.length, names: [], shorts: [], scan_pages: [], starts,
    select: [`n-0-${starts[n - 1] + 5}-0`],                     // a note in the middle of the page
  };
}

type Posted = { version: string; page: number; ops: unknown[]; server: boolean };
function fakeDesk() {
  const desk = {
    isReady: true,
    posts: [] as Posted[], serverPosts: [] as Posted[], asked: [] as number[], opened: [] as string[],
    async open(version: string) { desk.opened.push(version); },
    ready: () => desk.isReady,
    async quick() { return null; },
    async saved() {},
    async post(version: string, _work: string, body: { ops: unknown[]; page?: number }, opts?: { server?: boolean }) {
      const page = body.page ?? 1;
      // as `lib/desk.ts`: the server where the device is not ready or where asked
      const one = { version, page, ops: body.ops, server: !!opts?.server || !desk.isReady };
      desk.posts.push(one); desk.asked.push(page);
      if (one.server) desk.serverPosts.push(one);
      return pageOf(page);
    },
  };
  return desk;
}

let desk: ReturnType<typeof fakeDesk>;
let unsent: Op[];
beforeEach(() => { desk = fakeDesk(); unsent = []; });
const made: Drawing[] = [];
afterEach(() => { off["no-kept"] = false; off["server-draws"] = false; made.splice(0).forEach((d) => d.close()); });

function drawing(deps: { kept?: KeptStore; version?: string; opens?: boolean; againQuiet?: number; savedAs?: (is: string, of: string, bars: (number | null)[] | null) => void } = {}) {
  const d = new Drawing({ desk: desk as unknown as DeskLike, kept: deps.kept ?? memoryStore(), version: deps.version ?? "v1",
    unsent: () => unsent, view: {}, opens: deps.opens, againQuiet: deps.againQuiet ?? 0, savedAs: deps.savedAs });
  made.push(d);
  return d;
}
/** Everything asked has been answered: the fakes answer in microtasks. */
const settle = () => new Promise((done) => setTimeout(done, 0));
const settled = async () => { for (let k = 0; k < 6; k++) await settle(); };
async function drawingWith(pages: number[], deps: Parameters<typeof drawing>[0] = {}) {
  const d = drawing(deps);
  d.keepReady(pages);
  await settle();
  return d;
}

describe("the live drawing", () => {
  it("a page kept from last time is shown before anything is asked", async () => {
    const kept = memoryStore(); await kept.put(pageKey("v1", "page", 1), pageOf(1));
    const d = drawing({ kept }); const got = await d.want(1);
    expect(got.svg).toBe(pageOf(1).svg); expect(desk.posts).toHaveLength(0);
    expect(d.now(1)?.svg).toBe(pageOf(1).svg);
  });
  it("with the device's editor not ready the server is asked at once", async () => {
    desk.isReady = false; await drawing().want(2); expect(desk.serverPosts).toHaveLength(1);
  });
  it("asks for a page with the edits not sent yet, on the version they were made on", async () => {
    unsent = [{ op: "move", part: "P1", measure: 1, notes: [0], steps: 1 }];
    const d = drawing();
    await d.want(2);
    expect(desk.posts[0]).toMatchObject({ version: "v1", page: 2, ops: unsent });
    expect(d.state).toBe(stateKey("v1", unsent));
    expect([d.pages, d.starts]).toEqual([30, evenStarts]);
  });
  it("draws a page asked for twice at once only once", async () => {
    const d = drawing();
    const [a, b] = await Promise.all([d.want(3), d.want(3)]);
    expect(a.svg).toBe(b.svg); expect(desk.posts).toHaveLength(1);
    await d.want(3); expect(desk.posts).toHaveLength(1);       // and not again once it is here
  });
  it("only the pages a turn can reach are asked for", async () => {
    const d = drawing(); d.keepReady([4, 5, 3]); await settle(); expect(desk.asked).toEqual([4, 5, 3]);
  });
  it("a newer ready set replaces the pages the last one had still to ask", async () => {
    const d = drawing();
    d.keepReady([1, 2, 3]); d.keepReady([7, 8]);
    await settle();
    expect(desk.asked).toEqual([1, 7, 8]);                      // page 1 was on its way already
  });
  it("no more than sixteen drawings are held in memory", async () => {
    const d = drawing(); for (let p = 1; p <= 30; p++) await d.want(p);
    expect(IN_MEMORY).toBe(16); expect(d.shown.size).toBe(16);
    expect(d.shown.has(30) && !d.shown.has(1)).toBe(true);      // the oldest went
  });
  it("the sixteen are every drawing's together, and a drawing closed holds none", async () => {
    // a set list holds a drawing a piece: sixteen each was over the memory rule (Task 9 fix round 1)
    const a = await drawingWith([1]), b = drawing({ version: "v2" });
    for (let p = 2; p <= 10; p++) await a.want(p);
    for (let p = 1; p <= 10; p++) await b.want(p);
    expect(a.shown.size + b.shown.size).toBe(16);
    expect(a.shown.has(1) && !a.shown.has(2) && b.shown.has(10)).toBe(true);   // the ready page stays, the oldest other went
    b.close();
    expect(b.shown.size).toBe(0);
    for (let p = 11; p <= 20; p++) await a.want(p);
    expect(a.shown.size).toBe(16);
  });
  it("a neighbour in a set list leaves the device's editor alone until it is the one played", async () => {
    const d = drawing({ opens: false });
    d.keepReady([1]); await settle();
    expect(desk.opened).toEqual([]);
    d.focus(true);
    expect(desk.opened).toEqual(["v1"]);
  });
  it("keeps the ready pages when others crowd memory", async () => {
    const d = await drawingWith([1, 2]);
    for (let p = 3; p <= 30; p++) await d.want(p);
    expect(d.shown.has(1) && d.shown.has(2)).toBe(true);
    expect(d.shown.size).toBe(16);
  });
  it("finds a bar's page from where the pages begin", async () => {
    const d = drawing();
    expect(d.pageOf(55)).toBe(1);                               // nothing drawn yet: the first
    await d.want(1);
    expect([d.pageOf(0), d.pageOf(9), d.pageOf(10), d.pageOf(55), d.pageOf(299)]).toEqual([1, 1, 2, 6, 30]);
  });
  it("an edit redraws its page and keeps a later page whose bars did not move", async () => {
    const sameStarts = evenStarts;
    const shiftedFrom3 = evenStarts.map((s) => (s >= 20 ? s + 1 : s));
    const inserted = [...identity.slice(0, 15), null, ...identity.slice(15)];   // a bar put in on page 2
    const d = await drawingWith([1, 2, 3]);
    d.edited({ ...pageOf(2), svg: "<svg edited/>", starts: sameStarts }, { local: true });
    expect([...d.shown.keys()].sort()).toEqual([1, 2, 3]);
    expect(d.now(2)?.svg).toBe("<svg edited/>");
    d.edited({ ...pageOf(2, shiftedFrom3, inserted), starts: shiftedFrom3 }, { local: true }); expect(d.shown.has(3)).toBe(false);
    expect(d.shown.has(1)).toBe(true);
  });
  it("an edit lets a later page go whose first bar stayed but whose bars are other bars", async () => {
    // a bar put in on page 2 and one taken out on page 2: page 3 begins at bar 20 still, but bar 20 is another bar
    const moved = [...identity.slice(0, 12), null, ...identity.slice(12, 18), ...identity.slice(19)];
    const d = await drawingWith([1, 2, 3]);
    d.edited(pageOf(2, evenStarts, moved), { local: true });                     // bars in and out inside page 2: page 3 is as it was
    expect(d.shown.has(3)).toBe(true);
    d.edited(pageOf(2, evenStarts, [...identity.slice(0, 15), null, ...identity.slice(15, BARS - 1)]), { local: true });
    expect(d.shown.has(3)).toBe(false);
  });
  it("a page drawn that holds more than thought lets the page after it go, which is drawn again", async () => {
    // the owner, 2026-12-12, in the web app: a page break at bar 30 taken
    // out.  Page 4 was drawn first, from bar 30; page 3 then took bars 30-33
    // and page 4 was still shown from bar 30: "end of page 3 and start of page 4"
    const d = await drawingWith([3, 4, 5]);
    unsent = [{ op: "break", kind: "page", measure: 30 } as unknown as Op];
    const later = evenStarts.map((s) => (s === 30 ? 34 : s));
    desk.asked.length = 0;
    desk.post = async (version: string, _work: string, body: { ops: unknown[]; page?: number }) => {
      desk.asked.push(body.page ?? 1);
      return pageOf(body.page ?? 1, later);
    };
    d.edited({ ...pageOf(4), select: [] });                    // page 4 as first drawn: from bar 30
    await settled();
    expect(desk.asked[0]).toBe(3);                              // the page before, which reaches back
    expect(d.starts[3]).toBe(34);
    expect(d.now(4)?.svg).toContain('data-first="34"');        // drawn again, from where page 3 ended
  });
  it("a page kept from last time is not shown where the pages begin elsewhere now", async () => {
    const kept = memoryStore();
    await kept.put(pageKey("v1", "page", 4), pageOf(4));       // from bar 30, as once drawn
    const later = evenStarts.map((s) => (s === 30 ? 34 : s));
    const d = drawing({ kept });
    desk.post = async (_v: string, _w: string, body: { ops: unknown[]; page?: number }) => {
      desk.asked.push(body.page ?? 1);
      return pageOf(body.page ?? 1, later);
    };
    await d.want(3);
    expect((await d.want(4)).svg).toContain('data-first="34"');
  });
  it("an edit takes the edits not sent yet into its state, and asks again only the ready pages it let go", async () => {
    const d = await drawingWith([2, 3, 4]);
    desk.asked.length = 0;
    unsent = [{ op: "insert", part: "P1", measure: 15 }];
    const shifted = evenStarts.map((s) => (s >= 20 ? s + 1 : s));
    const inserted = [...identity.slice(0, 15), null, ...identity.slice(15)];
    const post = desk.post;
    desk.post = async (...args: Parameters<typeof post>) => {     // the pages as the edit has them
      await post(...args);
      return pageOf(args[2].page ?? 1, shifted, inserted);
    };
    d.edited({ ...pageOf(2, shifted, inserted) });
    expect(d.state).toBe(stateKey("v1", unsent));
    await settled();
    expect(desk.asked).toEqual([3, 4]);
  });
  it("the pages beside a press's own are drawn again only once nothing has been pressed for a while", async () => {
    // each is a second of the worker the page of the next press waits for (the owner's tablet, 2026-12-22)
    const d = drawing({ againQuiet: 250 });
    d.keepReady([2, 3]);
    await settled();
    desk.asked.length = 0;
    unsent = [{ op: "insert", part: "P1", measure: 15 }];
    d.edited(pageOf(2));
    await settled();
    window.dispatchEvent(new Event("keydown"));
    await new Promise((done) => setTimeout(done, 100));
    expect(desk.asked).toEqual([]);
    await new Promise((done) => setTimeout(done, 350));
    expect(desk.asked).toEqual([3]);
  });
  it("a page drawn for a state that has gone is not shown", async () => {
    const d = drawing();
    const late = d.want(5);
    unsent = [{ op: "move", part: "P1", measure: 1, notes: [0], steps: 1 }];
    d.edited(pageOf(1));
    await late;
    expect(d.shown.has(5)).toBe(false);
  });
  it("a saved batch renames the drawing instead of drawing it again", async () => {
    const kept = memoryStore();
    unsent = [{ op: "move", part: "P1", measure: 1, notes: [0], steps: 1 }];
    const d = drawing({ kept });
    await d.want(1);
    const was = d.state;
    expect(was).toBe(stateKey("v1", unsent));
    unsent = [];
    await d.saved("v2");
    expect(d.state).toBe("v2");
    expect((await kept.get(pageKey("v2", "page", 1)))?.svg).toBe(pageOf(1).svg);
    expect(await kept.get(pageKey(was, "page", 1))).toBeNull();
    expect(desk.posts).toHaveLength(1);
    expect(d.now(1)?.svg).toBe(pageOf(1).svg);
    await d.want(2);
    expect(desk.posts.at(-1)).toMatchObject({ version: "v2", page: 2, ops: [] });
  });
  it("a saved batch keeps the pages an edit drew for next time too", async () => {
    // (not at the press: a write of the page to the device's store at every press is what the press can least afford)
    const kept = memoryStore();
    const d = drawing({ kept });
    unsent = [{ op: "move", part: "P1", measure: 1, notes: [0], steps: 1 }];
    d.edited({ ...pageOf(1), svg: "<svg edited/>" });
    await settle();
    expect(await kept.size()).toBe(0);
    unsent = [];
    await d.saved("v2");
    expect((await kept.get(pageKey("v2", "page", 1)))?.svg).toBe("<svg edited/>");
    expect(desk.posts).toHaveLength(0);
  });
  it("a choice taken draws the ready pages again on the new version, kept ones first", async () => {
    const kept = memoryStore(); await kept.put(pageKey("v3", "page", 4), pageOf(4));
    const d = await drawingWith([4, 5], { kept }); desk.posts.length = 0; await d.reload("v3");
    expect(d.state).toBe("v3"); expect(desk.posts.map((p) => p.page)).toEqual([5]);
    expect(desk.posts[0].version).toBe("v3");
    expect(d.now(4) && d.now(5)).toBeTruthy();
  });
  it("another print asks the ready pages again, kept ones first, and lets the old print's go", async () => {
    const kept = memoryStore(); await kept.put(pageKey("v1", "large", 2), pageOf(2));
    const d = await drawingWith([1, 2], { kept });
    desk.asked.length = 0;
    d.setView({ profile: "large" });
    expect(d.shown.size).toBe(0);
    await settle();
    expect(desk.asked).toEqual([1]);
    expect(d.shown.has(1) && d.shown.has(2)).toBe(true);
  });
  it("with nothing kept switched on, a kept page is drawn again", async () => {
    const kept = memoryStore(); await kept.put(pageKey("v1", "page", 1), pageOf(1));
    off["no-kept"] = true; try { await drawing({ kept }).want(1); expect(desk.posts).toHaveLength(1); } finally { off["no-kept"] = false; }
  });
  it("with drawn by the server switched on, the server is asked though the device is ready", async () => {
    off["server-draws"] = true; try { desk.isReady = true; await drawing().want(2); expect(desk.serverPosts).toHaveLength(1); } finally { off["server-draws"] = false; }
  });
  it("a drawn page is kept on the device for next time", async () => {
    const kept = memoryStore();
    await drawing({ kept }).want(3);
    await settle();
    expect((await kept.get(pageKey("v1", "page", 3)))?.svg).toBe(pageOf(3).svg);
  });
});

describe("what an edit leaves drawn (fix round 1)", () => {
  const op: Op = { op: "key", part: "P1", measure: 15, fifths: 2 };
  it("an edit not said to be local lets every later page go, though they begin where they did", async () => {
    // a key put in at bar 15 changes page 3's music, and nothing in where the pages begin shows it
    const d = await drawingWith([1, 2, 3, 4]);
    unsent = [op];
    d.edited(pageOf(2));
    expect([...d.shown.keys()].sort()).toEqual([1, 2]);
  });
  it("a local edit keeps a later page that begins where it did", async () => {
    const d = await drawingWith([1, 2, 3]);
    unsent = [op];
    d.edited(pageOf(2), { local: true });
    expect([...d.shown.keys()].sort()).toEqual([1, 2, 3]);
  });
  it("an edit to a page's first bar lets the page before go, local or not", async () => {
    // a tie or a slur reaches back over the barline
    for (const local of [false, true]) {
      const d = await drawingWith([1, 2, 3]);
      unsent = [op];
      d.edited({ ...pageOf(2), select: ["n-0-10-0"] }, { local });
      expect(d.shown.has(1)).toBe(false);
      expect(d.shown.has(2)).toBe(true);
      unsent = [];
    }
  });
  it("a page kept over an edit carries the edit's starts, and is stored so", async () => {
    const kept = memoryStore();
    const d = await drawingWith([1, 2, 3], { kept });
    const shifted = evenStarts.map((s) => (s >= 20 ? s + 1 : s));
    const more = [...identity.slice(0, 25), null, ...identity.slice(25)];       // a bar put in on page 3
    unsent = [op];
    d.edited({ ...pageOf(3, shifted, more), select: ["n-0-25-0"] });
    expect(d.now(1)?.starts).toEqual(shifted);
    expect(d.now(1)?.measures).toBe(301);
    unsent = [];
    await d.saved("v2");
    const back = await kept.get(pageKey("v2", "page", 1));
    expect(back?.starts).toEqual(shifted);
    expect(back?.origins).toEqual(more);
    expect(back?.measures).toBe(301);
  });
  it("a choice taken forgets where the old version's pages began, though every page comes from the kept store", async () => {
    const shifted = evenStarts.map((s) => (s >= 40 ? s + 2 : s));
    const kept = memoryStore();
    await kept.put(pageKey("v3", "page", 4), pageOf(4, shifted));
    await kept.put(pageKey("v3", "page", 5), pageOf(5, shifted));
    const d = await drawingWith([4, 5], { kept });
    desk.posts.length = 0;
    await d.reload("v3");
    expect(desk.posts).toHaveLength(0);
    expect(d.starts).toEqual(shifted);
    expect(d.pageOf(41)).toBe(4);                               // bar 41 was on page 5 before two bars went in
  });
  it("after a choice taken with every page kept, the pages turned to next are still drawn", async () => {
    // Measured (Task 12, view-walk): the pump with nothing to ask finished
    // inside its own call and was kept anyway, finished, so nothing was asked
    // again; Play's pages stayed blank from then on, offline and online.
    const kept = memoryStore();
    await kept.put(pageKey("v3", "page", 4), pageOf(4));
    await kept.put(pageKey("v3", "page", 5), pageOf(5));
    const d = await drawingWith([4, 5], { kept });
    await d.reload("v3");
    desk.posts.length = 0;
    d.keepReady([6, 5, 7]);
    await settle();
    expect(desk.posts.map((p) => p.page)).toEqual([6, 7]);
  });
  it("an edit never holds more than sixteen drawings, and keeps the ready ones", async () => {
    const d = await drawingWith([1, 2]);
    for (let p = 3; p <= 16; p++) await d.want(p);
    expect(d.shown.size).toBe(16);
    d.edited(pageOf(20), { local: true });
    expect(d.shown.size).toBe(16);
    expect(d.shown.has(20) && d.shown.has(1) && d.shown.has(2)).toBe(true);
  });
});

describe("the open piece's other pages kept before a turn can reach them", () => {
  const filling = (kept: KeptStore, how: { version?: string; fails?: number } = {}) => {
    const ahead: string[] = [];
    const server = { ...desk, post: desk.post, ahead: async (version: string, _view: unknown, page: number) => {
      ahead.push(`${version}/${page}`);
      if (how.fails) throw Object.assign(new Error("no"), { status: how.fails });
      return JSON.stringify(pageOf(page));
    } };
    const d = new Drawing({ desk: server as unknown as DeskLike, kept, version: how.version ?? "v1", unsent: () => unsent, view: {}, fills: true, fillQuiet: 0 });
    made.push(d);
    return { d, ahead };
  };
  const until = async (yes: () => boolean) => { for (let k = 0; k < 400 && !yes(); k++) await new Promise((r) => setTimeout(r, 5)); };

  it("keeps them all, the nearest first, and a turn to one asks nobody", async () => {
    const kept = memoryStore(), { d, ahead } = filling(kept);
    d.keepReady([4, 5, 3]);
    await until(() => ahead.length >= 27);
    expect(ahead.slice(0, 3)).toEqual(["v1/6", "v1/7", "v1/8"]);
    await until(() => Array.from({ length: 30 }, (_, k) => k + 1).every((p) => kept.has(pageKey("v1", "", p)) || kept.has(pageKey("v1", "page", p))));
    const before = desk.posts.length;
    expect((await d.want(20)).page).toBe(20);
    expect(desk.posts.length).toBe(before);
    expect(new Set(ahead).size).toBe(ahead.length);
  });
  it("keeps none while edits are not sent: every press is another state", async () => {
    unsent = [{ op: "move", part: "P1", measure: 1, notes: [0], steps: 1 }];
    const { d, ahead } = filling(memoryStore());
    d.keepReady([1]);
    await new Promise((r) => setTimeout(r, 60));
    expect(ahead).toEqual([]);
  });
  it("stops when the piece is left, and does not go on asking a server that refuses", async () => {
    const one = filling(memoryStore());
    one.d.keepReady([1]); await new Promise((r) => setTimeout(r, 0)); one.d.close();
    const then = one.ahead.length;
    await new Promise((r) => setTimeout(r, 60));
    expect(one.ahead.length).toBeLessThanOrEqual(then + 1);
    const two = filling(memoryStore(), { version: "v2", fails: 500 });
    two.d.keepReady([1]); await until(() => two.ahead.length > 0);
    two.d.keepReady([1, 2]); await new Promise((r) => setTimeout(r, 60));
    expect(two.ahead).toHaveLength(1);
  });
});

describe("pages brought ahead of a turn", () => {
  const withServer = (kept: KeptStore, wait = 0) => {
    const ahead: number[] = [];
    const server = { ...desk, post: desk.post, ahead: async (_v: string, _view: unknown, page: number) => { ahead.push(page); if (wait) await new Promise((r) => setTimeout(r, wait)); return JSON.stringify(pageOf(page)); } };
    const d = new Drawing({ desk: server as unknown as DeskLike, kept, version: "v1", unsent: () => unsent, view: {}, fills: true, fillQuiet: 60_000 });
    made.push(d);
    return { d, ahead };
  };
  it("comes from the device where it is there, with nobody asked", async () => {
    const kept = memoryStore(), { d, ahead } = withServer(kept);
    await kept.put(d.keyOf(9), pageOf(9));
    await d.bring(9);
    expect([d.isFresh(9), ahead, desk.posts]).toEqual([true, [], []]);
  });
  it("is fetched once where it is not, and a turn to it meanwhile waits for that one", async () => {
    const { d, ahead } = withServer(memoryStore(), 20);
    const brought = d.bring(9);
    d.keepReady([9]);
    await brought; await settled();
    expect([d.isFresh(9), ahead, desk.posts]).toEqual([true, [9], []]);
  });
  it("with edits not sent is not asked of the server, which has not the edits", async () => {
    unsent = [{ op: "move", part: "P1", measure: 1, notes: [0], steps: 1 }];
    const { d, ahead } = withServer(memoryStore());
    await d.bring(9);
    expect([d.isFresh(9), ahead, desk.posts]).toEqual([false, [], []]);
  });
  it("a page the piece has not is not asked for", async () => {
    const { d, ahead } = withServer(memoryStore());
    await d.want(1); await d.bring(31);
    expect(ahead).toEqual([]);
  });
});

describe("pages an edit did not touch", () => {
  const LOCAL = { op: "pitch", part: "P1", measure: 52, notes: [0] } as Op;
  /** Every page on the device under v1, page 6 (bars 50 to 59) edited. */
  async function edited(op: Op, bars: number[] | null, now = pageOf(6)) {
    const kept = memoryStore();
    for (let p = 1; p <= 30; p++) await kept.put(pageKey("v1", "page", p), pageOf(p));
    const d = await drawingWith([6, 7, 5], { kept });
    unsent = [op];
    d.edited(now, { local: !!bars, bars });
    return { kept, d };
  }
  it("are kept under the new version's name without being drawn: a first quick run through it has them", async () => {
    const { kept, d } = await edited(LOCAL, [52]);
    unsent = [];
    const drawn = desk.posts.length;
    await d.saved("v2");
    const has = Array.from({ length: 30 }, (_, k) => kept.has(pageKey("v2", "page", k + 1)));
    expect(has.every(Boolean)).toBe(true);
    expect(desk.posts).toHaveLength(drawn);
    expect((await kept.get(pageKey("v2", "page", 20)))?.svg).toBe(pageOf(20).svg);
    expect(kept.idOf(pageKey("v2", "page", 20))).toBe(kept.idOf(pageKey("v1", "page", 20)));      // and so its pictures
  });
  it("one held as it is saved keeps its drawing's name too, and the page edited has its own at once", async () => {
    // (page 7 is held beside the page edited: put down anew it was another drawing, and its picture made again)
    const { kept, d } = await edited(LOCAL, [52]);
    unsent = [];
    expect(d.now(7)).toBeTruthy();
    await d.saved("v2");
    expect(kept.idOf(pageKey("v2", "page", 7))).toBe(kept.idOf(pageKey("v1", "page", 7)));
    expect(d.pictureId(7)).toBe(kept.idOf(pageKey("v1", "page", 7)));
    expect(d.pictureId(6)).toBe(kept.idOf(pageKey("v2", "page", 6)));
    expect(d.pictureId(6)).not.toBe(kept.idOf(pageKey("v1", "page", 6)));
  });
  it("are found by their pictures at once, before any of them is put under the new name", async () => {
    // (put there one after the other: on the tablet pages 6 to 13 of 15 were turned to first, 2026-12-24)
    const { kept, d } = await edited(LOCAL, [52]), was = (p: number) => kept.idOf(pageKey("v1", "page", p));
    expect([d.pictureId(7), d.pictureId(20), d.pictureId(6)]).toEqual([was(7), was(20), null]);
    unsent = [];
    const saving = d.saved("v2");
    expect(kept.has(pageKey("v2", "page", 20))).toBe(false);
    expect([d.pictureId(7), d.pictureId(20), d.pictureId(6)]).toEqual([was(7), was(20), null]);
    await saving;
    expect(d.pictureId(20)).toBe(was(20));
  });
  it("and so is where their bars are, without the page being read; not of the page edited", async () => {
    const { kept, d } = await edited(LOCAL, [52]), staves = { boxes: [], unit: 0.01 };
    for (const p of [6, 20]) d.stavesAre(kept.idOf(pageKey("v1", "page", p))!, staves);
    await settle();
    expect(d.placed).toBe(1);                                // (said once for all that came together)
    expect([d.stavesOf(20), d.stavesOf(6), d.stavesOf(21)]).toEqual([staves, null, null]);
    const one = d.glimpse(20)!;
    expect([one.page, one.svg, one.through, d.glimpse(20) === one]).toEqual([20, "", 200, true]);
    expect([d.glimpse(6), d.glimpse(21)]).toEqual([null, null]);      // (held, and not known)
  });
  it("one moved, or an edit that may have reached anywhere, is found by none", async () => {
    const { d } = await edited(LOCAL, null);
    expect([d.pictureId(6), d.pictureId(20)]).toEqual([null, null]);
  });
  it("the page before or after a bar changed at its edge is not among them", async () => {
    const { kept, d } = await edited({ ...LOCAL, measure: 50 } as Op, [50]);
    unsent = [];
    d.keepReady([]);
    await d.saved("v2");
    expect([4, 5, 7].map((p) => !!d.now(p) || kept.has(pageKey("v2", "page", p)))).toEqual([true, false, true]);
  });
  it("an edit that may have reached anywhere leaves none", async () => {
    const { kept, d } = await edited({ op: "key", measure: 52 } as unknown as Op, null);
    unsent = [];
    await d.saved("v2");
    expect(kept.has(pageKey("v2", "page", 20))).toBe(false);
  });
  it("nor does one made after it, until a version holds both", async () => {
    const { kept, d } = await edited({ op: "key", measure: 52 } as unknown as Op, null);
    unsent = [...unsent, LOCAL];
    d.edited(pageOf(6), { local: true, bars: [52] });
    unsent = [];
    await d.saved("v2");
    expect(kept.has(pageKey("v2", "page", 20))).toBe(false);
  });
  it("where the pages begin elsewhere now, those moved are not among them", async () => {
    const moved = [...evenStarts]; moved[20] = 201;
    const { kept, d } = await edited(LOCAL, [52], pageOf(6, moved));
    unsent = [];
    await d.saved("v2");
    expect([19, 20, 21, 22].map((p) => kept.has(pageKey("v2", "page", p)))).toEqual([true, false, false, true]);
  });
  it("a page kept that holds other bars than thought is not taken for this one", async () => {
    const kept = memoryStore();
    await kept.put(pageKey("v1", "page", 20), pageOf(20, evenStarts.map((s) => (s ? s + 1 : 0))));
    const d = await drawingWith([6], { kept });
    unsent = [LOCAL];
    d.edited(pageOf(6), { local: true, bars: [52] });
    unsent = [];
    await d.saved("v2");
    expect(kept.has(pageKey("v2", "page", 20))).toBe(false);
  });
  it("those come to as the edit's own neighbours are drawn again are taken from the device, not drawn", async () => {
    // (turned to in Play 1.2 s after an edit, two pages were drawn anew and had no picture as they were shown)
    const kept = memoryStore();
    for (let p = 1; p <= 30; p++) await kept.put(pageKey("v1", "page", p), pageOf(p));
    const get = kept.get.bind(kept);
    const d = drawing({ kept, againQuiet: 30 });
    d.keepReady([6, 7, 5]); await settled();
    unsent = [{ ...LOCAL, measure: 50 } as Op];
    d.edited(pageOf(6), { local: true, bars: [50] });         // (page 5 let go: a tie may reach back to it)
    kept.get = async (key) => { await new Promise((r) => setTimeout(r, 40)); return get(key); };
    d.keepReady([20, 21, 19]);
    await new Promise((r) => setTimeout(r, 300));
    expect(desk.asked).toEqual([]);
    expect([20, 21].map((p) => d.pictureId(p))).toEqual([20, 21].map((p) => kept.idOf(pageKey("v1", "page", p))));
  });
  it("one is shown while the edits are not sent yet, and nothing is drawn for it", async () => {
    const { d } = await edited(LOCAL, [52]), drawn = desk.posts.length;
    expect((await d.want(20)).svg).toBe(pageOf(20).svg);
    expect(desk.posts).toHaveLength(drawn);
  });
});

describe("what a page's pictures are found by", () => {
  it("is the drawing kept, and nothing while the page is drawn anew", async () => {
    const kept = memoryStore();
    for (const p of [1, 2]) await kept.put(pageKey("v1", "page", p), pageOf(p));
    const d = await drawingWith([1], { kept }), id = kept.idOf(pageKey("v1", "page", 1));
    expect([d.pictureId(1), d.pictureId(2)]).toEqual([id, kept.idOf(pageKey("v1", "page", 2))]);
    unsent = [{ op: "pitch", part: "P1", measure: 5, notes: [0] } as Op];
    d.edited(pageOf(1), { local: true, bars: [5] });
    expect(d.pictureId(1)).toBeNull();                       // the picture is of the page before the edit
  });
  it("is nothing for a page kept from before its bars moved", async () => {
    const kept = memoryStore();
    await kept.put(pageKey("v1", "page", 1), pageOf(1));
    await kept.put(pageKey("v1", "page", 9), pageOf(9, evenStarts.map((s) => (s ? s + 1 : 0))));
    const d = await drawingWith([1], { kept });
    expect(d.pictureId(9)).toBeNull();
  });
});

// A page is counted from the version it was drawn from.  Under the name of the version a save made, it was taken for
// counted from that one: after a bar put in, every marking, doubt and remark behind it stood, and was stored, one bar off,
// until the page was drawn again, a new start of the app included (all versions up to 0.9.2; found 2027-01-01).
describe("which bar is which after a bar was put in and saved", () => {
  const PUT = { op: "insert-bar", part: "P1", measure: 6 } as Op;
  const put = [...identity.slice(0, 7), null, ...identity.slice(7)], through = Array.from({ length: BARS + 1 }, (_, k) => k);
  const page = (n: number, of?: string) => ({ ...pageOf(n, evenStarts, [...put]), ...(of ? { of } : {}) });
  async function saved(behind = false, savedAs?: (is: string, of: string, bars: (number | null)[] | null) => void) {
    const kept = memoryStore(), d = await drawingWith([1, 2], { kept, savedAs });
    unsent = [PUT];
    d.edited(page(1, "v1"));
    unsent = [];
    await d.saved("v2", behind);
    return { kept, d };
  }
  it("the page is the new version's, bar for bar, and still says what it was counted from", async () => {
    const { d } = await saved();
    expect(storedBars(d.now(1)!, "v2")).toEqual(through);
    expect(storedBars(d.now(1)!, "v1")).toEqual(put);
    expect(storedBars(d.now(1)!, "v3").every((b) => b === null)).toBe(true);
  });
  it("the markings are told so at once, once a save, and nothing of pages without the last press", async () => {
    // (they waited for the server to say it, and were gone from Play until then: qa, 2027-01-01)
    const told: unknown[][] = [];
    await saved(false, (...said) => told.push(said));
    expect(told).toEqual([["v2", "v1", put]]);
    told.length = 0;
    const { d } = await saved(true, (...said) => told.push(said));
    expect(told).toEqual([]);
    d.edited(page(1, "v1"));
    expect(told).toEqual([["v2", "v1", put]]);
  });
  it("so is one opened again from the device, also where an older app kept it and said nothing of it", async () => {
    const { kept } = await saved();
    expect(storedBars(await drawing({ kept, version: "v2" }).want(1), "v2")).toEqual(through);
    await kept.put(pageKey("v9", "page", 1), page(1));
    expect(storedBars(await drawing({ kept, version: "v9" }).want(1), "v9")).toEqual(through);
  });
  it("one kept with edits not sent yet is not", async () => {
    const kept = memoryStore();
    unsent = [PUT];
    await kept.put(pageKey(stateKey("v2", unsent), "page", 1), { ...page(1, "v2"), is: "v2" });
    const got = await drawing({ kept, version: "v2" }).want(1);
    expect(storedBars(got, "v2")).toEqual(put);
  });
  it("pages without the last press on them are neither taken nor kept for the new version's", async () => {
    const { kept, d } = await saved(true);
    expect(storedBars(d.now(1)!, "v2").every((b) => b === null)).toBe(true);
    expect(storedBars(d.now(1)!, "v1")).toEqual(put);
    expect(kept.has(pageKey("v2", "page", 1))).toBe(false);
    d.edited(page(1, "v1"));                                       // the page of that press, asked for before the save
    expect(storedBars(d.now(1)!, "v2")).toEqual(through);
  });
  it("a page held from the version before is not the next one's while it is drawn again", async () => {
    const d = await drawingWith([1, 2]);
    let come!: () => void;
    const post = desk.post.bind(desk), gate = new Promise<void>((done) => { come = done; });
    desk.post = async (...asked) => { await gate; return post(...asked); };
    const moving = d.reload("v2");                                 // another device saved
    await settle();
    expect(storedBars(d.now(1)!, "v2").every((b) => b === null)).toBe(true);
    expect(storedBars(d.now(1)!, "v1")).toEqual(identity);
    come(); await moving;
    expect(storedBars(d.now(1)!, "v2")).toEqual(identity);
  });
});
