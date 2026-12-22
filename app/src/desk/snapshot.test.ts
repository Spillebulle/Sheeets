import { describe, expect, it } from "vitest";
import { filesUnder, putFiles, snapshotKey } from "./snapshot";

const bytes = (...b: number[]) => new Uint8Array(b).buffer;

describe("a kept start of the editor", () => {
  it("is another for any other code, and for another Pyodide", () => {
    const one = snapshotKey(bytes(1, 2, 3), "p/1");
    expect(snapshotKey(bytes(1, 2, 3), "p/1")).toBe(one);
    for (const other of [snapshotKey(bytes(1, 2, 4), "p/1"), snapshotKey(bytes(3, 2, 1), "p/1"), snapshotKey(bytes(1, 2, 3, 0), "p/1"), snapshotKey(bytes(1, 2, 3), "p/2")]) expect(other).not.toBe(one);
  });
  it("brings the unpacked files with it, each where it lay", () => {
    const world = () => {
      const held = new Map<string, Uint8Array | null>([["/s", null]]);
      return { held, fs: {
        readdir: (at: string) => [".", "..", ...[...held.keys()].filter((p) => p.startsWith(`${at}/`) && !p.slice(at.length + 1).includes("/")).map((p) => p.slice(at.length + 1))],
        stat: (p: string) => ({ mode: held.get(p) ? 1 : 2 }), isDir: (mode: number) => mode === 2,
        readFile: (p: string) => held.get(p)!, writeFile: (p: string, b: Uint8Array) => { if (held.get(p.slice(0, p.lastIndexOf("/"))) !== null) throw new Error(`no folder for ${p}`); held.set(p, b); },
        mkdirTree: (p: string) => { const parts = p.split("/"); for (let k = 2; k <= parts.length; k++) held.set(parts.slice(0, k).join("/"), null); },
      } };
    };
    const from = world(), to = world();
    from.fs.mkdirTree("/s/sheeets/server");
    from.fs.writeFile("/s/boot.py", new Uint8Array([1])); from.fs.writeFile("/s/sheeets/server/desk.py", new Uint8Array([2, 3]));
    putFiles(to.fs, filesUnder(from.fs, "/s"));
    expect([...to.held].sort()).toEqual([...from.held].sort());
  });
});
