// Which sound a part has at a bar, for playing along with it live (Play's keys
// panel).  Not a second mapping of names to sounds: it reads what playback
// itself plays, the `what` the server put on every note, stroke and roll of
// the piece's sound (`sounding.py`, where "To Xylo." changes it), so the keys
// change where the playback's sound does.  Pure.
import { KIT } from "./catalogue";
import { firstFrom, standIn, type Sound } from "./player";

/** A bar's own sound for a part, from what it plays there: the pitched sound
 *  most of its notes have; else the one drum it strikes, or the drum kit
 *  where it strikes several; null where it plays nothing. */
function own(pitched: Map<string, number>, struck: Set<string>): string | null {
  if (pitched.size) return [...pitched.entries()].sort((a, b) => b[1] - a[1])[0][0];
  if (struck.size === 1) return [...struck][0];
  return struck.size ? KIT : null;
}

export class Following {
  /** The bars in the order they are first played, and each one's own sound. */
  readonly order: number[] = [];
  private sounds: (string | null)[] = [];

  constructor(sound: Sound, readonly part: number) {
    const seen = new Set<number>();
    for (const [measure, start, end] of sound.bars) {
      if (seen.has(measure)) continue;
      seen.add(measure);
      const pitched = new Map<string, number>(), struck = new Set<string>();
      for (let k = firstFrom(sound.notes, start); k < sound.notes.length && sound.notes[k][0] < end - 1e-6; k++) {
        const n = sound.notes[k];
        if (n[4] === part) pitched.set(n[5], (pitched.get(n[5]) ?? 0) + 1);
      }
      for (let k = firstFrom(sound.strokes, start); k < sound.strokes.length && sound.strokes[k][0] < end - 1e-6; k++) {
        const s = sound.strokes[k];
        if (s[3] === part) struck.add(s[1]);
      }
      for (let k = firstFrom(sound.rolls, start); k < sound.rolls.length && sound.rolls[k][0] < end - 1e-6; k++) {
        const r = sound.rolls[k];
        if (r[5] !== part) continue;
        if (r[3] === null) struck.add(r[2]); else pitched.set(r[2], (pitched.get(r[2]) ?? 0) + 1);
      }
      this.order.push(measure);
      this.sounds.push(own(pitched, struck));
    }
  }

  /** The sound at a bar: its own; in a bar of rests the next one played (the
   *  sound a "To Xylo." before it changes to), else the last one before it. */
  at(measure: number): string | null {
    let k = this.order.indexOf(measure);
    if (k < 0) k = this.order.findIndex((m) => m > measure);
    if (k < 0) k = this.order.length - 1;
    if (k < 0) return null;
    for (let j = k; j < this.sounds.length; j++) if (this.sounds[j]) return this.sounds[j];
    for (let j = k - 1; j >= 0; j--) if (this.sounds[j]) return this.sounds[j];
    return null;
  }

  /** The sounds from bar `from` up to (not with) bar `to`, each once, in the
   *  order they come: the first is the one at `from`. */
  along(from: number, to: number): string[] {
    const out: string[] = [];
    const first = this.at(from);
    if (first) out.push(first);
    this.order.forEach((m, k) => { const s = this.sounds[k]; if (m >= from && m < to && s && !out.includes(s)) out.push(s); });
    return out;
  }
}

/** The instrument of the list a sound of the playback is played live with:
 *  itself, its stand-in, else the longest of them its name begins with. */
export function instrumentFor(keys: readonly string[], what: string): string | null {
  if (keys.includes(what)) return what;
  const instead = standIn(what);
  if (keys.includes(instead)) return instead;
  return keys.filter((k) => what.startsWith(k)).sort((a, b) => b.length - a.length)[0] ?? null;
}
