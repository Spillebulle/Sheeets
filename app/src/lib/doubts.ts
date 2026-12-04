// The doubts a reading carries, in plain words.  The kinds are those on
// tests/doubt_kinds.json, which a Python test holds against everything the
// source makes; each gets one sentence for the owner.

export type Doubt = {
  index: number; kind: string; detail: string; page: number | null; part: string | null;
  staff: number | null; measure: number | null; number: string | null;
  suggestions: string[]; resolved: string;
  // right: the reading is what the page prints.  wrong: it is not, and it is
  // still to fix.  taken: what the doubt offered was put in the file.
  // suggestion: the file is wrong and what the doubt suggests is what the page
  // prints.  unclear: the page itself does not settle it.
  state: "open" | "right" | "wrong" | "suggestion" | "unclear" | "taken";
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
  // Which instrument a text means: the words, and the keys of those it may be
  // (`lib/percussion.ts`), the likeliest first.  `written`: they are in the file.
  text?: string | null; instruments?: string[] | null; written?: boolean | null;
};

export const KINDS: Record<string, string> = {
  "bar-length": "This bar does not add up to its time signature.",
  "readings-disagree": "Two readings of the page differ in this bar.",
  "rest-and-notes": "A whole-bar rest sits beside written notes.",
  "voice-rests-alone": "One voice rests the whole bar while another plays.",
  "signature-flicker": "A key or clef changes for one line and changes back.",
  "instrument": "It is not certain which instrument is played from here.",
  "key-change-late": "A new key appears at the start of a line with no change read before it.",
  "parts-changed": "This page has a different number of parts from the others.",
  "page-failed": "Nothing could be read from this page.",
  "structural-repair": "Something that is not music was fixed so the file opens.",
  "metre": "The time signature was corrected to what its bars add up to.",
  "bar-count": "The bar numbers printed on the page say a different number of bars.",
  "rehearsal-marks": "Rehearsal letters on the page: check where they were put.",
  "text": "Words in the file that nothing checked.",
  "staff-text": "Words printed above and below the staff: tempo, how to play, which instrument.",
  "one-instrument": "One staff per line was read as several parts.",
  "drum-notation": "This percussion page was read again for drum notation.",
  "engines-differ": "The two engines read this bar differently.",
  "noteheads-from-second-engine": "Notehead shapes were taken from the second engine.",
  "noteheads-as-printed": "Noteheads in this bar were written in the shapes the page prints.",
  "notehead-differs": "The page prints a different notehead shape here from the one in the file.",
  "printed-signature": "The page prints a different time or key signature here from the one in the file.",
  "detections-differ": "What the first engine saw printed in this bar is not what it wrote.",
  "split-bar": "These bars look like one printed bar cut in pieces.",
  "cut-off-line": "A line at the edge of the image is cut off and may belong to another system.",
  "missing-bars": "The first engine saw more bars on this page than it wrote.",
  "engines-write-differently": "The two engines read the same notes here and wrote them under different clefs.",
  "second-engine-wrote": "The second engine wrote this file, because the first one split the parts differently on each page.",
  "written-as-printed": "The page prints something here that is not in the file.",
  "rhythm-as-printed": "The note heads and beams the first engine saw spell another rhythm for this bar than its file has.",
  "roll-not-written": "The page marks rolls here that are not in the file.",
  "rest-count-unread": "The page prints a rest of several bars here and the file has one bar or none.",
  "rest-count-differs": "The number printed over this rest is not the length it has in the file.",
  "front-matter": "The title, the names or a movement's heading: what was read, and where it was put.",
  "octave-clef": "This staff has a clef with an 8 or a 15 on it, and the first engine can take one for the other.",
  "repeat-signs": "Bars printed as a repeat sign were written out as the bar before them.",
  "repeat-sign-unread": "This bar is empty in the file and may be a repeat sign.",
  "two-bar-repeat": "A two-bar repeat sign was written as one bar.",
  "multi-bar-repeat": "The page prints one sign for several bars played again; they are not written out.",
  "drawing-differs": "The page's own drawing has something else in this bar than the file.",
  "head-not-read": "The page draws more notes in this bar than were read.",
  "repeat-sign-in-notes": "A repeat sign was seen among this bar's notes: it may print a beat repeat.",
  "bar-put-in": "This bar was missing from the first engine's file and was put in from the second engine.",
  "not-checked": "The second engine did not check these bars.",
  "second-reading-differs": "The page was read twice, and the two readings differ in this bar.",
  "one-line-staff": "Staves here are printed on one line. They were read with four lines drawn round them.",
};

export function groupLabel(kind: string): string {
  return KINDS[kind] ?? "Something to check.";
}

/**
 * What a row says of its doubt.  One kind covers everything set to what the
 * page prints (a key, a clef, a rest's length, a fermata, a double barline),
 * and the reading names the one it was: that is said, so a list of forty such
 * rows is not forty times the same line.  With nothing done the kind says so.
 */
export function sentence(doubt: Pick<Doubt, "kind" | "resolved">): string {
  return doubt.kind === "written-as-printed" && doubt.resolved
    ? `Changed to what the page prints: ${doubt.resolved}.` : groupLabel(doubt.kind);
}

// What a doubt can offer to put in the file, as the server names it (OFFERS in
// server/app.py): the button, what pressing it does, and what the row says
// once it is done.  Each is one press and makes a new version.
const KEPT = "The reading as it was is kept as an earlier version.";
export const OFFERS: Record<string, { label: string; title: string; done: string }> = {
  "second-engine-bar": {
    done: "the second engine's bar was put in the file",
    label: "Use the other engine's bar",
    title: `Put the second engine's reading of this bar in the file. ${KEPT}`,
  },
  "second-reading-bar": {
    done: "the other reading of the bar was put in the file",
    label: "Use the other reading",
    title: `Put the bar as it was read the second time in the file. ${KEPT}`,
  },
  "rhythm-as-printed": {
    done: "the rhythm as printed was put in the file",
    label: "Use the rhythm as printed",
    title: `Write this bar's notes at the times its note heads and beams spell on the page. ${KEPT}`,
  },
  "put-bar-in": {
    done: "the bar was put in",
    label: "Put this bar in",
    title: `Put the bar the second engine read into the file here. The bars after it are renumbered. ${KEPT}`,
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
};

const DONE: Record<string, string> = {
  "instrument": "Instrument chosen",
  "engines-differ": "Other bar used",
  "second-reading-differs": "Other reading used",
  "rhythm-as-printed": "Printed rhythm used",
  "missing-bars": "Bar put in",
  "bar-put-in": "Bar taken out",
  "repeat-sign-unread": "Bar before repeated",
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
  const open = version.doubts.filter((d) => d.state === "open").length;
  // A suggestion called right is a bar still to fix, as a wrong one is.
  const wrong = version.doubts.filter((d) => d.state === "wrong" || d.state === "suggestion").length;
  const warned = version.warnings.length > 0 || ((checker !== undefined || !!twice) && compared === 0);
  const unchecked = `${open} ${open === 1 ? "doubt" : "doubts"} not checked`;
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
