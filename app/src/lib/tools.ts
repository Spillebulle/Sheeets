// What is in the editor's palette: plain data, so that the buttons, the keys
// and the tests name the same commands (`Command`), and the editor does them
// in one place (`Editor.svelte`, `run`).
import { PERCUSSION, search } from "./percussion";
import { GLYPHS } from "./glyphs";
import type { Part, StampDef } from "./stamps";
import type { Component } from "svelte";
import { CornerLeftUp, ListRestart, SeparatorHorizontal, WrapText } from "@lucide/svelte";

export type Command =
  | { do: "undo" } | { do: "redo" } | { do: "play" } | { do: "save" } | { do: "escape" } | { do: "write" }
  | { do: "select"; by: 1 | -1; extend: boolean } | { do: "bar"; by: 1 | -1; extend?: boolean } | { do: "page"; by: 1 | -1 } | { do: "all" }
  | { do: "move"; steps: number } | { do: "length"; type: string } | { do: "dot" }
  | { do: "rest" } | { do: "cue" } | { do: "drum"; at: number | null } | { do: "delete" } | { do: "tie" } | { do: "head"; head: string }
  | { do: "roll"; strokes?: number } | { do: "accidental"; alter: number } | { do: "tuplet"; actual: number; normal?: number }
  | { do: "beam"; on: boolean } | { do: "bracket"; on: boolean }
  | { do: "letter"; step: string; chord: boolean } | { do: "voice"; layer: number } | { do: "grace"; slash: boolean } | { do: "full" }
  | { do: "mark"; mark: string } | { do: "fermata" } | { do: "curve"; kind: "slur" | "glissando" | "slide" } | { do: "trill-line" }
  | { do: "sticking"; text: string } | { do: "dynamic"; value: string } | { do: "line"; kind: string }
  | { do: "barline"; kind: string } | { do: "ending"; number: string } | { do: "jump"; kind: string }
  | { do: "joined-rest" } | { do: "single-rests" } | { do: "simile" } | { do: "simile-bars" } | { do: "break"; kind: "line" | "page" | "keep" } | { do: "relayout" }
  | { do: "copy" } | { do: "cut" } | { do: "paste"; new?: "before" | "after" } | { do: "repeat" } | { do: "bars-out" }
  | { do: "transpose"; steps?: number; semitones?: number } | { do: "extend" } | { do: "gather" }
  | { do: "sign"; by: 1 | -1 }
  | { do: "ask"; what: Asking };
export type Asking = "tempo" | "expression" | "instrument" | "rehearsal" | "lyric" | "chord" | "sticking" | "time" | "key" | "clef"
  | "rest" | "open" | "pickup" | "bars" | "ending" | "repeat-end" | "transpose";

/** What a button needs to have selected before it can be pressed. */
export type Needs = "notes" | "writing" | "bar" | "range" | "kept" | null;
export type Tool = { id: string; title: string; cmd: Command; art?: StampDef; word?: string; icon?: Component; needs: Needs; wide?: boolean };
export type Group = { label: string; tools: Tool[] };
export type Tab = { id: string; label: string; groups: Group[] };

// ------------------------------------------------------------------- pictures

const EM = 1000;
function art(parts: Part[], pad = 0.04): StampDef {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const part of parts) {
    if ("g" in part) {
      const g = GLYPHS[part.g], k = part.s / EM;
      x0 = Math.min(x0, part.x + g.x * k); x1 = Math.max(x1, part.x + (g.x + g.w) * k);
      y0 = Math.min(y0, part.y - (g.y + g.h) * k); y1 = Math.max(y1, part.y - g.y * k);
    } else if ("d" in part) {
      const at = [...part.d.matchAll(/(-?[\d.]+)[ ,]+(-?[\d.]+)/g)];
      for (const [, x, y] of at) { x0 = Math.min(x0, +x); x1 = Math.max(x1, +x); y0 = Math.min(y0, +y); y1 = Math.max(y1, +y); }
    } else { const w = part.t.length * part.size * 0.6; x0 = Math.min(x0, part.x - w / 2); x1 = Math.max(x1, part.x + w / 2); y0 = Math.min(y0, part.y - part.size * 0.6); y1 = Math.max(y1, part.y + part.size * 0.6); }
  }
  return { id: "", label: "", group: "", parts, box: [x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad] };
}
const glyph = (code: string, s = 1, x = 0, y = 0): Part => ({ g: code, x, y, s });
const line = (d: string, sw = 0.05): Part => ({ d, sw });
const solid = (d: string): Part => ({ d, fill: true });

// --------------------------------------------------------------------- tools

const tool = (id: string, title: string, cmd: Command, look: StampDef | string, needs: Needs = "notes", wide = false): Tool =>
  typeof look === "string" ? { id, title, cmd, word: look, needs, wide } : { id, title, cmd, art: look, needs, wide };

const value = (type: string, name: string, code: string, key: string) =>
  tool(type, `${name} (${key})`, { do: "length", type }, art([glyph(code, 0.9)]), null);
const mark = (name: string, title: string, look: StampDef | string) => tool(name, title, { do: "mark", mark: name }, look);
const dynamic = (name: string, code: string) => tool(`dyn-${name}`, name, { do: "dynamic", value: name },
  art([glyph(code, 0.9)]), "bar");
const staff = (extra: Part[], w = 1.1): StampDef =>
  art([line([0, 0.25, 0.5, 0.75, 1].map((y) => `M0 ${y} L${w} ${y}`).join(" "), 0.02), ...extra]);
const V = (x: number, sw = 0.04) => line(`M${x} 0 L${x} 1`, sw);
const dots = (x: number) => solid(`M${x - 0.06} 0.375 a0.06 0.06 0 1 0 0.12 0 a0.06 0.06 0 1 0 -0.12 0 M${x - 0.06} 0.625 a0.06 0.06 0 1 0 0.12 0 a0.06 0.06 0 1 0 -0.12 0`);

// Three notes under one beam, for the tuplet bracket's two buttons.
const beamed3: Part[] = [glyph("E0A4", 0.6, -0.42, 0.72), glyph("E0A4", 0.6, -0.09, 0.72), glyph("E0A4", 0.6, 0.24, 0.72),
  line("M-0.255 0.7 L-0.255 0.33 M0.075 0.7 L0.075 0.33 M0.405 0.7 L0.405 0.33", 0.035), solid("M-0.272 0.25 L0.422 0.25 L0.422 0.33 L-0.272 0.33 Z")];

export const TABS: Tab[] = [
  { id: "notes", label: "Notes", groups: [
    { label: "Length", tools: [
      value("whole", "Whole note", "E1D2", "7"), value("half", "Half note", "E1D3", "6"), value("quarter", "Quarter note", "E1D5", "5"),
      value("eighth", "Eighth note", "E1D7", "4"), value("16th", "Sixteenth note", "E1D9", "3"), value("32nd", "Thirty-second note", "E1DB", "2"),
      value("64th", "Sixty-fourth note", "E1DD", "1"),
      tool("dot", "Dot: none, one, two (.)", { do: "dot" }, art([glyph("E1D5", 0.9), glyph("E1E7", 1.1, 0.36, -0.06)]), null),
      tool("rest", "Rest (0)", { do: "rest" }, art([glyph("E4E5", 0.9)]), null),
      tool("cue", "Small note: another player's part to count by, not played (Q)", { do: "cue" }, art([glyph("E1D5", 0.55), { t: "cue", x: 0.42, y: 0.05, size: 0.32, style: "italic" }]), null, true) ] },
    { label: "Pitch", tools: [
      tool("up", "Up a step (↑)", { do: "move", steps: 1 }, art([line("M0 0.35 L0 -0.35 M-0.2 -0.12 L0 -0.35 M0.2 -0.12 L0 -0.35", 0.07)])),
      tool("down", "Down a step (↓)", { do: "move", steps: -1 }, art([line("M0 -0.35 L0 0.35 M-0.2 0.12 L0 0.35 M0.2 0.12 L0 0.35", 0.07)])),
      tool("flat", "Flat (-)", { do: "accidental", alter: -1 }, art([glyph("E260")])), tool("natural", "Natural (=)", { do: "accidental", alter: 0 }, art([glyph("E261")])),
      tool("sharp", "Sharp (+)", { do: "accidental", alter: 1 }, art([glyph("E262")])),
      tool("double-flat", "Double flat", { do: "accidental", alter: -2 }, art([glyph("E264")])),
      tool("double-sharp", "Double sharp", { do: "accidental", alter: 2 }, art([glyph("E263")])) ] },
    { label: "Tie and tuplet", tools: [
      tool("tie", "Tie to the same note after it (T)", { do: "tie" }, art([glyph("E0A4", 0.8, 0, 0), glyph("E0A4", 0.8, 0.75, 0), line("M0.12 0.2 Q0.48 0.44 0.86 0.2", 0.06)])),
      ...([[3, "Triplet"], [2, "Duplet"], [4, "Quadruplet"], [5, "Quintuplet"], [6, "Sextuplet"], [7, "Septuplet"], [9, "Nonuplet"]] as const).map(([n, name]) =>
        tool(`tuplet-${n}`, `${name} (Alt+${n})`, { do: "tuplet", actual: n },
          art([line("M-0.5 0.1 L-0.5 -0.1 L-0.2 -0.1 M0.2 -0.1 L0.5 -0.1 L0.5 0.1", 0.045), { t: String(n), x: 0, y: -0.1, size: 0.46, style: "italic" }]), "writing")),
      tool("tuplet-0", "No tuplet: one plain note again (Alt+1)", { do: "tuplet", actual: 0 }, "Plain"),
      // A tuplet's figure with its bracket, and alone; Verovio draws a bracket
      // unless the file says not, except over a beam of the tuplet's own.
      tool("bracket", "Draw the tuplet with a bracket round its number (K).", { do: "bracket", on: true },
        art([line("M-0.5 0.1 L-0.5 -0.1 L-0.2 -0.1 M0.2 -0.1 L0.5 -0.1 L0.5 0.1", 0.045), { t: "3", x: 0, y: -0.1, size: 0.46, style: "italic" }, ...beamed3])),
      tool("no-bracket", "Draw the tuplet's number alone, without a bracket (Shift+K).", { do: "bracket", on: false },
        art([{ t: "3", x: 0, y: -0.1, size: 0.46, style: "italic" }, ...beamed3])) ] },
    { label: "Beam", tools: [
      // Drawn as notation, like the tie and the tuplets beside them: Lucide has no beam.
      tool("beam", "Join the selected notes with one beam (J).", { do: "beam", on: true },
        art([glyph("E0A4", 0.8, 0, 0), glyph("E0A4", 0.8, 0.75, 0), line("M0.222 -0.02 L0.222 -0.7 M0.972 -0.02 L0.972 -0.7", 0.04),
          solid("M0.202 -0.72 L0.992 -0.72 L0.992 -0.6 L0.202 -0.6 Z")])),
      tool("no-beam", "Take the selected notes out of their beam (Shift+J).", { do: "beam", on: false },
        art([glyph("E1D7", 0.8, 0, 0), glyph("E1D7", 0.8, 0.75, 0)])) ] },
    { label: "Voice", tools: [1, 2, 3, 4].map((n) => tool(`voice-${n}`, `Write in voice ${n} of the staff${n === 1 ? " (stems up where there are two)" : n === 2 ? " (stems down)" : ""}`, { do: "voice", layer: n }, `V${n}`, null)) },
    { label: "Grace", tools: [
      tool("grace", "Grace note before the note, with a stroke", { do: "grace", slash: true }, art([glyph("E1D7", 0.6), line("M-0.02 -0.2 L0.3 -0.48", 0.04)])),
      tool("grace-plain", "Grace note before the note, without a stroke", { do: "grace", slash: false }, art([glyph("E1D9", 0.6)])) ] },
    { label: "Notehead", tools: [
      ...([["normal", "Normal", "E0A4"], ["x", "Cross (X)", "E0A9"], ["circle-x", "Circled cross", "E0B3"], ["diamond", "Diamond", "E0DB"], ["cross", "Plus", "E0AF"], ["slash", "Slash", "E101"]] as const)
        .map(([head, label, code]) => tool(`head-${head}`, `${label} notehead`, { do: "head", head }, art([glyph(code, 1.1)]), "writing")),
      tool("head-circled", "Ordinary notehead in a ring (a rim stroke)", { do: "head", head: "circled" },
        art([glyph("E0A4", 0.85, -0.125), line("M0.17 0 C0.17 0.094 0.094 0.17 0 0.17 C-0.094 0.17 -0.17 0.094 -0.17 0 C-0.17 -0.094 -0.094 -0.17 0 -0.17 C0.094 -0.17 0.17 -0.094 0.17 0 Z", 0.025)]), "writing"),
      tool("head-triangle", "Triangle notehead", { do: "head", head: "triangle" }, art([line("M-0.18 0.13 L0.18 0.13 L0 -0.15 Z", 0.05)]), "writing"),
      tool("head-inverted", "Triangle notehead, point down", { do: "head", head: "inverted triangle" }, art([line("M-0.18 -0.13 L0.18 -0.13 L0 0.15 Z", 0.05)]), "writing"),
      tool("head-square", "Square notehead", { do: "head", head: "square" }, art([solid("M-0.16 -0.12 L0.16 -0.12 L0.16 0.12 L-0.16 0.12 Z")]), "writing"),
      tool("head-none", "No notehead", { do: "head", head: "none" }, "None", "writing") ] } ] },
  { id: "marks", label: "Marks", groups: [
    { label: "Articulation", tools: [
      mark("accent", "Accent", art([glyph("E4A0")])), mark("strong-accent", "Marcato", art([glyph("E4AC")])), mark("staccato", "Staccato", art([glyph("E4A2", 1.6)], 0.12)),
      mark("tenuto", "Tenuto", art([glyph("E4A4")], 0.1)), mark("detached-legato", "Portato", art([glyph("E4B2")])), mark("staccatissimo", "Staccatissimo", art([glyph("E4A6")])),
      mark("stress", "Stress", art([line("M-0.16 -0.14 L0.16 -0.14 L-0.16 0.14", 0.05)])),
      tool("fermata", "Fermata", { do: "fermata" }, art([glyph("E4C0")])), mark("breath-mark", "Breath mark", art([glyph("E4CE", 1.2)])), mark("caesura", "Caesura", art([glyph("E4D1")])) ] },
    { label: "Roll", tools: [1, 2, 3, 4].map((n) => tool(`roll-${n}`, `${n === 3 ? "Roll: three" : n} stroke${n === 1 ? "" : "s"} through the stem${n === 3 ? " (R)" : ""}`, { do: "roll", strokes: n },
      art(n < 4 ? [glyph(`E22${n - 1}`, 0.9)] : [glyph("E222", 0.9), glyph("E220", 0.9, 0, 0.36)]))) },
    { label: "Ornament", tools: [
      mark("trill-mark", "Trill", art([glyph("E566", 0.9)])),
      tool("trill-line", "Trill with a wavy line over the selected notes", { do: "trill-line" }, art([glyph("E566", 0.7), line("M0.42 -0.1 q0.05 -0.12 0.1 0 t0.1 0 t0.1 0 t0.1 0 L0.82 -0.1", 0.05)])),
      mark("mordent", "Mordent", art([glyph("E56D", 0.8)])), mark("inverted-mordent", "Short trill", art([glyph("E56C", 0.8)])),
      mark("turn", "Turn", art([glyph("E567", 0.8)])), mark("inverted-turn", "Inverted turn", art([glyph("E568", 0.8)])),
      mark("arpeggiate", "Arpeggio", art([line("M0 0.4 q-0.12 -0.08 0 -0.16 t0 -0.16 t0 -0.16 t0 -0.16 t0 -0.16 L0 -0.4", 0.06)])) ] },
    { label: "Over several notes", tools: [
      tool("slur", "Slur over the selected notes; on a note that has one, takes it off (S)", { do: "curve", kind: "slur" }, art([line("M-0.5 0.12 Q0 -0.3 0.5 0.12", 0.06)])),
      tool("glissando", "Glissando, a wavy line to the last selected note", { do: "curve", kind: "glissando" }, art([line("M-0.4 0.25 q0.12 -0.02 0.1 -0.12 t0.2 -0.12 t0.2 -0.12 t0.2 -0.12 L0.4 -0.28", 0.05)])),
      tool("slide", "Slide, a straight line to the last selected note", { do: "curve", kind: "slide" }, art([line("M-0.4 0.25 L0.4 -0.25", 0.05)])),
      mark("let-ring", "Let ring", art([glyph("E4BA", 1.2)])) ] },
    { label: "Sticking", tools: [
      ...["R", "L"].map((hand) => tool(`stick-${hand}`, `${hand === "R" ? "Right" : "Left"} hand`, { do: "sticking", text: hand }, hand)),
      tool("sticking", "Other sticking or fingering", { do: "ask", what: "sticking" }, "R/L…"), tool("sticking-0", "No sticking", { do: "sticking", text: "" }, "None") ] },
    { label: "Technique", tools: [
      mark("up-bow", "Up bow", art([glyph("E612")])), mark("down-bow", "Down bow", art([glyph("E610")])), mark("snap-pizzicato", "Snap pizzicato", art([glyph("E631")])),
      mark("harmonic", "Harmonic", art([glyph("E614")])), mark("open-string", "Open string", "○"), mark("stopped", "Stopped, muted", "+"), mark("open", "Open", "○ open"),
      mark("double-tongue", "Double tongue", "• •"), mark("triple-tongue", "Triple tongue", "• • •") ] } ] },
  { id: "dynamics", label: "Dynamics", groups: [
    { label: "Hairpin, over the selected notes", tools: [
      tool("crescendo", "Crescendo over the selected notes (<)", { do: "line", kind: "crescendo" }, art([line("M0.5 -0.2 L-0.5 0 L0.5 0.2", 0.05)]), "notes", true),
      tool("diminuendo", "Diminuendo over the selected notes (>)", { do: "line", kind: "diminuendo" }, art([line("M-0.5 -0.2 L0.5 0 L-0.5 0.2", 0.05)]), "notes", true) ] },
    { label: "Dynamic", tools: [
      dynamic("pppp", "E529"), dynamic("ppp", "E52A"), dynamic("pp", "E52B"), dynamic("p", "E520"), dynamic("mp", "E52C"), dynamic("mf", "E52D"), dynamic("f", "E522"), dynamic("ff", "E52F"),
      dynamic("fff", "E530"), dynamic("ffff", "E531"), dynamic("fp", "E534"), dynamic("sf", "E536"), dynamic("sfz", "E539"), dynamic("sffz", "E53B"), dynamic("sfp", "E537"), dynamic("fz", "E535"),
      dynamic("rf", "E53C"), dynamic("rfz", "E53D"), dynamic("n", "E526") ] },
    { label: "Octave and pedal", tools: [
      tool("8va", "An octave higher, over the selected notes", { do: "line", kind: "8va" }, "8va"), tool("8vb", "An octave lower, under the selected notes", { do: "line", kind: "8vb" }, "8vb"),
      tool("15ma", "Two octaves higher", { do: "line", kind: "15ma" }, "15ma"), tool("15mb", "Two octaves lower", { do: "line", kind: "15mb" }, "15mb"),
      tool("pedal", "Pedal under the selected notes", { do: "line", kind: "pedal" }, art([glyph("E650", 0.7)])) ] } ] },
  { id: "bars", label: "Bars", groups: [
    { label: "Rests", tools: [
      tool("multi-rest", "A multi-bar rest: say how many bars, or select empty bars first to join them", { do: "joined-rest" },
        art([line("M-0.5 0.12 L-0.5 -0.22 M0.5 0.12 L0.5 -0.22", 0.04), line("M-0.48 -0.05 L0.48 -0.05", 0.16), { t: "8", x: 0, y: -0.45, size: 0.42, style: "digit" }]), "bar", true),
      tool("single-rests", "Write the multi-bar rest as single bars", { do: "single-rests" }, "Single bars", "bar") ] },
    { label: "Bars", tools: [
      tool("bars", "Put in empty bars", { do: "ask", what: "bars" }, "Add bars…", "bar"), tool("bars-out", "Take the selected bars out, with what is in them, in every instrument (Ctrl+Delete)", { do: "bars-out" }, "Remove bars", "bar"),
      tool("pickup", "Make the bar a pickup, shorter than the others", { do: "ask", what: "pickup" }, "Pickup…", "bar") ] },
    // Where lines and pages begin (owner, 2026-12-11: "I can't see a good way
    // to set if a bar should go to the next or previous page").
    { label: "Lines and pages", tools: [
      { id: "break-line", title: "Begin a new line at this bar, or no longer (Enter).", cmd: { do: "break", kind: "line" }, icon: WrapText as Component, needs: "bar" },
      { id: "break-page", title: "Begin a new page at this bar, or no longer (Ctrl+Enter).", cmd: { do: "break", kind: "page" }, icon: SeparatorHorizontal as Component, needs: "bar" },
      { id: "break-keep", title: "Keep the selected bars on the line before, and so on its page (Shift+Enter).", cmd: { do: "break", kind: "keep" }, icon: CornerLeftUp as Component, needs: "bar" },
      // The editor keeps the lines it opened with, and a bar written full
      // squeezes its line (the owner, 2026-12-12).  A paste and a rest
      // written as single bars do this by themselves (`desk.relays`).
      { id: "relayout", title: "Lay out the lines of the whole piece again, as Play shows them. No note changes.", cmd: { do: "relayout" }, icon: ListRestart as Component, needs: null } ] },
    { label: "From this bar on", tools: [
      tool("time", "Time signature", { do: "ask", what: "time" }, art([{ t: "4", x: 0, y: -0.22, size: 0.6, style: "digit" }, { t: "4", x: 0, y: 0.24, size: 0.6, style: "digit" }]), "bar"),
      tool("key", "Key signature", { do: "ask", what: "key" }, art([glyph("E262", 0.8, 0, -0.1), glyph("E262", 0.8, 0.26, 0.12)]), "bar"),
      tool("clef", "Clef", { do: "ask", what: "clef" }, art([glyph("E050", 0.55)]), "bar") ] },
    { label: "Barline", tools: [
      tool("bar-normal", "A normal barline", { do: "barline", kind: "normal" }, staff([V(0.55)]), "bar"),
      tool("bar-double", "Double barline", { do: "barline", kind: "double" }, staff([V(0.45), V(0.65)]), "bar"),
      tool("bar-final", "Final barline", { do: "barline", kind: "final" }, staff([V(0.8), V(1.02, 0.14)]), "bar"),
      tool("bar-dashed", "Dashed barline", { do: "barline", kind: "dashed" }, staff([line("M0.55 0 L0.55 0.18 M0.55 0.28 L0.55 0.46 M0.55 0.56 L0.55 0.74 M0.55 0.84 L0.55 1", 0.04)]), "bar"),
      tool("bar-hidden", "No barline to be seen", { do: "barline", kind: "hidden" }, staff([]), "bar") ] },
    { label: "Repeat", tools: [
      tool("repeat-start", "A repeat begins here", { do: "barline", kind: "repeat-start" }, staff([V(0.1, 0.14), V(0.3), dots(0.5)]), "bar"),
      tool("repeat-end", "A repeat ends here", { do: "ask", what: "repeat-end" }, staff([V(1, 0.14), V(0.8), dots(0.6)]), "bar"),
      tool("ending-1", "First time", { do: "ending", number: "1" }, art([line("M-0.4 0.2 L-0.4 -0.2 L0.4 -0.2 L0.4 0.2", 0.04), { t: "1.", x: -0.16, y: 0.06, size: 0.4, style: "digit" }]), "bar"),
      tool("ending-2", "Second time", { do: "ending", number: "2" }, art([line("M-0.4 0.2 L-0.4 -0.2 L0.4 -0.2", 0.04), { t: "2.", x: -0.12, y: 0.06, size: 0.4, style: "digit" }]), "bar"),
      tool("ending", "Another ending, or none", { do: "ask", what: "ending" }, "Ending…", "bar"),
      tool("simile", "Play the bar before again: the sign on the selected bars, or off them", { do: "simile" },
        art([line("M-0.32 0.4 L0.32 -0.4", 0.14), solid("M-0.3 -0.3 m-0.08 0 a0.08 0.08 0 1 0 0.16 0 a0.08 0.08 0 1 0 -0.16 0"),
          solid("M0.3 0.3 m-0.08 0 a0.08 0.08 0 1 0 0.16 0 a0.08 0.08 0 1 0 -0.16 0")]), "bar"),
      tool("simile-bars", "Play the bars before again: one sign over the selected bars (2 bars, 4, ...), which repeat as many bars before them; on its bars again, the sign comes off", { do: "simile-bars" },
        art([glyph("E501", 0.7)]), "bar") ] },
    { label: "Signs on the way", tools: [
      tool("segno", "Segno", { do: "jump", kind: "segno" }, art([glyph("E047", 0.8)]), "bar"), tool("coda", "Coda", { do: "jump", kind: "coda" }, art([glyph("E048", 0.8)]), "bar"),
      ...([["to-coda", "To Coda"], ["fine", "Fine"], ["dc", "D.C."], ["dc-fine", "D.C. al Fine"], ["dc-coda", "D.C. al Coda"], ["ds", "D.S."], ["ds-fine", "D.S. al Fine"], ["ds-coda", "D.S. al Coda"]] as const)
        .map(([kind, said]) => tool(kind, said, { do: "jump", kind }, said, "bar")) ] } ] },
  { id: "text", label: "Text", groups: [
    { label: "Over or under the staff", tools: [
      tool("rehearsal", "Rehearsal mark (Ctrl+M)", { do: "ask", what: "rehearsal" }, "[A] Rehearsal mark", "bar"), tool("tempo", "Tempo (Ctrl+Alt+T)", { do: "ask", what: "tempo" }, "Tempo", "bar"),
      tool("expression", "How to play, at the selected note (Ctrl+T)", { do: "ask", what: "expression" }, "How to play", "bar"),
      tool("instrument", "Change of instrument or sticks", { do: "ask", what: "instrument" }, "Change of instrument", "bar"),
      tool("next-sign", "Select the next text or sign of the selected bar, to change or take it out (W; Shift+W the one before)", { do: "sign", by: 1 }, "Next in the bar", "bar") ] },
    { label: "At a note", tools: [
      tool("lyric", "Words that are sung (Ctrl+L)", { do: "ask", what: "lyric" }, "Lyrics"), tool("chord", "Chord symbol (Ctrl+K)", { do: "ask", what: "chord" }, "Chord symbol") ] } ] },
  { id: "passage", label: "Selection", groups: [
    { label: "Copy", tools: [
      tool("copy", "Copy what is selected (Ctrl+C)", { do: "copy" }, "Copy", "range"), tool("cut", "Copy it and empty its place (Ctrl+X)", { do: "cut" }, "Cut", "range"),
      tool("paste", "Write what was copied over the music here (Ctrl+V)", { do: "paste" }, "Paste over", "kept"),
      tool("paste-after", "Put what was copied in as new bars after the selected bar (Ctrl+Shift+V)", { do: "paste", new: "after" }, "Paste as new bars", "kept"),
      tool("paste-before", "Put what was copied in as new bars before the selected bar", { do: "paste", new: "before" }, "…before", "kept"),
      tool("repeat", "Write the selection once more after itself (Ctrl+R)", { do: "repeat" }, "Write it again", "range") ] },
    { label: "Take out", tools: [
      tool("delete", "Empty what is selected (Delete)", { do: "delete" }, "Empty it", "range"), tool("bars-out-2", "Take the selected bars out (Ctrl+Delete)", { do: "bars-out" }, "Remove bars", "bar") ] },
    { label: "Move", tools: [
      tool("octave-up", "Up an octave (Ctrl+↑)", { do: "transpose", steps: 7 }, "Octave up", "range"), tool("octave-down", "Down an octave (Ctrl+↓)", { do: "transpose", steps: -7 }, "Octave down", "range"),
      tool("transpose", "Move it by half tones", { do: "ask", what: "transpose" }, "Transpose…", "range") ] },
    { label: "Select", tools: [ tool("gather", "Pick notes one by one: each tap adds a note or leaves it out (or hold Ctrl)", { do: "gather" }, "One by one", null), tool("extend", "Select up to the next place tapped", { do: "extend" }, "Up to…", "range"), tool("all", "The whole piece (Ctrl+A)", { do: "all" }, "Everything", null) ] } ] },
];

/** The tab whose tools are for what has just been selected: the owner
 *  (2026-12-05), "If I select a note, it should go to notes, if I select FF
 *  it should go to dynamics etc."  Null where nothing is selected. */
export function tabFor(what: { sign?: { what: "sign" | "text"; kind: string } | null; notes?: number; bars?: boolean; passage?: boolean }): string | null {
  const { sign } = what;
  if (sign) {
    if (sign.what === "text" || sign.kind === "chord") return "text";
    if (/^(dynamic|crescendo|diminuendo|wedge|pedal|octave-shift|(8|15|22)v[ab]|(8|15|22)m[ab])$/.test(sign.kind)) return "dynamics";
    return "bars";                       // segno, coda, D.C. and the like
  }
  if (what.bars) return "bars";
  if (what.notes || what.passage) return "notes";
  return null;
}

/** What stays under the music while writing, whichever tab is open: the
 *  lengths, a dot, a rest, a cue, a tie and a triplet. */
export const WRITING: Tool[] = (() => {
  const all = TABS.flatMap((t) => t.groups.flatMap((g) => g.tools));
  return ["whole", "half", "quarter", "eighth", "16th", "32nd", "dot", "rest", "cue", "tie", "tuplet-3"].map((id) => all.find((t) => t.id === id)!);
})();

/** The staves an instrument of a new piece has (`sheeets.blank`). */
export type Instrument = { name: string; short: string; clefs: string[]; lines?: number; transpose?: [number, number] };
const one = (name: string, short: string, clef = "treble", transpose?: [number, number]): Instrument => ({ name, short, clefs: [clef], ...(transpose ? { transpose } : {}) });
export const INSTRUMENTS: { family: string; list: Instrument[] }[] = [
  { family: "Percussion", list: [
    one("Percussion", "Perc.", "percussion"), one("Drum kit", "Dr.", "percussion"), { name: "Snare drum", short: "S. Dr.", clefs: ["percussion"], lines: 1 }, { name: "Bass drum", short: "B. Dr.", clefs: ["percussion"], lines: 1 },
    { name: "Cymbals", short: "Cym.", clefs: ["percussion"], lines: 1 }, { name: "Triangle", short: "Tri.", clefs: ["percussion"], lines: 1 }, { name: "Tambourine", short: "Tamb.", clefs: ["percussion"], lines: 1 },
    { name: "Tam-tam", short: "T.-t.", clefs: ["percussion"], lines: 1 }, one("Toms", "Toms", "percussion"), one("Timpani", "Timp.", "bass") ] },
  { family: "Mallets", list: [
    one("Glockenspiel", "Glock.", "treble", [14, 24]), one("Xylophone", "Xyl.", "treble", [7, 12]), one("Vibraphone", "Vib."), { name: "Marimba", short: "Mar.", clefs: ["treble", "bass"] },
    one("Tubular bells", "T. B."), one("Crotales", "Crot.", "treble", [14, 24]) ] },
  { family: "Keyboards", list: [
    { name: "Piano", short: "Pno.", clefs: ["treble", "bass"] }, { name: "Celesta", short: "Cel.", clefs: ["treble", "bass"], transpose: [7, 12] } ] },
  { family: "Brass band", list: [
    one("Soprano cornet in E♭", "Sop.", "treble", [2, 3]), one("Solo cornet in B♭", "Solo Cnt.", "treble", [-1, -2]), one("Repiano cornet in B♭", "Rep.", "treble", [-1, -2]), one("2nd cornet in B♭", "2nd Cnt.", "treble", [-1, -2]), one("3rd cornet in B♭", "3rd Cnt.", "treble", [-1, -2]),
    one("Flugelhorn in B♭", "Flug.", "treble", [-1, -2]), one("Solo horn in E♭", "Solo Hn.", "treble", [-5, -9]), one("1st horn in E♭", "1st Hn.", "treble", [-5, -9]), one("2nd horn in E♭", "2nd Hn.", "treble", [-5, -9]),
    one("Baritone in B♭", "Bar.", "treble", [-8, -14]), one("Euphonium in B♭", "Euph.", "treble", [-8, -14]), one("Trombone in B♭", "Tbn.", "treble", [-8, -14]), one("Bass trombone", "B. Tbn.", "bass"),
    one("Bass in E♭", "E♭ Bass", "treble", [-12, -21]), one("Bass in B♭", "B♭ Bass", "treble", [-15, -26]) ] },
  { family: "Wind and brass", list: [
    one("Piccolo", "Picc.", "treble", [7, 12]), one("Flute", "Fl."), one("Oboe", "Ob."), one("Clarinet in B♭", "Cl.", "treble", [-1, -2]), one("Bass clarinet in B♭", "B. Cl.", "treble", [-8, -14]), one("Bassoon", "Bsn.", "bass"),
    one("Alto saxophone", "A. Sax.", "treble", [-5, -9]), one("Tenor saxophone", "T. Sax.", "treble", [-8, -14]), one("Baritone saxophone", "B. Sax.", "treble", [-12, -21]),
    one("Horn in F", "Hn.", "treble", [-4, -7]), one("Trumpet in B♭", "Tpt.", "treble", [-1, -2]), one("Trumpet in C", "Tpt."), one("Trombone", "Tbn.", "bass"), one("Tuba", "Tba.", "bass") ] },
  { family: "Strings and voices", list: [
    one("Violin", "Vln."), one("Viola", "Vla.", "alto"), one("Cello", "Vc.", "bass"), one("Double bass", "Db.", "bass", [-7, -12]), one("Guitar", "Gtr.", "treble8"), one("Bass guitar", "Bass", "bass", [-7, -12]), { name: "Harp", short: "Hp.", clefs: ["treble", "bass"] },
    one("Soprano", "S."), one("Alto", "A."), one("Tenor", "T.", "treble8"), one("Bass voice", "B.", "bass"), one("Voice", "Voice") ] },
];

/** The instruments whose name or family has these letters in it. */
export function found(text: string): typeof INSTRUMENTS {
  const word = text.trim().toLowerCase();
  const out = INSTRUMENTS.map((f) => ({ ...f, list: f.list.filter((i) => !word || `${i.name} ${f.family}`.toLowerCase().includes(word)) })).filter((f) => f.list.length);
  // every percussion instrument there is, for who looks for one
  for (const one of word ? search(text) : []) {
    const same = (i: Instrument) => i.name.toLowerCase() === one.name.toLowerCase();
    if (out.some((f) => f.list.some(same))) continue;
    const group = out.find((f) => f.family === one.family) ?? out[out.push({ family: one.family, list: [] }) - 1], own = INSTRUMENTS.flatMap((f) => f.list).find(same);
    if (own) { group.list.push(own); continue; }
    const up = one.written ?? 0;
    group.list.push({ name: one.name, short: one.short, clefs: one.clefs, ...(one.clefs[0] === "percussion" && !one.heard[1] ? { lines: 1 } : {}), ...(up ? { transpose: [(up / 12) * 7, up] as [number, number] } : {}) });
  }
  return out;
}
/** What one more of an instrument is called: a second one is numbered, and so
 *  is the first then (`first`: which of `names` that is). */
export function another(one: Instrument, names: string[]): { name: string; short: string; first: number | null } {
  const same = names.filter((n) => n === one.name || (n.startsWith(`${one.name} `) && /^\d+$/.test(n.slice(one.name.length + 1))));
  if (!same.length) return { name: one.name, short: one.short, first: null };
  const most = Math.max(1, ...same.map((n) => Number(n.slice(one.name.length)) || 1)), plain = names.indexOf(one.name);
  return { name: `${one.name} ${most + 1}`, short: `${one.short} ${most + 1}`, first: plain < 0 ? null : plain };
}
/** The short name of an instrument on the list, "Flute 2" among them. */
export function abbreviation(name: string): string {
  const [, plain, n] = /^(.*?)( \d+)?$/.exec(name.trim())!;
  const one = INSTRUMENTS.flatMap((f) => f.list).find((i) => i.name === plain) ?? PERCUSSION.find((i) => i.name === plain);
  return one ? one.short + (n ?? "") : "";
}
