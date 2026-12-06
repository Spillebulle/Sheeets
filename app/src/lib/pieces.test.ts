import { describe, expect, it, vi } from "vitest";
import { Api } from "./api";
import { canRescan, deleteQuestion, removePiece, rescan } from "./pieces";
import type { Piece } from "./types";

function piece(state: "queued" | "running" | "done" | "failed" | null, versions = 1): Piece {
  return {
    id: "p1", title: "Prismatic", created: 0, current_version_id: versions ? "v1" : null,
    uploads: [], versions: Array.from({ length: versions }, (_, i) => ({ id: `v${i}`, created: 0, parent_id: null })),
    job: state && { id: "j", piece_id: "p1", state, stage: "", done: null, total: null, last_line: "",
      error: "", version_id: null, created: 0, finished: null },
  };
}

describe("pieces", () => {
  it("a piece waiting or being read cannot be queued again", () => {
    expect(canRescan(piece("queued"))).toBe(false);
    expect(canRescan(piece("running"))).toBe(false);
    expect(canRescan(piece("done"))).toBe(true);
    expect(canRescan(piece("failed"))).toBe(true);
  });

  it("asks before deleting, and says how many readings go with it", () => {
    expect(deleteQuestion(piece("done", 3))).toBe(
      "Delete “Prismatic”, its original and the 3 versions of its reading? This cannot be undone.");
    expect(deleteQuestion(piece("failed", 0))).toBe(
      "Delete “Prismatic” and its original? This cannot be undone.");
  });

  it("asks for the second engine only when told to", async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ job: { id: "j3", state: "queued" } }),
      { status: 200, headers: { "content-type": "application/json" } }));
    await rescan(new Api("", () => "t", vi.fn(), fetcher), "p1", true);
    const [, init] = (fetcher.mock.calls as unknown as [string, RequestInit][])[0];
    expect(JSON.parse(String(init.body))).toEqual({ thorough: true });
  });

  it("rescans and deletes through the piece's own routes", async () => {
    const fetcher = vi.fn(async () => new Response(JSON.stringify({ job: { id: "j2", state: "queued" } }),
      { status: 200, headers: { "content-type": "application/json" } }));
    const api = new Api("", () => "t", vi.fn(), fetcher);
    const job = await rescan(api, "p1");
    expect(job.id).toBe("j2");
    fetcher.mockImplementationOnce(async () => new Response(null, { status: 204 }));
    await removePiece(api, "p1");
    const calls = fetcher.mock.calls as unknown as [string, RequestInit][];
    expect(calls[0][1].body).toBeUndefined();
    expect(calls.map(([url, init]) => `${init.method} ${url}`)).toEqual([
      "POST /api/pieces/p1/rescan", "DELETE /api/pieces/p1"]);
  });
});
