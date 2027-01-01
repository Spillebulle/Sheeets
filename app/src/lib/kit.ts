// Which drum a place on a percussion staff is, as the player hears it
// (`sheeets.sounding._kit`, which this follows), and what is said of a place
// on any staff while a note is aimed at it: its name and where in the bar.
import type { Bar } from "./editor";
import { cmp, frac, num, type Frac } from "./select";

/** Heads drawn as a cross or the like: a cymbal's, or a stick on the rim. */
const CROSSED = new Set(["x", "circle-x", "cross", "diamond", "triangle", "slash"]);

/** The places of a five-line drum staff that have a drum of their own,
 *  counted in steps over the bottom line, with the head written there. */
export const KIT: { at: number; name: string; head: string }[] = [
  { at: -1, name: "Hi-hat pedal", head: "x" }, { at: 1, name: "Bass drum", head: "normal" }, { at: 3, name: "Floor tom", head: "normal" },
  { at: 4, name: "Low tom", head: "normal" }, { at: 5, name: "Snare drum", head: "normal" }, { at: 6, name: "Mid tom", head: "normal" },
  { at: 7, name: "High tom", head: "normal" }, { at: 8, name: "Ride cymbal", head: "x" }, { at: 9, name: "Hi-hat", head: "x" },
  { at: 10, name: "Crash cymbal", head: "x" },
];

/** What a staff of a bar is: pitched, drums on five lines, or one line. */
export function staffKind(bar: Bar, staff: number): "pitched" | "drums" | "line" {
  if ((bar.clefs[String(staff)]?.[0] ?? "") !== "percussion") return "pitched";
  return (bar.lines[String(staff)] ?? 5) === 1 ? "line" : "drums";
}

/** Steps over a staff's bottom line of a place on it. */
export function overBottom(bar: Bar, staff: number, position: number): number {
  const lines = bar.lines[String(staff)] ?? 5;
  return position - ((bar.tops[String(staff)] ?? 38) - 2 * (lines - 1));
}

/** The drum a head at a place on five lines is (`sounding._kit`). */
export function drumAt(steps: number, head: string): string {
  if (head === "circled") return "Rim";             // a ring round the head, wherever the drum stands
  if (CROSSED.has(head)) {
    if (head === "circle-x" && steps >= 7) return "Open hi-hat";
    if (head === "diamond" && steps === 8) return "Ride bell";
    return steps <= 0 ? "Hi-hat pedal" : steps <= 5 ? "Cross-stick" : steps === 8 ? "Ride cymbal" : steps <= 9 ? "Hi-hat" : "Crash cymbal";
  }
  return steps <= 1 ? "Bass drum" : steps <= 3 ? "Floor tom" : steps === 4 ? "Low tom" : steps === 5 ? "Snare drum" : steps === 6 ? "Mid tom" : "High tom";
}

/** The head a note written at a place gets where none is chosen: on a drum
 *  staff a cymbal's place has a cross, as a drum set in a notation program. */
export function headAt(bar: Bar, staff: number, position: number, chosen: string): string {
  if (chosen !== "normal" || staffKind(bar, staff) !== "drums") return chosen;
  return KIT.find((k) => k.at === overBottom(bar, staff, position))?.head ?? "normal";
}

/** The next place up or down a drum staff that has a drum, from a place.
 *  Null off the ends of the list. */
export function nextDrum(steps: number, by: 1 | -1): number | null {
  const places = KIT.map((k) => k.at);
  const next = by > 0 ? places.find((p) => p > steps) : [...places].reverse().find((p) => p < steps);
  return next ?? null;
}

const STEP_NAMES = ["C", "D", "E", "F", "G", "A", "B"];
const SIGN: Record<number, string> = { [-1]: "♭", 0: "", 1: "♯" };
/** Steps of the scale a key raises or lowers, by its number of sharps. */
function alterIn(fifths: number, step: string): number {
  const sharps = ["F", "C", "G", "D", "A", "E", "B"];
  if (fifths > 0) return sharps.slice(0, fifths).includes(step) ? 1 : 0;
  if (fifths < 0) return [...sharps].reverse().slice(0, -fifths).includes(step) ? -1 : 0;
  return 0;
}

/** What a place on a staff is called: the drum, the instrument of a one-line
 *  staff, or the note as the key makes it. */
export function placeName(bar: Bar, staff: number, position: number, head: string, instrument: string): string {
  const kind = staffKind(bar, staff);
  if (kind === "drums") return drumAt(overBottom(bar, staff, position), head);
  const step = STEP_NAMES[((position % 7) + 7) % 7], octave = Math.floor(position / 7);
  if (kind === "line") {
    const off = overBottom(bar, staff, position);
    return off === 0 ? instrument || "On the line" : off > 0 ? `${instrument || "Line"}, above` : `${instrument || "Line"}, below`;
  }
  return `${step}${SIGN[alterIn(bar.keys[String(staff)] ?? 0, step)]}${octave}`;
}

/** Where in its bar a time is, as it is counted: "Beat 2", "Beat 2 and",
 *  "Beat 3 e", or a fraction of the beat where counting has no word. */
export function beatName(bar: Bar, at: Frac): string {
  const [, unit] = bar.time ?? [4, 4];
  const beat = frac(4, unit);
  const inBeats = frac(at[0] * beat[1], at[1] * beat[0]);
  const whole = Math.floor(num(inBeats)), part = frac(inBeats[0] - whole * inBeats[1], inBeats[1]);
  const word = cmp(part, [0, 1]) === 0 ? "" : cmp(part, [1, 2]) === 0 ? " and" : cmp(part, [1, 4]) === 0 ? " e" : cmp(part, [3, 4]) === 0 ? " a"
    : cmp(part, [1, 3]) === 0 ? " trip" : cmp(part, [2, 3]) === 0 ? " let" : ` and ${part[0]}/${part[1]}`;
  return `Beat ${whole + 1}${word}`;
}
