// The percussion instruments there are (`sheeets.instruments`, written here by
// tools/instruments.py), found by any name a part or a person has for them.
import listed from "./instruments.json";
import type { Sound } from "./player";

export type Percussion = {
  key: string; name: string; short: string; family: string; words: string[]; clefs: string[]; heard: string[];
  /** Has a pitch: how many half tones higher it sounds than written. */
  written?: number;
};
export const PERCUSSION = listed as Percussion[];
export const percussion = (key: string | null | undefined): Percussion | null => PERCUSSION.find((one) => one.key === key) ?? null;

/** Small letters and figures with one space between, as the list has its names. */
export const plain = (text: string): string => text.toLowerCase().replace(/ø/g, "o").replace(/æ/g, "ae").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();

/** How well a name answers what was typed: 0 is best, null not at all. */
function near(name: string, typed: string): number | null {
  if (name === typed) return 0;
  if (name.startsWith(typed)) return 1;
  if (` ${name}`.includes(` ${typed}`)) return 2;
  // "wo bl" and "cym sus" too: every word typed begins a word of the name
  const words = name.split(" ");
  if (typed.split(" ").every((t) => words.some((w) => w.startsWith(t)))) return 3;
  return typed.length > 2 && name.includes(typed) ? 5 : null;
}

/** The instruments for what was typed, the best first; all of them for nothing. */
export function search(text: string): Percussion[] {
  const typed = plain(text);
  if (!typed) return PERCUSSION;
  const found: [number, number, Percussion][] = [];
  PERCUSSION.forEach((one, k) => {
    const own = [near(plain(one.name), typed), near(plain(one.short), typed)], other = one.words.map((w) => near(w, typed)), family = near(plain(one.family), typed);
    const best = Math.min(...own.map((n) => n ?? 9), ...other.map((n) => (n === null ? 9 : n + 0.5)), family === null ? 9 : 6);
    if (best < 9) found.push([best, k, one]);
  });
  return found.sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(([, , one]) => one);
}

/** The other name that was typed, to say why it is on the list. */
export function also(one: Percussion, text: string): string | null {
  const typed = plain(text);
  if (!typed || near(plain(one.name), typed) !== null) return null;
  return one.words.find((w) => near(w, typed) !== null) ?? null;
}

/** A few strokes on it, or a few notes, to hear which one it is. */
export function taste(one: Percussion): Sound {
  const step = one.heard.length > 1 ? 0.28 : 0.45, base = one.key === "timpani" ? 48 : (one.written ?? 0) >= 12 ? 84 : 60;
  const pitched = one.written !== undefined || one.key === "timpani";
  const notes: Sound["notes"] = pitched ? [0, 4, 7, 12].map((up, k) => [k * step, 1.4, base + (one.key === "timpani" ? up / 2 | 0 : up), 88, 0, one.heard[0]]) : [];
  const strokes: Sound["strokes"] = pitched ? [] : (one.heard.length > 1 ? one.heard : [one.heard[0], one.heard[0], one.heard[0]]).map((what, k) => [k * step, what, [84, 64, 100][k % 3], 0, 0]);
  const seconds = (notes.length || strokes.length) * step + 2.4;
  return { seconds, bars: [[0, 0, seconds, 1]], parts: [{ name: one.name, sound: one.key }], notes, strokes, tempos: [], rolls: [] };
}
