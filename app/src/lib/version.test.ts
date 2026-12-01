// @vitest-environment node
// One version, written in several places because each tool reads its own
// file.  `src/sheeets/__init__.py` is the one that is the version (the Python
// package and the server report it); the rest are copies, and a release whose
// copies disagree is a release whose installer, About line and tag name three
// different numbers.  The release workflow runs this before it builds.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { __version__ } from "./version";

const root = resolve(import.meta.dirname, "../../..");
const read = (path: string) => readFileSync(resolve(root, path), "utf-8").replace(/\r/g, "");
const declared = /^__version__ = "([^"]+)"/m.exec(read("src/sheeets/__init__.py"))?.[1];

describe("the version", () => {
  it("is declared by the Python package", () => {
    expect(declared).toMatch(/^\d+\.\d+\.\d+$/);
  });

  it("is the interface's", () => {
    expect(__version__).toBe(declared);
    expect(JSON.parse(read("app/package.json")).version).toBe(declared);
    const lock = JSON.parse(read("app/package-lock.json"));
    expect(lock.version).toBe(declared);
    expect(lock.packages[""].version).toBe(declared);
  });

  it("is the shell's", () => {
    expect(/^version = "([^"]+)"/m.exec(read("app/src-tauri/Cargo.toml"))?.[1]).toBe(declared);
    expect(/name = "sheeets-app"\nversion = "([^"]+)"/.exec(read("app/src-tauri/Cargo.lock"))?.[1]).toBe(declared);
    // The installers take theirs from package.json, by this path.
    expect(JSON.parse(read("app/src-tauri/tauri.conf.json")).version).toBe("../package.json");
  });

  it("is the one the README's download links name", () => {
    // The links are to one release's files by name, as the siblings' are, so
    // they go stale at every release unless something says so.
    const readme = read("README.md");
    const links = [...readme.matchAll(/releases\/download\/v([^/]+)\/([^)\s]+)/g)];
    expect(links.length).toBe(9);
    for (const [, tag, file] of links) {
      expect(tag).toBe(declared);
      expect(file).toContain(declared!);
    }
    expect(readme).toContain(`**Sheeets ${declared}.**`);
  });

  it("has release notes, and they are the newest", () => {
    // The rule tools/release-notes.sh reads by: a section starts at
    // `## <version>` and runs to the next `## `.
    const sections = read("CHANGELOG.md").split(/^## /m).slice(1);
    expect(sections[0].split(/[ \n]/)[0]).toBe(declared);
    expect(sections[0].split("\n").filter((line) => line.startsWith("- ")).length).toBeGreaterThan(0);
  });
});
