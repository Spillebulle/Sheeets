import { describe, expect, it } from "vitest";
import { ICONS } from "./icons";

const sources = { ...import.meta.glob("../**/*.svelte", { query: "?raw", import: "default", eager: true }), ...import.meta.glob("./*.ts", { query: "?raw", import: "default", eager: true }) } as Record<string, string>;
const imported = (t: string) => (/import \{([^}]*)\} from "@lucide\/svelte"/.exec(t)?.[1] ?? "").split(",").map((s) => s.trim().split(/\s+as\s+/)[0]).filter(Boolean);

describe("one icon, one meaning", () => {
  it("the plain pencil is used nowhere", () => expect(Object.entries(sources).filter(([, t]) => imported(t).includes("Pencil")).map(([f]) => f)).toEqual([]));
  it("every icon in use is in the table with its one meaning", () => expect([...new Set(Object.values(sources).flatMap(imported))].filter((n) => !ICONS[n]).sort()).toEqual([]));
  it("a ticked circle is not used for review", () => expect(Object.values(sources).some((t) => imported(t).includes("CircleCheck"))).toBe(false));
  it("every icon in the table is in use, so the table does not keep what is gone", () => {
    const used = new Set(Object.values(sources).flatMap(imported));
    expect(Object.keys(ICONS).filter((n) => !used.has(n)).sort()).toEqual([]);
  });
});
