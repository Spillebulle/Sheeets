// The doubts a reading carries, in plain words.  The kinds are those on
// tests/doubt_kinds.json, which a Python test holds against everything the
// source makes; each gets one sentence for the owner.

export type Doubt = {
  index: number; kind: string; detail: string; page: number | null; part: string | null;
  staff: number | null; measure: number | null; number: string | null;
  suggestions: string[]; resolved: string;
  // One doubt about many bars for one cause: all of them, `measure` the first
  // (`barsOf`).  `heads`: the notes it means, [bar, pitch, onset in quarters];
  // `shape`: the notehead the original prints there, where that was told.
  // `repeats`: bars under a repeat sign that stand for its own, right when it is,
  // with no question of their own.
  bars?: number[] | null; repeats?: number[] | null; heads?: [number, string, number][] | null; shape?: string | null;
  // right: the reading is what the page prints.  wrong: it is not, and it is
  // still to fix.  taken: what the doubt offered was put in the file.
  // suggestion: the file is wrong and what the doubt suggests is what the page
  // prints.  unclear: the page itself does not settle it (no longer offered,
  // still shown where it was given).  corrected: the reading was wrong and the
  // owner has since rewritten the bar as the original prints it.
  state: "open" | "right" | "wrong" | "suggestion" | "unclear" | "taken" | "corrected";
  // "edit": raised by an edit (a bar left not adding up), not by the reading.
  from?: string | null;
  // Texts the doubt left out for want of a bar, which can be written at a bar
  // the owner picks (`take` with the bar); empty or absent: none.
  write?: string[] | null;
  can_take?: boolean;
  // Which offer can be taken (OFFERS below); null: none.  A server from
  // before the offers had names sends can_take alone.
  take?: string | null;
  confidence?: number | null;
  // true: the first engine, reading the page again another way, read this bar
  // differently.  false: the same.  null or absent: it was not read again.
  reread_differs?: boolean | null;
  // How many of the second engine's other readings of the page hold exactly
  // this file's bar.  null or absent: not looked at.
  checker_agrees?: number | null;
  // Where the doubt stands in the order to read them in, 0 first, as the
  // server worked it out (sheeets.review.order).  Absent from a server from
  // before there was one order.
  rank?: number | null;
  // What a person calls it by, 1 first ("doubt 5"), the same however it is answered.
  no?: number | null;
  // The bar to go to: its own, or the first bar of the scan page it is about.
  at?: number | null;
  // Which instrument a text means: the words, and the keys of those it may be
  // (`lib/percussion.ts`), the likeliest first.  `written`: they are in the file.
  text?: string | null; instruments?: string[] | null; written?: boolean | null;
  /** A bar of which other instruments were left out of this piece: another reading of it is offered without them too. */
  others?: boolean;
};

export const KINDS: Record<string, string> = {
  "bar-length": "This bar does not add up to its time signature.",
  "readings-disagree": "Two readings of this bar differ.",
  "rest-and-notes": "Notes and a whole-bar rest at the same time.",
  "voice-rests-alone": "A whole-bar rest beside another voice's notes.",
  "signature-flicker": "A key or clef changes for one line and changes back.",
  "instrument": "Which instrument is played from here?",
  "key-change-late": "A new key appears at the start of a line with no change read before it.",
  "parts-changed": "This page has a different number of parts from the others.",
  "several-parts": "The original holds several printed parts.",
  "sheet-cut": "One sheet of the original holds more than one printed page.",
  "page-failed": "No music was read from this page.",
  "structural-repair": "The reading was repaired so that it opens.",
  "metre": "The time signature was corrected to what its bars add up to.",
  "bar-count": "The bars do not fit the bar numbers printed on the original.",
  "rehearsal-marks": "Rehearsal letters on the original: check where they were put.",
  "text": "Words in the reading that nothing has checked.",
  "staff-text": "Words printed above and below the staff: tempo, how to play, which instrument.",
  "one-instrument": "One staff per line was read as several parts.",
  "drum-notation": "This percussion page was read again for drum notation.",
  "engines-differ": "Two programs read this bar differently.",
  "noteheads-from-second-engine": "Notehead shapes were taken from another reading.",
  "noteheads-as-printed": "Noteheads were set to the shape on the original.",
  "notehead-differs": "The original may print another notehead shape here.",
  "printed-signature": "The original may print another time or key signature here.",
  "detections-differ": "Something seen on the original in this bar is not in the reading.",
  "split-bar": "These bars may be one bar on the original.",
  "cut-off-line": "A line at the edge of the picture is cut off.",
  "missing-bars": "Bars on the original may be missing from the reading.",
  "engines-write-differently": "Two readings have different clefs here.",
  "second-engine-wrote": "This whole reading comes from another reader than usual.",
  "written-as-printed": "The original prints something here that is not in the reading.",
  "rhythm-as-printed": "The original may print another rhythm here.",
  "accidental-unexplained": "A sharp, flat or natural in this bar may be wrong.",
  "roll-not-written": "The original marks rolls here that are not in the reading.",
  "rest-count-unread": "A long rest is too short in the reading.",
  "rest-count-differs": "Is this rest the right length?",
  "front-matter": "A title, a name or a heading.",
  "octave-clef": "Is the small number at this clef right?",
  "part-begins-later": "The first page of this part is not in the original you added.",
  "octave-line-unsure": "Should these notes sound an octave away from where they are written?",
  "repeat-signs": "Bars printed as a repeat sign were written out as the bar before them.",
  "repeat-sign-unread": "This bar is empty in the reading and may be a repeat sign.",
  "two-bar-repeat": "A two-bar repeat sign was written as one bar.",
  "multi-bar-repeat": "The original prints one sign for several bars played again; they are not written out.",
  "drawing-differs": "This bar differs from the original.",
  "head-not-read": "Notes on the original are missing from the reading.",
  "repeat-sign-in-notes": "There may be a repeat sign among these notes.",
  "bar-put-in": "This bar was put in: only one reading had it.",
  "not-checked": "These bars were only read once.",
  "second-reading-differs": "Two readings of this bar differ.",
  "one-line-staff": "These staves have one line instead of five.",
  "recorded": "A bar of a recorded take could be written two ways.",
  "playing-order": "Where the music goes back or on: a sign or words are missing or unsure.",
  "nothing-read": "Nothing was read in these bars.",
  "left-out": "Something here stood with an instrument that is not in this piece.",
  "not-decided": "Are these notes yours to play?",
};

export function groupLabel(kind: string): string {
  return KINDS[kind] ?? "Something to check.";
}

// What a doubt can offer to put in the file, as the server names it (OFFERS in
// server/app.py): the button, what pressing it does, and what the row says
// once it is done.  Each is one press and makes a new version.
const KEPT = "The reading as it was is kept as an earlier version.";
export const OFFERS: Record<string, { label: string; title: string; done: string }> = {
  "second-engine-bar": {
    done: "the second engine's bar was taken",
    label: "Use the other engine's bar",
    title: `Take the second engine's reading of this bar. ${KEPT}`,
  },
  "second-reading-bar": {
    done: "the other reading of the bar was taken",
    label: "Use the other reading",
    title: `Take the bar as it was read the second time. ${KEPT}`,
  },
  "rhythm-as-printed": {
    done: "the rhythm as printed was written in",
    label: "Use the rhythm as printed",
    title: `Write this bar's notes at the times its note heads and beams spell on the original. ${KEPT}`,
  },
  "put-bar-in": {
    done: "the bar was put in",
    label: "Put this bar in",
    title: `Put the bar the second engine read in here. The bars after it are renumbered. ${KEPT}`,
  },
  "take-bar-out": {
    done: "the bar was taken out",
    label: "Take this bar out",
    title: `Take out the bar that was put in from the second engine. The bars after it are renumbered. ${KEPT}`,
  },
  "repeat-previous-bar": {
    done: "the bar before was written again",
    label: "Repeat the bar before",
    title: `Write this empty bar out as the bar before it, as a repeat sign means. ${KEPT}`,
  },
  "heads-as-printed": {
    done: "the printed notehead was written",
    label: "Write the printed notehead",
    title: `Give these notes the head the original prints, in every bar this is about. ${KEPT}`,
  },
  "recorded-otherwise": {
    done: "the bar was written the other way",
    label: "Write it the other way",
    title: `Write this bar of the take the other way it could be heard. The take as it was written is kept as an earlier version.`,
  },
};

const DONE: Record<string, string> = {
  "instrument": "Instrument chosen",
  "engines-differ": "Other bar used",
  "second-reading-differs": "Other reading used",
  "rhythm-as-printed": "Printed rhythm used",
  "missing-bars": "Bar put in",
  "bar-put-in": "Bar taken out",
  "repeat-sign-unread": "Bar before repeated",
  "staff-text": "Written at the bar chosen",
  "playing-order": "Written in",
  "recorded": "Written the other way",
  "notehead-differs": "Printed notehead written",
};

/** The offer to show a button for; null when there is none or it was taken. */
export function offer(doubt: Doubt): { label: string; title: string; done: string } | null {
  if (!doubt.can_take || doubt.state === "taken") return null;
  return OFFERS[doubt.take ?? "second-engine-bar"] ?? null;
}

/** What a doubt whose offer was taken says in place of Right and Wrong. */
export function taken(doubt: Doubt): string | null {
  return doubt.state === "taken" ? DONE[doubt.kind] ?? "Suggestion used" : null;
}

/** Bars changed since the reading (the server's `changes`, by their place in
 *  the version shown): whether any of `first` to `last` of `part` is one.
 *  `part` null is any part. */
export function changedSince(changes: { part: string; new: number | null }[] | undefined, part: string | null, first: number, last = first): boolean {
  return !!changes?.some((c) => c.new !== null && c.new >= first && c.new <= last && (part === null || c.part === part));
}

/**
 * Whether the owner has corrected a doubt's bar since the doubt was raised,
 * so that "I have corrected the reading" can be offered: its bar differs
 * from the reading it came with.  A doubt an edit raised (a bar left not
 * adding up) was raised on a bar already changed, and is not one; nor is a
 * doubt whose offer was taken (the bar changed because of it).
 */
export function correctedSince(doubt: Doubt, changes: { part: string; new: number | null }[] | undefined): boolean {
  if (doubt.measure === null || doubt.from === "edit" || doubt.state === "taken") return false;
  return barsOf(doubt).some((b) => changedSince(changes, doubt.part, b));
}

/** "#5", or nothing from a server that numbers none. */
export const numberOf = (doubt: Doubt): string => (doubt.no ? `#${doubt.no}` : "");

/** Every bar a doubt is about: none where it names none. */
export const barsOf = (doubt: Pick<Doubt, "measure" | "bars">): number[] => (doubt.bars?.length ? doubt.bars : doubt.measure === null || doubt.measure === undefined ? [] : [doubt.measure]);
/** The same with the bars that repeat them under a sign: what is marked as asked about on the page. */
export const askedOn = (doubt: Pick<Doubt, "measure" | "bars" | "repeats">): number[] => (doubt.repeats?.length ? [...barsOf(doubt), ...doubt.repeats] : barsOf(doubt));
/** "Bar 12", "Bar 12 and 3 more"; "" where it names none. */
export function barsSaid(doubt: Doubt): string {
  const more = barsOf(doubt).length - 1;
  return doubt.number ? `Bar ${doubt.number}${more > 0 ? ` and ${more} more` : ""}` : "";
}
/** What the reader says of it, without the bars it lists: they have other numbers once a bar was put in or taken out. */
export const detailOf = (doubt: Doubt): string => (doubt.bars?.length ? doubt.detail.replace(/\s*Bars: [\d, -]+\.\s*$/, "") : doubt.detail);

/** The bar to show for a doubt, its own or where its page begins. */
export const barOf = (doubt: Doubt): number | null => doubt.measure ?? doubt.at ?? null;

/** The doubts about bars `first` to `last` of `part`, in the order given: a
 *  doubt names its part, or none where it is about every part of the bar. */
export function doubtsOn(order: Doubt[], part: string, first: number, last = first): Doubt[] {
  return order.filter((d) => (d.part === null || d.part === part) && barsOf(d).some((b) => first <= b && b <= last));
}

export function target(doubt: Doubt): { scanPage: number | null; measureNumber: string | null } {
  return {
    scanPage: doubt.page ?? null,
    measureNumber: doubt.measure !== null && doubt.number ? doubt.number : null,
  };
}

export type VersionFacts = {
  doubts: Doubt[]; warnings: string[];
  readings: { bars_compared?: number; bars_agreed?: number; bars_unchecked?: number };
  provenance: Record<string, string | number>;
};

/**
 * The line at the top of Review.  It may never make a reading look surer than
 * it is: "checked by" only when the second engine compared bars, never "all
 * checked" for a reading with nothing listed, and warnings keep it cautionary.
 */
export function summary(version: VersionFacts): { badge: string; tone: "caution" | "good" | "neutral"; engines: string } {
  const engines = String(version.provenance.engines ?? "unknown engines");
  const [first, checker] = engines.split(", checked by ");
  const compared = version.readings?.bars_compared ?? 0;
  // Bars of a staff or page the second engine has no reading of: said beside
  // the count of those it compared, so "checked on 40 bars" is not the whole file.
  const unchecked_bars = version.readings?.bars_unchecked ?? 0;
  const left = unchecked_bars > 0
    ? `; ${unchecked_bars} ${unchecked_bars === 1 ? "bar" : "bars"} not checked by it` : "";
  const twice = /^(.+), read twice$/.exec(engines)?.[1];
  const said = twice ? (compared > 0 ? `Read twice by ${twice}` : `Read by ${twice}. No bar was read twice.`)
    : checker === undefined ? `Read by ${engines}.`
    : compared > 0 ? `Read by ${first}, checked by ${checker} on ${compared} bars${left}`
    : `Read by ${first}. Not checked by a second engine.`;
  // What the reading settled by itself is listed, and is not a question.
  const open = version.doubts.filter((d) => d.state === "open" && !d.resolved).length;
  // A suggestion called right is a bar still to fix, as a wrong one is.
  const wrong = version.doubts.filter((d) => d.state === "wrong" || d.state === "suggestion").length;
  const warned = version.warnings.length > 0 || ((checker !== undefined || !!twice) && compared === 0);
  const unchecked = `${open} ${open === 1 ? "doubt" : "doubts"} to check`;
  if (open && wrong) return { badge: `${unchecked}, ${wrong} marked wrong`, tone: "caution", engines: said };
  if (open) return { badge: unchecked, tone: "caution", engines: said };
  if (wrong) return { badge: `${wrong} marked wrong, to fix`, tone: "caution", engines: said };
  if (!version.doubts.length) return { badge: "No doubts listed", tone: warned ? "caution" : "neutral", engines: said };
  return { badge: "All doubts checked", tone: warned ? "caution" : "good", engines: said };
}

/**
 * The order to show doubts in.  The server decides it, in one place and over
 * every kind of doubt (`rank`, from sheeets.review.order; measured 2026-11-13
 * on 100 real piano systems: the first doubt shown was on a wrong bar 8 times
 * in 100 while the words and the notes on the file came first, 63 this way):
 * bars the page has and the file lacks, bars the first engine read two ways,
 * the other open bars least sure first, open doubts that name no bar, bars the
 * second engine half agrees with, and last the records of changes and the
 * words.  It is worked out when a version is asked for, so an old version is
 * shown the same way.
 *
 * What follows is the order from before, kept for a list that came with no
 * rank.  Only the engines-differ bars move, among their
 * own places: first those the first engine read differently when it read the
 * page a second time (measured on generated music and engraved percussion:
 * those are the wrong ones far more often), then least sure first by the first
 * engine's own confidence (measured on real piano and engraved percussion:
 * wrong bars rank first), then those with no number in bar order.  Within each of
 * the two groups, last come the bars that one of the second engine's own other
 * readings holds exactly as the file does (measured 2026-11-13, where the first
 * engine's second reading agreed with its first: the file was right on 30 of
 * 31 such bars of real piano and on all 79 on generated and engraved music).
 * It is an
 * order, never a filter; the indices the server knows them by are unchanged.
 */
export function reviewOrder(doubts: Doubt[]): Doubt[] {
  if (doubts.length && doubts.every((d) => typeof d.rank === "number")) {
    return [...doubts].sort((a, b) => (a.rank as number) - (b.rank as number) || a.index - b.index);
  }
  const moving =(d: Doubt) => d.kind === "engines-differ" && d.measure !== null;
  const sorted = doubts.filter(moving).sort((a, b) => {
    const ra = a.reread_differs === true && !a.resolved, rb = b.reread_differs === true && !b.resolved;
    if (ra !== rb) return ra ? -1 : 1;
    const wa = !!a.checker_agrees && !a.resolved, wb = !!b.checker_agrees && !b.resolved;
    if (wa !== wb) return wa ? 1 : -1;
    const ca = a.confidence ?? null, cb = b.confidence ?? null;
    if (ca !== null && cb !== null && ca !== cb) return ca - cb;
    if ((ca === null) !== (cb === null)) return ca === null ? 1 : -1;
    return (a.measure ?? 0) - (b.measure ?? 0);
  });
  let next = 0;
  return doubts.map((d) => (moving(d) ? sorted[next++] : d));
}
