// @vitest-environment node
import { describe, expect, it } from "vitest";
import { Api } from "../api";
import type { Setlist } from "../setlists";
import type { Piece, Version } from "../types";
import { Local } from "./local";
import { memoryShelf, type Shelf } from "./shelf";

const piece = (id: string, title: string): Piece => ({ id, title, created: 1, current_version_id: `v-${id}`, versions: [], uploads: [], job: null });

/** A server in a few lines, whose network can be cut, also after it has done
 *  what it was asked and before it has said so. */
function world() {
  const state = {
    up: true, mute: false, status: 0,
    pieces: [piece("aaaaaa", "March"), piece("bbbbbb", "Waltz")],
    lists: [] as Setlist[],
    doubts: ["open", "open"],
    asked: [] as string[],
  };
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const serve = async (method: string, path: string, body: unknown): Promise<Response> => {
    if (path === "/api/health") return json({ ok: true, version: "1" });
    if (state.status && method !== "GET") return json({ detail: "No." }, state.status);
    if (path === "/api/pieces" && method === "GET") return json(state.pieces);
    if (path === "/api/pieces" && body instanceof FormData) {
      const id = String(body.get("id"));
      if (!state.pieces.some((p) => p.id === id)) {
        const file = body.get("files") as File;
        state.pieces.unshift({ ...piece(id, String(body.get("title") ?? file.name)), current_version_id: null, uploads: [{ position: 0, filename: file.name, media_type: file.type }] });
      }
      return json({ piece: state.pieces.find((p) => p.id === id), job: null });
    }
    if (path === "/api/setlists" && method === "GET") return json(state.lists);
    if (path === "/api/setlists") {
      const b = body as Setlist;
      if (!state.lists.some((l) => l.id === b.id)) state.lists.unshift({ id: b.id, name: b.name, items: [], created: 1, updated: 1, revision: 0 });
      return json(state.lists.find((l) => l.id === b.id));
    }
    const list = /^\/api\/setlists\/([^/]+)$/.exec(path);
    if (list) {
      const found = state.lists.find((l) => l.id === list[1]);
      if (!found) return json({ detail: "There is no such set list." }, 404);
      if (method === "DELETE") { state.lists = state.lists.filter((l) => l !== found); return new Response(null, { status: 204 }); }
      if (method === "PUT") Object.assign(found, body as object);
      return json(found);
    }
    if (path === "/api/versions/v-aaaaaa") return json({ id: "v-aaaaaa", doubts: state.doubts.map((s, index) => ({ index, state: s })) });
    const doubt = /^\/api\/versions\/v-aaaaaa\/doubts\/(\d+)$/.exec(path);
    if (doubt) { state.doubts[Number(doubt[1])] = (body as { state: string }).state; return json({}); }
    if (path === "/api/versions/v-aaaaaa/edit/desk") return json({ music: "<score/>", title: "March", spans: [] });
    if (path === "/api/versions/v-aaaaaa/edit/preview") return json({ page: 1 });
    if (path === "/desk/sheeets.zip") return new Response(new Uint8Array([0x50, 0x4b, 3, 4]), { headers: { "Content-Type": "application/zip" } });
    if (/\/scan\/\d+\.png/.test(path)) return new Response(new Uint8Array([0x89, 0x50]), { headers: { "Content-Type": "image/png" } });
    if (/\/view\/s2100x\d+/.test(path)) return json({ pages: 1, drawn: "d", of: path });
    return json({ detail: "Nothing there." }, 404);
  };
  const network = async (url: string, init: RequestInit = {}) => {
    const path = url.replace("https://s", ""), method = init.method ?? "GET";
    state.asked.push(`${method} ${path}`);
    if (!state.up) throw new TypeError("Failed to fetch");
    const body = typeof init.body === "string" ? JSON.parse(init.body) : init.body;
    const answer = await serve(method, path, body);
    if (state.mute) throw new TypeError("network changed");
    return answer;
  };
  const tell = { back: 0, written: 0, queued: 0 };
  const device = async (shelf: Shelf, first: string[] = []) => {
    const local = new Local(shelf, network, () => "https://s", () => "token", { changed() {}, back: () => { tell.back++; },
      written: (queued) => { tell.written++; if (queued) tell.queued++; } });
    await local.open(first);
    return { local, api: new Api("https://s", () => "token", () => {}, local.fetch) };
  };
  return { state, tell, device };
}

describe("with no network", () => {
  it("what was answered before is answered again, also after the app is closed", async () => {
    const w = world(), shelf = memoryShelf();
    await (await w.device(shelf)).api.get("/api/pieces");
    w.state.up = false;
    const { local, api } = await w.device(shelf);
    expect((await api.get<Piece[]>("/api/pieces")).map((p) => p.title)).toEqual(["March", "Waltz"]);
    expect(local.online).toBe(false);
  });

  it("what the first screen opens on is read as the copy is opened, and never given once it was written again", async () => {
    const w = world(), shelf = memoryShelf(), titles = async (local: Local) => ((await (await local.atHand("/api/pieces"))!.json()) as Piece[]).map((p) => p.title);
    await (await w.device(shelf)).api.get("/api/pieces");
    let read = 0;
    const counting = { ...shelf, get: ((store, key) => { if (store === "answers") read++; return shelf.get(store, key); }) as Shelf["get"] };
    const { local, api } = await w.device(counting, ["/api/pieces", "/api/setup"]);
    expect(read).toBe(2);
    expect(await titles(local)).toEqual(["March", "Waltz"]);
    expect(read).toBe(2);
    expect(await titles(local)).toEqual(["March", "Waltz"]);
    const again = await w.device(shelf, ["/api/pieces"]);
    w.state.pieces = [piece("cccccc", "Galop")];
    await again.api.get("/api/pieces");
    expect(await titles(again.local)).toEqual(["Galop"]);
    void api;
  });

  it("the editor this device runs, and what it is given to start, are there with no network; what it is asked is not", async () => {
    const w = world(), shelf = memoryShelf();
    const first = await w.device(shelf);
    await first.api.get("/api/versions/v-aaaaaa/edit/desk");
    await (await first.api.request("GET", "/desk/sheeets.zip", undefined, true)).arrayBuffer();
    await first.api.post("/api/versions/v-aaaaaa/edit/preview", { ops: [] });
    w.state.up = false;
    const { api } = await w.device(shelf);
    expect((await api.get<{ title: string }>("/api/versions/v-aaaaaa/edit/desk")).title).toBe("March");
    expect(new Uint8Array(await (await api.request("GET", "/desk/sheeets.zip", undefined, true)).arrayBuffer())[0]).toBe(0x50);
    await expect(api.post("/api/versions/v-aaaaaa/edit/preview", { ops: [] })).rejects.toMatchObject({ status: 0 });
  });

  it("what was never here says why it cannot be shown", async () => {
    const w = world();
    const { api } = await w.device(memoryShelf());
    w.state.up = false;
    await expect(api.get("/api/pieces")).rejects.toMatchObject({ status: 0, message: expect.stringContaining("offline") });
  });

  it("an edit and a reading are refused at once, not queued", async () => {
    const w = world();
    const { local, api } = await w.device(memoryShelf());
    w.state.up = false;
    await expect(api.post("/api/versions/v-aaaaaa/edits", { ops: [] })).rejects.toMatchObject({ status: 0 });
    await expect(api.post("/api/versions/v-aaaaaa/doubts/0/take")).rejects.toMatchObject({ status: 0 });
    await expect(api.put("/api/pieces/aaaaaa", { current_version_id: "other" })).rejects.toMatchObject({ status: 0 });
    expect(local.waiting).toBe(0);
  });

  it("a set list made, filled and renamed is there, and reaches the server in order", async () => {
    const w = world(), shelf = memoryShelf();
    const { local, api } = await w.device(shelf);
    await api.get("/api/pieces"); await api.get("/api/setlists");
    w.state.up = false;
    const made = await api.post<Setlist>("/api/setlists", { name: "Friday" });
    await api.put(`/api/setlists/${made.id}`, { items: [{ id: "e1", piece_id: "bbbbbb", note: "" }] });
    await api.put(`/api/setlists/${made.id}`, { name: "Saturday" });
    const here = await api.get<Setlist>(`/api/setlists/${made.id}`);
    expect([here.name, here.items[0].title]).toEqual(["Saturday", "Waltz"]);
    expect((await api.get<Setlist[]>("/api/setlists")).map((l) => l.name)).toEqual(["Saturday"]);
    expect(local.waiting).toBe(3);

    // the app is closed and opened; the network is back
    const again = await w.device(shelf);
    expect(again.local.waiting).toBe(3);
    w.state.up = true;
    await again.local.flush();
    expect(again.local.waiting).toBe(0);
    expect(w.state.lists).toMatchObject([{ id: made.id, name: "Saturday", items: [{ piece_id: "bbbbbb" }] }]);
    expect(w.tell.written).toBe(1);
    expect(w.tell.queued).toBe(1);
  });

  it("a change sent while online is not told as what waited, so the library is not loaded again for it", async () => {
    // Library loads everything again when what waited has been sent
    // (`link.sent`); every rename sent online did that too (2026-12-11).
    const w = world();
    const { api } = await w.device(memoryShelf());
    await api.get("/api/setlists");
    await api.post<Setlist>("/api/setlists", { name: "Friday" });
    expect([w.tell.written, w.tell.queued]).toEqual([1, 0]);
  });

  it("the server is not asked how things are until it has been told", async () => {
    const w = world();
    const { local, api } = await w.device(memoryShelf());
    await api.get("/api/versions/v-aaaaaa");
    w.state.up = false;
    await api.put("/api/versions/v-aaaaaa/doubts/1", { state: "right" });
    w.state.up = true;
    expect(await local.check()).toBe(true);
    const version = await api.get<Version>("/api/versions/v-aaaaaa");
    expect(version.doubts.map((d) => d.state)).toEqual(["open", "right"]);
    const order = w.state.asked.filter((a) => a.includes("v-aaaaaa"));
    expect(order.indexOf("PUT /api/versions/v-aaaaaa/doubts/1")).toBeLessThan(order.lastIndexOf("GET /api/versions/v-aaaaaa"));
  });

  it("an upload keeps its bytes and is one piece however often it is sent", async () => {
    const w = world();
    const { local, api } = await w.device(memoryShelf());
    await api.get("/api/pieces");
    w.state.mute = true;                       // it arrives, and the answer does not
    const form = new FormData();
    form.append("title", "New"); form.append("files", new File(["%PDF"], "new.pdf", { type: "application/pdf" }), "new.pdf");
    const { piece: made } = await api.post<{ piece: Piece }>("/api/pieces", form);
    expect([made.unsent, made.title, local.waiting]).toEqual([true, "New", 1]);
    expect((await api.get<Piece[]>("/api/pieces"))[0].id).toBe(made.id);
    w.state.mute = false;
    await local.check();
    await local.flush();
    expect(w.state.pieces.filter((p) => p.title === "New").length).toBe(1);
    expect((await api.get<Piece[]>("/api/pieces"))[0].unsent).toBeUndefined();
  });

  it("what the server refuses is set aside and named, and what is behind it goes", async () => {
    const w = world();
    const { local, api } = await w.device(memoryShelf());
    await api.get("/api/setlists"); await api.get("/api/versions/v-aaaaaa");
    w.state.up = false;
    await api.put("/api/setlists/gone42", { name: "Was deleted elsewhere" });
    await api.put("/api/versions/v-aaaaaa/doubts/0", { state: "wrong" });
    w.state.up = true;
    await local.flush();
    expect(local.refused).toEqual([{ what: "Changes to a set list", why: "There is no such set list." }]);
    expect([local.waiting, w.state.doubts[0]]).toEqual([0, "wrong"]);
  });

  it("a server that fails is tried again before it is given up, and nothing is lost meanwhile", async () => {
    const w = world();
    const { local, api } = await w.device(memoryShelf());
    await api.get("/api/versions/v-aaaaaa");
    w.state.up = false;
    await api.put("/api/versions/v-aaaaaa/doubts/0", { state: "wrong" });
    w.state.up = true; w.state.status = 500;
    for (let i = 0; i < 4; i++) { await local.flush(); expect(local.waiting).toBe(1); }
    w.state.status = 0;
    await local.flush();
    expect([local.waiting, w.state.doubts[0], local.refused.length]).toEqual([0, "wrong", 0]);
  });

  it("a page laid out for another shape of screen is shown where the asked one is not here", async () => {
    const w = world();
    const { api } = await w.device(memoryShelf());
    const index = (h: number) => `/api/versions/v-aaaaaa/view/s2100x${h}?instruments=lines`;
    const page = (h: number) => `/api/versions/v-aaaaaa/view/s2100x${h}/1.svg?instruments=lines&drawn=d`;
    for (const h of [1300, 3350]) { await api.get(index(h)); await api.text(page(h)); }
    w.state.up = false;
    expect(await api.get(index(3200))).toMatchObject({ of: index(3350) });
    expect(await api.text(page(3200))).toContain("s2100x3350");
    await expect(api.get("/api/versions/v-aaaaaa/view/s2100x3350")).rejects.toThrow();     // other headings are another page
  });
});

describe("with a network", () => {
  it("a page that never changes is fetched once, and the list of pieces every time", async () => {
    const w = world();
    const { api } = await w.device(memoryShelf());
    const page = "/api/pieces/p1/scan/1.png?width=1200";
    await api.text(page); await api.text(page);
    expect(w.state.asked.filter((a) => a === `GET ${page}`).length).toBe(1);
    await api.get("/api/pieces");
    w.state.pieces[0].title = "March, again";
    expect((await api.get<Piece[]>("/api/pieces"))[0].title).toBe("March, again");
  });

  it("says at once whether an answer still stands: another thing once it is written anew, nothing while it is in doubt or on its way", async () => {
    const w = world(), { local, api } = await w.device(memoryShelf()), path = "/api/pieces";
    expect(local.stands(path)).toBeNull();
    await api.get(path);
    const was = local.stands(path);
    expect(was).not.toBeNull();
    expect(local.stands(path)).toBe(was);
    await api.post("/api/pieces/aaaaaa/duplicate").catch(() => {});
    expect(local.stands(path)).toBeNull();
    await api.get(path);
    const now = local.stands(path);
    expect(now).not.toBeNull();
    expect(now).not.toBe(was);
  });

  it("signing out leaves nothing, and only letting go of the copy keeps what is unsent", async () => {
    const w = world(), shelf = memoryShelf();
    const { local, api } = await w.device(shelf);
    await api.get("/api/setlists");
    w.state.up = false;
    await api.post("/api/setlists", { name: "Friday" });
    await local.clear(false);
    expect([local.waiting, local.paths().length, local.size]).toEqual([1, 0, 0]);
    await local.clear(true);
    expect([local.waiting, (await shelf.keys("queue")).length]).toEqual([0, 0]);
  });
});
