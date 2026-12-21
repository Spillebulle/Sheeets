// @vitest-environment node
// What the device has is shown before the server is asked, and what is asked
// after something was said here is never older than it.
import { afterEach, describe, expect, it, vi } from "vitest";
import { Api } from "./api";
import { deviceFirst } from "./first";
import { Local } from "./offline/local";
import { memoryShelf } from "./offline/shelf";
import { way } from "./way";

const plain = { ...way };
afterEach(() => { Object.assign(way, plain); vi.useRealTimers(); });

type Row = { id: string; title: string; current_version_id: string };
/** One piece, `p1` at version `v1`, on a server that can be made to say
 *  nothing, and a device that keeps what passes. */
async function world(shelf = memoryShelf()) {
  const server = { up: true, silent: false, piece: { id: "p1", title: "Invented March", current_version_id: "v1" } as Row | null, asked: [] as string[], refuse: 0,
    hold: null as Promise<void> | null };
  const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const network = async (url: string, init: RequestInit = {}) => {
    const path = url.replace("https://s", ""), method = init.method ?? "GET";
    server.asked.push(`${method} ${path}`);
    if (!server.up) throw new TypeError("Failed to fetch");
    if (server.silent) return new Promise<Response>((_, no) => { init.signal?.addEventListener("abort", () => no(new DOMException("stopped", "AbortError"))); });
    const answer = ((): Response => {
      if (server.refuse) return json({ detail: "Sign in again." }, server.refuse);
      if (path === "/api/health") return json({ ok: true });
      if (path === "/api/pieces") return json(server.piece ? [server.piece] : []);
      if (path === "/api/pieces/p1") {
        if (!server.piece) return json({ detail: "There is no such piece." }, 404);
        if (method === "PUT") {
          const body = JSON.parse(String(init.body)) as Partial<Row>;
          // (a new name is written into the file, which makes a version)
          server.piece = { ...server.piece, ...body, ...(body.title ? { current_version_id: "v9" } : {}) };
          return json({ ...server.piece, version: body.title ? "v9" : null });
        }
        return json(server.piece);
      }
      const row = /^\/api\/versions\/(v\d+)$/.exec(path);
      if (row) return json({ id: row[1], piece_id: "p1", doubts: [] });
      if (path.endsWith("/edits")) { server.piece!.current_version_id = "v2"; return json({ version: "v2" }); }
      return json({ detail: "Nothing there." }, 404);
    })();
    // (worked out when it was asked; it arrives later)
    if (server.hold && method === "GET") await server.hold;
    return answer;
  };
  const local = new Local(shelf, network, () => "https://s", () => "token");
  await local.open();
  way.kept = (path) => local.atHand(path);
  const signedOut = vi.fn();
  return { server, local, shelf, signedOut, api: new Api("https://s", () => "token", signedOut, local.fetch) };
}
const PIECE = "/api/pieces/p1";

describe("a screen that opens on something", () => {
  it("shows what the device has with a server that never answers", async () => {
    const { server, api } = await world();
    await api.get(PIECE);
    server.silent = true;
    const got = await deviceFirst<Row>(api, PIECE);           // no clock is moved: nothing is waited for
    expect([got.kept, got.value.title]).toEqual([true, "Invented March"]);
  });
  it("is told what the server has otherwise, and nothing where it is the same", async () => {
    const { server, api } = await world();
    await api.get(PIECE);
    expect(await (await deviceFirst<Row>(api, PIECE)).later).toBeNull();
    server.piece!.current_version_id = "v7";
    const got = await deviceFirst<Row>(api, PIECE);
    expect(got.value.current_version_id).toBe("v1");
    expect((await got.later)?.current_version_id).toBe("v7");
    expect((await deviceFirst<Row>(api, PIECE)).value.current_version_id).toBe("v7");      // and kept
  });
  it("asks as before where the device has nothing, and in a browser", async () => {
    const { server, api } = await world();
    const first = await deviceFirst<Row>(api, PIECE);
    expect([first.kept, first.value.id, await first.later]).toEqual([false, "p1", null]);
    way.kept = plain.kept;
    expect((await deviceFirst<Row>(api, PIECE)).kept).toBe(false);
    expect(server.asked).toEqual([`GET ${PIECE}`, `GET ${PIECE}`]);
  });
  it("hears that the thing is gone, and the copy lets go of it", async () => {
    const { server, api, local } = await world();
    await api.get(PIECE);
    server.piece = null;
    const got = await deviceFirst<Row>(api, PIECE);
    await expect(got.later).rejects.toMatchObject({ status: 404 });
    expect(local.has(PIECE)).toBe(false);
  });
  it("a token the server no longer takes signs out, though the copy was shown", async () => {
    const { server, api, signedOut } = await world();
    await api.get(PIECE);
    server.refuse = 401;
    expect(await (await deviceFirst<Row>(api, PIECE)).later).toBeNull();
    expect(signedOut).toHaveBeenCalledTimes(1);
  });
  it("with no network shows what was kept, and is told nothing", async () => {
    const { server, api, local } = await world();
    await api.get(PIECE);
    server.up = false;
    const got = await deviceFirst<Row>(api, PIECE);
    expect([got.kept, await got.later, local.online]).toEqual([true, null, false]);
  });
});

describe("the check behind the screen", () => {
  it("is never answered from the copy, however long the server takes", async () => {
    vi.useFakeTimers();
    const { server, api } = await world();
    await api.get(PIECE);
    server.silent = true;
    const asked = api.get(PIECE, "now").then(() => "answered", (e) => e.status);
    await vi.advanceTimersByTimeAsync(10_000);                // a plain question has the copy after 4 s
    expect(await Promise.race([asked, Promise.resolve("still asking")])).toBe("still asking");
    await vi.advanceTimersByTimeAsync(15_000);
    expect(await asked).toBe(0);
  });
  it("is asked again where something was said here while it was on its way", async () => {
    const { server, api } = await world();
    await api.get(PIECE); await api.get("/api/versions/v1");
    let go = () => {};
    server.hold = new Promise((done) => { go = done; });
    const got = await deviceFirst<Row>(api, PIECE);
    await new Promise((r) => setTimeout(r, 0));                // answered as it was before the edit, and on its way
    await api.post("/api/versions/v1/edits", { ops: [] });
    server.hold = null; go();
    expect((await got.later)?.current_version_id).toBe("v2");
    expect((await deviceFirst<Row>(api, PIECE)).value.current_version_id).toBe("v2");
  });
});

describe("after something was said here", () => {
  it("a piece edited opens on its new version, and its list is asked for, also after the app is closed", async () => {
    const shelf = memoryShelf();
    const { api, local } = await world(shelf);
    await api.get(PIECE); await api.get("/api/pieces"); await api.get("/api/versions/v1");
    await api.post("/api/versions/v1/edits", { ops: [] });
    expect((await deviceFirst<Row>(api, PIECE)).value.current_version_id).toBe("v2");
    expect(local.trusts("/api/pieces")).toBe(false);
    const again = await world(shelf);
    expect([again.local.trusts("/api/pieces"), again.local.has("/api/pieces")]).toEqual([false, true]);
    await again.api.get("/api/pieces");
    expect(again.local.trusts("/api/pieces")).toBe(true);
  });
  it("an edit whose answer never came leaves the piece doubtful, so the server is asked first", async () => {
    const { server, api, local } = await world();
    await api.get(PIECE); await api.get("/api/versions/v1");
    server.up = false;
    await expect(api.post("/api/versions/v1/edits", { ops: [] })).rejects.toBeTruthy();
    expect(local.trusts(PIECE)).toBe(false);
    server.up = true; server.piece!.current_version_id = "v2";   // it had been done
    await local.check();
    expect(await deviceFirst<Row>(api, PIECE)).toMatchObject({ kept: false, value: { current_version_id: "v2" } });
  });
  it("another version chosen as the current one, and a new name, are there at once", async () => {
    const { api } = await world();
    await api.get(PIECE); await api.get("/api/pieces");
    await api.put(PIECE, { current_version_id: "v5" });
    expect((await deviceFirst<Row>(api, PIECE)).value.current_version_id).toBe("v5");
    await api.put(PIECE, { title: "Invented Waltz" });
    expect((await deviceFirst<Row>(api, PIECE)).value).toMatchObject({ title: "Invented Waltz", current_version_id: "v9" });
  });
  it("asking for a drawing or a sound makes nothing doubtful", async () => {
    const { api, local } = await world();
    await api.get(PIECE); await api.get("/api/versions/v1");
    await api.post("/api/versions/v1/edit/preview", { ops: [] }).catch(() => {});
    expect([local.trusts(PIECE), local.trusts("/api/versions/v1")]).toEqual([true, true]);
  });
});
