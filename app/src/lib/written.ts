// Where a key plays on each of the app's own pitched sounds when played live
// (the Instruments tab): a key is the note a player of that instrument reads,
// and it sounds where that instrument sounds.  Octave 0 on a glockenspiel is
// then its written octave, two under what is heard (the owner, 0.8.0:
// "crotales should have +2 as 0").  Only whole octaves: a clarinet, horn,
// trumpet or saxophone sounds what its key says, as before.  Keyed by the
// sound's name from its start, so a new sound of the family (`glockenspielhard`,
// `marimbadead`) is covered.  Pure.  Score playback does not use it: a score's
// notes already say what they sound.
import { shown } from "./playkeys";

export type Reading = {
  /** Half tones it sounds above what is written (whole octaves only). */
  shift: number;
  /** The lowest and highest written notes of the instrument (MIDI numbers);
   *  null: no range is held to, the recordings' reach as before. */
  range: [number, number] | null;
  /** Where the figures come from. */
  source: string;
};

const ORCH = "the usual orchestral range (Adler, The Study of Orchestration)";

/** In order: the first whose pattern the sound's name matches. */
export const READINGS: [RegExp, Reading][] = [
  // struck, sounding above what is written
  [/^glockenspiel/, { shift: 24, range: [55, 84], source: "written G3 to C6, sounding G5 to C8 (2.5-octave orchestral bells)" }],
  [/^crotales/, { shift: 24, range: [60, 84], source: "written C4 to C6, sounding C6 to C8 (a two-octave set)" }],
  [/^xylophone/, { shift: 12, range: [53, 96], source: "written F3 to C7, sounding F4 to C8 (3.5-octave)" }],
  [/^celesta/, { shift: 12, range: [48, 96], source: "written C3 to C7, sounding C4 to C8 (four-octave)" }],
  [/^handchimes/, { shift: 12, range: [48, 96], source: "instruments.json written +12; written C3 to C7 assumed (sets differ)" }],
  [/^handbells/, { shift: 12, range: [72, 84], source: "radwoc's set of 13 bells, sounding C6 to C7, written an octave under as hand bells are" }],
  // struck, sounding as written
  [/^vibraphone/, { shift: 0, range: [48, 89], source: "F3 to F6 (three-octave), down to C3 as on four-octave models, which the recordings reach" }],
  [/^marimba/, { shift: 0, range: [36, 96], source: "C2 to C7 (five-octave)" }],
  [/^chimes/, { shift: 0, range: [60, 77], source: "C4 to F5 (tubular bells, written at pitch)" }],
  [/^timpani/, { shift: 0, range: [38, 60], source: "D2 to C4 (32\" to 20\" drums)" }],
  [/^pianorhodes/, { shift: 0, range: [28, 100], source: "E1 to E7, a Rhodes Mark I Stage 73" }],
  [/^pianopianet/, { shift: 0, range: [29, 89], source: "F1 to F6, a Hohner Pianet T (61 keys)" }],
  [/^piano/, { shift: 0, range: [21, 108], source: "A0 to C8, the 88 keys" }],
  [/^harp(?!sichord)/, { shift: 0, range: [23, 104], source: "Cb1 to G#7, pedal harp" }],
  // strings
  // the solo basses as recorded: Meatbass's reaches A0 (an extension), Sneakybass's C1
  [/^contrabass(solo|finger|pluck|mute)/, { shift: -12, range: [33, 81], source: "written A1 to A5, sounding A0 to A4, as Meatbass and Sneakybass recorded it" }],
  [/^contrabass/, { shift: -12, range: [40, 79], source: "written E2 to G5, sounding E1 to G4 (four strings; C1 with an extension is not kept)" }],
  [/^guitarbass/, { shift: -12, range: [37, 75], source: "written C#2 to D#5, sounding C#1 to D#4 (bass guitar; Growlybass recorded down to C#1)" }],
  [/^guitarelectric/, { shift: -12, range: [48, 98], source: "written C3 to D7, sounding C2 to D6 (FreePats' Fender recorded from C2, a lowered string)" }],
  [/^guitararchtop/, { shift: -12, range: [49, 96], source: "written C#3 to C7, sounding C#2 to C6 (Shinyguitar recorded from C#2)" }],
  [/^guitarbanjo/, { shift: -12, range: [51, 84], source: "written D#3 to C6, sounding D#2 to C5 (a six-string banjo, tuned as a guitar)" }],
  [/^ukulele/, { shift: 0, range: [60, 84], source: "C4 to C6 (tenor ukulele, written at pitch)" }],
  [/^guitar/, { shift: -12, range: [52, 96], source: "written E3 to C7, sounding E2 to C6 (20 frets)" }],
  [/^violin/, { shift: 0, range: [55, 100], source: `G3 to E7, ${ORCH}` }],
  [/^violasolo/, { shift: 0, range: [48, 93], source: "C3 to A6, a solo viola's reach, as Iowa recorded it" }],
  [/^viola/, { shift: 0, range: [48, 88], source: `C3 to E6, ${ORCH}` }],
  [/^cello/, { shift: 0, range: [36, 84], source: `C2 to C6, ${ORCH}` }],
  // wind
  [/^piccolo(?!snare)/, { shift: 12, range: [62, 96], source: "written D4 to C7, sounding D5 to C8" }],
  [/^flutealto/, { shift: 0, range: null, source: "alto flute in G: a fourth, not done live" }],
  [/^flutebass/, { shift: -12, range: [60, 97], source: "written C4 to Db7, sounding C3 to Db6 (as Iowa's recordings reach)" }],
  [/^flute/, { shift: 0, range: [59, 98], source: `B3 to D7 (a B foot; TinySOL's recordings reach both), ${ORCH}` }],
  [/^recordersoprano/, { shift: 12, range: [60, 86], source: "written C4 to D6, sounding C5 to D7" }],
  [/^recordertenor/, { shift: 0, range: [60, 86], source: "C4 to D6" }],
  [/^recorderbass/, { shift: 12, range: [41, 67], source: "written F2 to G4 in the bass clef, sounding F3 to G5" }],
  [/^recorder/, { shift: 0, range: [65, 91], source: "alto (treble) recorder, F4 to G6" }],
  [/^oboe/, { shift: 0, range: [58, 93], source: `Bb3 to A6, ${ORCH}` }],
  [/^bassoon/, { shift: 0, range: [34, 76], source: `Bb1 to E5, ${ORCH}` }],
  [/^trombonebass/, { shift: 0, range: [24, 70], source: "C1 (pedal) to Bb4, a bass trombone with two valves (Iowa recorded it to Ab4)" }],
  [/^trombone/, { shift: 0, range: [34, 77], source: `Bb1 (pedal) to F5, ${ORCH}` }],
  [/^tuba/, { shift: 0, range: [26, 65], source: `D1 to F4, ${ORCH}` }],
  // sounding what the key says, the recordings' reach as before (no whole-octave
  // transposition; the others of these transpose by other intervals, not done live)
  [/^clarinet(?!bass)/, { shift: 0, range: null, source: "Bb clarinet: a tone, not done live" }],
  [/^clarinetbass/, { shift: 0, range: null, source: "bass clarinet: a ninth in treble (sounding.py -14), not done live" }],
  [/^saxophone/, { shift: 0, range: null, source: "saxophones: a sixth to an octave and a sixth, not done live" }],
  [/^trumpet/, { shift: 0, range: null, source: "Bb trumpet: a tone, not done live" }],
  [/^horn/, { shift: 0, range: null, source: "horn in F: a fifth, not done live" }],
  [/^(organ|harpsichord|accordion)/, { shift: 0, range: null, source: "keyboards: ranges differ by instrument" }],
  [/^(tunedgong|balafon|steelpan|kalimba|glasses)/, { shift: 0, range: null, source: "no standard range" }],
];

/** How a sound is read, or null where none is said (sounds as its key says, any key). */
export function readingOf(key: string): Reading | null {
  return READINGS.find(([word]) => word.test(key))?.[1] ?? null;
}

type Playable = { key: string; pitched: boolean; low: number; high: number; set?: string };

export type Keys = {
  /** Half tones a key sounds above itself. */
  shift: number;
  /** The keys that play (written notes), or null: every key. */
  playable: [number, number] | null;
  /** The keys drawn on the screen (written notes). */
  shown: [number, number];
  /** Half tones (whole octaves) added to a keyboard's key at the app's octave
   *  0, so that the keyboard's keys land on the middle of what plays
   *  (`homeOf`); the screen's keys are drawn as written and get none. */
  home: number;
};

/** The keys of the M32 at its own octave 0: F3 to C6, its 32 keys (the
 *  lowest key's byte in its USB report read 0x35 in 154 of 156 reports,
 *  0x29 after Octave down; `D:\sheeets-scratch\m32-hid`, 2026-12-20). */
export const KEYBOARD: [number, number] = [53, 84];

/** The whole octaves to add to a keyboard's keys so that as many of them as
 *  can play, and the fewest octaves moved where two choices play as many
 *  (the owner, 0.8.0: a glockenspiel "way too low" at both octaves 0). */
export function homeOf(reach: [number, number], keyboard: [number, number] = KEYBOARD): number {
  let best = 0, most = -1;
  for (const by of [0, 12, -12, 24, -24, 36, -36]) {
    const lo = Math.max(reach[0], keyboard[0] + by), hi = Math.min(reach[1], keyboard[1] + by), n = Math.max(0, hi - lo + 1);
    if (n > most) { most = n; best = by; }
  }
  return best;
}

/** The keys of an instrument as played live.  A key plays where the
 *  instrument has it and the recordings reach (`low`, `high`: a few half tones
 *  past them); a brought-in sound is played as its keys say. */
export function keysOf(inst: Playable): Keys {
  const r = inst.pitched && !inst.set ? readingOf(inst.key) : null, shift = r?.shift ?? 0;
  if (!r?.range) {
    const reach: [number, number] = [inst.low - shift, inst.high - shift];
    return { shift, playable: null, shown: shown(reach[0], reach[1]), home: inst.pitched && !inst.set ? homeOf(reach) : 0 };
  }
  const playable: [number, number] = [Math.max(r.range[0], inst.low - shift), Math.min(r.range[1], inst.high - shift)];
  return { shift, playable, shown: shown(playable[0], playable[1]), home: homeOf(playable) };
}

/** What a key sounds on an instrument's keys, or null: it plays nothing. */
export function soundOf(keys: Keys, key: number): number | null {
  if (keys.playable && (key < keys.playable[0] || key > keys.playable[1])) return null;
  const out = key + keys.shift;
  return out < 0 || out > 127 ? null : out;
}
