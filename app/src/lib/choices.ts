// Choosing between the versions of a bar a doubt is about.  The server draws
// them (GET /api/versions/<id>/doubts/<n>/choices, server/choices.py); this
// file is what the screen does with them: which request a choice is, which
// doubt comes next, what a key means, and how the last choice is undone.
// Nothing here answers a doubt by itself: every answer is a person's tap on a
// bar they were shown.

import { barsOf, type Doubt } from "./doubts";

export type Choice = {
  id: string;                  // "file", or the offer's name (OFFERS in doubts.ts)
  label: string;
  doubt: number;               // the doubt whose offer this is (take is posted there)
  take: boolean;               // true: choosing it makes a new version
  answer: "right" | "suggestion" | "taken";
  svg: string;                 // the bar, engraved; "" where it could not be drawn
  note: string;                // why it cannot be taken, where it cannot
  differs: number;             // how many of its notes the other side lacks
};

export type Box = [number, number, number, number];   // left, top, right, bottom: fractions of the page

// One place a doubt is about (server/evidence.py): the part of the page to
// show and the very words in it, what the file has there (music, or words), and
// the second reading's version where it differs; `agree`: it has the same.
// `box` and `page` are null where the server knows no page for the bars
// (`evidence._bars`): nothing of the page is shown for it then.
export type Place = {
  label: string; page: number | null; box: Box | null; mark: Box | null;
  text: string | null; where?: string; svg: string;
  again: { svg: string; differs: number } | null; agree: boolean;
};

export type Look = {
  index: number;
  choices: Choice[];
  scan: { page: number; box: Box | null } | null;
  places?: Place[];            // absent from a server from before there were any
};

/** The places to show for a doubt: the server's, or the one bar it outlined. */
export function placesOf(look: Look | null): Place[] {
  if (look?.places?.length) return look.places;
  return look?.scan?.box ? [{ label: "", page: look.scan.page, box: look.scan.box, mark: null, text: null, svg: "", again: null, agree: false }] : [];
}

/** Whether a box is (nearly) the whole page: shown larger, and not outlined. */
export const wholePage = (box: Box) => (box[2] - box[0]) * (box[3] - box[1]) > 0.9;

/** What to outline on the scan for a doubt, on the page now shown. */
export function marksOn(look: Look | null, page: number): Box[] {
  return placesOf(look).flatMap((p) => (p.page === page && p.box && !(wholePage(p.box) && !p.mark) ? [p.mark ?? p.box] : []));
}

/** Whether the second reading is to be shown beside the cards: it differs, and no card is it. */
export function againBeside(look: Look | null, place: Place): boolean {
  return !!place.again && !look?.choices.some((c) => c.id === "second-reading-bar");
}

/** A box of the page as it stands within another, in fractions of that one. */
export function within(mark: Box, box: Box): Box {
  const w = box[2] - box[0] || 1, h = box[3] - box[1] || 1;
  return [(mark[0] - box[0]) / w, (mark[1] - box[1]) / h, (mark[2] - box[0]) / w, (mark[3] - box[1]) / h];
}

export type State = Doubt["state"];

/** What choosing a card asks of the server. */
export type Request =
  | { kind: "take"; doubt: number; offer: string }
  | { kind: "answer"; doubt: number; state: State };

/**
 * The request a chosen card is.  The file's own bar is the answer "right";
 * a candidate that can be taken is a take (on the doubt that offers it, which
 * may be another doubt on the same bar, naming the card: the first engine's
 * other reading is offered on doubts whose own offer it is not); one that can only be seen is the
 * answer "suggestion": the file is wrong and that bar is what the page prints.
 * Choosing the answer already given takes it back.
 */
export function request(choice: Choice, doubt: Doubt): Request {
  if (choice.take) return { kind: "take", doubt: choice.doubt, offer: choice.id };
  const state: State = choice.answer === "taken" ? "suggestion" : choice.answer;
  return { kind: "answer", doubt: doubt.index, state: doubt.state === state ? "open" : state };
}

/** Which card shows as chosen, from the doubt's state; null: none. */
export function chosen(look: Look | null, doubt: Doubt): string | null {
  if (!look) return null;
  if (doubt.state === "right") return look.choices.find((c) => c.answer === "right")?.id ?? null;
  if (doubt.state === "suggestion") return look.choices.find((c) => !c.take && c.answer === "suggestion")?.id ?? null;
  return null;
}

/** A doubt still to answer: open, and not a record of something already done. */
export function toAnswer(doubt: Doubt): boolean {
  return doubt.state === "open" && !doubt.resolved;
}

/**
 * The doubt to go to once `current` is answered: the next one still to answer
 * after it in the order shown, else the first still to answer before it, else
 * none (the list is done; the screen stays where it is).
 */
export function nextToAnswer(order: Doubt[], current: number): Doubt | null {
  const at = order.findIndex((d) => d.index === current);
  const rest = [...order.slice(at + 1), ...order.slice(0, Math.max(at, 0))];
  return rest.find((d) => d.index !== current && toAnswer(d)) ?? null;
}

/** The doubt before or after `current` in the order shown, whatever its state. */
export function neighbour(order: Doubt[], current: number | null, by: 1 | -1): Doubt | null {
  if (!order.length) return null;
  const at = order.findIndex((d) => d.index === current);
  if (at < 0) return order[0];
  return order[Math.min(Math.max(at + by, 0), order.length - 1)];
}

export type Key =
  | { do: "choose"; card: number }      // the n-th card, 0 first
  | { do: "right" } | { do: "wrong" } | { do: "corrected" }
  | { do: "move"; by: 1 | -1 }
  | { do: "undo" } | { do: "larger" } | { do: "close" };

/**
 * What a key means on the review screen.  With cards shown, 1 to 9 choose
 * one (1 is always the bar as the file has it: "Reading 1 is correct"); with
 * none, 1 is "Reading is correct".  0 or N is "Reading is wrong", C "I have
 * corrected the reading", the arrows move between doubts, Z undoes the last
 * choice, Enter opens the larger view.  (U, "the original is unclear", went
 * with its button: the owner's list of answers, 2026-12-08, has no such one.)
 */
export function keyMeaning(key: string, cards: number): Key | null {
  if (/^[1-9]$/.test(key)) {
    const card = Number(key) - 1;
    if (cards === 0) return card === 0 ? { do: "right" } : null;
    return card < cards ? { do: "choose", card } : null;
  }
  switch (key.length === 1 ? key.toLowerCase() : key) {
    case "0": case "n": return { do: "wrong" };
    case "c": return { do: "corrected" };
    case "z": return { do: "undo" };
    case "ArrowRight": case "ArrowDown": case "j": return { do: "move", by: 1 };
    case "ArrowLeft": case "ArrowUp": case "k": return { do: "move", by: -1 };
    case "Enter": return { do: "larger" };
    case "Escape": return { do: "close" };
    default: return null;
  }
}

// ---------------------------------------------------------------- undo

/**
 * A choice that was made, kept so that it can be taken back.  An answer is
 * undone by putting the state before it back; a take made a new version, and
 * is undone by making the version it was made from the current one again
 * (the version made is kept, as every version is; nothing is deleted).
 */
export type Done =
  | { kind: "answer"; version: string; doubt: number; before: State; after: State; where: string }
  | { kind: "take"; version: string; parent: string; doubt: number; where: string; what: string };

/**
 * Whether taking this offer leaves every other bar where it was, so that the
 * next doubt can be gone to while the new version is being made.  A bar put in
 * or taken out moves the bars after it and their numbers.
 */
export function staysPut(offer: string | null | undefined): boolean {
  return offer !== "put-bar-in" && offer !== "take-bar-out";
}

/** Two doubts about one bar: what is taken for one changes the other's. */
export function sameBar(a: Doubt, b: Doubt): boolean {
  return a.measure === null || b.measure === null || barsOf(a).some((m) => barsOf(b).includes(m));
}

/** The line shown for the last choice, beside its Undo. */
export function doneLine(done: Done): string {
  if (done.kind === "take") return `${done.where}: ${done.what}.`;
  const said: Record<string, string> = {
    right: "the reading is right", wrong: "marked wrong, to fix",
    suggestion: "the suggestion is right; the bar is still to fix",
    unclear: "the original is unclear", open: "answer taken back",
    corrected: "corrected in the reading",
  };
  return `${done.where}: ${said[done.after] ?? done.after}.`;
}

/**
 * Whether the last choice can be undone on the version now shown.  A choice
 * is undone only on the version it was made on (or, for a take, the version
 * it made): after the piece is read again or another version is chosen, what
 * it would put back is no longer there.
 */
export function canUndo(done: Done | undefined, version: string | undefined): boolean {
  return !!done && !!version && done.version === version;
}

// ------------------------------------------------------------ the list

const LACKING = new Set(["missing-bars", "bar-count", "page-failed", "rest-count-unread", "rest-count-differs"]);

/**
 * Whether a doubt is one of the bars that one of the second engine's own
 * other readings holds exactly as the file does (group 4 of
 * sheeets.review.order).  They come together in the list and the file is
 * usually right on them, so they can be gone through quickly; never all at once.
 */
export function checkerAgrees(doubt: Doubt): boolean {
  return !doubt.resolved && doubt.kind !== "text" && !LACKING.has(doubt.kind)
    && doubt.measure !== null && doubt.kind !== "not-checked" && !!doubt.checker_agrees;
}

/** A doubt that records something already done, or words: nothing to decide. */
export function isRecord(doubt: Doubt): boolean {
  return !!doubt.resolved || doubt.kind === "text";
}

export type Heading = { title: string; text: string };

/**
 * The headings in the list, by the index of the doubt each stands before:
 * one where the bars the second engine half agrees with begin, one where the
 * records begin.  Only where the order shown really has them together.
 */
export function headings(order: Doubt[]): Map<number, Heading> {
  const out = new Map<number, Heading>();
  const agree = order.filter(checkerAgrees);
  const first = order.findIndex(checkerAgrees);
  if (agree.length > 1 && first >= 0 && order.slice(first, first + agree.length).every(checkerAgrees)) {
    const left = agree.filter(toAnswer).length;
    out.set(agree[0].index, {
      title: `${agree.length} bars that are probably right`,
      text: "Two readings of these bars differ, but a third has them exactly as the reading does. Where that was "
        + "measured the reading was right on 118 of 121 such bars. Three were not, so each is still yours to look at."
        + (left ? ` ${left} to go.` : ""),
    });
  }
  const records = order.findIndex(isRecord);
  if (records > 0 && order.slice(records).every(isRecord)) {
    out.set(order[records].index, {
      title: order.length - records === 1 ? "1 record" : `${order.length - records} records`,
      text: "What the reading changed or noted by itself, each on the bar it touched. Nothing to answer "
        + "unless one looks wrong beside the original.",
    });
  }
  return out;
}

// ------------------------------------------------------- the bar on the scan

/**
 * How to show one box of a page picture in a frame: the frame's shape, and
 * where the whole page sits behind it.  `ratio` is the page's width over its
 * height.  Percentages, so it holds at any size.
 */
export function cropStyle(box: Box, ratio: number): { aspect: string; shape: string; width: string; left: string; top: string } {
  const [l, t, r, b] = box;
  const w = Math.max(r - l, 0.01), h = Math.max(b - t, 0.01);
  return {
    aspect: `${(w * ratio).toFixed(4)} / ${h.toFixed(4)}`,
    shape: (w * ratio / h).toFixed(4),       // the frame's width over its height
    width: `${(100 / w).toFixed(3)}%`,
    left: `${(-100 * l / w).toFixed(3)}%`,
    top: `${(-100 * t / h).toFixed(3)}%`,
  };
}

/** What the coloured notes and rests of a card are; "" where none is marked. */
export function differsLine(count: number): string {
  return count > 0 ? `${count} coloured: the other reading has ${count === 1 ? "it" : "them"} differently, or not at all` : "";
}

/** An engraved bar's width over its height, from its `viewBox`; null where it
 *  has none.  Verovio's excerpts are cut tight round the music, so the paper
 *  drawn behind one can be its own size (`Music.svelte`). */
export function musicRatio(svg: string): number | null {
  const box = /<svg\b[^>]*\bviewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)\s*"/.exec(svg);
  const w = box ? Number(box[1]) : 0, h = box ? Number(box[2]) : 0;
  return w > 0 && h > 0 ? w / h : null;
}
