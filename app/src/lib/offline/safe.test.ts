// @vitest-environment node
import { describe, expect, it } from "vitest";
import { LEAVE, memorySafe, nameOf, nativeSafe, opened, PIECE, Twin, type Source } from "./safe";

/** The commands of `src-tauri/src/safe.rs`, as they answer. */
function commands(short = false) {
  const files = new Map<string, Uint8Array>(), coming = new Map<string, number[]>();
  const calls: string[] = [];
  const invoke = async <T,>(cmd: string, a: Record<string, unknown> = {}): Promise<T> => {
    calls.push(cmd);
    const id = `${a.space}/${a.name}`;
    if (cmd === "safe_put") {
      if (a.at === 0) { const head = new TextEncoder().encode(a.head as string); coming.set(id, [...new Uint8Array(new Uint32Array([head.length]).buffer), ...head]); }
      const all = coming.get(id)!;
      for (const c of atob(a.data as string)) all.push(c.charCodeAt(0));
      if (a.last) files.set(id, new Uint8Array(all));
      return undefined as T;
    }
    if (cmd === "safe_get") { const f = files.get(id); if (!f) throw new Error("none"); return (short ? [...f] : f.slice().buffer) as T; }
    throw new Error(cmd);
  };
  return { invoke, calls };
}

describe("the files", () => {
  it("take a body in pieces and give it back whole", async () => {
    for (const long of [0, 1, PIECE, PIECE + 1, PIECE * 2 + 7]) {
      const { invoke, calls } = commands(), safe = nativeSafe(invoke), body = new Uint8Array(long).map((_, i) => i * 31);
      await safe.put("copy", "a", { k: "é" }, body);
      expect(calls.length).toBe(Math.max(1, Math.ceil(long / PIECE)));
      const got = await safe.get("copy", "a");
      expect(got!.head).toEqual({ k: "é" });
      expect(Buffer.from(got!.body).equals(Buffer.from(body))).toBe(true);
    }
  });
  it("give a short one back as numbers on Android", async () => {
    const safe = nativeSafe(commands(true).invoke);
    await safe.put("said", "a", { k: 1 }, new Uint8Array([1, 255]));
    expect([...(await safe.get("said", "a"))!.body]).toEqual([1, 255]);
  });
  it("one that is no record is none", () => {
    expect(opened(new Uint8Array([1]))).toBeNull();
    expect(opened(new Uint8Array([9, 0, 0, 0, 1]))).toBeNull();
    expect(opened(new Uint8Array([1, 0, 0, 0, 33]))).toBeNull();
  });
  it("what was asked for before the app's code came is used once", async () => {
    let asked = 0;
    const safe = nativeSafe(async <T,>() => { asked++; return [["b", "{\"n\":2}"]] as T; }, { said: Promise.resolve([["a", "{\"n\":1}"]]) });
    expect(await safe.heads("said")).toEqual([["a", { n: 1 }]]);
    expect(await safe.heads("said")).toEqual([["b", { n: 2 }]]);
    expect(asked).toBe(1);
  });
  it("two keys do not share a name", () => {
    const names = new Set(Array.from({ length: 20_000 }, (_, i) => nameOf(`/api/pieces/${i}`)));
    expect(names.size).toBe(20_000);
    expect([...names].every((n) => /^[a-z0-9_]{3,40}$/.test(n))).toBe(true);
  });
});

function twin(space: "drawn" | "sounds" = "drawn") {
  const safe = memorySafe(), here = new Map<string, string>();
  const source: Source = { all: async () => new Map(here), read: async (k) => (here.has(k) ? { stamp: here.get(k)!, head: { k }, body: async () => new TextEncoder().encode(here.get(k)!) } : null) };
  const made = () => new Twin(safe, space, async () => source);
  const all = async (t: Twin) => { await t.look(); while (await t.step()); };
  return { safe, here, made, all, files: () => safe.held.get(space)?.size ?? 0 };
}

describe("a twin", () => {
  it("copies what is new and what is another, and not what is the same", async () => {
    const { safe, here, made, all, files } = twin();
    here.set("a", "1").set("b", "1");
    await all(made());
    expect(files()).toBe(2);
    let puts = 0;
    const put = safe.put;
    safe.put = async (...a) => { puts++; return put(...a); };
    here.set("b", "2");
    const next = made();
    await all(next);
    expect([puts, files()]).toEqual([1, 2]);
    expect(new TextDecoder().decode((await next.read("b"))!.body)).toBe("2");
  });
  it("a source that comes up empty empties nothing", async () => {
    const { here, made, all, files } = twin();
    for (let i = 0; i < 30; i++) here.set(`k${i}`, "1");
    await all(made());
    here.clear();
    await all(made());
    expect(files()).toBe(30);
    // Nor one that has come back in part.
    for (let i = 0; i < 20; i++) here.set(`k${i}`, "1");
    await all(made());
    expect(files()).toBe(30);
  });
  it("tidies a few that were let go of as the app was closed, but no recording", async () => {
    for (const [space, left] of [["drawn", 29], ["sounds", 30]] as const) {
      const { here, made, all, files } = twin(space);
      for (let i = 0; i < 30; i++) here.set(`k${i}`, "1");
      await all(made());
      here.delete("k3");
      await all(made());
      expect(files()).toBe(left);
    }
  });
  it("lets go at once of what is said to be gone, and keeps one that came again", async () => {
    const { here, made, all, files } = twin();
    here.set("a", "1").set("b", "1");
    const t = made();
    await all(t);
    t.gone("a"); t.gone("b"); t.note("b");
    while (await t.step());
    await new Promise((r) => setTimeout(r, 5));
    expect(files()).toBe(1);
    expect(await t.has("b")).toBe(true);
  });
  it("goes on where the device would not take one", async () => {
    const { safe, here, made, files } = twin();
    here.set("a", "1");
    const put = safe.put;
    safe.put = async () => { throw new Error("full"); };
    const t = made();
    await t.look();
    expect(await t.step()).toBe(false);
    expect(t.trouble).toBe("full");
    safe.put = put;
    while (await t.step());
    expect(files()).toBe(1);
  });
  it("cleared while one is being copied: nothing of it is left", async () => {
    const { here, made, files } = twin();
    here.set("a", "1").set("b", "1");
    const t = made();
    await t.look();
    const going = t.step();
    await t.clear();
    await going;
    while (await t.step());
    expect(files()).toBe(0);
  });
  it("leaves a device that is nearly full the room it has", async () => {
    const { safe, here, made, all, files } = twin("sounds");
    here.set("a", "1");
    safe.room = async () => LEAVE - 1;
    await all(made());
    expect(files()).toBe(0);
    safe.room = async () => LEAVE + 1;
    await all(made());
    expect(files()).toBe(1);
  });
});
