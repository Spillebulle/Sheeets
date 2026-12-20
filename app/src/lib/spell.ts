// A key of a keyboard as it is written: which letter, which octave, which
// sharp or flat.  The same rule as the editor's (`passages.spelled`, which
// `transpose` uses): as the key signature has it, else a sharp in a sharp key
// and a flat in a flat one.  `spelling.json` is the Python's answer for every
// key in every signature, and both are held to it (`spell.test.ts`,
// `tests/test_record.py`).

const SEMITONES: Record<string, number> = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };
const STEPS = "CDEFGAB";

/** What a key signature does to each letter: 1 sharp, -1 flat. */
export function keyAlters(fifths: number): Record<string, number> {
  const out: Record<string, number> = { C: 0, D: 0, E: 0, F: 0, G: 0, A: 0, B: 0 };
  for (const step of "FCGDAEB".slice(0, Math.max(0, fifths))) out[step] = 1;
  for (const step of "BEADGCF".slice(0, Math.max(0, -fifths))) out[step] = -1;
  return out;
}

export type Spelled = { step: string; octave: number; alter: number };

/** A MIDI key (60 is C4) as it is written in a key of `fifths`. */
export function spellKey(midi: number, fifths: number): Spelled {
  const sounds = midi - 12, keyed = keyAlters(fifths);
  let best: { rank: [number, number, number]; position: number; alter: number } | null = null;
  const from = Math.floor(sounds / 12) * 7;
  for (let position = from - 1; position < from + 8; position++) {
    const step = STEPS[((position % 7) + 7) % 7];
    const alter = sounds - (Math.floor(position / 7) * 12 + SEMITONES[step]);
    if (Math.abs(alter) > 1) continue;
    const rank: [number, number, number] = [alter !== keyed[step] ? 1 : 0, alter !== 0 && (alter > 0) !== (fifths >= 0) ? 1 : 0, Math.abs(alter)];
    // Python's min() over (rank, position, alter): the first smallest, by rank, then place, then alter
    if (!best || less([...rank, position, alter], [...best.rank, best.position, best.alter])) best = { rank, position, alter };
  }
  const { position, alter } = best!;
  return { step: STEPS[((position % 7) + 7) % 7], octave: Math.floor(position / 7), alter };
}

function less(a: number[], b: number[]): boolean {
  for (let k = 0; k < a.length; k++) if (a[k] !== b[k]) return a[k] < b[k];
  return false;
}

/** The place on the staff (steps over C0) of a spelled note. */
export const placeOf = (s: Pick<Spelled, "step" | "octave">): number => s.octave * 7 + STEPS.indexOf(s.step);

const SIGNS: Record<number, string> = { [-2]: "𝄫", [-1]: "♭", 0: "", 1: "♯", 2: "𝄪" };
/** "F♯4". */
export const spelledName = (s: Spelled): string => `${s.step}${SIGNS[s.alter] ?? ""}${s.octave}`;
