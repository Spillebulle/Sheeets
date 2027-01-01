// The bar a press makes, drawn into the page in the press's own frame
// (2026-12-22): the notes `foresee` says are in it, from glyphs the device
// has and the places already on the page.  The engraver's own drawing takes
// its place when it is here; heads, stems, flags, beams, dots and ledger
// lines stand where the engraver puts them (`beams.ts`), so that what then
// changes is how the line is spread.
//
// It reads places from the drawing's own numbers and never asks the browser
// where anything is: that would lay the page out in the middle of a press.
// What did not change is not touched.  Null, and nothing touched, where the
// bar cannot be drawn for certain.
//
// Not as the engraver has them: how far apart notes stand (they keep their
// places, and new ones go in between by their time), slurs and signs beside
// the staff (they stay), the height of a rest beside a second voice.
import type { Bar, Ev } from "../editor";
import { add, cmp, num, parse, ZERO } from "../select";
import { beamOver, dotLocs, HALF, stemEnd, stemUp, type Beamed } from "./beams";
import glyphs from "./engraved.json";
import { ACCIDENTALS, alters, FLAGS, tuplets, type Foreseen } from "./foresee";
import { outlineAt } from "./glyphs";
import { restLoc } from "./rests";

/** Where a note stands on the drawing, in its own units. */
export type Box = { x: number; y: number; w: number; h: number };
/** `again`: what was drawn and taken back with `undo` put in once more, on the bar as it stood then, with nothing worked out:
 *  a press drawn beforehand in a quiet moment is shown with it (`Page.drawBeforehand`). */
export type Drawn = { undo: () => void; again: () => void; boxes: Map<string, Box> };

const NS = "http://www.w3.org/2000/svg";
const SCALE = 0.72;
/** From a head's left edge to the middle of a stem down, and what is between two heads side by side in a chord. */
const DOWN = 9, FLIP = 208;

/** A notehead: its glyph (or outline) with the note filled, a half and a
 *  whole; how wide it is, and how far from its middle a stem begins. */
type Head = { black: string; half: string; whole: string; w: number; ww?: number; from: number; hollow?: number; path?: boolean; ring?: boolean };
const outline = (w: number, up: 1 | -1, hole = ""): string => `M0 ${-133 * up}L${w} ${-133 * up}L${w / 2} ${133 * up}Z${hole}`;
const HEADS: Record<string, Head> = {
  normal: { black: "E0A4", half: "E0A3", whole: "E0A2", w: 226, ww: 292, from: 28, hollow: 25 },
  x: { black: "E0A9", half: "E0B6", whole: "E0B5", w: 208, from: 79, hollow: 25 },
  "circle-x": { black: "E0B3", half: "E0B3", whole: "E0B3", w: 226, from: 22 },
  cross: { black: "E0AF", half: "E0AF", whole: "E0AF", w: 190, from: 0 },
  triangle: { black: outline(314, 1), half: outline(314, 1, "M157 62.2L250.9 -97L63.1 -97Z"), whole: outline(405, 1, "M202.5 73.6L332.3 -97L72.7 -97Z"), w: 226, ww: 292, from: -95.76, path: true },
  "inverted triangle": { black: outline(314, -1), half: outline(314, -1, "M157 -62.2L250.9 97L63.1 97Z"), whole: outline(405, -1, "M202.5 -73.6L332.3 97L72.7 97Z"), w: 226, ww: 292, from: 95.76, path: true },
  diamond: { black: "E0DB", half: "E0D9", whole: "E0D9", w: 226, from: 0 },
  slash: { black: "E101", half: "E103", whole: "E102", w: 331, from: 180 },
};
HEADS.circled = { ...HEADS.normal, ring: true };
/** The ring round a head (`render._put_rings`): out to its outside and its inside, in the font's units, by how wide the
 *  head is; and how far it sticks out of the head on either side, which the head moves in so that it stands against the stem. */
const ringOf = (wide: number): [number, number] => (wide > 226 ? [238, 220] : [195, 177]);
const pastRing = (wide: number): number => ringOf(wide)[0] * SCALE - (wide > 226 ? 405 : 314) * SCALE / 2;
const circle = (r: number): string => { const k = Math.round(r * 5.523) / 10; return `M${r} 0C${r} ${k} ${k} ${r} 0 ${r}C${-k} ${r} ${-r} ${k} ${-r} 0C${-r} ${-k} ${-k} ${-r} 0 ${-r}C${k} ${-r} ${r} ${-k} ${r} 0Z`; };
const ACCIDENTAL: Record<string, [string, number]> = { "flat-flat": ["E264", 324], flat: ["E260", 187], natural: ["E261", 158], sharp: ["E262", 186], "double-sharp": ["E263", 230] };
const REST: Record<string, string> = { breve: "E4E2", whole: "E4E3", half: "E4E4", quarter: "E4E5", eighth: "E4E6", "16th": "E4E7", "32nd": "E4E8", "64th": "E4E9" };
/** How wide a rest is, for the place of its dots and to stand whole bars' rests in the middle. */
const REST_W: Record<string, number> = { breve: 120, whole: 216, half: 216, quarter: 220, eighth: 199, "16th": 234, "32nd": 287, "64th": 346 };

/** What a sign says of its place: on the page as an outline (`glyphs.ts`), or as Verovio's own `<use>`. */
const placed = (el: Element | null | undefined): string => el?.getAttribute("data-at") ?? el?.getAttribute("transform") ?? "";
const SIGN = "[data-at], use";
const at = (el: Element | null): { x: number; y: number } | null => {
  const met = /translate\((-?[\d.]+)[,\s]+(-?[\d.]+)\)/.exec(placed(el));
  return met ? { x: Number(met[1]), y: Number(met[2]) } : null;
};
const LINE = /^\s*M\s*(-?[\d.]+)[,\s]+(-?[\d.]+)\s*L\s*(-?[\d.]+)[,\s]+(-?[\d.]+)\s*$/;
const ends = (el: Element | null): [number, number, number, number] | null => {
  const met = LINE.exec(el?.getAttribute("d") ?? "");
  return met ? [Number(met[1]), Number(met[2]), Number(met[3]), Number(met[4])] : null;
};
const child = (el: Element, cls: string): Element | null => {
  for (let c = el.firstElementChild; c; c = c.nextElementSibling) if (c.classList.contains(cls)) return c;
  return null;
};
const PLACES = { x: 0, cx: 0, x1: 0, x2: 0, y: 1, cy: 1, y1: 1, y2: 1 } as const;
/** A thing copied from the page stands `dx` and `dy` further: by its own numbers, not by a `transform`, which is a layer's
 *  business in Chromium: one more or one less and every layer of the page is worked out again, 3 to 7 ms of the press's
 *  frame on the owner's tablet (2026-12-22).  By a `transform` still where its numbers cannot all be read. */
function stand(el: Element, dx: number, dy: number): void {
  const by = [dx, dy], sets: [Element, string, string][] = [], n = (v: number) => String(Math.round(v * 100) / 100);
  const pairs = (text: string) => { let k = 0; return text.replace(/-?(?:\d+\.?\d*|\.\d+)/g, (t) => n(Number(t) + by[k++ % 2])); };
  const read = (one: Element): boolean => {
    if (one.hasAttribute("transform") || one.localName === "use" || (one.localName === "text" && !one.hasAttribute("x") && !one.querySelector("tspan[x]"))) return false;
    for (const name of one.getAttributeNames()) {
      const v = one.getAttribute(name)!;
      if (name in PLACES) { if (!/^-?[\d.]+$/.test(v)) return false; sets.push([one, name, n(Number(v) + by[PLACES[name as keyof typeof PLACES]])]); }
      else if (name === "points") sets.push([one, name, pairs(v)]);
      else if (name === "data-at") sets.push([one, name, v.replace(/translate\([^)]*\)/, pairs)]);
      else if (name === "d") {
        // (what is told from the point before it moves with that)
        const parts = v.match(/[a-zA-Z][^a-zA-Z]*/g) ?? [];
        if (!/^M/.test(v.trim()) || parts.some((p) => !/^[MLCSQTZa-z]/.test(p))) return false;
        sets.push([one, name, parts.map((p) => (/^[MLCSQT]/.test(p) ? pairs(p) : p)).join("")]);
      }
    }
    return [...one.children].every(read);
  };
  if (read(el)) { for (const [one, name, v] of sets) one.setAttribute(name, v); return; }
  const had = /translate\((-?[\d.]+)[,\s]+(-?[\d.]+)/.exec(el.getAttribute("transform") ?? "");
  el.setAttribute("transform", `translate(${dx + Number(had?.[1] ?? 0)} ${dy + Number(had?.[2] ?? 0)})`);
}
/** What an element is: its name and its class, but for the page's own marks. */
const kindOf = (el: Element): string => `${el.localName} ${[...el.classList].filter((c) => c !== "sel" && c !== "waiting" && c !== "fading").join(" ")}`;
const headAt = (note: Element | undefined): Element | null => [...((note && child(note, "notehead"))?.children ?? [])].find((c) => !c.classList.contains("ring")) ?? null;
const make = (name: string, set: Record<string, string | number> = {}, ...inside: (Element | null)[]): SVGElement => {
  const el = document.createElementNS(NS, name);
  for (const key in set) el.setAttribute(key, String(set[key]));
  for (const one of inside) if (one) el.append(one);
  return el;
};
const straight = (x: number, y1: number, y2: number) => make("path", { d: `M${x} ${y1} L${x} ${y2}`, "stroke-width": 18 });

type Slot = { events: Ev[]; from: (number | null)[]; at: ReturnType<typeof parse>; row: string; was: Slot | null;
  /** On the page: what holds it, where its heads begin, its stem, and what it hangs from. */
  el: Element | null; x: number | null; up: boolean | null;
  /** Another voice plays while it does (`beside`), once asked. */
  paired?: boolean;
  /** Which way its stem would go by itself (`autoUp`), once asked: for the bar as it was. */
  auto?: boolean };

function slotsOf(bar: Bar, from: (number | null)[]): Slot[] {
  const out: Slot[] = [];
  bar.events.forEach((ev, k) => {
    if (ev.grace) return;
    if (ev.chord && out.length) { const last = out[out.length - 1]; last.events.push(ev); last.from.push(from[k]); return; }
    out.push({ events: [ev], from: [from[k]], at: parse(ev.onset), row: `${ev.staff} ${ev.voice}`, was: null, el: null, x: null, up: null });
  });
  return out;
}

const look = (e: Ev): string => [e.position, e.type, e.dots, e.head, e.accidental, e.rest, e.whole_bar, e.cue, e.tremolo].join("|");

/** The bar with every sign the drawing has: one is put on each note that needs
 *  it to be read as what it is (`streams.accidentals`, `render.signs_heard`). */
function heard(bar: Bar): Bar {
  const held = new Map<string, number>(), signs = new Map<Ev, string>();
  const timed = bar.events.map((e) => [num(parse(e.onset)), e] as const).sort((a, b) => a[0] - b[0]);
  for (const [, e] of timed) {
    if (e.rest || e.position === null || e.unpitched) continue;
    const key = `${e.staff} ${e.position}`, now = e.alter ?? 0;
    if (!e.accidental && !e.tie_stop && now in ACCIDENTALS && now !== (held.get(key) ?? alters(bar.keys[String(e.staff)] ?? 0)["CDEFGAB"[e.position % 7]] ?? 0)) signs.set(e, ACCIDENTALS[now]);
    if (e.accidental || signs.has(e)) held.set(key, now);
  }
  return signs.size ? { ...bar, events: bar.events.map((e) => (signs.has(e) ? { ...e, accidental: signs.get(e)! } : e)) } : bar;
}

/** Whether another voice of its staff plays while it does: stems then go apart. */
function beside(slot: Slot, all: Slot[]): boolean {
  return slot.paired ??= together(slot, all);
}
function together(slot: Slot, all: Slot[]): boolean {
  const end = add(slot.at, parse(slot.events[0].length));
  return all.some((o) => o.row !== slot.row && o.events[0].staff === slot.events[0].staff && cmp(o.at, end) < 0 && cmp(slot.at, add(o.at, parse(o.events[0].length))) < 0);
}

/** From where a clef, a sharp or a flat stands to where a tie from the line before begins (Verovio 6, 2026-12-22). */
const CLEAR: Record<string, number> = { E050: 555, E062: 591, E069: 324, E262: 231, E260: 232 };

/** What is beside the bar: the group of the bar before on its line, for ties that
 *  end in this one; the same bar in the parts beside it; the bars before and after on its line. */
export type Near = { previous?: Element | null; others?: Bar[]; around?: [Bar | null, Bar | null];
  /** The bar after, for a tie into it: its group too (null: not on this page), and whether it is on another line. */
  after?: { bar: Bar; el: Element | null; below: boolean } | null };

type Staff = { y0: number; lines: number; left: number; right: number; el: Element; top: number };
/** The bar as it stands on the page, read off its drawing. */
type Stood = { old: Bar; first: number; was: Bar; staves: Element[]; byId: Map<string, Element>; before: Slot[]; heldBy: Map<number, Slot>;
  beamsBefore: Map<string, Slot[]>; oldBeam: Map<Slot, Slot[]>; rows: Staff[] };

/** A whole bar's rest stands in the middle of its bar and in no column. */
const bare = (s: Slot): boolean => s.events[0].rest && (s.events[0].whole_bar || !s.events[0].type);
/** Beams, as lists of what is under each. */
const runs = (slots: Slot[]): Map<string, Slot[]> => {
  const out = new Map<string, Slot[]>();
  for (const s of slots) if (s.events[0].beam) out.set(s.events[0].beam, [...(out.get(s.events[0].beam) ?? []), s]);
  return out;
};
const locIn = (row: Staff, e: Ev) => e.position! - row.top + 2 * (row.lines - 1);
/** Which way a stem goes by the notes alone. */
function stemWay(s: Slot, all: Slot[], run: Slot[] | null, row: Staff, x: (s: Slot) => number): boolean {
  const locs = (o: Slot) => o.events.map((e) => locIn(row, e)).sort((a, b) => a - b);
  if (beside(s, all)) return s.events[0].layer === Math.min(...all.filter((o) => o.events[0].staff === s.events[0].staff).map((o) => o.events[0].layer));
  return run ? beamOver(run.map((r) => ({ x: x(r), locs: r.events[0].rest ? [] : locs(r), level: FLAGS[r.events[0].type ?? ""] ?? 1, rest: r.events[0].rest })), row.lines, null).up
    : stemUp(locs(s), row.lines);
}

// Half of a press's work was reading the bar as it stands, which is known
// before it is pressed: read when the bar is selected (`prepare`, after the
// frame that shows it) and used by the press after.  A reading is of one
// drawing of one bar, and is used once: what is drawn changes both.
const STOOD = new WeakMap<Element, Stood>();
const readBar = (measure: Element, old: Bar, first: number): Stood | null => {
  const had = STOOD.get(measure);
  return had?.old === old && had.first === first ? had : stands(measure, old, first);
};
/** The bar read off the page ahead of a press on it (`drawBar`). */
export function prepare(measure: Element, old: Bar, first: number): void {
  const got = readBar(measure, old, first);
  if (!got || STOOD.get(measure) === got) return;
  for (const s of got.before) if (!s.events[0].rest) s.auto ??= stemWay(s, got.before, got.oldBeam.get(s) ?? null, got.rows[s.events[0].staff - 1], (r) => r.x ?? 0);
  STOOD.set(measure, got);
}

function stands(measure: Element, old: Bar, first: number): Stood | null {
  const was = heard(old);
  const staves = [...measure.children].filter((c) => c.classList.contains("staff")).slice(first, first + was.staves);
  if (staves.length !== was.staves) return null;
  const byId = new Map<string, Element>();
  for (const staff of staves) for (const el of staff.querySelectorAll('[id^="n-"]')) byId.set(el.id, el);
  const before = slotsOf(was, was.events.map((e) => e.i));

  // Where everything is.
  for (const slot of before) {
    const head = byId.get(slot.events[0].id);
    if (!head) return null;
    const chord = slot.events.length > 1 ? head.parentElement : null;
    if (chord && !chord.classList.contains("chord")) return null;
    slot.el = chord ?? head;
    if (slot.events[0].rest) { slot.x = slot.events[0].whole_bar || !slot.events[0].type ? null : at(head.querySelector(SIGN))?.x ?? null; continue; }
    const heads = slot.events.map((e) => at(headAt(byId.get(e.id)))), stem = ends(child(slot.el, "stem")?.firstElementChild ?? null);
    if (heads.some((h) => !h)) return null;
    slot.up = stem && stem[1] !== stem[3] ? stem[3] < stem[1] : null;
    // (a ringed head stands aside for its ring: its place is where the engraver had it)
    const xs = heads.map((h, k) => h!.x - (slot.events[k].head === "circled" && slot.up !== null ? Math.sign(h!.x + 113 - stem![0]) * pastRing(226) : 0));
    slot.x = slot.up === false ? Math.max(...xs) : Math.min(...xs);
    if (!/scale\(0\.72[,\s)]/.test(placed(headAt(head)))) return null;    // a small staff or a cue
  }
  const heldBy = new Map<number, Slot>();
  for (const slot of before) for (const e of slot.events) heldBy.set(e.i, slot);
  const beamsBefore = runs(before), oldBeam = new Map<Slot, Slot[]>();
  for (const run of beamsBefore.values()) for (const s of run) oldBeam.set(s, run);
  const rows: Staff[] = [];
  for (let k = 0; k < staves.length; k++) {
    const lines = [...staves[k].children].filter((c) => c.tagName === "path").map(ends);
    if (!lines.length || lines.some((l) => !l)) return null;
    const n = was.lines[String(k + 1)] ?? 5;
    // (a staff of one line drawn as five, four of them taken away: the one left is the middle one)
    if (lines.length !== n) return null;
    rows.push({ y0: lines[0]![1], lines: n, left: lines[0]![0], right: lines[0]![2], el: staves[k], top: was.tops[String(k + 1)] ?? 38 });
  }
  return { old, first, was, staves, byId, before, heldBy, beamsBefore, oldBeam, rows };
}

/**
 * Draw the bar `now` over `was`, which `measure` (its group on the page) holds.
 * `first`: which of the group's staves is the part's first.  `name`: what the
 * page's glyphs are called after.
 */
export function drawBar(measure: Element, old: Bar, made: Foreseen, first: number, name: string, near: Near = {}): Drawn | null {
  const stood = readBar(measure, old, first), now = { ...made, bar: heard(made.bar) }, { previous = null, others = [], around = [null, null], after: onward = null } = near;
  if (!stood) return null;
  const { was, staves, byId, heldBy, beamsBefore, oldBeam, rows } = stood, before = [...stood.before];
  const after = slotsOf(now.bar, now.from);
  for (const slot of after) {
    const first = slot.from.find((i) => i !== null);
    slot.was = first === undefined || first === null ? null : heldBy.get(first) ?? null;
  }

  // (ledger lines are the staff's own, and nothing here says which are a grace note's)
  if (was.events.some((e) => { const loc = e.grace ? locIn(rows[e.staff - 1], e) : 0; return (loc < -1 || loc > 2 * rows[e.staff - 1].lines - 1) && !now.from.includes(e.i); })) return null;

  const beamsAfter = runs(after);
  const same = (s: Slot): boolean => !!s.was && s.was.events.length === s.events.length && s.from.every((i, k) => i === s.was!.events[k].i && look(s.was!.events[k]) === look(s.events[k]))
    && beside(s, after) === beside(s.was, before) && (!s.events[0].rest || restAt(s, after) === restAt(s.was, before));

  const rowOf = (s: Slot) => rows[s.events[0].staff - 1];
  const locOf = (s: Slot, e: Ev) => locIn(rowOf(s), e);
  const height = (row: Staff, loc: number) => row.y0 + (2 * (row.lines - 1) - loc) * HALF;
  const over = (row: Staff, up: number) => row.y0 + (row.lines - 1) * 2 * HALF - up;       // from heights that go up from the bottom line

  /** A rest's height (`rests.ts`). */
  function restAt(s: Slot, all: Slot[]): number {
    const e = s.events[0], row = rowOf(s), upTo = add(s.at, parse(e.length)), mates = all.filter((o) => o.row === s.row), k = mates.indexOf(s);
    const others = all.filter((o) => o.row !== s.row && o.events[0].staff === e.staff && cmp(o.at, upTo) < 0 && cmp(s.at, add(o.at, parse(o.events[0].length))) < 0);
    const layers = new Set(others.map((o) => o.events[0].layer)), top = layers.size === 1 ? e.layer < [...layers][0] : null;
    const one = (o: Slot | undefined, high: boolean): number | null => (!o || o.events[0].rest ? null : (high ? Math.max : Math.min)(...o.events.map((n) => locOf(o, n))));
    const notes = (list: Slot[]) => list.find((o) => !o.events[0].rest);
    const mid = (o: Slot | undefined) => (o ? Math.trunc((one(o, true)! + one(o, false)!) / 2) : null), run = e.beam ? mates.filter((o) => o.events[0].beam === e.beam) : [], in_ = run.indexOf(s);
    // (nothing beside it in this bar: the last or first of the bar beside, where that is a note and has as many voices)
    const over = (bar: Bar | null, last: boolean): number | null => {
      const count = (b: Bar) => new Set(b.events.filter((n) => n.staff === e.staff).map((n) => n.layer)).size;
      if (!bar || count(bar) !== new Set(all.filter((o) => o.events[0].staff === e.staff).map((o) => o.events[0].layer)).size) return null;
      const slots = slotsOf(bar, []).filter((o) => o.events[0].staff === e.staff && o.events[0].layer === e.layer);
      return one(last ? slots[slots.length - 1] : slots[0], !top);
    };
    const back = notes(mates.slice(0, k).reverse()), on = notes(mates.slice(k + 1));
    return restLoc({ lines: row.lines, type: e.whole_bar ? "whole" : e.type ?? "whole", whole: e.whole_bar || !e.type,
      beam: run.length ? [mid(notes(run.slice(0, in_).reverse())), mid(notes(run.slice(in_ + 1)))] : null, top,
      others: others.map((o) => ({ loc: !bare(s) || !o.events[0].rest ? one(o, top!) : bare(o) ? 4 : restAt(o, all), together: cmp(o.at, s.at) === 0 })),
      own: top === null ? [null, null] : [back ? one(back, !top) : over(around[0], true), on ? one(on, !top) : over(around[1], false)] });
  }

  // Across.  Where the bar has the same onsets as before every note keeps its
  // place.  Where it has not, its columns are spread as the engraver spreads
  // them (`Alignment::HorizontalSpaceForDuration`), over the room the bar has:
  // how wide the bar is only the engraving of the whole line can say.  Beside
  // other parts the columns they have stay, and the new ones go in between.
  const total = (bar: Bar): number => { const [l, f] = [parse(bar.length), parse(bar.expected)]; return num(cmp(l, f) > 0 || !bar.adds_up && cmp(l, ZERO) > 0 ? l : f); };
  const wholeRest = before.find((s) => bare(s)), rest = wholeRest && at(wholeRest.el!.querySelector(SIGN));
  const inner = rest ? 2 * (rest.x + 121) - rows[0].right : rows[0].left, right = rows[0].right;
  const seen = new Map<number, number>(), older = new Map<number, number>();
  for (const s of before) if (s.x !== null) { const t = num(s.at), x = Math.min(older.get(t) ?? Infinity, s.x); older.set(t, x); seen.set(t, x); }
  const alongside = measure.children.length > staves.length && [...measure.children].filter((c) => c.classList.contains("staff")).length > staves.length;
  for (const bar of alongside ? others : []) for (const e of bar.events) {
    if (e.grace || e.whole_bar || seen.has(num(parse(e.onset)))) continue;
    const el = [...measure.children].flatMap((c) => (c.classList.contains("staff") && !staves.includes(c) ? [c.querySelector(`[id="${e.id}"]`)] : [])).find(Boolean);
    const x = at(el ? headAt(el) ?? el.querySelector(SIGN) : null)?.x;
    if (x !== undefined) seen.set(num(parse(e.onset)), x);
  }
  const columns = [...new Set(after.filter((s) => !bare(s)).map((s) => num(s.at)))].sort((a, b) => a - b), end = Math.max(total(now.bar), (columns[columns.length - 1] ?? 0) + 1 / 16);
  const inColumn = columns.map((t) => after.filter((s) => !bare(s) && num(s.at) === t));
  const wide = (time: number) => 25 * (time * 256) ** 0.6;
  /** The least from one column to the next: heads, and what stands between them where it would be in the way. */
  const least = columns.map((_, k) => Math.max(...inColumn[k].map((s) => {
    const e = s.events[0], next = inColumn[k + 1] ?? [];
    let w = e.rest ? (REST_W[e.type ?? "quarter"] ?? 200) + 90 : 316;
    const close = (by: number) => next.some((n) => n.events.some((o) => o.rest || s.events.some((m) => m.position !== null && o.position !== null && Math.abs(m.position - o.position) <= by)));
    if (e.dots && close(2)) w += 126 + (e.dots - 1) * 135;
    for (const n of next) for (const o of n.events) if (o.accidental && ACCIDENTAL[o.accidental] && (e.rest || s.events.some((m) => Math.abs((m.position ?? 0) - o.position!) <= 4))) w = Math.max(w, 316 + ACCIDENTAL[o.accidental][1]);
    return w;
  })));
  const placeOf = new Map<number, number>();
  const sameTimes = columns.length === older.size && columns.every((t) => older.has(t)) && Math.abs(end - Math.max(total(was), ...older.keys())) < 1e-6;
  const signAt = (slots: Slot[], t: number) => Math.max(0, ...slots.filter((s) => num(s.at) === t).flatMap((s) => s.events.map((e) => (e.accidental ? ACCIDENTAL[e.accidental]?.[1] ?? 0 : 0))));
  if (alongside) {
    const known = [...seen].sort((a, b) => a[0] - b[0]);
    if (!known.length || known[0][0] > 0) known.unshift([0, Math.min(inner + 182, known[0]?.[1] ?? Infinity)]);
    known.push([Math.max(end, known[known.length - 1][0] + 1 / 16), right]);
    for (const t of columns) {
      const k = Math.max(1, known.findIndex(([when]) => when >= t)), [[t0, x0], [t1, x1]] = [known[k - 1], known[k]];
      const [a, b] = [wide(t - t0), wide(t1 - t)];
      placeOf.set(t, seen.get(t) ?? Math.round(x0 + ((x1 - x0) * a) / (a + b)));
    }
  } else {
    // (a sign before the first note asks for room of its own)
    const lead = signAt(after, 0), led = signAt(before, 0);
    let begin = older.get(0) ?? inner + 182;
    if (lead > led) begin = Math.max(begin, (led ? begin - led : begin - 182 + 90) + lead + 10);
    else if (led > lead && Math.abs(begin - led - rows[0].left - 95) < 60) begin = rows[0].left + Math.max(187, lead ? lead + 95 : 0);
    const gaps = columns.map((t, k) => (columns[k + 1] ?? end) - t), crowded = columns.some((t, k) => k + 1 < columns.length && older.has(t) && older.has(columns[k + 1]) && older.get(columns[k + 1])! - older.get(t)! < least[k]);
    if (sameTimes && !crowded && begin === older.get(0)) for (const t of columns) placeOf.set(t, older.get(t)!);
    else {
      const room = right - begin, natural = gaps.map(wide);
      let by = room / natural.reduce((a, b) => a + b, 0);
      for (let again = 0; again < 6; again++) {
        const held = natural.map((n, k) => k + 1 < natural.length && n * by < least[k]);
        const taken = least.reduce((a, l, k) => a + (held[k] ? l : 0), 0), free = natural.reduce((a, n, k) => a + (held[k] ? 0 : n), 0);
        by = Math.max(0, room - taken) / (free || 1);
      }
      const steps = natural.map((n, k) => (k + 1 < natural.length ? Math.max(n * by, least[k]) : n * by)), sum = steps.reduce((a, b) => a + b, 0), fit = Math.min(1, room / sum);
      let x = begin;
      columns.forEach((t, k) => { placeOf.set(t, Math.round(x)); x += steps[k] * fit; });
    }
  }
  const xs = new Map<Slot, number>();
  for (const s of after) if (!bare(s)) {
    const t = num(s.at), x = placeOf.get(t)!;
    // (what stood beside its column, two voices on one beat, stands beside it still)
    xs.set(s, s.was?.x != null && num(s.was.at) === t && older.has(t) ? x + s.was.x - older.get(t)! : x);
  }

  const still = (s: Slot): boolean => same(s) && (bare(s) || xs.get(s) === s.was!.x);
  const kept = new Set<Slot>(), rebuilt: { slots: Slot[]; el: Element | null }[] = [], alone: Slot[] = [];
  const inRun = new Set<Slot>();
  for (const run of beamsAfter.values()) {
    run.forEach((s) => inRun.add(s));
    const old = run[0].was && oldBeam.get(run[0].was), whole = !!old && old.length === run.length && run.every((s, k) => s.was === old[k]);
    if (whole && run.every(still)) { run.forEach((s) => kept.add(s)); continue; }
    rebuilt.push({ slots: run, el: whole ? run[0].was!.el!.closest(".beam") : null });
  }
  for (const s of after) {
    if (inRun.has(s)) continue;
    if (still(s) && !oldBeam.has(s.was!)) kept.add(s); else alone.push(s);
  }
  const changed = [...rebuilt.flatMap((r) => r.slots), ...alone];
  // A roll, a cue or something under a tuplet's own number that has to be drawn again: not here.
  if (changed.some((s) => s.events.some((e) => e.tremolo || e.cue || (e.head !== "normal" && !HEADS[e.head])) || (s.was && s.was.events.some((e) => e.tremolo)))) return null;

  // The tuplets, each with what the page draws it in: its number and bracket stay, and go along with its notes.
  type Group = { slots: Slot[]; was: Slot[]; el: Element; stays: boolean };
  const groupOf = new Map<Slot, Group>(), groups: Group[] = [];
  const inRows = (all: Slot[]) => [...new Set(all.map((s) => s.row))].flatMap((row) =>
    tuplets(all.filter((s) => s.row === row).map((s) => ({ s, at: s.at, length: parse(s.events[0].length) })), (o) => o.s.events[0].tuplet).map((g) => g.map((o) => o.s)));
  const held = inRows(before);
  for (const slots of inRows(after)) {
    const old = held.find((g) => g[0].row === slots[0].row && cmp(g[0].at, slots[0].at) === 0), el = old?.[0].el!.closest(".tuplet");
    if (!old || !el) continue;                    // (one with no number on the page)
    const beam = el.closest(".beam"), one: Group = { slots, was: old, el, stays: !beam || rebuilt.some((r) => r.el === beam) || slots.every((s) => kept.has(s)) };
    groups.push(one);
    slots.forEach((s) => groupOf.set(s, one));
  }
  /** What a note is put in: its tuplet, where that stays, or its voice. */
  const holderOf = (slots: Slot[]): Element => {
    const g = groupOf.get(slots[0]);
    return g?.stays && slots.every((s) => groupOf.get(s) === g) ? g.el : layerOf(slots[0]);
  };

  // ------------------------------------------------------------ drawn
  const steps: [does: () => void, undoes: () => void][] = [];
  const change = (does: () => void, undoes: () => void) => { does(); steps.push([does, undoes]); };
  const glyph = (code: string, x: number, y: number): Element =>
    make("path", { "data-glyph": `${code}-${name}`, "data-at": `translate(${x}, ${y}) scale(${SCALE}, ${SCALE})`, "stroke-width": SCALE,
      d: outlineAt((glyphs as Record<string, string>)[code], x, y, SCALE, SCALE)! });
  const boxes = new Map<string, Box>();
  const dot = (x: number, y: number) => make("ellipse", { cx: x, cy: y, rx: 36, ry: 36 });
  const headOf = (e: Ev) => HEADS[e.head] ?? HEADS.normal;
  /** A head the file says is hollow, or filled, against its length (`filled="no"`; the bar as it is known here does not say
   *  so) stays as it was drawn while its shape is the same. */
  const headDrawn = (s: Slot, e: Ev): string => {
    const h = headOf(e), usual = e.type === "half" ? h.half : h.black, i = s.from[s.events.indexOf(e)], old = i === null ? undefined : was.events.find((o) => o.i === i);
    if (!old || old.head !== e.head || h.half === h.black || (old.type === "half") !== (e.type === "half")) return usual;
    const el = headAt(byId.get(old.id)), had = h.path ? el?.getAttribute("d") : /E[0-9A-F]{3}/.exec(el?.getAttribute("data-glyph") ?? el?.getAttribute("href") ?? el?.getAttribute("xlink:href") ?? "")?.[0];
    return had === h.half || had === h.black ? had : usual;
  };
  const long = (e: Ev) => e.type === "whole" || e.type === "breve";
  /** A stem the file itself turns is turned the same way after: told by its not going as the notes say. */
  const wayOf = (s: Slot, run: Slot[] | null): boolean => {
    const old = s.was, drawnUp = old?.up ?? null;
    if (old && drawnUp !== null && !old.events[0].rest) {
      const oldRun = oldBeam.get(old) ?? null;
      if (beside(old, before) === beside(s, after) && (old.auto ??= stemWay(old, before, oldRun, rowOf(old), (r) => r.x ?? 0)) !== drawnUp) return drawnUp;
    }
    return stemWay(s, after, run, rowOf(s), (r) => xs.get(r) ?? r.x ?? 0);
  };

  const beamX = (s: Slot, up: boolean) => xs.get(s)! + (up ? headOf(s.events[0]).w - DOWN : DOWN);

  /** A note, a chord or a rest, with its stem ending at `end` (none: its own length and flag). */
  function draw(s: Slot, up: boolean, end: number | null): Element {
    const row = rowOf(s), ev = s.events[0];
    if (ev.rest) {
      const whole = ev.whole_bar || !ev.type, type = whole ? "whole" : ev.type!, w = REST_W[type], loc = restAt(s, after);
      const x = whole ? Math.round((inner + row.right) / 2) - 121 : xs.get(s)!;
      // (one the file itself places stays at its height)
      const old = s.was && s.was.events[0].rest && s.was.events[0].type === ev.type ? at(s.was.el!.querySelector(SIGN)) : null;
      const y = old && Math.abs(old.y - height(row, restAt(s.was!, before))) > 5 ? old.y : height(row, loc);
      const dots = ev.dots ? make("g", { class: "dots" }, ...Array.from({ length: ev.dots }, (_, k) => dot(x + w + (type === "half" || type === "whole" ? 99 : 89) + k * 135, y - HALF))) : null;
      boxes.set(ev.id, { x, y: y - 150, w, h: 300 });
      return make("g", { id: ev.id, class: whole ? "mRest" : "rest" }, glyph(REST[type] ?? "E4E5", x, y), dots);
    }
    const x = xs.get(s)!, notes = [...s.events].sort((a, b) => a.position! - b.position!), locs = notes.map((e) => locOf(s, e));
    const stemless = long(ev), side = stemless || up;
    // Two heads a step apart stand on either side of the stem.
    const aside = new Set<Ev>();
    const order = side ? notes : [...notes].reverse();
    order.forEach((e, k) => { if (k && Math.abs(e.position! - order[k - 1].position!) < 2 && !aside.has(order[k - 1])) aside.add(e); });
    const xAt = (e: Ev) => x + (aside.has(e) ? (side ? FLIP : -FLIP) : 0);
    const right = Math.max(...notes.map(xAt)), left = Math.min(...notes.map(xAt));
    // A ring stands against the stem, its head in the middle of it; signs and dots make room.
    const ringed = notes.filter((e) => headOf(e).ring), past = ringed.length ? pastRing(stemless ? 292 : 226) : 0;
    const way = (e: Ev) => (stemless ? 0 : up !== aside.has(e) ? -1 : 1);
    const roomLeft = Math.max(0, ...ringed.map((e) => past * (1 - way(e)))), roomRight = Math.max(0, ...ringed.map((e) => past * (1 + way(e))));
    // Accidentals from the top and the bottom inwards, each as near as it goes.
    const signs = new Map<Ev, number>(), marked = [...notes].reverse().filter((e) => e.accidental && ACCIDENTAL[e.accidental]);
    const outside = locs[0] <= -2 || locs[locs.length - 1] >= row.lines * 2;
    for (let a = 0, b = marked.length - 1; a <= b; a++, b--) for (const e of a === b ? [marked[a]] : [marked[a], marked[b]]) {
      let to = left - (outside ? 26 : 0);
      for (let again = true; again;) {
        again = false;
        for (const [o, ox] of signs) {
          if (Math.abs(o.position! - e.position!) < 6 && ox < to && to - ACCIDENTAL[e.accidental!][1] < ox + ACCIDENTAL[o.accidental!][1] - 20) { to = ox; again = true; }
        }
      }
      signs.set(e, to - ACCIDENTAL[e.accidental!][1]);
    }
    if (roomLeft) for (const [e, x] of signs) signs.set(e, x - roomLeft);
    const near = up ? notes[notes.length - 1] : notes[0], far = up ? notes[0] : notes[notes.length - 1];
    const level = end === null ? FLAGS[ev.type ?? ""] ?? 0 : 0, sx = beamX(s, up);
    const stop = stemless ? 0 : end ?? over(row, stemEnd(locs, up, level, row.lines));
    const shape = headOf(far), begin = ev.type === "half" ? up ? shape.from : shape.hollow ?? shape.from : shape.from;
    const stem = stemless ? null : make("g", { class: "stem" }, straight(sx, height(row, locOf(s, far)) + (shape.path ? -shape.from : up ? -begin : begin), stop),
      level ? make("g", { class: "flag" }, glyph(`E24${(level - 1) * 2 + (up ? 0 : 1)}`, sx - DOWN, stop)) : null);
    const heads = notes.map((e) => {
      const h = headOf(e), y = height(row, locOf(s, e)), code = stemless ? h.whole : headDrawn(s, e);
      boxes.set(e.id, { x: xAt(e), y: y - HALF, w: stemless ? h.ww ?? h.w : h.w, h: 2 * HALF });
      const shapeOf = h.path ? make("path", { d: code, style: "fill-rule:evenodd", transform: `translate(${xAt(e)} ${y}) scale(${SCALE} ${-SCALE})` }) : glyph(code, xAt(e) + (h.ring ? way(e) * past : 0), y);
      const [outer, inner] = ringOf(stemless ? 292 : 226), ring = !h.ring ? null : make("path", { class: "ring", d: circle(outer) + circle(inner), style: "fill-rule:evenodd",
        transform: `translate(${xAt(e) + way(e) * past + (stemless ? 405 : 314) * SCALE / 2} ${y}) scale(${SCALE} ${-SCALE})` });
      return make("g", { id: e.id, class: "note" }, make("g", { class: "notehead" }, shapeOf, ring),
        signs.has(e) ? make("g", { class: "accid" }, glyph(ACCIDENTAL[e.accidental!][0], signs.get(e)!, y)) : null);
    });
    const dots: Element[] = [];
    if (ev.dots) {
      const chord = notes.length > 1, tall = height(row, locs[locs.length - 1]) - stop, together = beside(s, after);
      const mate = together ? after.find((o) => o.row !== s.row && !o.events[0].rest && o.events[0].staff === ev.staff && cmp(o.at, s.at) === 0) : undefined;
      for (const to of dotLocs(locs, up || !together, mate ? { locs: mate.events.map((e) => locOf(mate, e)).sort((a, b) => a - b), up: wayOf(mate, null) } : null, !mate || ev.layer < mate.events[0].layer)) {
        // (a flag up beside a note on a line stands where its dot would)
        const by = level && up && !chord && tall - (level === 1 ? 500 : 561) - 56 - (to - locs[0]) * HALF < 0 ? 158 : 0;
        for (let k = 0; k < ev.dots; k++) dots.push(dot(right + roomRight + (stemless ? 382 : ev.head === "x" ? 298 : 316) + by + k * 135, height(row, to)));
      }
    }
    const group = dots.length ? make("g", { class: "dots" }, ...dots) : null;
    const extras: Element[] = [];
    if (s.was && !s.was.events[0].rest) {
      // Marks and words the note carries go along with it.
      const old = s.was, was = old.events.map((e) => height(row, locOf(old, e))), dx = x - old.x!;
      const holders = [old.el!, ...(old.events.length > 1 ? old.events.map((e) => byId.get(e.id)!) : [])];
      for (const holder of holders) for (const c of holder.children) {
        if (["note", "notehead", "stem", "dots", "accid"].some((k) => c.classList.contains(k)) || !c.classList.length) continue;
        const copy = c.cloneNode(true) as Element, y = at(c.querySelector(SIGN))?.y;
        const head = y === undefined ? undefined : was.find((h) => Math.abs(h - y) < 230);
        const dy = head === undefined ? 0 : (y! > head ? height(row, locs[0]) - Math.max(...was) : height(row, locs[locs.length - 1]) - Math.min(...was));
        if (dx || dy) stand(copy, dx, dy);
        extras.push(copy);
      }
    }
    if (notes.length === 1) { for (const el of [group, stem, ...extras]) if (el) heads[0].append(el); return heads[0]; }
    return make("g", { class: "chord" }, group, stem, ...heads, ...extras);
  }

  const fresh: { slot: Slot; el: Element }[] = [], beams: { slots: Slot[]; el: Element | null; polygons: Element[] }[] = [];
  for (const s of alone) fresh.push({ slot: s, el: draw(s, s.events[0].rest || wayOf(s, null), null) });
  for (const { slots, el } of rebuilt) {
    const lead = slots.find((s) => s.was && !s.events[0].rest && s.was.up !== null && !s.was.events[0].rest) ?? slots[0], way = wayOf(lead, slots), row = rowOf(slots[0]);
    const all: Beamed[] = slots.map((s) => ({ x: s.events[0].rest ? xs.get(s)! : beamX(s, way), locs: s.events[0].rest ? [] : s.events.map((e) => locOf(s, e)).sort((a, b) => a - b),
      level: FLAGS[s.events[0].type ?? ""] ?? 1, rest: s.events[0].rest, group: groupOf.get(s) }));
    const beam = beamOver(all, row.lines, way);
    slots.forEach((s, k) => fresh.push({ slot: s, el: draw(s, beam.up, over(row, beam.ends[k])) }));
    beams.push({ slots, el, polygons: beam.bars.map((p) => make("polygon", { points: p.map(([x, y]) => `${Math.round(x)},${Math.round(over(row, y))}`).join(" ") })) });
  }

  // ------------------------------------------------------------ put in
  // (everything is worked out but the ties, and what was read of the bar is of the past)
  STOOD.delete(measure);
  /** A note drawn again in place of what it was: what stands already is moved and only what is new is put in.  An element
   *  put into the page is styled and laid out from nothing, five for each note under a beam, and that was a third of the
   *  press's frame on the owner's tablet (2026-12-22).  (A rest is put in whole: its ledger line is read off the old one.) */
  const swap = (old: Element, next: Element) => {
    if (kindOf(old) === kindOf(next) && /^(note|chord)$/.test(kindOf(old).slice(2))) become(old, next);
    else change(() => old.replaceWith(next), () => next.replaceWith(old));
  };
  function become(old: Element, next: Element): void {
    // (its own marks and classes a group keeps: the selection's colour is put on and off by the page)
    const group = old.localName === "g", names = group ? ["id", "transform"] : [...new Set([...old.getAttributeNames(), ...next.getAttributeNames()])];
    for (const name of names) {
      const had = old.getAttribute(name), to = next.getAttribute(name);
      if (had === to || (name === "id" && to === null)) continue;
      const set = (v: string | null) => (v === null ? old.removeAttribute(name) : old.setAttribute(name, v));
      change(() => set(to), () => set(had));
    }
    const left = [...old.children];
    for (const c of [...next.children]) {
      const same = left.filter((o) => kindOf(o) === kindOf(c)), o = (c.id && same.find((o) => o.id === c.id)) || same[0];
      if (o) { left.splice(left.indexOf(o), 1); become(o, c); } else put(old, c);
    }
    left.forEach(take);
  }
  const take = (el: Element) => {
    const mark = document.createComment("");
    change(() => el.replaceWith(mark), () => mark.replaceWith(el));
  };
  const put = (into: Element, el: Element) => change(() => into.append(el), () => el.remove());
  const elOf = new Map(fresh.map(({ slot, el }) => [slot, el]));
  const used = new Set<Slot>([...kept].map((s) => s.was!));
  // Notes that stay are called what they are called now.
  const names: [Element, string][] = [];
  for (const s of kept) s.events.forEach((e, k) => {
    const el = byId.get(s.was!.events[k].id)!;
    if (el.id !== e.id) names.push([el, e.id]);
  });
  // (a grace note goes with the note it is before, and with it when that is written over)
  for (const e of was.events) if (e.grace) {
    const next = now.bar.events[now.from.indexOf(e.i)], el = byId.get(e.id);
    if (el && next && el.id !== next.id) names.push([el, next.id]); else if (el && !next) take(el);
  }
  for (const [el, id] of names) { const old = el.id; change(() => { el.id = id; }, () => { el.id = old; }); }
  const layerOf = (s: Slot): Element => {
    const mate = before.find((o) => o.row === s.row)?.el?.closest(".layer");
    if (mate) return mate;
    const layer = make("g", { class: "layer" });
    put(rowOf(s).el, layer);
    before.push({ ...s, el: layer });         // (the voice's own from here on)
    return layer;
  };
  const goesOn = new Set<Element>();
  for (const { slots, el: whole, polygons } of beams) {
    const el = whole ?? beamOf(slots);
    if (el) {
      goesOn.add(el);
      for (const s of slots) if (s.was && !used.has(s.was) && s.was.el!.parentElement === el) { used.add(s.was); swap(s.was.el!, elOf.get(s)!); } else put(el, elOf.get(s)!);
      const old = [...el.children].filter((c) => c.tagName === "polygon");
      polygons.forEach((p, k) => (old[k] ? become(old[k], p) : change(() => el.prepend(p), () => p.remove())));
      old.slice(polygons.length).forEach(take);
    } else put(holderOf(slots), make("g", { class: "beam" }, ...polygons, ...slots.map((s) => elOf.get(s)!)));
  }
  for (const s of alone) {
    if (s.was && !used.has(s.was) && !oldBeam.has(s.was)) { used.add(s.was); swap(s.was.el!, elOf.get(s)!); } else put(holderOf([s]), elOf.get(s)!);
  }
  /** The beam on the page that notes under a new one stood under, where it can go on as theirs: none other has it, and no tuplet is near. */
  function beamOf(slots: Slot[]): Element | null {
    if (groups.length || held.length) return null;
    const el = slots.map((s) => (s.was && oldBeam.has(s.was) ? s.was.el!.closest(".beam") : null)).find((b) => b && !goesOn.has(b) && !rebuilt.some((r) => r.el === b)) ?? null;
    return el && el.parentElement === holderOf(slots) ? el : null;
  }
  const emptied = new Set<Element>();
  for (const s of [...heldBy.values()]) {
    if (used.has(s) || !s.el!.parentNode) continue;
    const beam = oldBeam.has(s) ? s.el!.closest(".beam") : null;
    if (beam && !goesOn.has(beam)) emptied.add(beam); else take(s.el!);
    used.add(s);
  }
  for (const beam of emptied) take(beam);
  for (const g of groups) {
    const middle = (all: Slot[], x: (s: Slot) => number) => (x(all[0]) + x(all[all.length - 1])) / 2;
    const dx = Math.round(middle(g.slots, (s) => xs.get(s) ?? 0) - middle(g.was, (s) => s.x ?? 0)), lost = !measure.contains(g.el);
    const bracket = g.slots[0].events[0].bracket ?? g.was[0].events[0].bracket;
    for (const c of [...g.el.children].filter((c) => c.classList.contains("tupletNum") || c.classList.contains("tupletBracket"))) {
      const gone = c.classList.contains("tupletBracket") && bracket === false && g.was[0].events[0].bracket !== false;
      if (!lost && !dx && !gone) continue;
      if (!lost) take(c);
      if (gone) continue;
      const copy = c.cloneNode(true) as Element;
      if (dx) stand(copy, dx, 0);
      put(lost ? layerOf(g.slots[0]) : g.el, copy);
    }
  }

  ledgers();
  if (!tied()) { for (let k = steps.length - 1; k >= 0; k--) steps[k][1](); STOOD.set(measure, stood); return null; }
  return { boxes,
    // (as it was read: what is on the page is again the bar `old`, for the next drawing of it)
    undo: () => { for (let k = steps.length - 1; k >= 0; k--) steps[k][1](); STOOD.set(measure, stood); },
    again: () => { STOOD.delete(measure); for (const [does] of steps) does(); } };

  /** Ledger lines of the heads that went, taken out, and of those that came, put in. */
  function ledgers(): void {
    const lines = (s: Slot, el: Element, x: (e: Ev) => number): [Staff, number, number][] => {
      const row = rowOf(s), out: [Staff, number, number][] = [];
      if (s.events[0].rest) {
        // (a half or whole rest outside the staff hangs from a line of its own)
        const here = at(el.querySelector(SIGN)), loc = here ? 2 * (row.lines - 1) - (here.y - row.y0) / HALF : 0;
        return here && (bare(s) || ["half", "whole"].includes(s.events[0].type!)) && (loc < 0 || loc > 2 * (row.lines - 1)) ? [[row, loc, here.x]] : [];
      }
      for (const e of s.events) {
        const loc = locOf(s, e);
        for (let l = -2; l >= loc; l -= 2) out.push([row, l, x(e)]);
        for (let l = row.lines * 2; l <= loc; l += 2) out.push([row, l, x(e)]);
      }
      return out;
    };
    const gone = new Set<Slot>([...changed.map((s) => s.was), ...[...heldBy.values()].filter((s) => ![...kept].some((k) => k.was === s))].filter((s): s is Slot => !!s));
    const out: [Staff, number, number][] = [...gone].flatMap((s) => lines(s, s.el!, () => s.x ?? 0));
    const come = changed.flatMap((s) => lines(s, elOf.get(s)!, (e) => boxes.get(e.id)!.x));
    if (!out.length && !come.length) return;
    for (const row of rows) {
      const groups = [...row.el.children].filter((c) => c.classList.contains("ledgerLines"));
      for (const [r, loc, x] of out) if (r === row) for (const g of groups) for (const p of [...g.children]) {
        const e = ends(p);
        if (e && Math.abs(e[1] - height(row, loc)) < 5 && e[0] <= x + 113 && x + 113 <= e[2]) take(p);
      }
      const mine = come.filter(([r]) => r === row);
      if (mine.length) put(row.el, make("g", { class: "ledgerLines" }, ...mine.map(([, loc, x]) => make("path", { d: `M${x - 48} ${height(row, loc)} L${x + 274} ${height(row, loc)}`, "stroke-width": 22 }))));
    }
  }

  /** Ties go with the notes they join, and are gone where one of them is.
   *  False where a new one cannot be drawn as the engraver will. */
  function tied(): boolean {
    const by = new Map<number, { e: Ev; x: number; y: number; s: Slot }>(), joined = new Set<Ev>(), plain = new Set<number>();
    for (const s of after) s.events.forEach((e, k) => {
      const box = boxes.get(e.id), i = s.from[k];
      if (i !== null && !e.rest) by.set(i, { e, s, x: box ? box.x : s.was!.x!, y: height(rowOf(s), locOf(s, e)) });
    });
    const curves = (el: Element | null) => (el ? [...el.children].filter((c) => c.classList.contains("tie")) : []);
    const heads = before.filter((s) => heldBy.get(s.events[0].i) === s && !s.events[0].rest).flatMap((s) => s.events.map((e) => ({ s, e, x: s.x!, y: height(rowOf(s), locOf(s, e)) })));
    const here = curves(measure), reaches = (by: number) => [45, 112, 135, 202].some((d) => Math.abs(Math.abs(by) - d) < 12);     // (a dotted note's tie goes over its dot, a short one begins over the head)
    // (two the file ties and the page does not: left as the page has them)
    before.forEach((s, k) => s.events.forEach((e) => { if (e.tie_start && before.slice(k + 1).find((o) => o.row === s.row)?.events.some((o) => o.tie_stop && o.position === e.position)) plain.add(e.i); }));
    // (the second half of one over a line's end hangs from the line, not from a bar)
    for (const tie of [...here, ...curves(previous ?? measure.parentElement)]) {
      const path = tie.querySelector("path"), d = path?.getAttribute("d") ?? "", all = (d.match(/-?[\d.]+/g) ?? []).map(Number);
      if (!path || all.length < 14) continue;
      const [x1, y1, x2, y2] = [all[0], all[1], all[6], all[7]];
      const start = here.includes(tie) ? heads.find((h) => h.e.tie_start && x1 > h.x + 100 && x1 < h.x + 420 + 135 * h.e.dots && reaches(y1 - h.y)) : undefined;
      const stop = heads.find((h) => h.e.tie_stop && x2 > h.x - 200 && x2 < h.x + 160 && reaches(y2 - h.y));
      if (!start && !stop) continue;
      if (start && stop) plain.delete(start.e.i);
      const a = start && by.get(start.e.i), b = stop && by.get(stop.e.i);
      if ((start && !a?.e.tie_start) || (stop && !b?.e.tie_stop)) { take(tie); continue; }
      // (nor between notes that are no longer the same; one over a barline has the bar's own end)
      const pitch = (e: Ev) => `${e.position} ${e.alter}`, stops = (x: Slot) => num(add(x.at, parse(x.events[0].length)));
      const holds = a && b ? pitch(a.e) === pitch(b.e)
        : a ? (around[1] ? around[1].events.some((e) => e.tie_stop && pitch(e) === pitch(a.e)) : pitch(a.e) === pitch(start!.e)) && stops(a.s) - total(now.bar) === stops(start!.s) - total(was) : pitch(b!.e) === pitch(stop!.e) && cmp(b!.s.at, stop!.s.at) === 0;
      if (!holds) { take(tie); continue; }
      if (a && b) joined.add(a.e);
      const da = start ? [a!.x - start.x, a!.y - start.y] : [0, 0], db = stop ? [b!.x - stop.x, b!.y - stop.y] : [0, 0];
      if (![...da, ...db].some(Boolean)) continue;
      let k = 0;
      const next = d.replace(/-?[\d.]+/g, () => {
        const i = k++, across = i % 2 === 0, x = all[across ? i : i - 1], t = Math.min(1, Math.max(0, (x - x1) / (x2 - x1 || 1)));
        return String(Math.round(all[i] + (across ? da[0] * (1 - t) + db[0] * t : da[1] * (1 - t) + db[1] * t)));
      });
      change(() => path.setAttribute("d", next), () => path.setAttribute("d", d));
    }
    // A tie that is new: from the middle of one head to the middle of the next where they are near, and
    // else from after the one to before the other; over a line's end to the end of its staff.  (Verovio 6's
    // numbers, off 1,418 ties, 2026-12-22.)
    for (let k = 0; k < after.length; k++) for (const e of after[k].events) {
      const i = after[k].from[after[k].events.indexOf(e)];
      if (!e.tie_start || joined.has(e) || (i !== null && plain.has(i))) continue;
      const next = after.slice(k + 1).find((s) => s.row === after[k].row), to = next?.events.find((o) => o.tie_stop && o.position === e.position && o.alter === e.alter);
      if (!next && i !== null && !heldBy.get(i)?.events.find((o) => o.i === i)?.tie_start) { if (!over(after[k], e)) return false; continue; }
      if (!next || !to) continue;
      if (!into(after[k], e, headX(next, to), to, next.events)) return false;
    }
    return true;

    function headX(s: Slot, o: Ev): number { return boxes.get(o.id)?.x ?? s.was!.x!; }
    /** Over the barline, to the first note of its voice there. */
    function over(s: Slot, e: Ev): boolean {
      if (!onward) return false;
      const { bar, el, below } = onward, from = headX(s, e), row = rowOf(s);
      const all = heard(bar).events.filter((o) => o.staff === e.staff && o.voice === e.voice && !o.grace), first = all.filter((o, k) => !k || (o.chord && o.onset === all[0].onset));
      const to = first.find((o) => o.tie_stop && o.position === e.position);
      if (!to) return false;
      const there = el?.querySelector(`[id="${to.id}"]`) ?? undefined, head = at(headAt(there));
      if (el && !head) return false;
      if (el && !below) {
        return !!head && into(s, e, head.x, to, first);
      }
      // (a new clef, key or time is told at the end of the line before it, and the tie goes to that)
      const is = (b: Bar) => JSON.stringify([b.clefs[String(e.staff)], b.keys[String(e.staff)], b.time]);
      if (is(bar) !== is(was)) return false;
      const room = row.right - from - 135 * e.dots, near = room < 565;
      if (room > 565 && room < 690) return false;        // (which of the two it is has not been seen in between)
      if (!el) return curve(s, e, from + 135 * e.dots * (near ? 0 : 1), near, row.right - 71);
      // Its second half, before the first head of the line below.
      const holder = there!.parentElement!.classList.contains("chord") ? there!.parentElement! : there!, line = ends(child(holder, "stem")?.firstElementChild ?? null);
      if (first.length > 1 || s.events.length > 1 || !line || line[1] === line[3] || line[3] < line[1] !== stemOf(s) || !curve(s, e, from + 135 * e.dots * (near ? 0 : 1), near, row.right - 71)) return false;
      const up = beside(s, after) ? !stemOf(s) : stemOf(s), begins = clear(el);
      if (begins === null) return false;
      put(el, bow(begins, head!.x + 113, head!.y + (up ? 135 : -135), up));
      return true;
    }
    /** To a head at `x`.  One with an accidental of its own is gone round, as high as that takes: only the engraver knows. */
    function into(s: Slot, e: Ev, x: number, to: Ev, mates: Ev[]): boolean {
      const from = headX(s, e), near = x - from - 316 < 180;
      return !to.accidental && !tight(mates) && curve(s, e, from, near, near ? x + 113 : x - 45);
    }
    /** Two heads a step apart stand on either side of the stem, and their ties begin elsewhere. */
    function tight(mates: Ev[]): boolean {
      const at = mates.map((o) => o.position!).sort((a, b) => a - b);
      return at.some((p, k) => k > 0 && p - at[k - 1] < 2);
    }
    function stemOf(s: Slot): boolean { return kept.has(s) && s.was!.up !== null ? s.was!.up : wayOf(s, beamsAfter.get(s.events[0].beam ?? "") ?? null); }
    /** Away from the stem; in a chord the upper ones up and the lower ones down; with two voices on the staff to its own side. */
    function curve(slot: Slot, e: Ev, from: number, near: boolean, x2: number): boolean {
      const loc = locOf(slot, e), stem = stemOf(slot);
      const paired = beside(slot, after), upper = paired && slot.events[0].layer === Math.min(...after.filter((o) => o.events[0].staff === e.staff).map((o) => o.events[0].layer));
      const under = slot.events.filter((o) => o.position! < e.position!).length * 2 + 1 - slot.events.length;
      if ((paired || slot.events.length > 1) && (near || (e.dots && slot.events.length > 1) || (paired && (slot.events.length > 1 || stem !== upper))) || tight(slot.events)) return false;
      const up = paired ? !upper : under ? under < 0 : stem, s = up ? 1 : -1;
      const online = loc % 2 === 0;
      put(measure, bow(from + (near ? 113 : 271), x2, height(rowOf(slot), loc) + s * (near ? 135 : !e.dots ? 45 : online ? (up && !paired ? 45 : 202) : 112), up));
      return true;
    }
    /** Where a line's clefs and keys are past, and what comes over from the line before begins; null where that is not known. */
    function clear(el: Element): number | null {
      let to: number | null = null;
      for (const staff of el.children) if (staff.classList.contains("staff")) {
        const last = [...staff.querySelectorAll(":scope > .keySig use, :scope > .keySig [data-glyph]")].at(-1) ?? staff.querySelector(":scope > .clef use, :scope > .clef [data-glyph]");
        const here = at(last), wide = CLEAR[(last?.getAttribute("data-glyph") ?? last?.getAttribute("xlink:href") ?? "").replace("#", "").slice(0, 4)];
        if (!here || !wide) return null;
        to = Math.max(to ?? 0, here.x + wide);
      }
      return to;
    }
    function bow(x1: number, x2: number, y: number, up: boolean): Element {
      const wide = Math.max(60, x2 - x1), s = up ? 1 : -1, [out, back] = [Math.max(20, wide * 0.25 - 13), wide * 0.25 + 14].map(Math.round);
      const [go, far, come, close] = up ? [back, 107, out, 154] : [out, 153, back, 106];       // (its upper edge first)
      return make("g", { class: "tie" }, make("path", { "stroke-width": 9, "stroke-linecap": "round", "stroke-linejoin": "round",
        d: `M${x1},${y} C${x1 + go},${y + s * far} ${x2 - go},${y + s * far} ${x2},${y} C${x2 - come},${y + s * close} ${x1 + come},${y + s * close} ${x1},${y}` }));
    }
  }
}
