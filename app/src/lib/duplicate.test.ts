import { describe, expect, it, vi } from "vitest";
import { OFFLINE, UNSENT, duplicatePiece, markingsLine, whyNot } from "./duplicate";
import type { Api } from "./api";
import type { Piece } from "./types";

const piece: Piece = { id: "p1", title: "Prismatic", created: 0, current_version_id: "v1", uploads: [], versions: [], job: null, markings: 0 };

/** An api whose piece has this many markings; what was posted is kept. */
function server(markings: number) {
  const posted: [string, unknown][] = [];
  const api = {
    get: vi.fn(async <T>(path: string) => (path.includes("/annotations") ? { cursor: 0, added: [], removed: [] } : { ...piece, markings }) as T),
    post: vi.fn(async <T>(path: string, body?: unknown) => { posted.push([path, body]); return { ...piece, id: "p2", title: "Prismatic (copy)" } as T; }),
  };
  return { api: api as unknown as Pick<Api, "get" | "post">, posted };
}

describe("duplicating a piece", () => {
  it("needs the server, and a piece that has reached it", () => {
    expect(whyNot(piece, true)).toBe("");
    expect(whyNot(piece, false)).toBe(OFFLINE);
    expect(whyNot({ ...piece, unsent: true }, true)).toBe(UNSENT);
  });

  it("says how many markings there are in words", () => {
    expect(markingsLine("Prismatic", 1)).toBe("“Prismatic” has one marking drawn on it: pen, stamps or text.");
    expect(markingsLine("Prismatic", 12)).toBe("“Prismatic” has 12 markings drawn on it: pen, stamps or text.");
  });

  it("asks nothing where the piece has no markings", async () => {
    const { api, posted } = server(0);
    const ask = vi.fn(async () => true);
    const made = await duplicatePiece(api, piece, ask);
    expect(ask).not.toHaveBeenCalled();
    expect(posted).toEqual([["/api/pieces/p1/duplicate", { markings: false }]]);
    expect(made?.id).toBe("p2");
  });

  it("asks where it has markings, and sends the answer", async () => {
    for (const answer of [true, false]) {
      const { api, posted } = server(3);
      const ask = vi.fn(async () => answer);
      await duplicatePiece(api, piece, ask);
      expect(ask).toHaveBeenCalledWith("Prismatic", 3);
      expect(posted.filter(([path]) => path.endsWith("/duplicate"))).toEqual([["/api/pieces/p1/duplicate", { markings: answer }]]);
    }
  });

  it("makes no copy when the question is closed", async () => {
    const { api, posted } = server(3);
    expect(await duplicatePiece(api, piece, async () => null)).toBeNull();
    expect(posted.filter(([path]) => path.endsWith("/duplicate"))).toEqual([]);
  });
});
