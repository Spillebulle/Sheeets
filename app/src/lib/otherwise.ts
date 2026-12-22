// A piece played otherwise than written: parts changed to a variant or a
// brought-in instrument (`variants.ts`), the piece sent over MIDI
// (`midiout.ts`).  The player's own `fill` runs where nothing is chosen, so a
// piece played as written runs the very code it always did; this is loaded
// with score playback's choices (`scoresound.ts`) and never at start.
import type { PartChange, Player, Sound } from "./player";
import { struck, type Voices } from "./voices";
import { inKit, KITS } from "./catalogue";
import GM_JSON from "./gmdrums.json";

const GM = GM_JSON as Record<string, string>;

/** What of the player this reads: its own, kept private to everything else. */
type Inside = {
  sound: Sound | null; context: AudioContext | null; master: GainNode; room: GainNode; voices: Voices;
  beats: [number, boolean][]; next: { note: number; stroke: number; roll: number; click: number };
  muted: Set<number>; changed: Map<number, PartChange>; done: number; rate: number; click: boolean; out: Player["out"];
};
const inside = (p: Player) => p as unknown as Inside;

/** A changed part's way out: placed, duller, its own share of the room. */
export function through(player: Player, row: GainNode, change: PartChange) {
  const p = inside(player), c = p.context!, pan = c.createStereoPanner(), dull = c.createBiquadFilter(), room = c.createGain();
  pan.pan.value = change.pan;
  dull.type = "lowpass";
  dull.frequency.value = change.corner;
  room.gain.value = change.room / 0.16;      // the shared room is fed at 0.16
  row.connect(pan).connect(dull);
  dull.connect(p.master);
  dull.connect(room).connect(p.room);
}

/** The player's `fill`, where parts are changed or the piece goes out over MIDI. */
export function fill(player: Player, until: number, when: (t: number) => number) {
  const p = inside(player), sound = p.sound!, c = p.context!, out = p.out, next = p.next;
  // a moment of the sound's clock as performance.now's, where MIDI is stamped: as heard here, plus the offset
  const heard = out ? performance.now() - c.currentTime * 1000 + ((c.baseLatency ?? 0) + (c.outputLatency ?? 0)) * 1000 + out.offset : 0;
  const ms = (t: number) => Math.max(performance.now(), heard + t * 1000);
  const live = (part: number) => !p.muted.has(part);
  for (; next.note < sound.notes.length && sound.notes[next.note][0] < until; next.note++) {
    let [t, length, pitch, level, part, what] = sound.notes[next.note];
    const x = p.changed.get(part);
    if (x) { pitch += x.pitchBy; level = x.level(level); what = x.base && !KITS[x.base] ? x.base : what; }
    if (!out || out.here) p.voices.tone(what, when(t), length / p.rate, pitch, level, part);
    if (out && live(part)) out.to.note(ms(when(t)), (length / p.rate) * 1000, pitch, level, part, what);
  }
  for (; next.stroke < sound.strokes.length && sound.strokes[next.stroke][0] < until; next.stroke++) {
    let [t, what, level, part, shift] = sound.strokes[next.stroke];
    const x = p.changed.get(part);
    if (x) { shift += x.pitchBy; level = x.level(level); if (x.base && KITS[x.base]) what = inKit(x.base, what, GM); }
    if (!out || out.here) p.voices.stroke(what, when(t), level, part, shift);
    if (out && live(part)) out.to.stroke(ms(when(t)), what, level);
  }
  for (; next.roll < sound.rolls.length && sound.rolls[next.roll][0] < until; next.roll++) {
    let [t, length, what, pitch, levels, part, shift, hand] = sound.rolls[next.roll];
    const x = p.changed.get(part);
    if (x) {
      if (pitch !== null) { pitch += x.pitchBy; what = x.base && !KITS[x.base] ? x.base : what; } else { shift += x.pitchBy; if (x.base && KITS[x.base]) what = inKit(x.base, what, GM); }
      levels = levels.map(([a, l]) => [a, x.level(l)]);
    }
    if (!out || out.here) p.voices.roll(what, when(t), length / p.rate, pitch, levels.map(([at, l]) => [at / p.rate, l]), part, shift, hand);
    if (!out || !live(part)) continue;
    // a roll as single strokes, as other programs have no roll of their own
    const each = length / Math.max(1, Math.round(length * 13));
    for (const [after, l] of struck(length, levels, hand)) {
      const at = ms(when(t + after));
      if (pitch === null) out.to.stroke(at, what, l); else out.to.note(at, (each / p.rate) * 1000 * 0.9, pitch, l, part, what);
    }
  }
  for (; next.click < p.beats.length && p.beats[next.click][0] < until; next.click++) {
    const [t, first] = p.beats[next.click];
    if (p.click) p.voices.drum({ tone: [first ? 1900 : 1300, first ? 1900 : 1300, 0.03, 0.9] }, when(t), 0.5, p.master);
  }
  out?.to.flush(ms(when(until)));
  p.done = until;
}
