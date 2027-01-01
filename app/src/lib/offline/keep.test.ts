import { describe, expect, it, vi } from "vitest";
import { Api } from "../api";
import { keepAll, LOOK_AGAIN, printsOf } from "./keep";
import type { Local } from "./local";
import { calm, QUIET, QUIET_ON_PIECE, waitFor, type Calm } from "./polite";
import { forgetOpened, setWays } from "../soundfiles";
import recordings from "../sounds.json";
import { partsOf, partsWantedBy, type Recordings } from "../samples";
import type { Sound } from "../player";

/** A server with nothing in its library, and this answer for the editor. */
function server(zip: () => Response) {
  const went: string[] = [];
  const api = new Api("", () => "t", () => {}, async (path) => {
    went.push(path);
    if (path.endsWith(".zip")) return zip();
    if (path === "/api/viewer-settings") return new Response(JSON.stringify({}));
    return new Response(JSON.stringify(path === "/api/pieces" || path === "/api/setlists" ? [] : {}));
  });
  return { api, local: nothingKept(), went };
}

/** A device that keeps nothing, and remembers its facts. */
function nothingKept(): Local {
  const facts = new Map<string, unknown>();
  return { has: () => false, trusts: () => false, paths: () => [], prune: async () => {},
    fact: async (name: string) => facts.get(name), setFact: async (name: string, v: unknown) => { facts.set(name, v); } } as unknown as Local;
}

/** A library of one piece (`p`, version `v`) in one set list (`L`) whose own
 *  setting is the rest signs, with these common settings. */
function library(common: Record<string, unknown> = {}) {
  const went: string[] = [];
  const answers: Record<string, unknown> = {
    "/api/pieces": [{ id: "p", title: "A", current_version_id: "v" }],
    "/api/setlists": [{ id: "L", name: "Set", items: [{ piece_id: "p" }] }],
    "/api/setlists/L": { id: "L", name: "Set", items: [{ piece_id: "p" }] },
    "/api/pieces/p": { id: "p", title: "A", current_version_id: "v", scan_pages: 0 },
    "/api/pieces/p/versions?limit=0": { versions: [], next: null, total: 1, current: null },
    "/api/viewer-settings": { common, setlists: { L: { restStyle: "signs" } }, pieces: {} },
  };
  const api = new Api("", () => "t", () => {}, async (path) => {
    went.push(path);
    if (path.endsWith(".zip")) return new Response(new Uint8Array([0x50, 0x4b, 3, 4]));
    if (path.includes("/annotations")) return new Response(JSON.stringify({ cursor: 0, added: [], removed: [] }));
    return new Response(JSON.stringify(answers[path] ?? {}));
  });
  return { api, local: nothingKept(), went };
}

/** A server with `n` pieces (each with an original of two pages, the first
 *  forty in a set list), and a device that keeps what passes and its facts
 *  across a start of the app, as the shelf does. */
function big(n: number) {
  const went: string[] = [], kept = new Set<string>(), facts = new Map<string, unknown>();
  const server = { version: "0.7.3" };
  const pieces = Array.from({ length: n }, (_, i) => ({ id: `p${i}`, title: `P${i}`, current_version_id: `v${i}`, uploads: [{}] as unknown[] }));
  const list = { id: "L", name: "Set", items: pieces.slice(0, 40).map((p) => ({ piece_id: p.id })) };
  const answer = (path: string): unknown => {
    if (path === "/api/health") return { ok: true, version: server.version };
    if (path === "/api/pieces") return pieces;
    if (path === "/api/setlists") return [list];
    if (path === "/api/setlists/L") return list;
    if (path === "/api/viewer-settings") return { common: {}, setlists: { L: { restStyle: "signs" } }, pieces: {} };
    const m = /^\/api\/pieces\/(p\d+)$/.exec(path);
    if (m) return { ...pieces.find((p) => p.id === m[1]), scan_pages: 2 };
    if (path.includes("/annotations")) return { cursor: 0, added: [], removed: [] };
    if (path.endsWith("/versions?limit=0")) return { versions: [], next: null, total: 1, current: null };
    return {};
  };
  let open = 0, most = 0;
  const api = new Api("", () => "t", () => {}, async (path) => {
    went.push(path);
    open++; most = Math.max(most, open);
    await Promise.resolve();
    open--;
    // (the server's health and the viewer's settings are never kept: `local.ts`)
    if (path !== "/api/health" && !path.startsWith("/api/viewer-settings") && !path.includes("/annotations")) kept.add(path);
    if (path.endsWith(".zip")) return new Response(new Uint8Array([0x50, 0x4b, 3, 4]));
    return new Response(JSON.stringify(answer(path)));
  });
  const local = { has: (p: string) => kept.has(p), trusts: (p: string) => kept.has(p), paths: () => [...kept], prune: async () => {},
    fact: async (name: string) => facts.get(name), setFact: async (name: string, v: unknown) => { facts.set(name, structuredClone(v)); } } as unknown as Local;
  const run = () => keepAll(api, local, GUESSED, () => {}, () => false);
  return { api, local, went, kept, pieces, server, run, most: () => most };
}
/** The two shapes guessed for a device that has seen no screen of its own (`link.shapes`). */
const GUESSED = [{ width: 800, height: 1280 }, { width: 1280, height: 800 }];

describe("keeping the library on this device", () => {
  it("keeps all a device that has opened nothing needs to draw a set list's pages with no network", async () => {
    // The set list played offline on a new device (NOTES, "After the merge",
    // 2026-12-07) is drawn by this device's own editor: its code, what a
    // version's editor is given, and the index of the print in force alone
    // and in the set list.  No drawn page is kept, and none is needed.
    const { api, local, went } = library();
    expect(await keepAll(api, local, GUESSED, () => {}, () => false)).toBe(true);
    expect(went).toEqual(expect.arrayContaining(["/desk/sheeets.zip", "/api/versions/v/edit/desk",
      "/api/versions/v/view/s2100x3350?instruments=lines", "/api/versions/v/view/s2100x3350?instruments=lines&reststyle=signs"]));
  });
  it("keeps the same prints whichever shapes it guessed, where the paper is a sheet and not the window", async () => {
    // the built-in paper is 10x16: the screen's shape does not change the print
    const shapes = (sets: { width: number; height: number }[]) => printsOf("p", { common: {}, setlists: { L: { restStyle: "signs" } }, pieces: {} },
      [{ id: "L", name: "Set", items: [{ piece_id: "p" }] }] as never, sets);
    expect(shapes(GUESSED)).toEqual(shapes([{ width: 600, height: 960 }]));
    expect(shapes(GUESSED)).toEqual(["s2100x3350?instruments=lines", "s2100x3350?instruments=lines&reststyle=signs"]);
  });
  it("keeps an index for each way the device is held where the paper is the window", async () => {
    const { api, local, went } = library({ profile: "window" });
    await keepAll(api, local, GUESSED, () => {}, () => false);
    const indexes = went.filter((path) => path.startsWith("/api/versions/v/view/"));
    expect(new Set(indexes.map((path) => path.split("?")[0])).size).toBe(2);
  });
  it("goes on where the server has no editor to run here", async () => {
    // the catch covered only reading the answer, so a 404 on the zip stopped the whole run (Task 9 review, fix round 1)
    const { api, local, went } = server(() => new Response("no such file", { status: 404 }));
    expect(await keepAll(api, local, [{ width: 800, height: 1280 }], () => {}, () => false)).toBe(true);
    expect(went).toContain("/api/viewer-settings");
  });
});

describe("a start of the app with the library kept", () => {
  it("a piece looked at before a restart is not asked for again", async () => {
    const lib = big(3);
    expect(await lib.run()).toBe(true);
    lib.went.length = 0;
    expect(await lib.run()).toBe(true);           // the memo is on the shelf, not in memory
    expect(lib.went.some((p) => p.startsWith("/api/pieces/p") || p.startsWith("/api/versions/"))).toBe(false);
  });

  it("asks again for a piece whose row in the list changed, and for that piece only", async () => {
    const lib = big(3);
    await lib.run();
    lib.went.length = 0;
    lib.pieces[1].current_version_id = "v1b";
    await lib.run();
    const of = lib.went.filter((p) => /^\/api\/(pieces|versions)\//.test(p));
    expect(of).toContain("/api/versions/v1b/edit/desk");
    expect(of.every((p) => p.includes("p1") || p.includes("v1b"))).toBe(true);
  });

  it("looks at everything again when the server is another version, whose drawing an index kept before may not fit", async () => {
    const lib = big(3);
    await lib.run();
    lib.went.length = 0;
    lib.server.version = "0.7.4";
    await lib.run();
    expect(lib.went).toEqual(expect.arrayContaining(["/desk/sheeets.zip", "/api/pieces/p0", "/api/pieces/p2"]));
    expect(lib.went.filter((p) => p.includes("/view/")).length).toBe(6);       // two prints of each
  });

  it("asks again for a piece whose index is no longer kept, so that it still opens with no network", async () => {
    const lib = big(3);
    await lib.run();
    lib.went.length = 0;
    lib.kept.delete("/api/versions/v2/view/s2100x3350?instruments=lines");
    await lib.run();
    expect(lib.went.filter((p) => p.includes("/view/"))).toEqual(["/api/versions/v2/view/s2100x3350?instruments=lines",
      "/api/versions/v2/view/s2100x3350?instruments=lines&reststyle=signs"]);
  });

  it("looks at an unchanged piece again after a day or two", async () => {
    const lib = big(2);
    const now = Date.now();
    await lib.run();
    lib.went.length = 0;
    const clock = vi.spyOn(Date, "now").mockReturnValue(now + 2 * LOOK_AGAIN + 1);
    try { await lib.run(); } finally { clock.mockRestore(); }
    expect(lib.went).toEqual(expect.arrayContaining(["/api/pieces/p0", "/api/pieces/p1"]));
  });

  it("asks one thing at a time, each after its turn", async () => {
    const lib = big(4);
    let turns = 0;
    await keepAll(lib.api, lib.local, GUESSED, () => {}, () => false, async () => { turns++; });
    expect(lib.most()).toBe(1);
    // (the markings' sync is one turn and may ask more than once)
    expect(turns).toBeGreaterThanOrEqual(lib.went.length - lib.went.filter((p) => p.includes("/annotations")).length);
  });

  it("asks four things on a start with 171 unchanged pieces, where it asked 1,757", async () => {
    // The owner's library (2026-12-11): every start asked for every piece
    // again, about ten requests each, because what was looked at was kept in
    // memory only.  Measured with this library on the code before: 1,757.
    const lib = big(171);
    await lib.run();
    const first = lib.went.length;
    lib.went.length = 0;
    await lib.run();
    expect(first).toBeGreaterThan(1700);
    expect(lib.went).toEqual(["/api/health", "/api/pieces", "/api/setlists", "/api/viewer-settings"]);
  });
});

describe("the app's own sounds the pieces use", () => {
  // the app carries none (the owner, 2026-12-22: "On demand, kept"): with no network a piece would play stand-ins
  const all = recordings as unknown as Recordings, piece = { notes: [[0, 1, 60, 70, 0, "marimba"]], strokes: [[0, "floor", 60, 0, 0]], rolls: [] } as unknown as Sound;
  // the parts the piece's notes play (a sound is fetched in parts, 2026-12-23), and the rest of those two sounds
  const wanted = partsWantedBy(all, piece).map((p) => `/api/sounds/builtin/${p.sha}`);
  const rest = ["marimba", "tomlow"].flatMap((k) => partsOf(all.sounds[k]).map(([sha]) => `/api/sounds/builtin/${sha}`)).filter((p) => !wanted.includes(p));
  function played(fail = "", papers?: number) {
    const lib = library();
    const sound = { notes: [[0, 1, 60, 70, 0, "marimba"]], strokes: [[0, "floor", 60, 0, 0]], rolls: [] };
    // a device that keeps what passes and its facts, and a server of one version
    const kept = new Set<string>(), facts = new Map<string, unknown>();
    const api = new Api("", () => "t", () => {}, async (path) => {
      if (path !== "/api/health" && !path.includes("viewer-settings") && !path.includes("/annotations")) kept.add(path);
      if (path === "/api/health") return new Response(JSON.stringify({ version: "0.8.2" }));
      if (path.startsWith("/api/versions/v/sound?paper=")) { lib.went.push(path); return new Response(JSON.stringify({ ...sound, papers })); }
      if (path === "/api/versions/v/sound" && papers) { lib.went.push(path); return new Response(JSON.stringify({ ...sound, papers })); }
      if (path === "/api/versions/v/sound") { lib.went.push(path); return new Response(JSON.stringify(sound)); }
      return (lib.api as unknown as { fetcher: (p: string) => Promise<Response> }).fetcher(path);
    });
    const local = { has: (p: string) => kept.has(p), trusts: (p: string) => kept.has(p), paths: () => [...kept], prune: async () => {},
      fact: async (name: string) => facts.get(name), setFact: async (name: string, v: unknown) => { facts.set(name, structuredClone(v)); } } as unknown as Local;
    const order: string[] = [];
    forgetOpened();
    setWays({ fetch: async (path) => { order.push(path); return path.endsWith(fail) && fail ? new Response("{}", { status: 404 }) : new Response(path); },
      digest: async (bytes) => new TextDecoder().decode(bytes).split("/").pop()! });
    return { api, local, went: lib.went, order };
  }
  it("are fetched after the pieces, one at a time, each after the owner is idle", async () => {
    const { api, local, order } = played();
    const whole = await keepAll(api, local, GUESSED, () => {}, () => false, async () => { order.push("turn"); });
    expect(whole).toBe(true);
    const fetched = order.filter((o) => o.startsWith("/api/sounds/builtin/"));
    expect(wanted.length).toBe(2);
    expect(fetched.slice(0, 2).sort()).toEqual([...wanted].sort());
    expect(fetched.slice(2).sort()).toEqual([...rest].sort());
    for (const f of fetched) expect(order[order.indexOf(f) - 1]).toBe("turn");
  });
  it("are remembered with the piece, so an unchanged piece is not asked for its sound again", async () => {
    const { api, local, went } = played();
    await keepAll(api, local, GUESSED, () => {}, () => false);
    const asked = went.filter((p) => p.endsWith("/sound")).length;
    await keepAll(api, local, GUESSED, () => {}, () => false);
    expect(asked).toBe(1);
    expect(went.filter((p) => p.endsWith("/sound")).length).toBe(1);
  });
  it("of several printed parts each one's sound is kept: any of them may be on the stand with no network", async () => {
    const { api, local, went } = played("", 3);
    await keepAll(api, local, GUESSED, () => {}, () => false);
    expect(went.filter((p) => p.includes("/sound"))).toEqual(["/api/versions/v/sound", "/api/versions/v/sound?paper=1", "/api/versions/v/sound?paper=2"]);
    expect(local.trusts("/api/versions/v/sound?paper=2")).toBe(true);
  });
  it("one the server does not have leaves the copy not whole, to be tried again", async () => {
    const { api, local } = played(wanted[0].split("/").pop());
    expect(await keepAll(api, local, GUESSED, () => {}, () => false)).toBe(false);
  });
  it("come after the pages, which wait for no sound: on the tablet none was got ready for as long as sounds were still to come", async () => {
    // (0.9.2-beta.1, 2026-12-24: 5 s a sound, the last whole look 15 days before, no small picture made)
    const { api, local, order } = played(wanted[0].split("/").pop());
    await keepAll(api, local, GUESSED, () => {}, () => false, async () => {}, async () => { order.push("pages"); });
    expect(order[0]).toBe("pages");
    expect(order.filter((o) => o === "pages")).toHaveLength(1);
    expect(order.length).toBeGreaterThan(2);
  });
  it("and all the rest are here although one reading cannot be drawn: that is the server's answer, not something missing", async () => {
    // (one such piece in the owner's library, and no look had been whole since it was read, 2026-12-24)
    const { api, local, went } = played(), was = (api as unknown as { fetcher: (p: string) => Promise<Response> }).fetcher;
    (api as unknown as { fetcher: (p: string) => Promise<Response> }).fetcher = async (path) =>
      path.includes("/view/") ? new Response(JSON.stringify({ detail: "The reading could not be drawn." }), { status: 422 }) : was(path);
    expect(await keepAll(api, local, GUESSED, () => {}, () => false)).toBe(true);
    expect(went.some((p) => p.endsWith("/sound"))).toBe(true);
  });
  it("got ahead go their own way, so that they are not taken for the owner waiting for one", async () => {
    const { api, local, order } = played(), own: string[] = [];
    setWays({ ahead: async (path) => { own.push(path); return new Response(path); } });
    try { expect(await keepAll(api, local, GUESSED, () => {}, () => false)).toBe(true); } finally { setWays({ ahead: undefined }); }
    expect(own).toHaveLength(wanted.length + rest.length);
    expect(order).toEqual([]);
  });
});

describe("the copy's manners", () => {
  const at = (o: Partial<Calm>): Calm => ({ now: () => 100_000, hidden: () => false, onPiece: () => false, asking: () => 0, busyAt: () => 0, ...o });
  it("waits while the app is hidden or a screen's request is on its way", () => {
    expect(waitFor(at({ hidden: () => true }))).toBeGreaterThan(0);
    expect(waitFor(at({ asking: () => 1 }))).toBeGreaterThan(0);
    expect(waitFor(at({}))).toBe(0);
  });
  it("waits longer for quiet on a piece's screen, where the device draws the music", () => {
    expect(waitFor(at({ busyAt: () => 100_000 - QUIET }))).toBe(0);
    expect(waitFor(at({ busyAt: () => 100_000 - QUIET, onPiece: () => true }))).toBe(QUIET_ON_PIECE - QUIET);
  });
  it("does not wait for quiet off a piece's screen when asked to fetch now", () => {
    expect(waitFor(at({ busyAt: () => 100_000, eager: () => true }))).toBe(0);
    expect(waitFor(at({ busyAt: () => 100_000, eager: () => true, onPiece: () => true }))).toBe(QUIET_ON_PIECE);
  });
  it("goes on once the owner has stopped, and gives up when stopped", async () => {
    let now = 0, slept = 0;
    const c = at({ now: () => now, busyAt: () => 0 });
    await calm(c, () => false, async (ms) => { slept += ms; now += ms; });
    expect(slept).toBe(QUIET);
    let asked = 0;
    await calm(at({ hidden: () => true }), () => ++asked > 3, async () => {});
    expect(asked).toBe(4);
  });
});
