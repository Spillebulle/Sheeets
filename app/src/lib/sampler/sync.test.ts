import { beforeEach, describe, expect, it, vi } from "vitest";
import type { KeptSet } from "./store";

// the device's store and the server, both in memory
const files = new Map<string, Blob>(), sets = new Map<string, KeptSet>();
const server = { received: new Map<string, number>(), puts: [] as string[], set: null as unknown, lose: 0 };

vi.mock("./store", () => ({
  listSets: async () => [...sets.values()],
  getSet: async (id: string) => sets.get(id) ?? null,
  putSet: async (s: KeptSet) => void sets.set(s.id, s),
  dropSet: async (id: string) => { sets.delete(id); for (const k of [...files.keys()]) if (k.startsWith(`${id}\n`)) files.delete(k); },
  fileOf: async (id: string, p: string) => files.get(`${id}\n${p}`) ?? null,
  keepFile: async (id: string, p: string, b: Blob) => void files.set(`${id}\n${p}`, b),
  pathsOf: async (id: string) => [...files.keys()].filter((k) => k.startsWith(`${id}\n`)).map((k) => k.slice(id.length + 1)),
}));

class Refused extends Error { constructor(readonly status: number, readonly detail: unknown) { super("refused"); } }

vi.mock("../client.svelte", () => ({
  api: {
    post: async (_p: string, shas: string[]) => Object.fromEntries(shas.map((s) => [s, server.received.get(s) ?? 0])),
    request: async (method: string, path: string, body: Blob, _f: boolean, headers: Record<string, string>) => {
      const [, first, last] = /bytes (\d+)-(\d+)\/(\d+)/.exec(headers["Content-Range"])!.map(Number);
      const sha = path.split("/").pop()!, had = server.received.get(sha) ?? 0;
      if (server.lose && first > 0) { server.lose--; throw new Refused(409, { received: 0 }); }   // the server lost its pieces
      if (first > had) throw new Refused(409, { received: had });
      expect(body.size).toBe(last - first + 1);
      server.puts.push(`${sha.slice(0, 4)} ${first}-${last}`);
      server.received.set(sha, last + 1);
      return new Response("{}");
    },
    put: async (_p: string, body: unknown) => { server.set = body; return { updated: 77 }; },
  },
}));

const { compare, fromServer, merged, recordOf, send } = await import("./sync");

const kept = (id: string, server?: number): KeptSet => ({ id, name: id, format: "sfz", created: 1, bytes: 0, licence: null, says: null, instruments: [], warnings: [], server });
const listed = (id: string, updated: number) => ({ id, name: id, format: "sfz", bytes: 0, created: 1, updated, record: {} });

beforeEach(() => { files.clear(); sets.clear(); server.received.clear(); server.puts = []; server.set = null; server.lose = 0; });

describe("what a device does to match the server", () => {
  it("keeps sets new or changed there, drops sets sent and gone there, sends sets never sent", () => {
    const plan = compare([kept("same", 5), kept("older", 3), kept("gone", 4), kept("unsent")], [listed("same", 5), listed("older", 6), listed("new", 1)]);
    expect(plan.keep.map((s) => s.id)).toEqual(["older", "new"]);
    expect(plan.drop.map((s) => s.id)).toEqual(["gone"]);
    expect(plan.send.map((s) => s.id)).toEqual(["unsent"]);
  });

  it("sends a set's record without what is this device's own, and reads it back as sent", () => {
    const record = recordOf({ ...kept("a", 9), files: { "x.wav": "f" } });
    expect(record).not.toHaveProperty("server");
    expect(record).not.toHaveProperty("files");
    const back = fromServer({ ...listed("a", 12), record });
    expect(back.server).toBe(12);
    expect(back.files).toBeUndefined();
  });

  it("puts two devices' variants together, this one's winning where both have one", () => {
    const mine = { list: [{ id: "a", name: "mine" }], live: { k: "a" }, score: {} };
    const theirs = { list: [{ id: "a", name: "theirs" }, { id: "b", name: "b" }], live: { k: "b", j: "b" }, score: { s: "v:b" } };
    const both = merged(mine, theirs);
    expect(both.list.map((v) => v.name)).toEqual(["mine", "b"]);
    expect(both.live).toEqual({ k: "a", j: "b" });
    expect(both.score).toEqual({ s: "v:b" });
  });
});

describe("sending a set", () => {
  it("sends each recording once in pieces, then the record naming each by its sha256", async () => {
    sets.set("s", kept("s"));
    files.set("s\na.wav", new Blob([new Uint8Array(10).fill(1)]));
    files.set("s\nb.wav", new Blob([new Uint8Array(10).fill(1)]));    // the same bytes: sent once
    files.set("s\nc.wav", new Blob([new Uint8Array(3).fill(2)]));
    const seen: number[] = [];
    await send(sets.get("s")!, 4, (sent) => seen.push(sent));
    expect(server.puts.length).toBe(4);              // 10 bytes in 4s, and 3
    const body = server.set as { files: { path: string; sha: string; size: number }[] };
    expect(body.files.map((f) => f.path)).toEqual(["a.wav", "b.wav", "c.wav"]);
    expect(body.files[0].sha).toBe(body.files[1].sha);
    expect(body.files[0].sha).toMatch(/^[0-9a-f]{64}$/);
    expect(seen.at(-1)).toBe(13);
    expect(sets.get("s")!.server).toBe(77);
    expect(Object.keys(sets.get("s")!.files!)).toEqual(["a.wav", "b.wav", "c.wav"]);
  });

  it("carries on from what the server says it has", async () => {
    sets.set("s", kept("s"));
    files.set("s\na.wav", new Blob([new Uint8Array(10).fill(1)]));
    await send(sets.get("s")!, 4);
    server.puts = []; sets.set("s", kept("s"));
    const sha = (server.set as { files: { sha: string }[] }).files[0].sha;
    server.received.set(sha, 8);
    await send(sets.get("s")!, 4);
    expect(server.puts).toEqual([`${sha.slice(0, 4)} 8-9`]);
    server.puts = []; server.received.set(sha, 4); server.lose = 1;
    await send(sets.get("s")!, 4);
    expect(server.puts[0]).toBe(`${sha.slice(0, 4)} 0-3`);    // told it had nothing: from the start
  });
});

describe("SHA-256 in script", () => {
  it("is the browser's own, on the standard's examples and across a block's edge", async () => {
    const { sha256 } = await import("./sync");
    const { createHash } = await import("node:crypto");
    expect(sha256(new Uint8Array())).toBe("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
    expect(sha256(new TextEncoder().encode("abc"))).toBe("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    for (const n of [55, 56, 63, 64, 65, 1000, 100_003]) {
      const bytes = new Uint8Array(n).map((_, i) => (i * 31 + 7) & 255);
      expect(sha256(bytes)).toBe(createHash("sha256").update(bytes).digest("hex"));
    }
  });
});
