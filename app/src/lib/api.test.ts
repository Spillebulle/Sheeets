import { describe, expect, it, vi } from "vitest";
import { Api, ApiError } from "./api";

function answer(status: number, body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), {
    status, headers: { "content-type": "application/json" },
  }));
}

describe("Api", () => {
  it("a 401 signs the user out with a sentence", async () => {
    const signedOut = vi.fn();
    const api = new Api("", () => "old-token", signedOut, answer(401, { detail: "Sign in to continue." }));
    await expect(api.get("/api/pieces")).rejects.toBeInstanceOf(ApiError);
    expect(signedOut).toHaveBeenCalledWith("You have been signed out. Sign in again.");
  });

  it("a server error shows the server's sentence", async () => {
    const api = new Api("", () => "t", vi.fn(), answer(422, { detail: "cat.pdf: This file is not a PDF or an image Sheeets can read." }));
    await expect(api.post("/api/pieces", new FormData())).rejects.toThrow(
      "cat.pdf: This file is not a PDF or an image Sheeets can read.");
  });

  it("sends the token as a bearer header", async () => {
    const fetcher = answer(200, { ok: true });
    const api = new Api("https://x", () => "abc", vi.fn(), fetcher);
    await api.get("/api/health");
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("https://x/api/health");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer abc");
  });

  it("an unreachable server says so in a sentence", async () => {
    const api = new Api("", () => null, vi.fn(), vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(api.get("/api/health")).rejects.toThrow("The server could not be reached.");
  });
});

describe("following a job", () => {
  function stream(text: string) {
    return new Response(text, { status: 200, headers: { "content-type": "text/event-stream" } });
  }

  it("reconnects when the stream ends before the job does", async () => {
    // A proxy closes a quiet response; the row froze at an old stage (review I4).
    const fetcher = vi.fn()
      .mockResolvedValueOnce(stream('event: progress\ndata: {"state":"running"}\n\n'))
      .mockResolvedValueOnce(stream('event: done\ndata: {"state":"done"}\n\n'));
    const api = new Api("", () => "t", vi.fn(), fetcher as never);
    const seen: string[] = [];
    await new Promise<void>((resolve) => {
      api.follow<{ state: string }>("/api/jobs/j/events", (name) => {
        seen.push(name);
        if (name === "done") resolve();
      }, 1);
    });
    expect(seen).toEqual(["progress", "done"]);
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
});
