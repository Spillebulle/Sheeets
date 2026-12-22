// @vitest-environment jsdom
// The library's questions asked as the app starts, taken once by the library.
import { afterEach, describe, expect, it, vi } from "vitest";
import { route, session, way } from "./client.svelte";
import { askEarly, takeCopy, takeEarly } from "./early";

const answers: Record<string, unknown> = { "/api/pieces": [{ id: "p" }], "/api/formats": { export: [] }, "/api/setlists": [] };
const asked: string[] = [];
const realFetch = way.fetch;
function server(status = 200) {
  asked.length = 0;
  way.fetch = async (input: string) => {
    asked.push(input);
    return new Response(JSON.stringify(answers[input] ?? null), { status });
  };
}
afterEach(() => { way.fetch = realFetch; session.token = null; route.parts = ["library"]; vi.useRealTimers(); });

describe("asked early", () => {
  it("asks the three, once, with the token, and gives each answer once", async () => {
    server(); session.token = "t";
    askEarly();
    expect(asked.sort()).toEqual(["/api/formats", "/api/pieces", "/api/setlists"]);
    expect(await takeEarly("/api/pieces")).toEqual([{ id: "p" }]);
    expect(takeEarly("/api/pieces")).toBeNull();
    expect(await takeEarly("/api/setlists")).toEqual([]);
  });
  it("asks nothing without a token, or when the app opens elsewhere", () => {
    server();
    askEarly();
    session.token = "t"; route.parts = ["piece", "x", "play"];
    askEarly();
    expect(asked).toEqual([]);
  });
  it("a refusal is null, so the library asks again in the usual way (and nobody is signed out here)", async () => {
    server(401); session.token = "t";
    askEarly();
    expect(await takeEarly("/api/pieces")).toBeNull();
    expect(session.token).toBe("t");
  });
  it("is not used for another sign-in, or once it is old", async () => {
    server(); session.token = "t";
    askEarly();
    session.token = "u";
    expect(takeEarly("/api/pieces")).toBeNull();
    vi.useFakeTimers();
    session.token = "t";
    askEarly();
    vi.advanceTimersByTime(21_000);
    expect(takeEarly("/api/pieces")).toBeNull();
  });
});
