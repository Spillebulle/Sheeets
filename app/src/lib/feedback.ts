// What a person says about a reading, beyond an answer on a doubt: a bar
// marked as what the page prints, a bar called wrong, something printed that
// the file lacks, and the choice to send all of it to the developers.  The
// server's words are in sheeets/feedback.py; this file is their sentences and
// the small sums the screen needs.  Nothing here changes the music.

import type { Doubt } from "./doubts";

export type Remark = {
  id: string; version_id: string; kind: "wrong" | "missing" | "unclear" | "note";
  what: string; text: string; part: string | null; staff: number | null;
  measure: number | null; number: string | null; page: number | null;
  x: number | null; y: number | null; at: number;
};

export type Change = {
  part: string; staff: number; old: number | null; new: number | null;
  old_number: string; new_number: string; what: string[]; was: string; now: string;
};

export type PieceFeedback = {
  piece_id: string; version_id: string | null; reading_id: string | null;
  versions: { id: string; parent_id: string | null; created: number; made: string; decision: string }[];
  remarks: Remark[];
  proofread: { id: string; part: string | null; first: number | null; last: number | null; state: string; at: number }[];
  // right: [part, bar, how]; how is marked, changed, taken or verdict.
  truth: { right: [string, number, string][]; wrong: [string, number, string][]; unclear: [string, number][] };
  bars: { part: string; staves: number; numbers: string[] }[];
  changes: Change[];
  sent: { id: string; sent: number; note: string }[];
  unsent: boolean;
};

// What can be missing from a bar, as the server names it, in the order a
// percussionist meets them.  One tap each: typing on a stand is the last resort.
export const MISSING: { what: string; label: string }[] = [
  { what: "roll", label: "Roll" },
  { what: "rehearsal-mark", label: "Rehearsal mark" },
  { what: "dynamic", label: "Dynamic" },
  { what: "articulation", label: "Accent or articulation" },
  { what: "grace-note", label: "Grace note" },
  { what: "tie-or-slur", label: "Tie or slur" },
  { what: "repeat", label: "Repeat" },
  { what: "text", label: "Words" },
  { what: "other", label: "Something else" },
];

export type BarState = "right" | "wrong" | "unclear" | "open";

/** What is known of one bar: vouched for, known wrong, unclear, or nothing said. */
export function barState(feedback: PieceFeedback, part: string, measure: number): { state: BarState; how: string } {
  const wrong = feedback.truth.wrong.find(([p, i]) => p === part && i === measure);
  if (wrong) return { state: "wrong", how: wrong[2] };
  if (feedback.truth.unclear.some(([p, i]) => p === part && i === measure)) return { state: "unclear", how: "" };
  const right = feedback.truth.right.find(([p, i]) => p === part && i === measure);
  return right ? { state: "right", how: right[2] } : { state: "open", how: "" };
}

// What a mark or a remark does to the bars, worked out here so that the screen
// changes as it is made; the server's answer replaces it once it is sent.  The
// rules are `sheeets.feedback.truth`'s: "unclear" stands over "wrong", and
// both over "right", however wide a stretch is marked.

const is = (part: string, measure: number) => ([p, i]: readonly [string, number, ...unknown[]]) => p === part && i === measure;

function said(feedback: PieceFeedback, part: string, measure: number): { wrong: boolean; unclear: boolean; marked: boolean } {
  const here = feedback.remarks.filter((r) => r.version_id === feedback.version_id && r.part === part && r.measure === measure);
  let marked = false;
  for (const mark of feedback.proofread) {
    if ((mark.part === null || mark.part === part) && (mark.first === null || (measure >= mark.first && measure <= (mark.last ?? mark.first)))) {
      marked = mark.state !== "not";
    }
  }
  return { wrong: here.some((r) => r.kind === "wrong"), unclear: here.some((r) => r.kind === "unclear"), marked };
}

/** One bar's state again from what is said of it.  What a doubt's answer or an
 *  earlier version says of it is not among that, and stays. */
function restated(feedback: PieceFeedback, part: string, measure: number): PieceFeedback {
  const at = is(part, measure);
  const now = said(feedback, part, measure);
  const { truth } = feedback;
  const other = { wrong: truth.wrong.find(at), unclear: truth.unclear.some(at), right: truth.right.find(at) };
  const wrong = now.wrong ? "remarked wrong" : other.wrong && other.wrong[2] !== "remarked wrong" ? other.wrong[2] : "";
  const right = now.marked ? "marked" : other.right && other.right[2] !== "marked" ? other.right[2] : "";
  const next = { right: truth.right.filter((b) => !at(b)), wrong: truth.wrong.filter((b) => !at(b)), unclear: truth.unclear.filter((b) => !at(b)) };
  if (now.unclear) next.unclear.push([part, measure]);
  else if (wrong) next.wrong.push([part, measure, wrong]);
  else if (right) next.right.push([part, measure, right]);
  return { ...feedback, truth: next };
}

/** The feedback with a stretch marked proofread, or not.  `part` null is every
 *  part, and no range the whole version. */
export function withMark(feedback: PieceFeedback, part: string | null, first: number | null, last: number | null, state: "proofread" | "not"): PieceFeedback {
  const proofread = [...feedback.proofread, { id: "", part, first, last, state, at: Date.now() / 1000 }];
  const covered = feedback.bars.filter((b) => part === null || b.part === part).flatMap((b) =>
    b.numbers.map((_, i) => i).filter((i) => first === null || (i >= first && i <= (last ?? first))).map((i): [string, number] => [b.part, i]));
  const key = (b: readonly [string, number, ...unknown[]]) => `${b[1]} ${b[0]}`;
  const here = new Set(covered.map(key));
  const held = new Set([...feedback.truth.wrong, ...feedback.truth.unclear].map(key));
  const right = state === "not"
    ? feedback.truth.right.filter((b) => !(here.has(key(b)) && b[2] === "marked"))
    : [...feedback.truth.right.filter((b) => !here.has(key(b))),
       ...covered.filter((b) => !held.has(key(b))).map(([p, i]): [string, number, string] => [p, i, "marked"])];
  return { ...feedback, proofread, unsent: true, truth: { ...feedback.truth, right } };
}

/** The feedback with a remark made. */
export function withRemark(feedback: PieceFeedback, remark: Partial<Remark> & Pick<Remark, "id" | "kind">): PieceFeedback {
  const whole: Remark = { version_id: feedback.version_id ?? "", what: "", text: "", part: null, staff: null, measure: null,
    number: null, page: null, x: null, y: null, at: Date.now() / 1000, ...remark };
  const next = { ...feedback, unsent: true, remarks: [...feedback.remarks, whole] };
  return whole.part !== null && whole.measure !== null ? restated(next, whole.part, whole.measure) : next;
}

/** The feedback with a remark taken back. */
export function withoutRemark(feedback: PieceFeedback, id: string): PieceFeedback {
  const gone = feedback.remarks.find((r) => r.id === id);
  const next = { ...feedback, unsent: true, remarks: feedback.remarks.filter((r) => r.id !== id) };
  return gone && gone.part !== null && gone.measure !== null && gone.version_id === feedback.version_id
    ? restated(next, gone.part, gone.measure) : next;
}

const HOW: Record<string, string> = {
  marked: "You marked this bar as what the page prints.",
  changed: "You corrected this bar, so it counts as what the page prints.",
  taken: "You chose this bar from a suggestion, so it counts as what the page prints.",
  verdict: "You answered a doubt on this bar: the file is right.",
  "remarked wrong": "You said this bar is wrong. It is still to fix.",
  "doubt answered wrong": "You answered a doubt on this bar: the file is wrong. It is still to fix.",
  "doubt answered suggestion": "You answered a doubt on this bar: the suggestion is right. It is still to put in.",
};

/** The sentence under a selected bar. */
export function barSentence(state: BarState, how: string): string {
  if (state === "open") return "Nothing has been said about this bar.";
  if (state === "unclear") return "You said the page itself does not settle this bar. It is left out of every count.";
  return HOW[how] ?? (state === "right" ? "This bar counts as what the page prints." : "This bar is marked wrong.");
}

/**
 * The state of a whole column of the score (one bar through every part), for
 * tinting the reading: wrong if any part is, right only when every part is.
 */
export function columnState(feedback: PieceFeedback, measure: number): BarState {
  const states = feedback.bars.filter((b) => measure < b.numbers.length)
    .map((b) => barState(feedback, b.part, measure).state);
  if (!states.length) return "open";
  if (states.includes("wrong")) return "wrong";
  if (states.includes("unclear")) return "unclear";
  return states.every((s) => s === "right") ? "right" : "open";
}

/** "12 of 40 bars proofread", and how many are known wrong. */
export function progress(feedback: PieceFeedback): { right: number; wrong: number; total: number; label: string } {
  const total = feedback.bars.reduce((sum, b) => sum + b.numbers.length, 0);
  const right = feedback.truth.right.length, wrong = feedback.truth.wrong.length;
  const label = `${right} of ${total} ${total === 1 ? "bar" : "bars"} proofread`
    + (wrong ? `, ${wrong} marked wrong` : "");
  return { right, wrong, total, label };
}

/**
 * The bars "everything up to here is right" covers: back from the chosen bar
 * to the bar after the last one already vouched for, so one tap at the end
 * of a line marks the line.  Bars called wrong on the way are inside the
 * range and stay wrong (the server keeps them out of the truth).
 */
export function rangeUpTo(feedback: PieceFeedback, part: string, measure: number): { first: number; last: number } {
  let first = measure;
  while (first > 0 && barState(feedback, part, first - 1).state !== "right") first--;
  return { first, last: measure };
}

/** Where each bar is on the scan: by part and bar, the page and the box as
 *  fractions of it.  Empty where the reading does not say. */
export type ScanBoxes = Record<string, Record<string, [number, number, number, number, number]>>;

/** The place on the scan of the bars from `first` to `last`: the part's own,
 *  or where only another part's is known, that one's. */
export function onScan(boxes: ScanBoxes, part: string, first: number, last = first): { page: number; box: [number, number, number, number] } | null {
  for (const bars of [boxes[part], ...Object.values(boxes)]) {
    let found: [number, number, number, number, number] | null = null;
    for (let bar = first; bars && bar <= last; bar++) {
      const b = bars[bar];
      if (!b) continue;
      if (!found) found = [...b];
      else if (b[0] === found[0] && b[2] < found[4] && found[2] < b[4]) found = [found[0], Math.min(found[1], b[1]), Math.min(found[2], b[2]), Math.max(found[3], b[3]), Math.max(found[4], b[4])];
    }
    if (found) return { page: found[0], box: [found[1], found[2], found[3], found[4]] };
  }
  return null;
}

/** Which part a staff of a drawn measure belongs to, counted from the top. */
export function partOfStaff(bars: PieceFeedback["bars"], staffIndex: number): string | null {
  let seen = 0;
  for (const bar of bars) {
    seen += Math.max(1, bar.staves);
    if (staffIndex < seen) return bar.part;
  }
  return bars.length ? bars[bars.length - 1].part : null;
}

/** One remark as a line: where, and what. */
export function remarkLine(remark: Remark): { where: string; what: string } {
  const where = remark.measure !== null ? `Bar ${remark.number || remark.measure + 1}`
    : remark.page !== null ? `Scan page ${remark.page}` : "The whole piece";
  const missing = MISSING.find((m) => m.what === remark.what)?.label.toLowerCase();
  const what = remark.kind === "wrong" ? "Wrong"
    : remark.kind === "missing" ? `Missing: ${missing ?? "something"}`
    : remark.kind === "unclear" ? "The page is unclear" : "Note";
  return { where, what: remark.text ? `${what}. ${remark.text}` : what };
}

const WHAT: Record<string, string> = {
  notes: "notes", rests: "rests", noteheads: "notehead shapes", rolls: "rolls",
  frame: "clef, key or time", "grace-notes": "grace notes", bar: "",
};

/** One changed bar as a line for the list of what was corrected. */
export function changeLine(change: Change): string {
  if (change.old === null) return `Bar ${change.new_number} put in`;
  if (change.new === null) return `Bar ${change.old_number} taken out`;
  const what = change.what.map((w) => WHAT[w] ?? w).filter(Boolean).join(", ");
  return `Bar ${change.new_number}: ${what} changed`;
}

/** What the send panel says about where a piece's feedback stands. */
export function sendState(feedback: PieceFeedback): { label: string; tone: "neutral" | "good" | "caution"; action: string } {
  if (!feedback.sent.length) return { label: "Not sent. Nothing about this piece has left your library.", tone: "neutral", action: "Send to the developers" };
  if (feedback.unsent) return { label: "Changed since it was sent. The developers have the earlier state.", tone: "caution", action: "Send again" };
  return { label: "Sent. The developers have this piece as it is now.", tone: "good", action: "Send again" };
}

// The answers on a doubt.  Right and Wrong were all there was; a doubt that
// offers another reading can now be answered "the suggestion is right", and
// any doubt "the page is unclear".
export type Answer = "right" | "wrong" | "suggestion" | "unclear";

export function answers(doubt: Doubt): { state: Answer; label: string; title: string }[] {
  const out: { state: Answer; label: string; title: string }[] = [];
  if (doubt.suggestions.length && !doubt.resolved) {
    out.push({ state: "suggestion", label: "Suggestion is right",
      title: "The file is wrong here and what the doubt suggests is what the page prints." });
  }
  out.push({ state: "unclear", label: "Page is unclear",
    title: "The page itself does not settle it: smudged, cut off or ambiguous. Left out of every count." });
  return out;
}

/** Whether an answer counts as looked at (anything but open). */
export function answered(state: string): boolean { return state !== "open"; }
