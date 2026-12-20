// Writing from a MIDI keyboard: what a key pressed writes on a staff.  On a
// pitched staff the note spelled in the bar's key (`spell.ts`), written where
// a transposing instrument reads it (a glockenspiel two octaves under what it
// sounds); on a five-line drum staff the drum General MIDI gives the key, at
// its place in the kit (`kit.ts`), or the staff place the key has on a treble
// staff ("by height"); on a one-line staff, the line.  Pure, and kept on this
// device: how keys are read is the player's, not the piece's.
import { GM_DRUMS } from "./catalogue";
import type { Bar } from "./editor";
import { drumAt, headAt, staffKind } from "./kit";
import { placeOf, spellKey, spelledName } from "./spell";

export type Entry = {
  /** A key is what sounds ("sounding": a glockenspiel's written two octaves
   *  lower), or the note as written. */
  keys: "sounding" | "written";
  /** On a drum staff: the General MIDI drum of the key, or its height. */
  drums: "gm" | "height";
  /** The pedal writes a rest of the length chosen. */
  pedalRest: boolean;
};

export const ENTRY: Entry = { keys: "sounding", drums: "gm", pedalRest: true };
const KEY = "sheeets.entry";

export function loadEntry(store: Pick<Storage, "getItem"> | null = typeof localStorage === "undefined" ? null : localStorage): Entry {
  try {
    const kept = JSON.parse(store?.getItem(KEY) ?? "{}") as Partial<Entry>;
    const out = { ...ENTRY, ...kept };
    if (out.keys !== "written") out.keys = "sounding";
    if (out.drums !== "height") out.drums = "gm";
    out.pedalRest = out.pedalRest !== false;
    return out;
  } catch { return { ...ENTRY }; }
}
export function saveEntry(e: Entry, store: Pick<Storage, "setItem"> | null = typeof localStorage === "undefined" ? null : localStorage) {
  try { store?.setItem(KEY, JSON.stringify(e)); } catch { /* this visit only */ }
}

// How far above what is written an instrument sounds, by its name
// (`sounding._WRITTEN`, which this follows; a clef with an octave says it
// itself).  Only for the clef given where one is named.
const WRITTEN: [RegExp, string | null, number][] = [
  [/glock|campanelli|crotale/, null, 24], [/xylo|celest|picc/, null, 12], [/double bass|contrabass|string bass/, null, -12], [/guitar/, "G", -12],
  [/bari\w* sax/, "G", -21], [/tenor sax/, "G", -14], [/alto sax/, "G", -9], [/sopran\w* sax/, "G", -2], [/bass clarinet/, "G", -14],
  [/soprano cornet|clarinet in e|(e ?b|e♭|eb) clarinet/, "G", 3], [/clarinet in a\b|trumpet in a\b/, "G", -3], [/(trumpet|clarinet) in c\b/, "G", 0],
  [/clarinet|cornet|flug|trumpet in b|(b ?b|b♭|bb) trumpet/, "G", -2], [/(tenor|alto) horn|horn in e/, "G", -9], [/horn in f|french horn|\bf horn/, "G", -7],
  [/euph|bariton|tromb\w* in b|(b ?b|b♭|bb) tromb/, "G", -14], [/(e ?b|e♭|eb) (bass|tuba)|(bass|tuba) in e/, "G", -21], [/(b ?b|b♭|bb) (bass|tuba)|(bass|tuba) in b/, "G", -26],
];

/** Half tones an instrument sounds above what is written. */
export function writtenShift(name: string, clef: [string, number, number] | undefined): number {
  const said = name.toLowerCase().replace(/[.\s]+/g, " ").trim(), c = clef ?? ["G", 2, 0];
  if (c[2]) return 0;
  return WRITTEN.find(([word, only]) => word.test(said) && (only === null || only === c[0]))?.[2] ?? 0;
}

/** Where a General MIDI drum stands on a five-line drum staff: steps over the
 *  bottom line and the head (`sounding._kit` read the other way). */
export const KIT_PLACES: Record<string, [number, string]> = {
  kick: [1, "normal"], kitsnare: [5, "normal"], kitrim: [5, "normal"], kitcross: [5, "x"], kitfloor: [3, "normal"], kittom: [4, "normal"],
  kitmidtom: [6, "normal"], kithightom: [7, "normal"], pedal: [-1, "x"], hat: [9, "x"], openhat: [9, "circle-x"], ride: [8, "x"],
  ridebell: [8, "diamond"], crash: [10, "x"], china: [10, "x"], splash: [10, "x"],
};

export type Written = { step: string; octave: number; alter: number; head: string; position: number; label: string };

const STEPS = "CDEFGAB";
const at = (position: number) => ({ step: STEPS[((position % 7) + 7) % 7], octave: Math.floor(position / 7) });

/** What key `midi` writes on `staff` of a bar of the instrument `name`:
 *  the note, or why it writes nothing. */
export function keyWrites(bar: Bar, staff: number, midi: number, name: string, set: Entry, head = "normal"): Written | { refused: string } {
  const kind = staffKind(bar, staff), top = bar.tops[String(staff)] ?? 38;
  if (kind === "line") {
    return { ...at(top), alter: 0, head, position: top, label: name || "On the line" };
  }
  if (kind === "drums") {
    const bottom = top - 8;
    if (set.drums === "height") {
      const position = placeOf(spellKey(midi, 0)), withHead = headAt(bar, staff, position, head);
      return { ...at(position), alter: 0, head: withHead, position, label: drumAt(position - bottom, withHead) };
    }
    const sound = (GM_DRUMS as Record<string, string>)[String(midi)];
    const place = sound ? KIT_PLACES[sound] : undefined;
    if (!place) return { refused: sound ? `Key ${midi} plays a drum the kit has no place for. Choose "By height" to write by the keys' places.` : `Key ${midi} has no drum in the General MIDI kit.` };
    const position = bottom + place[0], chosen = head === "normal" ? place[1] : head;
    return { ...at(position), alter: 0, head: chosen, position, label: drumAt(place[0], chosen) };
  }
  const shift = set.keys === "sounding" ? writtenShift(name, bar.clefs[String(staff)]) : 0;
  const spelled = spellKey(midi - shift, bar.keys[String(staff)] ?? 0);
  return { ...spelled, head, position: placeOf(spelled), label: spelledName(spelled) };
}

/** The note values a knob turns through, long to short. */
export const KNOB_LENGTHS = ["whole", "half", "quarter", "eighth", "16th", "32nd"] as const;
/** The length a knob's level (0 to 127) stands for. */
export const lengthAt = (level: number): string => KNOB_LENGTHS[Math.min(KNOB_LENGTHS.length - 1, Math.floor((Math.max(0, Math.min(127, level)) / 128) * KNOB_LENGTHS.length))];
