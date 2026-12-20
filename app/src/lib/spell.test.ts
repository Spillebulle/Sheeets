import { describe, expect, it } from "vitest";
import table from "./spelling.json";
import { spellKey, spelledName } from "./spell";

describe("a key pressed, spelled", () => {
  it("as the editor's Python spells it, every key in every key signature", () => {
    const wrong: string[] = [];
    for (const [fifths, keys] of Object.entries(table as unknown as Record<string, [string, number, number][]>)) {
      keys.forEach(([step, octave, alter], midi) => {
        const got = spellKey(midi, Number(fifths));
        if (got.step !== step || got.octave !== octave || got.alter !== alter) wrong.push(`${fifths}:${midi}`);
      });
    }
    expect(wrong).toEqual([]);
  });
  it("by the key signature, a sharp in a sharp key and a flat in a flat one", () => {
    expect(spelledName(spellKey(61, 0))).toBe("C♯4");
    expect(spelledName(spellKey(61, -3))).toBe("D♭4");
    expect(spelledName(spellKey(65, 6))).toBe("E♯4");
  });
});
