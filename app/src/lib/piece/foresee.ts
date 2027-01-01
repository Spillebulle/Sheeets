// What a press makes of its bar, worked out here at once (2026-12-22).
//
// The file is only ever changed by `sheeets.edits`, on the server or in this
// device's worker, and its answer (`desk.quick`) is what stays.  On the
// owner's tablet that answer takes several frames, and a press has to show
// what it did in its own.  So the presses made most are followed here too, on
// the bar as the editor has it, and the bar they make is drawn (`instant.ts`)
// until the answer is here.  Nothing of this is sent or saved.
//
// It is the same rules as `sheeets/edits.py`, `passages.py` and `streams.py`,
// only for what is certain: null for everything else (a tuplet cut or moved, a
// note that runs on into the next bar, a slur that loses its end), and the
// press is then shown as before.  `foresee.test.ts` holds it to the bars the
// Python code makes of the same presses.
import type { Bar, Ev, Op } from "../editor";
import { add, cmp, frac, parse, str, sub, valueOf, ZERO, type Frac } from "../select";

export type Foreseen = {
  bar: Bar;
  /** For each note of the bar as it will be, which of the bar's notes before
   *  it is (by number); null for one that is new. */
  from: (number | null)[];
  /** The notes selected after it. */
  select: string[];
  /** Whether whoever counts notes in this bar next waits for the answer:
   *  notes were put in or taken out and it is not plain which number each has
   *  now.  In a bar of one voice, told in order, it is: a note put in or taken
   *  out there moves the ones after it by one, and a note typed 80 ms later
   *  need not wait 0.4 s to be told so (2026-12-22). */
  counted: boolean;
};

const TYPES = ["breve", "whole", "half", "quarter", "eighth", "16th", "32nd", "64th"];
export const FLAGS: Record<string, number> = { eighth: 1, "16th": 2, "32nd": 3, "64th": 4 };
export const ACCIDENTALS: Record<number, string> = { [-2]: "flat-flat", [-1]: "flat", 0: "natural", 1: "sharp", 2: "double-sharp" };
const HEADS = new Set(["normal", "x", "circle-x", "cross", "triangle", "inverted triangle", "diamond", "slash", "square", "circled", "none"]);
const STEPS = "CDEFGAB";

/** A note of the bar being made, and which it was. */
type N = { ev: Ev; from: number | null };
type Slot = { at: Frac; length: Frac; notes: N[]; graces: N[] };

const end = (s: Slot): Frac => add(s.at, s.length);
const times = (a: Frac, n: number): Frac => frac(a[0] * n, a[1]);
const floor = (a: Frac, b: Frac): number => Math.floor((a[0] * b[1]) / (a[1] * b[0]));
const mod = (a: Frac, b: Frac): Frac => sub(a, times(b, floor(a, b)));
const isRest = (s: Slot): boolean => !!s.notes.length && s.notes[0].ev.rest;
/** The tuplet a slot is in, by its ratio; null for a plain one. */
const inTuplet = (s: Slot): [number, number] | null => s.notes[0]?.ev.tuplet ?? null;
const rank = (voice: string): number => (/^\d+$/.test(voice) ? Number(voice) : 99);

export function alters(fifths: number): Record<string, number> {
  const out: Record<string, number> = {};
  for (const s of "FCGDAEB".slice(0, Math.max(0, fifths))) out[s] = 1;
  for (const s of "BEADGCF".slice(0, Math.max(0, -fifths))) out[s] = -1;
  return out;
}

/** The type and dots that write a length; null where none does. */
function asType(length: Frac): [string, number] | null {
  for (const type of TYPES) for (const dots of [0, 1, 2]) if (!cmp(valueOf(type, dots), length)) return [type, dots];
  return null;
}

/** `edits._beat`: a dotted quarter in 6/8, 9/8 and 12/8. */
function beatOf([beats, kind]: [number, number]): Frac {
  return kind === 8 && beats % 3 === 0 && beats > 3 ? [3, 2] : frac(4, kind);
}

/** `streams.spell`: the values that write a length from a place in the bar. */
function spell(length: Frac, at: Frac, time: [number, number], rest: boolean): [string, number][] | null {
  if (length[0] <= 0) return [];
  const beat = beatOf(time), three = beat[1] === 2;
  const whole = asType(length), inside = mod(at, beat);
  if (whole && whole[1] < 2) {
    const dotted = !inside[0] && cmp(length, beat) <= 0;
    if (!rest || dotted || (!mod(at, length)[0] && (whole[1] === 0 || three))) return [whole];
  }
  const more = (first: [string, number][] | null, size: Frac): [string, number][] | null => {
    const after = first && spell(sub(length, size), add(at, size), time, rest);
    return after && [...first, ...after];
  };
  const first = sub(beat, inside);
  if (inside[0] && cmp(first, length) < 0) return more(spell(first, at, time, rest), first);
  for (const type of TYPES) for (const dots of [1, 0]) {
    const size = valueOf(type, dots);
    if (cmp(size, length) < 0 && (!rest || (!mod(at, size)[0] && (dots === 0 || three)))) return more([[type, dots]], size);
  }
  return null;
}

type Key = { voice: string; staff: number; layer: number };
function blank(bar: Bar, key: Key): Ev {
  return { id: "", i: 0, rest: true, chord: false, grace: false, whole_bar: false, voice: key.voice, staff: key.staff, position: null, layer: key.layer,
    spelled: "rest", unpitched: false, alter: null, accidental: null, type: null, dots: 0, head: "normal", cue: false, tie_start: false, tie_stop: false,
    tuplet: null, tremolo: 0, fermata: false, beam: null, bracket: null, onset: "0", length: bar.expected, marks: [], slur_start: false, slur_stop: false,
    gliss: false, sticking: "", lyrics: {} };
}

function named(ev: Ev): Ev {
  if (ev.rest || ev.position === null) return { ...ev, spelled: "rest" };
  const step = STEPS[ev.position % 7], octave = Math.floor(ev.position / 7);
  const sign = ({ [-2]: "bb", [-1]: "b", 1: "#", 2: "##" } as Record<number, string>)[ev.alter ?? 0] ?? "";
  return { ...ev, spelled: ev.unpitched ? `x:${step}${octave}` : `${step}${sign}${octave}` };
}

/** A rest made the note at a place (`passages._pitched`, `edits._rest_to_note`). */
function pitched(bar: Bar, ev: Ev, position: number, alter?: unknown): Ev | null {
  if (!(position >= 0 && position <= 63)) return null;
  const drums = (bar.clefs[String(ev.staff)]?.[0] ?? "G") === "percussion", step = STEPS[position % 7];
  const by = typeof alter === "number" && alter in ACCIDENTALS ? alter : alters(bar.keys[String(ev.staff)] ?? 0)[step] ?? 0;
  return named({ ...ev, rest: false, whole_bar: false, position, unpitched: drums, alter: drums ? null : by });
}

/** The bar's voices in the order the file has them, each as slots. */
function read(bar: Bar): Map<string, Slot[]> | null {
  const out = new Map<string, Slot[]>();
  let graces: N[] = [], last: Slot | null = null;
  for (const ev of bar.events) {
    const key = `${ev.staff} ${ev.voice}`, one: N = { ev, from: ev.i };
    if (ev.grace) { graces.push(one); continue; }
    if (ev.chord) { if (!last) return null; last.notes.push(one); continue; }
    if (!out.has(key)) out.set(key, []);
    last = { at: parse(ev.onset), length: parse(ev.length), notes: [one], graces };
    // An empty bar is as long as its time signature says, whatever its rest.
    if (ev.whole_bar) { last.at = ZERO; last.length = parse(bar.expected); }
    graces = [];
    out.get(key)!.push(last);
  }
  return graces.length ? null : out;
}

/** Rests from one place to another. */
function rests(bar: Bar, key: Key, from: Frac, to: Frac): Slot[] | null {
  const values = spell(sub(to, from), from, bar.time!, true);
  if (!values) return null;
  let at = from;
  return values.map(([type, dots]) => {
    const one: Slot = { at, length: valueOf(type, dots), notes: [{ ev: { ...blank(bar, key), type, dots }, from: null }], graces: [] };
    at = add(at, one.length);
    return one;
  });
}

/** A slot that ends sooner, tied over as many values as its new length takes (`streams.shortened`). */
function shortened(bar: Bar, key: Key, slot: Slot, length: Frac): Slot[] | null {
  if (isRest(slot)) return rests(bar, key, slot.at, add(slot.at, length));
  const values = spell(length, slot.at, bar.time!, false);
  if (!values) return null;
  let at = slot.at;
  return values.map(([type, dots], k) => {
    const last = k === values.length - 1;
    const notes = slot.notes.map(({ ev, from }): N => ({ from: k ? null : from, ev: { ...ev, type, dots, tie_start: !last, tie_stop: k ? true : ev.tie_stop,
      ...(k ? { accidental: null, marks: [], fermata: false, sticking: "", lyrics: {}, slur_start: false, slur_stop: false } : {}) } }));
    const one: Slot = { at, length: valueOf(type, dots), notes, graces: k ? [] : slot.graces };
    at = add(at, one.length);
    return one;
  });
}

const spans = ({ ev }: N): boolean => ev.slur_start || ev.slur_stop || ev.gliss;
const ties = ({ ev }: N): boolean => ev.tie_start || ev.tie_stop;

/** A voice's new slot laid over what is there (`passages.lay`), in one bar. */
function lay(bar: Bar, voices: Map<string, Slot[]>, name: string, key: Key, fresh: Slot): boolean {
  const full = parse(bar.expected), to = end(fresh);
  if (cmp(fresh.at, full) >= 0 || cmp(to, full) > 0) return false;
  const kept: Slot[] = [];
  for (const slot of voices.get(name) ?? []) {
    if (cmp(end(slot), fresh.at) <= 0 || cmp(slot.at, to) >= 0) { kept.push(slot); continue; }
    // (a tuplet is whole or it is nothing: only one of its own notes takes a note's place in it)
    const ratio = inTuplet(slot), own = inTuplet(fresh);
    if (String(ratio) !== String(own) || (ratio && (cmp(slot.at, fresh.at) || cmp(slot.length, fresh.length)))) return false;
    if (slot.notes[0].ev !== fresh.notes[0].ev && slot.notes[0].from !== fresh.notes[0].from && [...slot.graces, ...slot.notes].some(spans)) return false;
    if (cmp(slot.at, fresh.at) < 0) {
      const cut = shortened(bar, key, slot, sub(fresh.at, slot.at));
      if (!cut) return false;
      kept.push(...cut);
    }
    if (cmp(end(slot), to) > 0) {
      const left = rests(bar, key, to, end(slot));
      if (!left) return false;
      kept.push(...left);
    }
  }
  let now = [...kept, fresh].sort((a, b) => cmp(a.at, b.at));
  // Nothing but rests is one rest for the whole bar, or nothing beside a voice that fills it.
  if (now.every((s) => isRest(s) && !s.graces.length && s.notes.every((n) => !n.ev.fermata))) {
    const filled = [...voices].some(([other, slots]) => other !== name && slots[0]?.notes[0].ev.staff === key.staff
      && cmp(slots.reduce<Frac>((n, s) => add(n, s.length), ZERO), full) >= 0);
    now = filled ? [] : [{ at: ZERO, length: full, notes: [{ ev: { ...blank(bar, key), whole_bar: true }, from: null }], graces: [] }];
  }
  if (now.length) voices.set(name, now); else voices.delete(name);
  return true;
}

/** Ties between notes that are no longer beside each other are none, over the
 *  bar's own lines too where the bar beside it is known. */
function mendTies(voices: Map<string, Slot[]>, beside: Beside): void {
  const edge = (by: -1 | 1, name: string): Slot | null | undefined => {
    const bar = beside(by), slots = bar && read(bar)?.get(name);
    return bar ? slots?.[by > 0 ? 0 : slots.length - 1] ?? null : undefined;
  };
  const meets = (n: N, other: Slot | null, key: "tie_start" | "tie_stop") => !!other?.notes.some((o) => o.ev.spelled === n.ev.spelled && o.ev[key]);
  for (const [name, slots] of voices) slots.forEach((slot, k) => {
    for (const n of slot.notes) {
      const after = n.ev.tie_start ? slots[k + 1] ?? edge(1, name) : undefined, before = n.ev.tie_stop ? slots[k - 1] ?? edge(-1, name) : undefined;
      if (after !== undefined && !meets(n, after, "tie_stop")) n.ev = { ...n.ev, tie_start: false };
      if (before !== undefined && !meets(n, before, "tie_start")) n.ev = { ...n.ev, tie_stop: false };
    }
  });
}

/** `streams.accidentals`: one printed on every note that needs it. */
function accidentals(bar: Bar, voices: Map<string, Slot[]>): void {
  for (let staff = 1; staff <= bar.staves; staff++) {
    const held = new Map<number, number>(), keyed = alters(bar.keys[String(staff)] ?? 0);
    const timed = [...voices.values()].flat().filter((s) => s.notes[0].ev.staff === staff).sort((a, b) => cmp(a.at, b.at));
    for (const slot of timed) for (const n of [...slot.graces, ...slot.notes]) {
      const { position, alter, unpitched, rest } = n.ev;
      if (rest || unpitched || position === null) continue;
      const now = alter ?? 0;
      if (n.ev.accidental === null && now in ACCIDENTALS && now !== (held.get(position) ?? keyed[STEPS[position % 7]] ?? 0) && !n.ev.tie_stop) {
        n.ev = { ...n.ev, accidental: ACCIDENTALS[now] };
      }
      if (n.ev.accidental !== null) held.set(position, now);
    }
  }
}

/** The tuplets of a voice (`streams.tuplets`, where the file marks none of them): a run
 *  of one ratio, cut where it has come to a length that plain notes have. */
const byRatio = (slots: Slot[]): Slot[][] => tuplets(slots, inTuplet);
export function tuplets<S extends { at: Frac; length: Frac }>(slots: S[], inTuplet: (s: S) => [number, number] | null): S[][] {
  const out: S[][] = [];
  for (let at = 0; at < slots.length;) {
    const ratio = inTuplet(slots[at]);
    if (!ratio) { at++; continue; }
    const group: S[] = [];
    let total: Frac = ZERO, least = slots[at].length;
    for (; at < slots.length && String(inTuplet(slots[at])) === String(ratio) && (!group.length || !cmp(slots[at].at, add(group[group.length - 1].at, group[group.length - 1].length))); ) {
      const slot = slots[at++];
      group.push(slot);
      total = add(total, slot.length);
      if (cmp(slot.length, least) < 0) least = slot.length;
      if (asType(total) && (total[0] * least[1]) / (total[1] * least[0]) >= ratio[0]) break;
    }
    out.push(group);
  }
  return out;
}

/** The beams an engraver draws (`edits._by_beat`), and the brackets of its
 *  tuplets.  False where a beam goes into a tuplet and out of it, which the
 *  Python code cuts (`edits._nested`). */
function rebeam(bar: Bar, voices: Map<string, Slot[]>): boolean {
  const beat = beatOf(bar.time!), half: Frac = frac(bar.time![0] * 2, bar.time![1]);
  let made = 0;
  for (const slots of voices.values()) {
    let runs: Slot[][] = [];
    let now: Slot[] = [];
    const groups = byRatio(slots), beams = slots.map((s) => (isRest(s) ? null : s.notes[0].ev.beam ?? null));
    slots.forEach((s, k) => {                      // (a rest between two notes of a beam is under it)
      if (!isRest(s)) return;
      const back = beams.slice(0, k).reverse().find((_, i) => !isRest(slots[k - 1 - i])), on = beams.find((_, i) => i > k && !isRest(slots[i]));
      if (back && back === on) beams[k] = back;
    });
    const before = groups.map((g) => new Set(g.map((s) => beams[slots.indexOf(s)])));
    const close = () => {
      const sounding = now.map((s, k) => (isRest(s) ? -1 : k)).filter((k) => k >= 0);
      if (sounding.length > 1) runs.push(now.slice(sounding[0], sounding[sounding.length - 1] + 1));
      now = [];
    };
    for (const slot of slots) {
      const head = slot.notes[0].ev;
      if (now.length && (cmp(slot.at, end(now[now.length - 1])) || floor(slot.at, beat) !== floor(now[0].at, beat))) close();
      if (head.rest && now.length && head.type && !head.whole_bar) now.push(slot);
      else if (!head.rest && FLAGS[head.type ?? ""]) now.push(slot);
      else close();
    }
    close();
    // Tuplets one after another are under one beam within half a bar.
    runs = runs.reduce<Slot[][]>((all, run) => {
      const last = all[all.length - 1], tail = last?.[last.length - 1];
      if (tail && !cmp(end(tail), run[0].at) && inTuplet(tail) && inTuplet(run[0]) && floor(last[0].at, half) === floor(run[run.length - 1].at, half)) last.push(...run);
      else all.push(run);
      return all;
    }, []);
    for (const run of runs) for (const g of groups) {
      const inside = run.filter((s) => g.includes(s)).length;
      if (inside && inside < run.length && inside < g.length) return false;
    }
    groups.forEach((g, k) => {
      const together = (beam: unknown) => beam !== null && beam !== -1;
      const now = new Set(g.map((s) => runs.findIndex((r) => r.includes(s)))), was = before[k];
      const is = now.size === 1 && together([...now][0]), did = was.size === 1 && together([...was][0]);
      const said = g.flatMap((s) => s.notes).map((n) => n.ev.bracket ?? null).find((b) => b !== null) ?? null;
      const bracket = is === did || said === null ? said : !is;
      for (const s of g) for (const n of s.notes) if ((n.ev.bracket ?? null) !== bracket) n.ev = { ...n.ev, bracket };
    });
    for (const slot of slots) {
      const run = runs.findIndex((r) => r.includes(slot)), beam = run < 0 ? null : `${bar.id}:${made + run}`;
      for (const n of slot.notes) if ((n.ev.beam ?? null) !== beam) n.ev = { ...n.ev, beam };
    }
    made += runs.length;
  }
  return true;
}

/** The bar with these voices in it. */
function written(bar: Bar, voices: Map<string, Slot[]>, chosen: (n: N) => boolean, counted: boolean): Foreseen {
  const events: Ev[] = [], from: (number | null)[] = [], select: string[] = [];
  const ends = new Map<string, Frac>();
  let reach: Frac = ZERO, empty = true;
  const put = (n: N, more: Partial<Ev>) => {
    const i = events.length, id = `n-${bar.id.slice(2)}-${i}`;
    events.push({ ...n.ev, id, i, ...more });
    from.push(n.from);
    if (chosen(n)) select.push(id);
  };
  for (const slots of voices.values()) for (const slot of slots) {
    for (const n of slot.graces) put(n, { onset: str(slot.at) });
    slot.notes.forEach((n, k) => put(n, { onset: str(slot.at), length: str(slot.length), chord: k > 0 }));
    if (slot.graces.length || slot.notes.length > 1 || !slot.notes[0].ev.whole_bar) empty = false;
    const voice = slot.notes[0].ev.voice, to = end(slot);
    if (cmp(to, ends.get(voice) ?? ZERO) > 0) ends.set(voice, to);
    if (cmp(to, reach) > 0) reach = to;
  }
  const full = parse(bar.expected);
  return {
    bar: { ...bar, events, edited: true, length: str(reach),
      adds_up: empty || (!cmp(reach, full) && [...ends.values()].every((e) => cmp(e, full) <= 0)),
      voices: [...ends].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)).map(([voice, e]) => ({ voice, length: str(e) })) },
    from, select, counted,
  };
}

/** Voices in the order `streams.write` puts them back in. */
const ordered = (voices: Map<string, Slot[]>): Map<string, Slot[]> => new Map([...voices].filter(([, s]) => s.length)
  .sort(([, a], [, b]) => a[0].notes[0].ev.staff - b[0].notes[0].ev.staff || rank(a[0].notes[0].ev.voice) - rank(b[0].notes[0].ev.voice)));

type Beside = (by: -1 | 1) => Bar | null | undefined;

const placeOf = (op: Op): number => STEPS.indexOf(op.step as string) + 7 * (op.octave as number);

/** Whether a note's voice goes to another staff too, where the Python code follows it by its name alone. */
const crosses = (ev: Ev, ...bars: (Bar | undefined)[]): boolean => bars.some((b) => b?.events.some((e) => e.voice === ev.voice && e.staff !== ev.staff));

/** Why `op` cannot be made, in the Python code's words, where that is certain
 *  here: said in the press's own frame, and nothing asked.  Null otherwise. */
export function refusal(bar: Bar, op: Op, beside: Beside = () => undefined): string | null {
  if (op.op !== "accidental" && op.op !== "tie") return null;
  if (op.part !== bar.part || op.measure !== bar.measure) return null;
  const picked = (op.notes ?? (typeof op.note === "number" ? [op.note] : [])) as number[], notes = picked.map((i) => bar.events[i]);
  if (!notes.length || notes.some((ev) => !ev || ev.grace)) return null;
  if (op.op === "accidental") return notes.some((ev) => ev.rest || ev.unpitched) ? "Only a note with a pitch takes an accidental; a percussion note has a place on the staff and no pitch." : null;
  if (notes.some((ev) => ev.rest)) return notes[0].rest ? "A rest cannot be tied." : null;
  if (op.on !== undefined && !op.on) return null;
  const list = [...(read(bar)?.values() ?? [])].find((slots) => slots.some((s) => s.notes.some((n) => n.from === notes[0].i)));
  if (!list) return null;
  const at = list.findIndex((s) => s.notes.some((n) => n.from === notes[0].i));
  let next: Slot | null | undefined = list[at + 1];
  if (!next) {                                     // (over the barline; null: nothing of its voice follows)
    const bar = beside(1), voices = bar && read(bar);
    next = bar === null ? null : voices && crosses(notes[0], bar) === false ? voices.get(`${notes[0].staff} ${notes[0].voice}`)?.[0] ?? null : undefined;
  }
  return next !== undefined && !next?.notes.some((n) => n.ev.spelled === notes[0].spelled) ? "A tie needs the same note straight after it in the same voice, and there is none." : null;
}

/** A tie from a bar's last note to the first of the bar after, put on or taken
 *  off: both bars; null where that is not certain here, or where it is within the bar. */
export function foreseeOver(bar: Bar, op: Op, after: Bar | null | undefined): [Foreseen, Foreseen] | null {
  const picked = (op.notes ?? (typeof op.note === "number" ? [op.note] : [])) as number[], on = op.on === undefined || !!op.on;
  if (op.op !== "tie" || picked.length !== 1 || !after || after.part !== bar.part || after.measure !== bar.measure + 1) return null;
  if ([bar, after].some((b) => !b.time || b.pickup || b.multi_rest > 1)) return null;
  const here = read(bar), there = read(after);
  if (!here || !there) return null;
  const chosen = (n: N) => n.from === picked[0];
  const [name, list] = [...here].find(([, slots]) => slots.some((s) => s.notes.some(chosen))) ?? [], last = list?.[list.length - 1], n = last?.notes.find(chosen);
  const first = name === undefined ? undefined : there.get(name)?.[0];
  if (!n || n.ev.rest || !first || crosses(n.ev, bar, after)) return null;
  const follows = first.notes.filter((o) => o.ev.spelled === n.ev.spelled);
  if (on && !follows.length) return null;
  n.ev = { ...n.ev, tie_start: on };
  follows.forEach((o, i) => { o.ev = { ...o.ev, tie_stop: on && !i }; });
  return [written(bar, here, chosen, false), written(after, there, () => false, false)];
}

/** What `op` makes of its bar; null where that is not certain here.
 *  `voiceOf`: what the file calls a staff's first or second voice, where this
 *  bar has none of it (any bar of the part that has says).  `beside`: the
 *  part's bar before (-1) or after (1), undefined where it is not known. */
export function foresee(bar: Bar, op: Op, voiceOf: (staff: number, layer: number) => string | null = () => null, beside: Beside = () => undefined): Foreseen | null {
  if (op.part !== bar.part || op.measure !== bar.measure || !bar.time || bar.pickup || bar.multi_rest > 1) return null;
  const picked = new Set((op.notes ?? (typeof op.note === "number" ? [op.note] : [])) as number[]);
  if ([...picked].some((i) => !bar.events[i])) return null;
  const chosen = (n: N) => n.from !== null && picked.has(n.from);
  const voices = read(bar);
  if (!voices) return null;
  const slots = () => [...voices.values()].flat();
  /** Every note chosen made another, all else as it was. */
  const each = (change: (ev: Ev) => Ev | null): boolean => {
    for (const slot of slots()) for (const n of [...slot.graces, ...slot.notes]) {
      if (!chosen(n)) continue;
      const now = change(n.ev);
      if (!now) return false;
      n.ev = now;
    }
    return true;
  };
  const same = (done: boolean) => (done ? written(bar, voices, chosen, false) : null);
  const single = voices.size < 2;
  // (what is counted in time after a gap, `<forward>`, does not move as the notes do)
  const whole = single && slots().every((s, k, all) => !cmp(s.at, k ? end(all[k - 1]) : ZERO));
  // Every tuplet stays where it is in the bar: one moved over a beat is spelled and beamed another way.
  const places = new Map(slots().filter(inTuplet).map((s) => [s, s.at] as const));
  const stayed = () => { const now = new Set(slots()); return [...places].every(([s, at]) => now.has(s) && !cmp(s.at, at)); };
  switch (op.op) {
    case "move": case "pitch": {
      const to = op.op === "pitch" ? placeOf(op) : null;
      if (to === null && [...picked].every((i) => bar.events[i].rest)) return null;
      return same(each((ev) => {
        if (ev.rest) return to === null ? ev : null;
        const position = to ?? ev.position! + (op.steps as number);
        if (!(position >= 0 && position <= 63)) return null;
        return named({ ...ev, position, ...(ev.unpitched ? {} : { alter: 0, accidental: null }) });
      }));
    }
    case "accidental": {
      const alter = op.alter as number;
      if (!(alter in ACCIDENTALS)) return null;
      return same(each((ev) => (ev.rest || ev.unpitched ? null : named({ ...ev, alter, accidental: ACCIDENTALS[alter] }))));
    }
    case "tie": {
      // To the next note of its voice, in this bar: one over the barline changes two bars.
      const on = op.on === undefined || !!op.on;
      for (const list of voices.values()) for (const [k, slot] of list.entries()) for (const n of slot.notes) {
        if (!chosen(n)) continue;
        const next = list[k + 1];
        if (n.ev.rest || !next) return null;
        const follows = next.notes.filter((o) => o.ev.spelled === n.ev.spelled);
        if (on && !follows.length) return null;
        n.ev = { ...n.ev, tie_start: on };
        follows.forEach((o, i) => { o.ev = { ...o.ev, tie_stop: on && !i }; });
      }
      return slots().some((s) => s.graces.some(chosen)) ? null : written(bar, voices, chosen, false);
    }
    case "head": {
      const head = op.head as string;
      if (!HEADS.has(head) || op.parentheses || [...picked].every((i) => bar.events[i].rest)) return null;
      return same(each((ev) => (ev.rest ? ev : { ...ev, head })));
    }
    case "note": {
      if ([...picked].some((i) => !bar.events[i].rest)) return null;
      const made = each((ev) => {
        const value = ev.whole_bar ? asType(parse(bar.expected)) : [ev.type!, ev.dots] as const;
        return value && pitched(bar, { ...ev, type: value[0], dots: value[1] }, placeOf(op), op.alter);
      });
      return same(made && rebeam(bar, voices));
    }
    case "duration": {
      if (!whole) return null;
      const type = op.type as string | undefined, dots = op.dots as number | undefined;
      let shift: Frac = ZERO;
      for (const slot of slots()) {
        slot.at = add(slot.at, shift);
        if (slot.graces.some(chosen)) return null;
        if (!slot.notes.some(chosen)) continue;
        if (inTuplet(slot) || (type === undefined && slot.notes[0].ev.whole_bar)) return null;
        for (const n of slot.notes) n.ev = { ...n.ev, whole_bar: false, type: type ?? n.ev.type, dots: dots ?? n.ev.dots };
        const length = valueOf(slot.notes[0].ev.type!, slot.notes[0].ev.dots);
        shift = add(shift, sub(length, slot.length));
        slot.length = length;
      }
      return stayed() && rebeam(bar, voices) ? written(bar, voices, chosen, false) : null;
    }
    case "rest": {
      const heads = new Set<N>();
      for (const slot of slots()) {
        if (slot.graces.some(chosen)) return null;
        if (!slot.notes.some(chosen)) continue;
        if (slot.notes.some((n) => spans(n) || ties(n))) return null;
        const { ev, from } = slot.notes[0];
        slot.notes = [{ from, ev: ev.rest ? ev : { ...blank(bar, ev), type: ev.type, dots: ev.dots, whole_bar: !ev.type, cue: ev.cue, tuplet: ev.tuplet, bracket: ev.bracket } }];
        heads.add(slot.notes[0]);
      }
      if (!heads.size || !rebeam(bar, voices)) return null;
      // (the first note of a tuplet carries its mark, and a rest in its place has none)
      for (const list of voices.values()) for (const g of byRatio(list)) {
        if (heads.has(g[0].notes[0]) && !bar.events[g[0].notes[0].from!].rest) for (const s of g) for (const n of s.notes) n.ev = { ...n.ev, bracket: null };
      }
      return written(bar, voices, (n) => heads.has(n), !whole);
    }
    case "delete": {
      if (!whole || !picked.size) return null;
      let shift: Frac = ZERO;
      for (const [name, list] of voices) {
        const left: Slot[] = [];
        for (const slot of list) {
          slot.at = sub(slot.at, shift);
          if (slot.graces.some(chosen)) return null;
          const notes = slot.notes.filter((n) => !chosen(n));
          if (notes.length === slot.notes.length) { left.push(slot); continue; }
          if (slot.notes.some((n) => spans(n) || ties(n))) return null;
          // (what stands on a chord may go with the note taken out of it; on a note alone it does)
          if (notes.length && slot.notes.some((n) => n.ev.marks.length || n.ev.fermata || n.ev.tremolo || n.ev.sticking || Object.keys(n.ev.lyrics).length)) return null;
          if (notes.length) { slot.notes = notes; left.push(slot); continue; }
          if (slot.graces.length || inTuplet(slot)) return null;
          shift = add(shift, slot.length);
        }
        if (!left.length) return null;
        voices.set(name, left);
      }
      if (!stayed() || !rebeam(bar, voices)) return null;
      const got = written(bar, voices, () => false, false);
      return { ...got, select: [got.bar.events[Math.min(...picked, got.bar.events.length - 1)].id] };
    }
    case "insert": {
      const after = op.after as number, base = bar.events[after];
      if (op.chord) {
        const slot = slots().find((s) => s.notes.some((n) => n.from === after));
        if (!base || !slot || base.rest) return null;
        const head = slot.notes[0].ev;
        const ev = pitched(bar, { ...blank(bar, head), type: head.type, dots: head.dots, beam: head.beam ?? null, tuplet: head.tuplet, bracket: head.bracket, marks: head.marks, slur_start: head.slur_start,
          slur_stop: head.slur_stop, gliss: head.gliss, sticking: head.sticking, lyrics: head.lyrics }, placeOf(op), op.alter);
        if (!ev || slot.notes.some((n) => n.ev.spelled === ev.spelled)) return null;
        const one: N = { ev, from: null };
        slot.notes.push(one);
        return written(bar, voices, (n) => n === one, true);
      }
      const like = base ?? bar.events[0];
      if (!whole || !like || (op.voice && op.voice !== like.voice)) return null;
      const type = (op.type as string) ?? "quarter", dots = (op.dots as number) ?? 0, length = valueOf(type, dots);
      const rest = { ...blank(bar, like), type, dots }, ev = op.rest ? rest : pitched(bar, rest, placeOf(op), op.alter);
      if (!ev) return null;
      const [name, list] = [...voices][0], one: N = { ev, from: null };
      const slot: Slot = { at: ZERO, length, notes: [one], graces: [] };
      if (list.length === 1 && list[0].notes[0].ev.whole_bar) voices.set(name, [slot]);
      else {
        const at = after < 0 ? 0 : list.findIndex((s) => s.notes.some((n) => n.from === after)) + 1;
        if ((after >= 0 && !at) || (!at && list[0].graces.length)) return null;
        slot.at = at ? end(list[at - 1]) : ZERO;
        for (const s of list.slice(at)) s.at = add(s.at, length);
        voices.set(name, [...list.slice(0, at), slot, ...list.slice(at)]);
      }
      return stayed() && rebeam(bar, voices) ? written(bar, voices, (n) => n === one, false) : null;
    }
    case "write": case "length": {
      let fresh: Slot, name: string, key: Key;
      if (op.op === "write") {
        const staff = (op.staff as number) ?? 1, layer = (op.layer as number) ?? 1;
        const voice = bar.events.find((e) => e.staff === staff && e.layer === layer)?.voice ?? voiceOf(staff, layer);
        const type = (op.type as string) ?? "quarter", dots = (op.dots as number) ?? 0, head = (op.head as string) ?? "normal";
        if (!voice || op.cue || op.plain || !HEADS.has(head)) return null;
        key = { voice, staff, layer };
        name = `${staff} ${voice}`;
        const rest = { ...blank(bar, key), type, dots }, ev = op.rest ? rest : pitched(bar, { ...rest, head }, placeOf(op), op.alter);
        if (!ev) return null;
        const at = parse(op.onset as string), under = (voices.get(name) ?? []).find((s) => cmp(s.at, at) <= 0 && cmp(at, end(s)) < 0), ratio = under && inTuplet(under);
        // (in a tuplet: one of its notes for another as long)
        if (ratio && (cmp(under.at, at) || under.notes[0].ev.type !== type || under.notes[0].ev.dots !== dots)) return null;
        fresh = { at, length: ratio ? under.length : valueOf(type, dots), notes: [{ ev: ratio ? { ...ev, tuplet: ratio, bracket: under.notes[0].ev.bracket } : ev, from: null }], graces: [] };
      } else {
        const found = [...voices].flatMap(([n, list]) => list.filter((s) => s.notes.some(chosen)).map((s) => [n, s] as const))[0];
        if (!found) return null;
        const slot = found[1], ev = slot.notes[0].ev, type = (op.type as string) ?? ev.type, dots = (op.dots as number) ?? ev.dots;
        if (!type || inTuplet(slot)) return null;
        name = found[0];
        key = ev;
        fresh = { at: slot.at, length: valueOf(type, dots), graces: slot.graces,
          notes: slot.notes.map((n) => ({ from: n.from, ev: { ...n.ev, whole_bar: false, type, dots } })) };
      }
      const mine = new Set(fresh.notes);
      if (!lay(bar, voices, name, key, fresh)) return null;
      const now = ordered(voices);
      if (!rebeam(bar, now)) return null;
      accidentals(bar, now);
      mendTies(now, beside);
      const got = written(bar, now, (n) => mine.has(n), true);
      const there = got.bar.events.find((e) => e.staff === key.staff && e.voice === key.voice && !e.grace && !cmp(parse(e.onset), fresh.at));
      return { ...got, select: got.select.length ? got.select.slice(0, 1) : there ? [there.id] : [] };
    }
  }
  return null;
}
