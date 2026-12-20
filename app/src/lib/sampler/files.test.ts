import { deflateRawSync } from "node:zlib";
import { describe, expect, it } from "vitest";
import { definitions, fromFileList, fromZip, instrumentsIn, licenceOf, resolve } from "./files";

/** A zip made the plain way: local headers, then the directory, then its end. */
function zipOf(entries: { name: string; data: string; deflate?: boolean }[]): Blob {
  const parts: Uint8Array[] = [], dir: Uint8Array[] = [];
  let at = 0;
  for (const e of entries) {
    const raw = new TextEncoder().encode(e.data), body = e.deflate ? new Uint8Array(deflateRawSync(raw)) : raw, name = new TextEncoder().encode(e.name);
    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true); local.setUint16(6, 0x800, true); local.setUint16(8, e.deflate ? 8 : 0, true);
    local.setUint32(18, body.length, true); local.setUint32(22, raw.length, true); local.setUint16(26, name.length, true);
    const central = new DataView(new ArrayBuffer(46));
    central.setUint32(0, 0x02014b50, true); central.setUint16(8, 0x800, true); central.setUint16(10, e.deflate ? 8 : 0, true);
    central.setUint32(20, body.length, true); central.setUint32(24, raw.length, true); central.setUint16(28, name.length, true); central.setUint32(42, at, true);
    parts.push(new Uint8Array(local.buffer), name, body);
    dir.push(new Uint8Array(central.buffer), name);
    at += 30 + name.length + body.length;
  }
  const size = dir.reduce((s, d) => s + d.length, 0), end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true); end.setUint16(8, entries.length, true); end.setUint16(10, entries.length, true);
  end.setUint32(12, size, true); end.setUint32(16, at, true);
  return new Blob([...parts, ...dir, new Uint8Array(end.buffer)] as BlobPart[]);
}

describe("a set's files", () => {
  it("reads a zip's stored and deflated files and skips its folders", async () => {
    const files = await fromZip(zipOf([{ name: "Lib/", data: "" }, { name: "Lib/a.sfz", data: "<region> sample=a.wav" }, { name: "Lib/LICENSE.txt", data: "CC0 ".repeat(50), deflate: true }]));
    expect([...files.keys()]).toEqual(["Lib/a.sfz", "Lib/LICENSE.txt"]);
    expect(await files.get("Lib/LICENSE.txt")!.text()).toBe("CC0 ".repeat(50));
    expect(await files.get("Lib/a.sfz")!.text()).toBe("<region> sample=a.wav");
  });

  it("refuses what is not a zip with a reason", async () => {
    await expect(fromZip(new Blob(["not a zip at all"]))).rejects.toThrow(/not a zip/);
  });

  it("takes a chosen folder's files by their path inside it", () => {
    const f = Object.assign(new File(["x"], "a.wav"), { webkitRelativePath: "Lib\\Samples\\a.wav" });
    expect([...fromFileList([f, new File(["y"], "b.sfz")]).keys()]).toEqual(["Lib/Samples/a.wav", "b.sfz"]);
  });

  it("lists what says how to play the set", () => {
    const files = new Map(["b/x.SFZ", "a/y.sf2", "c/z.wav", "d/p.dspreset", "e/q.sf3"].map((p) => [p, new Blob([])]));
    expect(definitions(files)).toEqual(["a/y.sf2", "b/x.SFZ", "d/p.dspreset", "e/q.sf3"]);
  });

  it("offers an SFZ file only where no other one includes it and it has regions", async () => {
    const files = new Map([
      ["Kit/Programs/01-full.sfz", new Blob(['#include "mappings/kick.sfz"\n#include "mappings/curves.sfz"'])],
      ["Kit/Programs/mappings/kick.sfz", new Blob(["<region> sample=k.wav"])],
      ["Kit/Programs/mappings/curves.sfz", new Blob(["<curve> curve_index=7"])],
      ["Kit/Programs/notes.sfz", new Blob(["// nothing"])],
      ["Kit/font.sf2", new Blob([])],
    ]);
    expect(await instrumentsIn(files)).toEqual(["Kit/font.sf2", "Kit/Programs/01-full.sfz"]);
  });

  it("finds a file from a path with backslashes, dots and another case", () => {
    const files = new Map([["Lib/Samples/C4.wav", new Blob([])]]);
    expect(resolve(files, "Lib/Programs", "..\\samples\\./c4.WAV")).toBe("Lib/Samples/C4.wav");
    expect(resolve(files, "Lib", "gone.wav")).toBeNull();
  });

  it("takes the licence before a readme, nearest the top", async () => {
    const files = new Map([["Lib/readme.txt", new Blob(["Read me"])], ["Lib/deep/License.txt", new Blob(["deep"])], ["Lib/LICENSE", new Blob(["CC0\r\nno rights"])]]);
    expect(await licenceOf(files)).toEqual({ path: "Lib/LICENSE", text: "CC0\nno rights" });
    expect(await licenceOf(new Map([["x/README.md", new Blob(["hello"])]]))).toEqual({ path: "x/README.md", text: "hello" });
    expect(await licenceOf(new Map([["a.wav", new Blob([])]]))).toBeNull();
  });
});
