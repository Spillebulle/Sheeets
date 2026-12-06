import { describe, expect, it } from "vitest";
import { ICONS } from "./icons";

// Every Svelte file and every TypeScript file under src/ that is not a test, so
// an icon imported from lib/piece/ or lib/offline/ is held to the table too.
const sources = Object.fromEntries(
  Object.entries(import.meta.glob("../**/*.{svelte,ts}", { query: "?raw", import: "default", eager: true }) as Record<string, string>).filter(([f]) => !/\.test\.ts$/.test(f)),
);
// Every `import { ... } from "@lucide/svelte"` in a file, not only the first.
const imported = (t: string) => [...t.matchAll(/import\s*\{([^}]*)\}\s*from\s*"@lucide\/svelte"/g)].flatMap((m) => m[1].split(",")).map((s) => s.trim().split(/\s+as\s+/)[0]).filter(Boolean);

describe("one icon, one meaning", () => {
  it("the guard reads every lucide import in a file", () => expect(imported(`import { A } from "@lucide/svelte";\nimport { B as C, D } from "@lucide/svelte";`)).toEqual(["A", "B", "D"]));
  it("the plain pencil is used nowhere", () => expect(Object.entries(sources).filter(([, t]) => imported(t).includes("Pencil")).map(([f]) => f)).toEqual([]));
  it("every icon in use is in the table with its one meaning", () => expect([...new Set(Object.values(sources).flatMap(imported))].filter((n) => !ICONS[n]).sort()).toEqual([]));
  it("a ticked circle is not used for review", () => expect(Object.values(sources).some((t) => imported(t).includes("CircleCheck"))).toBe(false));
  it("every icon in the table is in use, so the table does not keep what is gone", () => {
    const used = new Set(Object.values(sources).flatMap(imported));
    expect(Object.keys(ICONS).filter((n) => !used.has(n)).sort()).toEqual([]);
  });
});
