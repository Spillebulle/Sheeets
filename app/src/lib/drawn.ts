// What Verovio drew, as places: the staves of every bar, the notes, and the
// signs round them.  The only module that reads the drawing.
import { positionOf, type Bar, type Said, type Sign } from "./editor";
import { cmp, parse, xOf, type Geo, type Rect, type Row, type StaffBox } from "./select";

/** `same`: the first part of a sign drawn on two lines of music, for its other part. */
export type DrawnSign = { cls: string; measure: number; text: string; rect: Rect; same?: DrawnSign };
export type Drawn = Geo & { signs: DrawnSign[] };

const SIGNS = ["dynam", "hairpin", "octave", "pedal", "harm", "repeatMark", "dir", "tempo", "reh"];

/** Where everything is, from the top left corner of the page.  `through` is
 *  the first bar that is not on it.  `staves`: the staff lines alone (what
 *  Play places markings and doubts by), not every head and sign. */
export function measured(page: HTMLElement, bars: Bar[], through: number, only: "all" | "staves" = "all"): Drawn {
  const corner = page.getBoundingClientRect();
  const of = (el: Element): Rect => { const r = el.getBoundingClientRect(); return { x: r.left - corner.left, y: r.top - corner.top, w: r.width, h: r.height }; };
  const staves: StaffBox[] = [], signs: DrawnSign[] = [], firsts = new Map<string, DrawnSign>();
  const heads = new Map<string, Rect>();
  const groups = [...page.querySelectorAll<SVGGElement>("g.measure")]
    .map((el) => ({ el, measure: Number(/^m-\d+-(\d+)$/.exec(el.id)?.[1] ?? NaN) })).filter((g) => !Number.isNaN(g.measure));
  let space = 0;
  groups.forEach(({ el, measure }, k) => {
    const upTo = Math.max(measure + 1, groups[k + 1]?.measure ?? through);
    let row = 0;
    for (const child of el.children) {
      if (child.classList.contains("staff")) {
        const lines = [...child.children].filter((c) => c.tagName === "path").map(of);
        if (lines.length) {
          const ys = lines.map((r) => r.y + r.h / 2);
          if (ys.length > 1 && !space) space = (ys[ys.length - 1] - ys[0]) / (ys.length - 1);
          const left = lines[0].x;
          // The music begins after the clef and what stands beside it.
          const inner = Math.max(left, ...[...child.querySelectorAll(".clef, .keySig, .meterSig")].map(of).filter((r) => r.w && r.x < left + lines[0].w / 2).map((r) => r.x + r.w));
          staves.push({ row, measure, upTo, ys, left, inner, right: left + lines[0].w });
        }
        row += 1;
        continue;
      }
      const cls = only === "all" ? SIGNS.find((name) => child.classList.contains(name)) : undefined;
      if (cls) {
        const r = signRect(child, of);
        const one = { cls, measure, text: (child.textContent ?? "").replace(/\s+/g, " ").trim(), rect: r };
        if (r.w || r.h) signs.push(one);
        if (child.id) firsts.set(child.id, one);
      }
    }
  });
  // What runs on into the next line of music (a dashed line, a hairpin) is
  // drawn there as a part of the system, named by its first part's id
  // ("dir id-<id> spanning"): pressing it is pressing that one.
  if (only === "all") for (const el of page.querySelectorAll("g.system > g.spanning")) {
    const first = firsts.get([...el.classList].find((c) => c.startsWith("id-"))?.slice(3) ?? "");
    const r = first && of(el);
    if (first && r && (r.w || r.h)) signs.push({ ...first, rect: r, same: first });
  }
  // Found by one walk, not one search for each: with the drawings before it
  // kept hidden beside it the same ids stand more than once in the document,
  // and the browser then walks the whole drawing for every `#id` asked for
  // (872 ms of one press with the processor slowed six times, 2026-12-05).
  const byId = new Map<string, Element>();
  if (only === "all") for (const el of page.querySelectorAll('[id^="n-"]')) byId.set(el.id, el);
  if (only === "all") for (const bar of bars) for (const ev of bar.events) {
    const el = byId.get(ev.id) ?? null;
    if (el) heads.set(ev.id, of(el.querySelector(".notehead") ?? el));
  }
  if (!space) space = [...heads.values()].find((r) => r.h)?.h ?? 10;
  return { space, staves, heads, signs };
}

/** A note in a text's line: where it stands across, its baseline and its
 *  font's em, in the page's pixels. */
export type Glyph = { x: number; w: number; base: number; em: number };

/**
 * The box of a sign drawn with words and music-font characters in one line,
 * such as "Alla Marcia pesante. (quarter) = 112".  A browser gives a text the
 * height of its font's line, and the music font's line is about three of its
 * ems: the metronome mark's note made a tempo 52 px tall over a staff 17 px
 * high (2026-12-11), so a press on the staff under it took the tempo.  A
 * music-font character counts here as what SMuFL's metronome note with its
 * stem covers: 0.7 of an em over its baseline to 0.15 under.
 */
export function textBox(plain: Rect[], glyphs: Glyph[]): Rect | null {
  const all = [...plain.filter((r) => r.w || r.h), ...glyphs.map((g) => ({ x: g.x, y: g.base - 0.7 * g.em, w: g.w, h: 0.85 * g.em }))];
  if (!all.length) return null;
  const x = Math.min(...all.map((r) => r.x)), y = Math.min(...all.map((r) => r.y));
  return { x, y, w: Math.max(...all.map((r) => r.x + r.w)) - x, h: Math.max(...all.map((r) => r.y + r.h)) - y };
}

/** Where a sign is drawn.  Its group's box, unless a music-font character
 *  stands in its words (`textBox`); only those signs pay for more than one box. */
function signRect(el: Element, of: (el: Element) => Rect): Rect {
  if (!el.querySelector("text tspan[font-family]")) return of(el);
  const plain: Rect[] = [], glyphs: Glyph[] = [];
  for (const part of el.children) {
    if (part.tagName !== "text") { plain.push(of(part)); continue; }
    const ctm = (part as SVGTextElement).getScreenCTM?.(), base = Number(part.getAttribute("y"));
    const corner = of(part), box = part.getBoundingClientRect();
    // (from the screen to the page: the same shift `of` makes)
    const shiftY = corner.y - box.top;
    for (const leaf of part.querySelectorAll("tspan")) {
      if (leaf.querySelector("tspan") || !(leaf.textContent ?? "").trim()) continue;
      const music = leaf.getAttribute("font-family"), r = of(leaf);
      if (!music || !ctm) { plain.push(r); continue; }
      const size = parseFloat(leaf.getAttribute("font-size") ?? "") || 0;
      const y = new DOMPoint(0, base).matrixTransform(ctm).y + shiftY;
      glyphs.push({ x: r.x, w: r.w, base: y, em: size * Math.abs(ctm.d) });
    }
  }
  return textBox(plain, glyphs) ?? of(el);
}

/** The same places on the page drawn `k` times as large.  A page made larger
 *  or smaller is the same drawing scaled, so its places are worked out, not
 *  measured again: measuring every head and line of a page took 85 ms of each
 *  step of a pinch with the processor slowed six times (2026-12-05). */
export function scaled(drawn: Drawn, k: number): Drawn {
  if (k === 1) return drawn;
  const r = (x: Rect): Rect => ({ x: x.x * k, y: x.y * k, w: x.w * k, h: x.h * k });
  const signs = drawn.signs.map((s) => ({ ...s, rect: r(s.rect) }));
  for (const s of signs) if (s.same) s.same = signs[drawn.signs.indexOf(s.same)];
  return {
    space: drawn.space * k,
    staves: drawn.staves.map((s) => ({ ...s, ys: s.ys.map((y) => y * k), left: s.left * k, right: s.right * k, ...(s.inner === undefined ? {} : { inner: s.inner * k }) })),
    heads: new Map([...drawn.heads].map(([id, x]) => [id, r(x)])),
    signs,
  };
}

/** Half a staff space in the drawing's own units, from the lines of the staff
 *  a note stands on: what a head is moved by for one step.  The drawing's
 *  units are not the screen's (Verovio draws at ten units to a pixel or so),
 *  and a head pulled by screen pixels hardly moved until it was let go. */
export function halfStep(el: Element): number | null {
  const ys = [...(el.closest("g.staff")?.children ?? [])].map((c) => /^M\s*[-\d.]+[ ,]+([-\d.]+)\s*L/.exec(c.getAttribute("d") ?? "")?.[1]).filter(Boolean).map(Number);
  return ys.length < 2 ? null : (Math.max(...ys) - Math.min(...ys)) / (ys.length - 1) / 2;
}

/** What an edit will do to the drawing, done to it at once: notes moved up or
 *  down stand where they will stand, what is taken away fades.  The page drawn
 *  again takes its place a moment later.  Returns the way back, for an edit
 *  that could not be made. */
export function foretold(page: HTMLElement, ops: { op: string; notes?: number[]; note?: number; steps?: unknown }[], idOf: (op: never, note: number) => string): () => void {
  const back: (() => void)[] = [];
  for (const op of ops) {
    const moves = op.op === "move" && typeof op.steps === "number";
    const fades = op.op === "delete" || op.op === "rest";
    for (const n of op.notes ?? (op.note !== undefined ? [op.note] : [])) {
      const el = page.querySelector<SVGGElement>(`[id="${idOf(op as never, n)}"]`);
      if (!el) continue;
      if (!moves && !fades) {
        // Changed in a way not drawn here (a length, a mark): shown as
        // waiting for the page, in the colour of what is selected.
        el.classList.add("waiting"); back.push(() => el.classList.remove("waiting"));
        continue;
      }
      if (!moves) { el.classList.add("fading"); back.push(() => el.classList.remove("fading")); continue; }
      const half = halfStep(el);
      if (half === null) { el.classList.add("waiting"); back.push(() => el.classList.remove("waiting")); continue; }
      el.setAttribute("transform", `translate(0 ${-(op.steps as number) * half})`);
      back.push(() => el.removeAttribute("transform"));
    }
  }
  return () => back.forEach((undo) => undo());
}

/** A note or rest an edit will write, drawn over the page until the page is
 *  drawn again: where, and how it looks. */
export type Ghost = { x: number; y: number; filled: boolean; rest: boolean; head: string; space: number;
  /** A stem up (1), down (-1) or none (0): drawn ahead it looks like a note,
   *  not a mark that something will come. */
  stem?: number };

/** Which way a note's stem goes: up from the middle line down, else down; a
 *  whole note has none. */
export function stemOf(y: number, ys: number[], type?: string): number {
  if (type === "whole" || type === "breve") return 0;
  return y >= ys[Math.floor(ys.length / 2)] - 0.5 ? 1 : -1;
}

const HOLLOW = new Set(["half", "whole", "breve"]);
type Placing = { op: string; part?: string; measure?: number; staff?: number; layer?: number; onset?: string; type?: string;
  step?: string; octave?: number; rest?: boolean; head?: string; after?: number; chord?: boolean; notes?: number[]; note?: number };

/** Where the notes and rests these edits write will stand on the page as it
 *  is drawn now, and which notes they write over.  Only what can be placed
 *  for certain is: a note in a bar that is not on the page has no ghost. */
export function ghostsOf(geo: Geo, bars: Bar[], rows: Row[], ops: Placing[]): { ghosts: Ghost[]; over: string[] } {
  const ghosts: Ghost[] = [], over: string[] = [];
  for (const op of ops) {
    const bar = bars.find((b) => b.part === op.part && b.measure === op.measure);
    if (!bar) continue;
    const staff = op.staff ?? (op.op === "insert" || op.op === "note"
      ? bar.events[op.after ?? op.notes?.[0] ?? -1]?.staff ?? 1 : 1);
    const row = rows.findIndex((r) => r.p === bar.p && r.staff === staff);
    const box = geo.staves.find((s) => s.row === row && s.measure <= bar.measure && bar.measure < s.upTo);
    if (!box) continue;
    const y = (step?: string, octave?: number) => {
      const top = bar.tops[String(staff)] ?? 38;
      if (!step || octave === undefined) return box.ys[Math.floor(box.ys.length / 2)];
      return box.ys[0] + (top - positionOf(step, octave)) * (geo.space / 2);
    };
    const looks = (rest: boolean, type: string | undefined, at: number) => ({ filled: !HOLLOW.has(type ?? ""), rest, head: op.head ?? "normal", space: geo.space,
      stem: rest || op.chord ? 0 : stemOf(at, box.ys, type) });
    if (op.op === "write" && op.onset !== undefined) {
      const at = parse(op.onset), high = y(op.step, op.octave);
      ghosts.push({ x: xOf(geo, bars, box, at), y: high, ...looks(!!op.rest, op.type, high) });
      for (const e of bar.events) {
        if (e.staff === staff && e.layer === (op.layer ?? 1) && !e.grace && cmp(parse(e.onset), at) === 0) over.push(e.id);
      }
    } else if (op.op === "insert") {
      const before = bar.events[op.after ?? -1], head = before ? geo.heads.get(before.id) : undefined;
      const x = !before ? (box.inner ?? box.left) + 1.5 * geo.space : head ? head.x + head.w / 2 + (op.chord ? 0 : 2.2 * geo.space) : null;
      const high = y(op.step, op.octave);
      if (x !== null) ghosts.push({ x, y: high, ...looks(!!op.rest, (op.type as string) ?? before?.type ?? "quarter", high) });
    } else if (op.op === "note") {
      for (const n of op.notes ?? []) {
        const e = bar.events[n], head = e && geo.heads.get(e.id);
        if (!head) continue;
        const high = y(op.step, op.octave);
        ghosts.push({ x: head.x + head.w / 2, y: high, ...looks(false, e.type ?? undefined, high) });
        over.push(e.id);
      }
    }
  }
  return { ghosts, over };
}

export type Held = { p: number; part: string; measure: number } & ({ what: "sign"; sign: Sign } | { what: "text"; said: Said });

// Words are drawn as `dir`, `tempo` or `repeatMark` by what they hold, not by
// what the file says they are: a tempo's "poco accel." with its dashed line
// is a `dir`, and was not found under `tempo` (the owner, 2026-12-11: it
// could not be selected or taken out).  So all three are one family.
const WORDS = (h: Held) => h.what === "text" ? h.said.kind !== "rehearsal" : ["words", "other", "segno", "coda"].includes(h.sign.kind);
const CLASS: Record<string, (held: Held) => boolean> = {
  dynam: (h) => h.what === "sign" && h.sign.kind === "dynamic",
  hairpin: (h) => h.what === "sign" && (h.sign.kind === "crescendo" || h.sign.kind === "diminuendo"),
  octave: (h) => h.what === "sign" && /^(8|15|22)v|^(8|15|22)m|octave/.test(h.sign.kind),
  pedal: (h) => h.what === "sign" && h.sign.kind === "pedal",
  harm: (h) => h.what === "sign" && h.sign.kind === "chord",
  repeatMark: WORDS, dir: WORDS, tempo: WORDS,
  reh: (h) => h.what === "text" && h.said.kind === "rehearsal",
};
const FAMILY: Record<string, string> = { repeatMark: "dir", tempo: "dir" };
const family = (cls: string) => FAMILY[cls] ?? cls;
const words = (h: Held) => (h.what === "text" ? h.said.text : h.sign.text);
const plain = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

/**
 * Which sign of the file a drawn one is.  The drawing has no names for them:
 * the ones of a bar are drawn in the order the file has them, so it is the
 * one that says the same, and among several the one at the same place in line.
 */
export function heldBy(drawn: DrawnSign[], pressed: DrawnSign, bars: Bar[]): Held | null {
  const one = pressed.same ?? pressed;
  const of = (bar: Bar) => ({ p: bar.p, part: bar.part, measure: bar.measure });
  const all: Held[] = bars.filter((b) => b.measure === one.measure).sort((a, b) => a.p - b.p).flatMap((bar) => [
    ...bar.texts.map((said): Held => ({ ...of(bar), what: "text", said })), ...bar.signs.map((sign): Held => ({ ...of(bar), what: "sign", sign }))]);
  // A dashed line carried on to the next line of music is drawn with no
  // words: it is the text's whose line runs through its bar.
  if (!one.text && family(one.cls) === "dir") {
    const line = bars.flatMap((bar) => (bar.dashed ?? []).map((d) => ({ bar, d })))
      .filter(({ d }) => d.from < one.measure && (d.to === null || one.measure <= d.to)).sort((a, b) => b.d.from - a.d.from)[0];
    if (line) {
      const said = bars.find((b) => b.p === line.bar.p && b.measure === line.d.from)?.texts[line.d.i]
        ?? { i: line.d.i, kind: "tempo" as const, text: line.d.text, placement: "above" as const, note: null, staff: 1 };
      return { p: line.bar.p, part: line.bar.part, measure: line.d.from, what: "text", said };
    }
  }
  const mine = all.filter(CLASS[one.cls] ?? (() => false));
  const beside = drawn.filter((d) => !d.same && d.measure === one.measure && family(d.cls) === family(one.cls));
  const same = one.text ? mine.filter((h) => plain(words(h)) === plain(one.text)) : [];
  if (same.length) return same[Math.min(beside.filter((d) => plain(d.text) === plain(one.text)).indexOf(one), same.length - 1)];
  return mine[Math.min(beside.indexOf(one), mine.length - 1)] ?? null;
}

/** The sign at a point, or within a finger's width of it.  On a staff's
 *  lines only a sign drawn there is: near is not enough, a press on the
 *  staff is for its bar or its notes. */
export function signAt(drawn: Drawn, x: number, y: number, reach: number): DrawnSign | null {
  const onStaff = drawn.staves.some((s) => s.left <= x && x <= s.right && s.ys[0] <= y && y <= s.ys[s.ys.length - 1]);
  let best: DrawnSign | null = null, gap = onStaff ? 0 : reach;
  for (const s of drawn.signs) {
    const dx = Math.max(s.rect.x - x, 0, x - s.rect.x - s.rect.w), dy = Math.max(s.rect.y - y, 0, y - s.rect.y - s.rect.h);
    const d = Math.hypot(dx, dy);
    // Of two that are both under the finger the smaller is meant: a dynamic
    // stands inside the box of its hairpin.
    if (d > gap) continue;
    if (!best || d < gap || s.rect.w * s.rect.h < best.rect.w * best.rect.h) { gap = d; best = s; }
  }
  return best;
}
