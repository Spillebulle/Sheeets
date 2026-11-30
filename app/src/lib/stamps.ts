// The stamps: a fixed set for a band player and percussionist.
//
// A stamp is drawn in *staff heights*: 1 is the distance from a staff's top
// line to its bottom line, x to the right, y downwards, (0, 0) the point the
// player tapped.  So a note stamped on an engraved staff is the size of the
// notes printed on it.  A part of a stamp is a music glyph (Bravura, from
// `glyphs.ts`), a path drawn here, or a word.
//
// To add a stamp: one line in STAMPS (or SPANS for something dragged from a
// start to an end).  For a music symbol, add its SMuFL code to
// `app/tools/glyphs.py`, run it, and use `centred("E...")`.
import { GLYPHS } from "./glyphs";

export type Part =
  | { g: string; x: number; y: number; s: number; turned?: boolean }      // a glyph, its origin at (x, y)
  | { d: string; sw?: number; fill?: boolean }                             // a path; stroked sw wide unless filled
  | { t: string; x: number; y: number; size: number; style: "word" | "italic" | "digit" };

export type Box = [number, number, number, number];   // left, top, width, height

export type StampDef = { id: string; label: string; group: string; parts: Part[]; box: Box };

export const GROUPS = ["Notes", "Rests", "Dynamics", "Articulation", "Sticking", "Signs", "Words"] as const;

const EM = 1000;

function glyphBox(part: Extract<Part, { g: string }>): Box {
  const g = GLYPHS[part.g];
  const k = part.s / EM;
  return part.turned
    ? [part.x - (g.x + g.w) * k, part.y + g.y * k, g.w * k, g.h * k]
    : [part.x + g.x * k, part.y - (g.y + g.h) * k, g.w * k, g.h * k];
}

function boxOf(parts: Part[], given?: Box): Box {
  if (given) return given;
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const part of parts) {
    let b: Box;
    if ("g" in part) b = glyphBox(part);
    else if ("t" in part) {
      const w = part.t.length * part.size * 0.6;
      b = [part.x - w / 2, part.y - part.size * 0.6, w, part.size * 1.2];
    } else continue;
    x0 = Math.min(x0, b[0]); y0 = Math.min(y0, b[1]);
    x1 = Math.max(x1, b[0] + b[2]); y1 = Math.max(y1, b[1] + b[3]);
  }
  return Number.isFinite(x0) ? [x0, y0, x1 - x0, y1 - y0] : [-0.5, -0.5, 1, 1];
}

function stamp(id: string, label: string, group: string, parts: Part[], box?: Box): StampDef {
  return { id, label, group, parts, box: boxOf(parts, box) };
}

/** A glyph with the middle of its ink on the point tapped. */
function centred(code: string, s = 1): Part {
  const g = GLYPHS[code];
  return { g: code, x: -(g.x + g.w / 2) * s / EM, y: (g.y + g.h / 2) * s / EM, s };
}

/** A note with the middle of its head on the point tapped, so it lands on
 *  the line or space it is put on. */
function note(code: string, turned = false, s = 1): Part {
  const half = (GLYPHS.E0A4.w / 2) * s / EM;
  return turned ? { g: code, x: half, y: 0, s, turned: true } : { g: code, x: -half, y: 0, s };
}

const dot = (x: number): Part => ({ g: "E1E7", x, y: -0.125, s: 1 });
const word = (t: string, size = 0.62): Part => ({ t, x: 0, y: 0, size, style: "word" });
const italic = (t: string, size = 0.7): Part => ({ t, x: 0, y: 0, size, style: "italic" });
const digit = (t: string): Part => ({ t, x: 0, y: 0, size: 0.72, style: "digit" });

const line = (d: string, sw = 0.07): Part => ({ d, sw });

export const STAMPS: StampDef[] = [
  // ---- single notes, for a note the page is missing
  stamp("note-quarter", "Quarter note", "Notes", [note("E1D5")]),
  stamp("note-eighth", "Eighth note", "Notes", [note("E1D7")]),
  stamp("note-sixteenth", "Sixteenth note", "Notes", [note("E1D9")]),
  stamp("note-half", "Half note", "Notes", [note("E1D3")]),
  stamp("note-whole", "Whole note", "Notes", [{ g: "E1D2", x: -0.2295, y: 0, s: 1 }]),
  stamp("note-quarter-down", "Quarter note, stem down", "Notes", [note("E1D5", true)]),
  stamp("note-half-down", "Half note, stem down", "Notes", [note("E1D3", true)]),
  stamp("note-quarter-dot", "Dotted quarter note", "Notes", [note("E1D5"), dot(0.23)]),
  stamp("note-eighth-dot", "Dotted eighth note", "Notes", [note("E1D7"), dot(0.23)]),
  stamp("note-half-dot", "Dotted half note", "Notes", [note("E1D3"), dot(0.23)]),
  stamp("head", "Notehead", "Notes", [note("E0A4")]),
  stamp("head-x", "Cross notehead", "Notes", [note("E0A9")]),
  stamp("note-x", "Cross note with a stem", "Notes",
    [note("E0A9"), line("M0.136 -0.03 L0.136 -0.86", 0.03)], [-0.15, -0.88, 0.3, 1.01]),
  stamp("grace", "Grace note", "Notes",
    [note("E1D7", false, 0.6), line("M-0.02 -0.22 L0.3 -0.5", 0.035)], [-0.1, -0.6, 0.45, 0.7]),
  stamp("dot", "Dot", "Notes", [centred("E1E7")]),
  stamp("sharp", "Sharp", "Notes", [centred("E262")]),
  stamp("flat", "Flat", "Notes", [centred("E260")]),
  stamp("natural", "Natural", "Notes", [centred("E261")]),

  // ---- rests, and the two places to stop
  stamp("rest-quarter", "Quarter rest", "Rests", [centred("E4E5")]),
  stamp("rest-eighth", "Eighth rest", "Rests", [centred("E4E6")]),
  stamp("rest-sixteenth", "Sixteenth rest", "Rests", [centred("E4E7")]),
  stamp("rest-half", "Half rest", "Rests", [centred("E4E4"), line("M-0.24 0.072 L0.24 0.072", 0.02)], [-0.24, -0.08, 0.48, 0.17]),
  stamp("rest-whole", "Whole rest", "Rests", [centred("E4E3"), line("M-0.24 -0.072 L0.24 -0.072", 0.02)], [-0.24, -0.09, 0.48, 0.17]),
  stamp("breath", "Breath mark", "Rests", [centred("E4CE", 1.4)]),
  stamp("caesura", "Caesura", "Rests", [centred("E4D1")]),
  stamp("fermata", "Fermata", "Rests", [centred("E4C0")]),

  // ---- dynamics
  ...([["ppp", "E52A"], ["pp", "E52B"], ["p", "E520"], ["mp", "E52C"], ["mf", "E52D"], ["f", "E522"],
       ["ff", "E52F"], ["fff", "E530"], ["fp", "E534"], ["sf", "E536"], ["sfz", "E539"]] as const)
    .map(([name, code]) => stamp(`dyn-${name}`, name, "Dynamics", [centred(code)])),
  stamp("word-cresc", "cresc.", "Dynamics", [italic("cresc.")]),
  stamp("word-dim", "dim.", "Dynamics", [italic("dim.")]),
  stamp("word-subito", "subito", "Dynamics", [italic("subito")]),

  // ---- articulation
  stamp("accent", "Accent", "Articulation", [centred("E4A0")]),
  stamp("marcato", "Marcato", "Articulation", [centred("E4AC")]),
  stamp("staccato", "Staccato", "Articulation", [centred("E4A2", 1.2)], [-0.12, -0.12, 0.24, 0.24]),
  stamp("tenuto", "Tenuto", "Articulation", [centred("E4A4")], [-0.18, -0.1, 0.36, 0.2]),
  stamp("staccatissimo", "Staccatissimo", "Articulation", [centred("E4A6")]),
  stamp("roll-1", "One stroke through the stem", "Articulation", [centred("E220")]),
  stamp("roll-2", "Two strokes through the stem", "Articulation", [centred("E221")]),
  stamp("roll-3", "Roll: three strokes through the stem", "Articulation", [centred("E222")]),
  stamp("trill", "Trill", "Articulation", [centred("E566")]),

  // ---- sticking and counting
  stamp("stick-r", "Right hand", "Sticking", [digit("R")]),
  stamp("stick-l", "Left hand", "Sticking", [digit("L")]),
  ...["1", "2", "3", "4", "5", "6", "7", "8"].map((d) => stamp(`count-${d}`, `Count ${d}`, "Sticking", [digit(d)])),
  stamp("count-and", "Count: and", "Sticking", [digit("+")]),
  stamp("count-e", "Count: e", "Sticking", [digit("e")]),
  stamp("count-a", "Count: a", "Sticking", [digit("a")]),

  // ---- signs
  stamp("watch", "Watch the conductor", "Signs", [
    line("M-0.52 0 A0.24 0.24 0 1 0 -0.04 0 A0.24 0.24 0 1 0 -0.52 0 M0.04 0 A0.24 0.24 0 1 0 0.52 0 A0.24 0.24 0 1 0 0.04 0 " +
         "M-0.04 -0.04 Q0 -0.1 0.04 -0.04 M-0.52 -0.03 L-0.66 -0.2 M0.52 -0.03 L0.66 -0.2", 0.06)],
    [-0.7, -0.3, 1.4, 0.6]),
  stamp("ring", "Ring round something", "Signs",
    [line("M-0.6 0 A0.6 0.42 0 1 0 0.6 0 A0.6 0.42 0 1 0 -0.6 0 Z", 0.06)], [-0.63, -0.45, 1.26, 0.9]),
  stamp("box", "Box round something", "Signs",
    [line("M-0.55 -0.4 H0.55 V0.4 H-0.55 Z", 0.06)], [-0.58, -0.43, 1.16, 0.86]),
  stamp("attention", "Look out", "Signs", [digit("!")]),
  stamp("tick", "Tick", "Signs", [line("M-0.25 0.02 L-0.07 0.22 L0.28 -0.26", 0.08)], [-0.3, -0.3, 0.6, 0.56]),
  stamp("arrow-up", "Arrow up", "Signs", [line("M0 0.4 V-0.4 M-0.2 -0.18 L0 -0.4 L0.2 -0.18", 0.07)], [-0.24, -0.44, 0.48, 0.88]),
  stamp("arrow-down", "Arrow down", "Signs", [line("M0 -0.4 V0.4 M-0.2 0.18 L0 0.4 L0.2 0.18", 0.07)], [-0.24, -0.44, 0.48, 0.88]),
  stamp("arrow-left", "Arrow left", "Signs", [line("M0.4 0 H-0.4 M-0.18 -0.2 L-0.4 0 L-0.18 0.2", 0.07)], [-0.44, -0.24, 0.88, 0.48]),
  stamp("arrow-right", "Arrow right", "Signs", [line("M-0.4 0 H0.4 M0.18 -0.2 L0.4 0 L0.18 0.2", 0.07)], [-0.44, -0.24, 0.88, 0.48]),
  stamp("segno", "Segno", "Signs", [centred("E047")]),
  stamp("coda", "Coda", "Signs", [centred("E048")]),
  stamp("repeat-start", "Repeat from here", "Signs", [
    { d: "M-0.2 -0.5 H-0.08 V0.5 H-0.2 Z", fill: true }, line("M0.02 -0.5 V0.5", 0.035),
    { d: "M0.1 -0.125 a0.055 0.055 0 1 0 0.11 0 a0.055 0.055 0 1 0 -0.11 0 M0.1 0.125 a0.055 0.055 0 1 0 0.11 0 a0.055 0.055 0 1 0 -0.11 0", fill: true }],
    [-0.22, -0.52, 0.46, 1.04]),
  stamp("repeat-end", "Repeat back", "Signs", [
    { d: "M0.2 -0.5 H0.08 V0.5 H0.2 Z", fill: true }, line("M-0.02 -0.5 V0.5", 0.035),
    { d: "M-0.21 -0.125 a0.055 0.055 0 1 0 0.11 0 a0.055 0.055 0 1 0 -0.11 0 M-0.21 0.125 a0.055 0.055 0 1 0 0.11 0 a0.055 0.055 0 1 0 -0.11 0", fill: true }],
    [-0.24, -0.52, 0.46, 1.04]),
  stamp("bar-repeat", "Repeat the bar before", "Signs", [
    { d: "M-0.25 0.25 L0.13 -0.25 H0.25 L-0.13 0.25 Z M-0.25 -0.19 a0.06 0.06 0 1 0 0.12 0 a0.06 0.06 0 1 0 -0.12 0 M0.13 0.19 a0.06 0.06 0 1 0 0.12 0 a0.06 0.06 0 1 0 -0.12 0", fill: true }],
    [-0.27, -0.27, 0.54, 0.54]),

  // ---- words
  ...([["vs", "V.S."], ["tacet", "tacet"], ["solo", "solo"], ["tutti", "tutti"], ["sticks", "sticks"],
       ["mallets", "mallets"], ["soft", "soft mallets"], ["hard", "hard mallets"], ["brushes", "brushes"],
       ["rim", "rim"], ["mute", "dampen"], ["lv", "l.v."], ["change", "change"], ["count", "count!"]] as const)
    .map(([id, text]) => stamp(`word-${id}`, text, "Words", [word(text)])),
];

/** Something dragged from where it starts to where it ends. */
export type SpanDef = { id: string; label: string };

export const SPANS: SpanDef[] = [
  { id: "cresc", label: "Crescendo" },
  { id: "dim", label: "Diminuendo" },
  { id: "slur", label: "Slur or tie, over" },
  { id: "slur-under", label: "Slur or tie, under" },
  { id: "line", label: "Line" },
  { id: "dashed", label: "Dashed line" },
  { id: "bracket", label: "Bracket" },
  { id: "arrow", label: "Arrow" },
];

const byId = new Map(STAMPS.map((s) => [s.id, s] as const));
const spanById = new Map(SPANS.map((s) => [s.id, s] as const));

export function stampDef(id: string): StampDef | undefined { return byId.get(id); }
export function spanDef(id: string): SpanDef | undefined { return spanById.get(id); }
export function isSpan(id: string): boolean { return spanById.has(id); }

/** What stands in for a stamp this build does not know (a newer device drew
 *  it): a marking is shown as something rather than dropped. */
export const UNKNOWN: StampDef = stamp("unknown", "A stamp this device does not know", "Signs",
  [line("M-0.3 -0.3 H0.3 V0.3 H-0.3 Z M-0.3 -0.3 L0.3 0.3 M0.3 -0.3 L-0.3 0.3", 0.04)], [-0.33, -0.33, 0.66, 0.66]);

const r = (v: number) => (Math.round(v * 10000) / 10000).toString();

/**
 * How a span is drawn between two points, in the units the points are in.
 * `h` is the opening of a hairpin, the rise of a slur, the hook of a bracket
 * and the head of an arrow; `sw` the line's width.
 */
export function spanPath(id: string, x1: number, y1: number, x2: number, y2: number, h: number):
    { d: string; dashed: boolean } {
  const dx = x2 - x1, dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1e-6;
  const ux = dx / len, uy = dy / len;       // along
  const nx = -uy, ny = ux;                  // across (downwards for a line drawn left to right)
  const at = (x: number, y: number) => `${r(x)} ${r(y)}`;
  switch (id) {
    case "cresc":
      return { d: `M${at(x2 + nx * h / 2, y2 + ny * h / 2)}L${at(x1, y1)}L${at(x2 - nx * h / 2, y2 - ny * h / 2)}`, dashed: false };
    case "dim":
      return { d: `M${at(x1 + nx * h / 2, y1 + ny * h / 2)}L${at(x2, y2)}L${at(x1 - nx * h / 2, y1 - ny * h / 2)}`, dashed: false };
    case "slur":
    case "slur-under": {
      // "over" is over whichever way it is dragged
      const side = (id === "slur" ? -1 : 1) * (dx >= 0 ? 1 : -1);
      const rise = Math.min(h, len * 0.35) * 1.4 * side;
      const cx = (x1 + x2) / 2 + nx * rise, cy = (y1 + y2) / 2 + ny * rise;
      return { d: `M${at(x1, y1)}Q${at(cx, cy)} ${at(x2, y2)}`, dashed: false };
    }
    case "bracket": {
      const hook = h * 0.6 * (dx >= 0 ? 1 : -1);
      return { d: `M${at(x1 + nx * hook, y1 + ny * hook)}L${at(x1, y1)}L${at(x2, y2)}L${at(x2 + nx * hook, y2 + ny * hook)}`, dashed: false };
    }
    case "arrow": {
      const a = Math.min(h * 0.7, len * 0.5);
      const bx = x2 - ux * a, by = y2 - uy * a;
      return { d: `M${at(x1, y1)}L${at(x2, y2)}M${at(bx + nx * a * 0.6, by + ny * a * 0.6)}L${at(x2, y2)}L${at(bx - nx * a * 0.6, by - ny * a * 0.6)}`, dashed: false };
    }
    case "dashed":
      return { d: `M${at(x1, y1)}L${at(x2, y2)}`, dashed: true };
    default:
      return { d: `M${at(x1, y1)}L${at(x2, y2)}`, dashed: false };
  }
}
