// What a doubt is about, said to the person who has the page in front of them:
// one line for the list (`title`), what to look at (`text`), and the question
// the answers are to (`ask`).  The owner, 2026-12-04: "sometimes they are
// completely incoherent and I can't figure out what it's actually doubting".
//
// The reading's own words (`doubt.detail`) are written for whoever mends the
// reader: notes as "Bb4@0+1.33333", engines by name, lengths as fractions of a
// whole note.  They are kept, folded away.  What is said here is taken out of
// them where their shape is known; where it is not, the kind's own plain
// sentences stand, which hold whatever the numbers were.

import { KINDS, type Doubt } from "./doubts";

export type About = { title: string; text: string; ask: string };
type Said = Partial<About>;
type Asked = Pick<Doubt, "kind" | "detail" | "resolved" | "suggestions"> & Partial<Pick<Doubt, "bars" | "heads" | "shape" | "others">>;

const MATCHES = "Does the reading match the original here?";

const many = (n: number | string, one: string, more = `${one}s`) => `${n} ${Number(n) === 1 ? one : more}`;
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const stop = (text: string) => (/[.!?…]$/.test(text) ? text : `${text}.`);
const list = (items: string[]) => items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
const join = (...parts: string[]) => parts.filter(Boolean).join(" ");
/** The engine's words in the two names: a doubt written before them says "the page" and "the file". */
const renamed = (text: string) => text.replace(/\bthe page\b/g, "the original").replace(/\bthe file\b/g, "the reading");
/** The words the reading quoted: 'one', "two". */
const quoted = (text: string) => [...text.matchAll(/(?<!\w)(?:'((?:[^']|'(?=\w))+)'|"([^"]+)")/g)].map((m) => m[1] ?? m[2]);
const inQuotes = (words: string[]) => words.length > 4
  ? `${words.slice(0, 4).map((w) => `“${w}”`).join(", ")} and ${words.length - 4} more` : list(words.map((w) => `“${w}”`));

const CLEFS: Record<string, string> = {
  "G 2": "the treble clef", "F 4": "the bass clef", "C 3": "the alto clef", "C 4": "the tenor clef",
  "F 3": "the baritone clef", "percussion": "the percussion clef", "percussion 2": "the percussion clef",
};
const clefSaid = (name: string) => CLEFS[name] ?? `the clef ${name}`;
export function keySaid(fifths: string): string {
  const n = Number(fifths);
  if (!Number.isInteger(n)) return fifths;
  return n === 0 ? "no sharps or flats" : many(Math.abs(n), n > 0 ? "sharp" : "flat");
}

const number = (fraction: string) => { const [a, b = "1"] = fraction.split("/"); return Number(a) / Number(b); };
/** A fraction of a whole note, in quarter notes; "" where that is no round number. */
function quarters(fraction: string): string {
  const q = 4 * number(fraction), whole = Math.floor(q);
  const part = ({ 0: "", 0.25: "¼", 0.5: "½", 0.75: "¾" } as Record<number, string>)[q - whole];
  return part === undefined ? "" : `${whole || (part ? "" : 0)}${part} ${q > 0 && q <= 1 ? "quarter note" : "quarter notes"}`;
}

type Note = { pitch: string; at: string; long: string };
const notesOf = (text: string): Note[] => [...text.matchAll(/([A-G][#b]*-?\d)@([\d.]+)\+([\d.]+)/g)]
  .map((m) => ({ pitch: m[1], at: m[2], long: m[3] }));

/** How two readings of a bar differ, given the notes each has and the other
 *  has not; "" where there is nothing to tell it by. */
export function difference(mine: string, theirs: string, other = "the second reading"): string {
  const a = notesOf(mine), b = notesOf(theirs);
  if (!a.length && !b.length) return "";
  if (a.length !== b.length) {
    const more = Math.abs(a.length - b.length);
    return a.length > b.length ? `The reading has ${many(more, "note")} more than ${other}.` : `${capital(other)} has ${many(more, "note")} more.`;
  }
  const same = (of: (n: Note) => string) => a.map(of).sort().join(" ") === b.map(of).sort().join(" ");
  if (same((n) => n.pitch)) {
    if (same((n) => `${n.at} ${n.long}`)) return "The notes are the same, with another notehead.";
    return same((n) => n.at) ? "The pitches are the same and the note lengths differ." : "The pitches are the same and the rhythm differs.";
  }
  return same((n) => `${n.at} ${n.long}`) ? `The rhythm is the same and the pitch of ${many(a.length, "note")} differs.` : "Both pitches and rhythm differ.";
}

const ACCIDENTAL = /^at beat ([\d.]+) the note sounds (.+?) by the signs drawn and the (?:file|reading) has it (.+)$/;
const VALUE: Record<string, string> = { "16th": "sixteenth", "32nd": "thirty-second", "64th": "sixty-fourth" };
const value = (name: string) => VALUE[name] ?? name;
const values = (text: string) => list(text.split(", ").map((one) => {
  const m = /^(\d+) (.+)$/.exec(one.trim());
  return m ? many(m[1], `${value(m[2])} note`) : one;
}));

/** One difference between the page's own drawing and the file. */
function drawn(one: string): string {
  let m = /^the (?:page|original) draws (\d+) head\(s\) in this bar and the (?:file|reading) has (\d+) note\(s\)$/.exec(one);
  if (m) return `the original has ${many(m[1], "note")} in this bar and the reading has ${m[2]}`;
  m = /^the (?:page|original) draws (\d+) rest\(s\) in this bar and the (?:file|reading) has (\d+)$/.exec(one);
  if (m) return `the original has ${many(m[1], "rest")} in this bar and the reading has ${m[2]}`;
  m = /^the (?:page|original) draws (\d+) small head\(s\) in this bar and the (?:file|reading) has (\d+) grace note\(s\)$/.exec(one);
  if (m) return `the original has ${many(m[1], "grace note")} in this bar and the reading has ${m[2]}`;
  m = ACCIDENTAL.exec(one);
  if (m) return `the note at beat ${m[1]} is ${m[2]} on the original and ${m[3]} in the reading`;
  return one.replace("head(s) on one stem", "notes on one stem").replace("a head is drawn", "the original has a note")
    .replace(/(\d+) step\(s\)/g, (_all, n) => many(n, "place on the staff", "places on the staff"))
    .replace(/(no|\d+) stroke\(s\) of a roll/g, (_all, n) => (n === "no" ? "no roll strokes" : many(n, "roll stroke")))
    .replace(/the (?:page|original) draws/g, "the original has").replace(/(\w+)\(s\)/g, "$1s")
    .replace(/\b(16th|32nd|64th)\b/g, (name) => value(name))
    // A detail written before the two names were set says "the page" and "the file".
    .replace(/\bthe page\b/g, "the original").replace(/\bthe file\b/g, "the reading");
}
/** Every difference the check against the page's own drawing found, as a sentence. */
function drawnAll(detail: string): string {
  const m = /(?:drawing differs from the (?:file|reading)|and the (?:file|reading) has another): (.+)$/s.exec(detail);
  return m ? capital(stop(m[1].split("; ").map(drawn).join("; "))) : "";
}

const TWICE = "The original was read twice, and the two readings of this bar are not the same.";

/** A bar two readings have differently, or only one of them has. */
function differing(d: string, other: string): Said {
  const rests = /this file has (a bar's rest|(\d+) bars of rest) here where the reading at \S+ has (no bar at all|(\d+) bars of rest|a bar's rest)/.exec(d);
  if (rests) return {
    title: "Is this rest the right length?",
    text: `The reading has ${rests[2] ? `a rest of ${many(rests[2], "bar")}` : "one bar of rest"} here, and ${other} has ${rests[4] ? many(rests[4], "bar") : rests[3] === "no bar at all" ? "none" : "one"}.`,
  };
  if (/has no bar here at all/.test(d)) return {
    title: "Only one of the two readings has this bar.",
    text: `The reading has a bar here and ${other} has none.`, ask: "Is this bar on the original?",
  };
  const more = /(?:has|found) (\d+) (?:more )?bar\(s\)/.exec(d);
  if (more) return {
    title: `${capital(many(more[1], "bar"))} may be missing from the reading.`,
    text: `${capital(other)} has ${many(more[1], "bar")} ${/just before/.test(d) ? "just before this one" : "on this page"} that the reading does not have.`,
    ask: "Are all the bars in the reading?",
  };
  const m = /main reading has (.+?) where the reading at \S+ has (.+?)(?:;|$)/.exec(d);
  return { text: join(m ? difference(m[1], m[2], other) : "", drawnAll(d)) };
}

const twoSlashes = (n: number): Said => ({
  title: n > 1 ? `Do the signs in these ${n} bars repeat two bars by turns?` : "Does the sign in this bar repeat two bars by turns?",
  text: "The original prints a repeat sign with two slanted lines in each bar. That sign usually stands once over two bars and means: play the last two bars again. In the reading the two written bars before the signs go on by turns.",
  ask: "Are the two bars played by turns here? If each sign means only the bar right before it, answer that the reading is wrong, and correct these bars.",
});
const noClef = (n: number): Said => ({
  title: `Is the staff in ${n > 1 ? `these ${n} bars` : "this bar"} for an instrument with pitches?`,
  text: "The original prints sharps or flats before these notes, but the staff has the percussion clef. The reading shows the notes and the signs where they are printed, and they have no pitch when played.",
  ask: "Is it right that these notes have no pitch? If they are for bells or a xylophone, answer that the reading is wrong, and give these bars a treble clef in the editor.",
});
const SAY: Record<string, (detail: string, doubt: Asked) => Said> = {
  "bar-length": (d, doubt) => {
    const m = /adds up to (\S+) of a whole note where the metre asks for (\S+)/.exec(d);
    if (!m) return {};
    if (m[1] === "0") return {
      title: "Nothing was read in this bar.",
      text: "The reading has an empty bar here. If the original prints notes or rests, they are still to be written.",
      ask: "Is this bar empty on the original too?",
    };
    if (/reading/.test(doubt.resolved)) return { title: `The first reading had too ${number(m[1]) > number(m[2]) ? "many" : "few"} beats in this bar.`, text: "It did not fill the bar as the time signature asks." };
    const long = number(m[1]) > number(m[2]), has = quarters(m[1]), wants = quarters(m[2]);
    return {
      title: long ? "Too many beats in this bar." : "Too few beats in this bar.",
      text: join(has && wants ? `What the reading has here lasts ${has}, and the time signature asks for ${wants}.` : "",
        long ? "Look for a note or rest that is too long, or that is not on the original."
          : "Look for a note or rest that is missing, or that is too short."),
    };
  },
  "second-reading-differs": (d) => {
    const m = /this file has (.+?) where its second reading has (.+?)(?:;|$)/.exec(d);
    const rolled = /with (\d+) of them rolled in this file and (\d+) in the second reading/.exec(d);
    return { text: join(
      d.includes("printed twice on this sheet") ? "This part is printed twice on the sheet, and each print was read." : "",
      m ? difference(m[1], m[2]) : rolled ? `The notes are the same. The reading has ${many(rolled[1], "roll")} here, and the second reading has ${rolled[2]}.` : "",
      drawnAll(d)) };
  },
  "engines-differ": (d, doubt) => /^used/.test(doubt.resolved) ? {} : differing(d, "the second engine"),
  "readings-disagree": (d) => differing(d, "the second reading"),
  "detections-differ": (d) => {
    const more = drawnAll(d);
    let m = /read and not written ([^;]+)/.exec(d);
    if (m) return {
      title: "Notes on the original may be missing from the reading.",
      text: join(`${capital(values(m[1]))} seen in this bar on the original did not end up in the reading.`, more),
      ask: "Are all the notes of this bar in the reading?",
    };
    m = /written and not read ([^;]+)/.exec(d);
    if (m) return {
      title: "The reading may have notes that are not on the original.",
      text: join(`The reading has ${values(m[1])} in this bar that were not seen on the original.`, more),
    };
    m = /saw a tuplet bracket marked (\S+) in this bar/.exec(d);
    if (m) return {
      title: `Is there a ${m[1]} over some of these notes?`,
      text: join(`The original seems to mark a group of notes with a ${m[1]}${m[1] === "3" ? " (a triplet)" : ""}, and the reading has no such group. Check the rhythm.`, more),
    };
    if (/writes a tuplet in this bar/.test(d)) return {
      title: "Is this really a triplet?",
      text: join("The reading has a triplet or another such group here, and no number or bracket for one was seen on the original. Check the rhythm.", more),
    };
    if (/fermata/.test(d)) return {
      title: "A fermata on the original is missing from the reading.",
      text: "It was seen in this bar, and it could not be told which note it stands over.", ask: "Is it right that the reading has no fermata here?",
    };
    if (/clef/.test(d)) return {
      title: "Is this the right clef?",
      text: "The clef seen on the original does not fit the notes in the reading. Under a wrong clef every note has the wrong pitch.",
    };
    return { text: more };
  },
  "drawing-differs": (d) => {
    const all = drawnAll(d), found = /and the (?:file|reading) has another: (.+)$/s.exec(d)?.[1].split("; ") ?? [];
    const m = found.length === 1 ? ACCIDENTAL.exec(found[0]) : null;
    if (m) return {
      title: `A note is ${m[3]} in the reading and ${m[2]} on the original.`,
      text: `It is the note at beat ${m[1]}. Look for a sharp, flat or natural before it, or earlier in the bar.`,
    };
    if (found.length && found.every((one) => ACCIDENTAL.test(one))) return { title: "Sharps, flats or naturals differ from the original.", text: all };
    if (found.length === 1 && /rest\(s\) in this bar/.test(found[0])) return { title: "The reading has another number of rests than the original.", text: all };
    if (found.length === 1 && /head\(s\) in this bar/.test(found[0])) return { title: "The reading has another number of notes than the original.", text: all };
    return { text: all };
  },
  "head-not-read": (d, doubt) => {
    const m = /the (?:page|original) draws (\d+) heads? in this bar and the (?:file|reading) has (\d+) notes?: (.+?) from the left/.exec(d);
    if (!m) return {};
    const which = [...m[3].matchAll(/head (\d+)/g)].map((x) => x[1]), one = which.length === 1;
    const kind = /small/.test(m[3]) ? "grace note" : "note";
    const at = doubt.suggestions.map((s) => /: (\S+) at beat ([\d.]+)/.exec(s)).find(Boolean);
    return {
      title: one ? `A ${kind} on the original is missing from the reading.` : `${which.length} ${kind}s on the original are missing from the reading.`,
      text: join(`The original has ${many(m[1], "note")} in this bar and the reading has ${m[2]}.`,
        `Counted from the left, number ${list(which)} on the original ${one ? "is" : "are"} not in the reading.`,
        at ? `It seems to be ${/^e/.test(value(at[1])) ? "an" : "a"} ${value(at[1])} note at beat ${at[2]}.` : ""),
      ask: "Are all the notes of this bar in the reading?",
    };
  },
  "rhythm-as-printed": (d) => ({
    text: `The notes are the same, but the noteheads and beams on the original seem to spell another rhythm than the reading has${/tuplet|triplet/.test(d) ? ", with a triplet or a similar group in it" : ""}.`,
  }),
  "bar-count": (d) => {
    let m = /page (\d+) system (\d+): (\d+) bar\(s\) the (?:page|original) has and the recognition does not/.exec(d);
    if (m) return {
      title: `${capital(many(m[3], "bar"))} missing from this line.`,
      text: `By the bar numbers printed on the original, line ${m[2]} of page ${m[1]} has ${many(m[3], "bar")} more than the reading. Every bar after it has too low a number in the reading.`,
      ask: "Are all the bars of this line in the reading?",
    };
    m = /system (\d+): the printed bar numbers give this system (\d+) bar\(s\) \(it starts at bar (\d+)\) and (\d+) were read/.exec(d);
    if (m) return {
      title: `This line should have ${many(m[2], "bar")}, and the reading has ${m[4]}.`,
      text: `So say the bar numbers printed at the start of line ${m[1]} (bar ${m[3]}) and of the line after it.`,
    };
    m = /bar number (\d+) on page (\d+)/.exec(d);
    if (m) return { title: `The bar number ${m[1]} was not used.`, text: `It was read on page ${m[2]} and does not fit the numbers of the lines around it, so it was taken for a misreading.` };
    m = /bar (\d+) is a (\d+)-bar rest on the (?:page|original)/.exec(d);
    if (m) return { title: `A rest of ${m[2]} bars was put back at bar ${m[1]}.`, text: "The original prints it, and it had not been read as a long rest." };
    m = /(?:scan|original) shows (\d+) system\(s\) on this page and the reading (\d+)/.exec(d);
    if (m) return {
      title: `The original has ${many(m[1], "line")} of music, and ${m[2]} were read.`,
      text: "The bars of this page could therefore not be counted against the printed bar numbers. Look for a line that is missing from the reading.",
      ask: "Are all the lines of this page in the reading?",
    };
    m = /one multi-bar rest could not be read; the bar numbers make it (\d+)/.exec(d);
    if (m) return { title: `A rest was set to ${many(m[1], "bar")}.`, text: "Its own number could not be read. The bar numbers printed on this line and the next leave room for that many.", ask: `Does the original print ${m[1]} over the rest?` };
    return {};
  },
  "missing-bars": (d) => {
    let m = /barlines count (\d+) bars? in line (\d+) of page (\d+) and the (?:file|reading) holds (\d+)/.exec(d);
    if (m) return {
      title: `${capital(many(Number(m[1]) - Number(m[4]), "bar"))} may be missing from this line.`,
      text: `Line ${m[2]} of page ${m[3]} seems to have ${many(m[1], "bar")} on the original, and the reading has ${m[4]}.`,
      ask: "Are all the bars of this line in the reading?",
    };
    m = /holds (\d+) bars? from page (\d+), and its own detections show (\d+)/.exec(d);
    if (!m) return {};
    const lines = [...d.matchAll(/line (\d+) \(bars? ([\d-]+)\) holds (\d+) and the (?:page|original) shows (\d+)/g)];
    return {
      title: `${capital(many(Number(m[3]) - Number(m[1]), "bar"))} may be missing from page ${m[2]} of the original.`,
      text: join(`Page ${m[2]} of the original seems to have ${many(m[3], "bar")}, and the reading has ${m[1]} from it. The bar marked in the reading is where that page begins.`,
        lines.length ? `Look at ${list(lines.map((l) => `line ${l[1]} (bars ${l[2].replace("-", " to ")})`))}.`
          : "Compare the bars of each line of the original with the reading."),
      ask: "Are all the bars of this page in the reading?",
    };
  },
  "rest-count-differs": (d) => {
    const by = /has a rest of (\d+) bars? here: the number over this long rest is written by hand/.exec(d);
    if (by) return { title: `Is this rest ${many(by[1], "bar")} long?`, text: HAND, ask: `Does the original print ${by[1]}, as the reading has?` };
    const m = /has a rest of (\d+) bars? here and the number over it on the (?:page|original) reads (\d+)/.exec(d);
    return m ? {
      title: `Is this rest ${m[1]} or ${many(m[2], "bar")} long?`,
      text: `The reading has a rest of ${many(m[1], "bar")}. The number over it on the original was read as ${m[2]}.`,
      ask: `Does the original print ${m[1]}, as the reading has?`,
    } : {};
  },
  "rest-count-unread": (d) => {
    if (/rest of several bars here by hand/.test(d)) return { title: "A rest of several bars is drawn here by hand.", text: "Two small blocks with a number between them: the number could not be read. What the reading has in this bar is not what is printed, and every bar after it has too low a number." };
    const m = /line (\d+) of this page shows .* with (\d+) over it/.exec(d);
    return m ? {
      title: `A rest of ${many(m[2], "bar")} may be missing.`,
      text: `Line ${m[1]} of this page shows a long rest with ${m[2]} over it, and the reading has one bar there or none. Every bar after it has too low a number in the reading.`,
    } : {};
  },
  "printed-signature": (d) => {
    let m = /the (?:page|original) prints an? (\S+) time signature on page (\d+), line (\d+) that the (?:file|reading) does not have/.exec(d);
    if (m) return { title: `The time signature ${m[1]} is missing from the reading.`, text: `The original seems to print it on line ${m[3]} of page ${m[2]}.` };
    m = /the (?:page|original) prints a key signature of (.+?) on page (\d+), line (\d+),? that the (?:file|reading) does not have/.exec(d);
    if (m) return { title: `A key signature is missing from the reading: ${m[1]}.`, text: `The original seems to print it on line ${m[3]} of page ${m[2]}. Without it the notes after it are wrong in the reading.` };
    m = /here and the (?:page|original) prints (\S+): the (?:file|reading) now has that/.exec(d) ?? /the (?:page|original) prints an? (\S+) time signature here, which the (?:file|reading) did not have/.exec(d)
      ?? /the (?:page|original) prints no change, and (\S+) is still in force: the (?:file|reading) now has/.exec(d);
    if (m) return { title: `The time signature was set to ${m[1]}.`, text: "The reading had another one here, or none, and the original prints this one.", ask: `Is this bar in ${m[1]} on the original?` };
    m = /the (?:file|reading) ha[sd] an? (\S+) time signature here(?: and|;) the (?:page|original) prints ([^\s:;]+)/.exec(d);
    if (m) return { title: `Is the time signature ${m[1]} or ${m[2]}?`, text: `The reading has ${m[1]} here, and the original seems to print ${m[2]}.` };
    m = /the (?:file|reading) (?:changes the time to|prints an?|writes an?) (\S+) .*?and the (?:page|original) prints no change(?: of time)? here; (\S+) is still in force/.exec(d);
    if (m) return {
      title: `The reading goes to ${m[1]} here, and the original prints no change.`,
      text: `By the original it is still ${m[2]}. A misread rhythm can cause this: check that the bar fills ${m[2]}.`,
      ask: `Is this bar in ${m[1]} on the original?`,
    };
    m = /on page (\d+) and the (?:page|original) (?:does|prints it) on page (\d+): a bar may be on the wrong page/.exec(d);
    if (m) return {
      title: "Is this bar on the right page?",
      text: `A ${/key/.test(d) ? "key" : "time"} signature that the reading has on page ${m[1]} is printed on page ${m[2]}. One of the pages may have a bar too few or too many in the reading.`,
    };
    return {};
  },
  "signature-flicker": (d) => {
    const q = quoted(d).map(/the clef/.test(d) ? clefSaid : keySaid);
    return q.length < 2 ? {} : {
      title: `Does this line really have ${q[1]}?`,
      text: `The lines before and after it have ${q[0]}, and the reading has ${q[1]} on this line alone. If the original shows no change, every note of the line is wrong in the reading.`,
      ask: `Does the original print ${q[1]} on this line?`,
    };
  },
  "key-change-late": (d) => {
    const q = quoted(d).map(keySaid), m = /next system, bar (\d+)/.exec(d);
    return q.length < 2 ? {} : {
      title: "Does the key change already on this line?",
      text: `The reading goes from ${q[0]} to ${q[1]}${m ? ` at bar ${m[1]}` : ""}, at the start of the next line. If the original prints the new key signature earlier, the bars after it are in the wrong key in the reading.`,
      ask: "Is this bar still in the old key on the original?",
    };
  },
  "metre": (_d, doubt) => {
    const m = /the (?:file|reading) says (\S+) from this bar/.exec(doubt.resolved);
    return m ? {
      title: `The time signature was set to ${m[1]}.`,
      text: `Another one was read here, and most of the bars from here on do not fill it: they last ${m[1]}.`, ask: `Does the original print ${m[1]} here?`,
    } : {
      title: "The bars from here on do not fill the time signature.",
      text: "Most of them have a length that no time signature has, so it is their notes that were misread.",
    };
  },
  "front-matter": (d) => {
    const words = quoted(d);
    let m = /^(\w+) read as ['"](.+?)['"] \(read from the image/.exec(d);
    if (m) return {
      title: `Is the ${m[1] === "part" ? "name of the part" : m[1]} “${m[2]}”?`,
      text: join("It was read from the picture and did not look right, so it was left out of the reading.",
        /file's name spells|file name spells/.test(d) && words.length > 1 ? `The original's file name suggests “${words.at(-1)}”.` : "",
        "You can write it in the piece's details."),
      ask: "Is it right to leave it out?",
    };
    if (/words at the head of the (?:page|original) that were not placed/.test(d) && words.length) return {
      title: words.length === 1 ? `What is “${words[0]}”?` : "What are these words at the top of this page?",
      text: `${words.length === 1 ? "It" : inQuotes(words)} could be part of the title, a name or a heading. Nothing on the original says which, so ${words.length === 1 ? "it is" : "they are"} not in the reading. You can write ${words.length === 1 ? "it" : "them"} in the piece's details.`,
      ask: words.length === 1 ? "Is it right to leave it out?" : "Is it right to leave them out?",
    };
    m = /a tempo over bar (\d+) read as '(.+?)'/.exec(d);
    if (m) return { title: `Is the tempo “${m[2]}”?`, text: `It was read from the picture over bar ${m[1]}, but not surely enough to write it in the reading.`, ask: "Is it right to leave it out?" };
    m = /^(\w+) '(.+?)' written/.exec(d);
    if (m) return { title: `${m[1] === "part" ? "Name of the part" : capital(m[1])}: “${m[2]}”.`, text: "It was written in the reading as the original has it." };
    m = /movement starts at bar (\d+) \('(.+?)'/.exec(d);
    if (m) return { title: `A movement starts at bar ${m[1]}: “${stop(m[2]).slice(0, -1)}”.`, text: "Its heading was found on the original and written in the reading." };
    return {};
  },
  "staff-text": (d, doubt) => {
    const words = quoted(d), one = words.length === 1;
    if (!words.length) return {};
    if (doubt.resolved) return {
      title: `${capital(many(words.length, "text"))} over or under the staff.`,
      text: `Written in the reading at the bar each stands at on the original: ${inQuotes(words)}.`, ask: "Are the words right, and at the right bars?",
    };
    return {
      title: one ? `“${words[0]}” is not in the reading.` : `${words.length} texts on the original are not in the reading.`,
      text: `${one ? "It is" : `${inQuotes(words)} are`} printed on the original, and it could not be told which bar ${one ? "it belongs" : "they belong"} to. Words that are not part of the music, such as an order number, can stay out.`,
      ask: one ? "Is it right to leave it out?" : "Is it right to leave them out?",
    };
  },
  "text": (d) => {
    let m = /^text beside the staff read as ['"](.*)['"], which/.exec(d);
    if (m) return { title: `“${m[1]}” does not look like words.`, text: "The reading has this beside the staff. It is usually a sign or a smudge that was read as letters.", ask: "Does the original print this?" };
    m = /^read as lyrics under this bar: '(.*)'; if/.exec(d);
    if (m) return { title: `Is “${m[1]}” really sung here?`, text: "The reading has it as words to sing. It may be a copyright line or something else printed near the staff.", ask: "Is it sung, by the original?" };
    m = /none of them checked — (.+)$/s.exec(d);
    if (m) return { title: "Titles and names in the reading.", text: `They are as they were read, and nothing has checked them: ${stop(m[1])}` };
    return {};
  },
  "rehearsal-marks": (d, doubt) => {
    const m = /^(\d+) box-like shape/.exec(d);
    if (m) return {
      title: "Are there rehearsal letters on the original?",
      text: `${capital(many(m[1], "box", "boxes"))} over the staves could be rehearsal letters, and could not be read as a series such as A, B, C. The reading has none of them.`,
      ask: "Is it right that the reading has none?",
    };
    // (numbers in a frame: each should stand on the bar of that number)
    const boxed = /boxed number (?:over this bar that was read as )?(\d+)/.exec(d)?.[1];
    if (boxed && /out of order/.test(d)) return { title: `Is the number in the frame here really ${boxed}?`, text: "It does not fit between the framed numbers before and after it, so it was not written into the reading." };
    if (boxed) {
      const as = /counts it as bar (\d+)/.exec(d)?.[1];
      return { title: as ? `The original numbers this bar ${boxed}, and the reading ${as}.` : `No bar of the reading begins under the framed number ${boxed}.`,
        text: as ? "Bars before it are missing from the reading, or it has some too many." : "A bar is missing here, or two were read as one. The number was not written into the reading.", ask: "Does the reading have every bar up to here?" };
    }
    const many_ = /^(\d+) boxed number\(s\) stand over the staves \((.+?)\)/.exec(d);
    if (many_) return { title: "The framed numbers do not fit the reading's bars.", text: `The original has ${many_[2]} over the staves, and the bars under them have other numbers in the reading: it has bars too few or too many. None of them was written.`, ask: "Does the reading have every bar?" };
    const letters = /\((?:the (?:page|original) has: )?((?:[A-Z]{1,2}|\d+)(?: (?:[A-Z]{1,2}|\d+))*)\)/.exec(d)?.[1] ?? /rehearsal (?:mark|letter)\(s\) (.+?) (?:are drawn|stand)/.exec(d)?.[1];
    if (!letters) return {};
    return doubt.resolved ? { title: "Rehearsal letters were written in.", text: `Each stands over the bar the original shows it at: ${letters}.`, ask: "Are they over the right bars?" } : {
      title: `Rehearsal letters missing from the reading: ${letters}.`,
      text: "They are on the original, and it could not be told which bars all of them belong to. They can be added in the editor.",
      ask: "Is it right to leave them out?",
    };
  },
  "parts-changed": (d) => {
    let m = /read as (\d+) part\(s\) .* where page (\d+) has (\d+)/.exec(d);
    if (m) return { title: `This page was read as ${many(m[1], "part")}, and page ${m[2]} as ${m[3]}.`, text: "The staves were matched from the top, so music may be in the wrong part. Check which staff is which on this page.", ask: "Is every staff in the right part?" };
    m = /found (\d+) staves on this page where the main reading found (\d+)/.exec(d);
    return m ? { title: `Are there ${m[2]} or ${m[1]} staves on a line?`, text: `The reading has ${m[2]} on this page, and another reading found ${m[1]}.` } : {};
  },
  "part-begins-later": (d) => {
    const m = /^(.+?) begins at bar (\d+) in the original/.exec(d);
    return m
      ? { title: `${m[1]} begins at bar ${m[2]}.`, text: "A page with the bars before it is missing from the original you added, so they are not in the reading.", ask: `Does the original have the number ${m[2]} at this bar?` }
      : { text: "No number was found at its first bar, so the reading counts from 1.", ask: "Is this bar 1 of the part?" };
  },
  // (of a piece with only some of the instruments of a staff: `server/sharing.py`)
  "not-decided": (d, doubt) => {
    const m = /^(\d+) note\(s\) (on the (.+?)|of (.+?)|with pitches) are in this part/.exec(d), played = /they are played as (.+)$/.exec(d)?.[1];
    if (!m) return {};
    const bars = doubt.bars?.length ?? 1, what = m[3] ? `The notes on the ${m[3]}` : m[4] ? `The notes of ${m[4]}` : "The notes with pitches";
    return { title: bars > 1 ? `Are these ${m[1]} notes, in ${bars} bars, yours to play?` : `${m[1] === "1" ? "Is this note" : `Are these ${m[1]} notes`} yours to play?`,
      text: `${what} were not decided when this piece was made, so they are in it${played ? `, and are played as ${played.toLowerCase()}` : ""}. If they are not yours, make the piece again from the whole one and leave them out.`,
      ask: "Are they this player's?" };
  },
  "left-out": (d) => {
    let m = /^“(.+?)” stood at bar (\S+) at notes/.exec(d);
    if (m) return { title: `Do you enter with “${m[1]}” here?`, text: `On the original it stands at bar ${m[2]}, at notes that are not in this piece. It was written here, where you enter, so that you know how loud.`, ask: "Is that how loud you enter?" };
    m = /^the hairpin here began at bar (\S+) /.exec(d);
    if (m) return { title: "Is this hairpin for you?", text: `On the original it begins at bar ${m[1]}, at notes that are not in this piece. Here it begins where you enter.`, ask: "Is it right from here on?" };
    m = /^“(.+?)” stands at notes that are not in this part/.exec(d);
    if (m) return { title: `Is “${m[1]}” for you?`, text: "On the original these words stand at notes that are not in this piece. They were kept, in case they are for everybody.", ask: "Are these words for this player?" };
    m = /^“(.+?)” stays here/.exec(d);
    if (m) return { title: `“${m[1]}” was kept here.`, text: "It names an instrument that is not in this piece, but notes after it may be meant by it.", ask: "Should it stand here?" };
    if (/^the small notes here led/.test(d)) return { title: "Are these small notes yours?", text: "On the original they lead to a note that is not in this piece.", ask: "Are they this player's?" };
    if (/^the sign here repeats a bar/.test(d)) return { title: "Is this repeat sign for you?", text: "It repeats a bar of which nothing is left in this piece, and notes were read in this bar as well.", ask: "Is this bar right for this player?" };
    if (/^nothing was read at a place in this bar/.test(d)) return { title: "Is a note missing in this bar?", text: "At one place in it neither a note nor a rest was read, for any of the instruments here. It may be yours.", ask: "Is everything you play here in the reading?" };
    return {};
  },
  "several-parts": (d) => {
    const m = /holds (\d+) printed parts, one after another: (.+?)\. Each was/.exec(d);
    if (!m) return {};
    return { title: `The original holds ${m[1]} printed parts.`, text: `Each was read on its own, and each begins at its own first bar: ${m[2]}. They follow one another as on the original. “Split into separate pieces” under More makes pieces of them.`, ask: "Are these the parts the original holds?" };
  },
  "sheet-cut": (d) => d.includes("in the reading once")
    ? { title: "The same part is printed more than once on this sheet.", text: "It is in the reading once. The other print was left out.", ask: "Is it the same music each time?" }
    : d.includes("each is a part of its own")
    ? { title: "Two cards on this sheet have the same name.", text: "Their music is not the same, so each was read as a part of its own.", ask: "Are they two parts?" }
    : { title: "This sheet holds more than one printed page.", text: d.includes("facing") ? "The two facing pages were read one after the other, the left one first." : "Each was read as a page of its own, from the top.", ask: "Were the pages read in the right order?" },
  "one-instrument": (d, doubt) => {
    if (doubt.resolved) return { title: "The lines were joined into one part.", text: `Each line has one staff, and the names at the start can be the same player's: ${inQuotes(quoted(d))}.` };
    const names = (/labels differ: (.+)$/.exec(d)?.[1] ?? "").split(" / ").filter(Boolean);
    return names.length ? { title: "Are all these lines the same player?", text: `The names at the start of the lines differ: ${inQuotes(names)}. They were kept as separate parts.`, ask: "Are they different players, as in the reading?" } : {};
  },
  "split-bar": (d) => {
    const m = /bars (\d+) to (\d+)/.exec(d);
    return m ? { title: `Are bars ${m[1]} to ${m[2]} one bar on the original?`, text: "Each begins where the one before it stopped, and no barline was seen between them.", ask: "Does the original print a barline between them?" } : {};
  },
  "structural-repair": (d) => {
    const m = /^measure (\d+)/.exec(d);
    return { title: `A repair of the reading${m ? ` in bar ${m[1]}` : ""}.`, text: "Something would have stopped other programs from opening the reading, and was put right. No notes were changed." };
  },
  "repeat-sign-unread": (_d, doubt) => doubt.resolved ? {} : {
    title: "Is this empty bar a repeat sign?",
    text: "Nothing was read in this bar, and other bars of this page are printed as a repeat sign (a slanted line with two dots), which means: play the bar before again.",
    ask: "Is this bar empty on the original too?",
  },
  "repeat-sign-two-slashes": () => twoSlashes(1),
  "pitched-under-percussion-clef": () => noClef(1),
  "two-bar-repeat": (_d, doubt) => ({
    title: "A sign here repeats the last two bars.",
    text: doubt.resolved ? "It is marked in the reading over the bars it stands for."
      : "The reading has only one bar for it, so a bar is missing here and every bar after it has too low a number.",
  }),
  "multi-bar-repeat": (d) => {
    const m = /a sign with (\d+) over it here, across bars (\d+)-(\d+)/.exec(d);
    return m ? { title: `A sign here repeats the last ${m[1]} bars.`, text: `It stands over bars ${m[2]} to ${m[3]} and means that the ${m[1]} bars before them are played again. The sign is in the reading; the notes are not written out.` } : {};
  },
  "playing-order": (d, doubt) => {
    const at = /\b(?:at|over) (bars? [\d, ]*\d)/.exec(d)?.[1] ?? "here", sign = /\b(segno|coda)\b/.exec(d)?.[1] ?? "sign";
    if (/\bbracket\b/.test(d)) {
      const time = /is time ([\d, ]*\d)/.exec(d)?.[1] ?? /for time ([\d, ]*\d)/.exec(d)?.[1] ?? "1", times = `${time.includes(",") ? "times" : "time"} ${time.replace(/, (?=\d+$)/, " and ")}`;
      if (/number in it was not read/.test(d)) return { title: "Which time is this bracket for?", text: `There is a bracket over ${at}, as over a first or second ending, and its number could not be read. The reading has it as the first time's, and no other bracket follows it.`, ask: "Is it the first time's, with no other after it?" };
      if (/no end of a repeat was read/.test(d)) return { title: "Where does this first ending go back?", text: `There is a bracket for the first time at ${at}, and no repeat sign was read after it. Until one is written, these bars are played once.`, ask: "Is it right that no repeat sign follows?" };
      if (/none for the second was read/.test(d)) return { title: "Where is the second ending?", text: `There is a bracket for the first time at ${at}, and none for the second was read after its repeat.`, ask: "Is it right that there is no second bracket?" };
      if (/none for the time before it was read/.test(d)) return { title: "Where is the ending before this one?", text: `There is a bracket for ${times} at ${at}, and none for the time before it. The bars that belong to that time alone are played every time.`, ask: "Is it right that there is no bracket before it?" };
      if (/^the bracket of the first time written/.test(d)) return { title: `A bracket for the first time was put in over ${at}.`, text: "The words there begin with its number, and the second ending follows the repeat. Playback goes by it.", ask: "Does the original have this bracket?" };
      return { title: `The bracket over ${at} was set to ${times}.`, text: `${/runs to its repeat sign/.test(d) ? "It now runs to its repeat sign. " : ""}Playback goes by it.`, ask: "Does the original have the bracket so?" };
    }
    if (/had been missed: written in/.test(d)) return { title: `A ${sign} sign was put in at ${at}.`, text: "It was found on the original by its shape. Playback goes by it.", ask: `Is there a ${sign} sign on the original?` };
    if (/shape \(most often a number/.test(d)) return { title: `A ${sign} sign was taken out at ${at}.`, text: "What the original has there does not look like one. It is most often a number in a circle or over a rest.", ask: `Is it right that there is no ${sign} sign?` };
    if (/has the shape of a/.test(d)) return { title: `Is this a ${sign} sign?`, text: `What is printed over ${at} looks like one, and nothing else in this part says to go there. It was not written.`, ask: `Is it right that there is no ${sign} sign in the reading?` };
    if (/could not be found again/.test(d)) return { title: `Is there really a ${sign} sign at ${at}?`, text: "The reading has one. Where it stands on the original could not be found again." };
    if (/not read surely enough/.test(d)) { const words = /“([^”]+)”/.exec(d)?.[1] ?? doubt.suggestions?.[0]?.match(/'(.+)'/)?.[1] ?? ""; return { title: `Does it say “${words}” here?`, text: "It says where the music goes on from, and it was not read surely enough to write. Until it is in the reading, playback goes straight on.", ask: "Is it right to leave it out?" }; }
    if (/to go back to the sign/.test(d)) return { title: "Where is the segno sign this goes back to?", text: `The original says at ${at} to go back to the sign, and the reading has no such sign before it. Until it is written, playback goes back to the beginning.` };
    if (/to go on to the coda/.test(d)) return { title: "Where does the coda begin?", text: `The original says at ${at} to go on to the coda, and the reading has no coda sign after it. Until it is written, playback goes straight on.` };
    if (/^a (segno|coda) stands/.test(d)) return { title: `What sends the player to this ${sign} sign?`, text: `A ${sign} sign stands at ${at}, and nothing that was read says to go to it${sign === "segno" ? " (Dal Segno, D.S.)" : " (To Coda, D.S., D.C.)"}. Until that is written, playback goes straight on.` };
    return {};
  },
  "nothing-read": (d, doubt) => {
    const part = /nothing was read from (beat .+?) of this bar/.exec(d);
    if (part) {
      const from = /; (bars? .+?) of the piece (?:hold|have)/.exec(d)?.[1], put = /that is written in/.test(d);
      return { title: put ? "Part of this bar was filled from a bar like it." : "Part of this bar was not read.",
        text: `Nothing was read from ${part[1]}. ${put ? `What stands there now was taken from ${from ?? "bars that are otherwise the same"}, not seen here.` : doubt.suggestions.length ? "Bars that are otherwise the same have music there." : "The original may print a note or a rest there."}`,
        ask: put ? "Does the original print the same here?" : "Is it right that nothing stands there?" };
    }
    const at = /nothing was read in (bars? [\d, and]*\d)/.exec(d)?.[1];
    return at ? { title: `Nothing was read in ${at}.`, text: "The reading has neither notes nor a rest there. Look at each of them on the original: it may print music, a rest or nothing." } : {};
  },
  "notehead-differs": (d, doubt) => {
    const bars = doubt.bars?.length ?? 0;
    if (bars > 1) {
      const n = doubt.heads?.length ?? 0, notes = n > 1 ? `${n} notes in ${bars} bars` : `these notes in ${bars} bars`;
      const many = { x: "a cross", cross: "a cross", "circle-x": "a cross in a circle", circled: "an ordinary head in a ring", triangle: "a triangle", "inverted triangle": "a triangle, point down", diamond: "a diamond", slash: "a slash", square: "a square", normal: "an ordinary head" }[doubt.shape ?? ""];
      return many ? { title: `Do ${notes} have ${many} for a head?`, text: `The original seems to print ${many} on this line of the staff each time, and the reading has another head there. The shape can mean another instrument or way of playing.` }
        : { title: `Do ${notes} have special noteheads?`, text: "On this line of the staff the original prints another notehead than the reading has, each time." };
    }
    const where = new Set([...d.matchAll(/@[\d.]+/g)].map((m) => m[0])).size, some = where > 1 ? `${where} notes` : "a note";
    if (/ordinary head where the (?:file|reading) has a cross/.test(d)) return { title: `Should ${some} here really have a cross?`, text: "The reading has a cross for a notehead, and the original seems to print an ordinary one." };
    const shape = /triangle/.test(d) ? "a triangle" : /prints a cross/.test(d) ? "a cross" : "";
    return shape ? { title: where > 1 ? `Do ${where} notes here have ${shape} for a head?` : `Does a note here have ${shape} for a head?`, text: `The original seems to print ${shape}, and the reading has an ordinary notehead. The shape can mean another instrument or way of playing.` }
      : { title: where > 1 ? `Do ${where} notes here have special noteheads?` : "Does a note here have a special notehead?", text: "The original prints something that is neither an ordinary notehead nor a cross." };
  },
  "noteheads-as-printed": (d) => ({
    title: "Noteheads were set to the shape on the original.",
    text: /cross/.test(d) && !/circle/.test(d) ? "The reading had ordinary noteheads where the original prints crosses." : "The reading had another shape here.",
  }),
  "accidental-unexplained": (d) => {
    if (/no note read after it/.test(d)) return { title: "A note may be missing in this bar.", text: "The original prints a sharp, flat or natural here, and the reading has no note after it." };
    const m = /^(.+?) is sharp or flat in the reading/.exec(d);
    return m ? { title: `Is ${m[1].replace(/, ([^,]+)$/, " or $1")} really sharp or flat here?`, text: "The reading has it so, with no sign for it in the bar, in the key or in a tie from the bar before. The original may have a sign that was not read, or the note may be a plain one." } : {};
  },
  "roll-not-written": (d) => {
    const n = Number(/^(\d+) notes? /.exec(d)?.[1] ?? 1), page = /on this page/.test(d), one = n === 1;
    return {
      title: one ? "A roll on the original is missing from the reading." : `${n} rolls on the original are missing from the reading.`,
      text: `${page ? "On this page" : "In this bar"}, ${many(n, "note")} ${one ? "has" : "have"} strokes across the stem, and it could not be told which ${one ? "note of the reading that is" : "notes of the reading those are"}. Add ${one ? "it" : "them"} in the editor.`,
      ask: one ? "Is the roll in the reading after all?" : "Are the rolls in the reading after all?",
    };
  },
  "engines-write-differently": () => ({
    text: "Both have the notes on the same lines, but under different clefs, so they sound different. The clef on the original settles it.",
    ask: "Is the clef in the reading the one on the original?",
  }),
  "octave-clef": (d) => {
    const m = /clef with an? (\d+)/.exec(d);
    return m ? { title: `Is the small number at the clef really ${m[1]}?`, text: "An 8 means one octave and a 15 two, and one can be taken for the other. Then every note of this staff is an octave out.", ask: `Does the original print ${m[1]}?` } : {};
  },
  "not-checked": (d) => {
    const m = /^bars (\d+) to (\d+)/.exec(d) ?? /^bar (\d+)/.exec(d);
    return m ? { title: m[2] ? `Bars ${m[1]} to ${m[2]} were only read once.` : `Bar ${m[1]} was only read once.`, text: "There is nothing to hold them against, so a mistake would not show. Nothing says that anything is wrong." } : {};
  },
  "repeat-signs": (d) => {
    const m = /: bars? ([\d, ]+\d)/.exec(d);
    return { title: "Repeat signs were written out.", text: `The original prints these bars as a sign that means “the bar before again”, and the reading has its notes written out${m ? `: ${m[1]}` : ""}.` };
  },
  "written-as-printed": (d, doubt) => {
    if (!doubt.resolved) return /hairpin/.test(d) ? { title: "A hairpin on the original is missing from the reading.", text: "It could not be told which bar it starts or ends in. Add it in the editor.", ask: "Is it right to leave it out?" } : {};
    const m = /^a rest of (\d+) bars/.exec(d);
    if (m) return { title: `A rest of ${many(m[1], "bar")}.`, text: `The number ${m[1]} over it was read off the original. If it is wrong, every bar after it has the wrong number.`, ask: `Does the original print ${m[1]}?` };
    if (/does not count its first bar/.test(d)) return { title: "The first bar is not counted.", text: "The numbers the original prints at its lines begin with the bar after it, which is bar 1.", ask: "Do the bar numbers match the original now?" };
    return { title: `Changed to what the original prints: ${renamed(doubt.resolved)}.`, text: "The reading had something else here at first." };
  },
};

// What stands where the detail has no shape known here: true of every doubt of
// the kind.  Its line in the list is `KINDS`, in lib/doubts.ts.
const PLAIN: Record<string, string> = {
  "playing-order": "It decides in which order the bars are played.",
  "nothing-read": "The reading has neither notes nor a rest there. Look at each of them on the original: it may print music, a rest or nothing.",
  "bar-length": "Look for a note or rest that is missing, too long or too short.",
  "readings-disagree": TWICE,
  "second-reading-differs": TWICE,
  "engines-differ": "Two different programs read this bar, and they do not agree.",
  "recorded": "The notes were played between two places on the grid, so the bar could be written two ways. Listen to it, and write it the other way if that is what was meant.",
  "rest-and-notes": "The reading has a rest that fills the whole bar together with notes. Either the bar is empty on the original, or the rest should not be there.",
  "voice-rests-alone": "That can be right. It can also be a bar that is empty on the original, where notes were read that are not there.",
  "signature-flicker": "If the original shows no change, every note of this line is wrong in the reading.",
  "instrument": "It decides which sound the notes are played back with.",
  "key-change-late": "Look for a new key signature earlier, on the line before.",
  "octave-line-unsure": "The reading has an octave line from this bar on, and no 8 or 15 was found at it in the original. It may be a pedal mark. If so, every note under it is an octave out.",
  "parts-changed": "Music may be in the wrong part. Check which staff is which on this page.",
  "part-begins-later": "The bars before this one are missing from the reading, because their page was not added.",
  "several-parts": "Each printed part was read on its own, and they follow one another as on the original. “Split into separate pieces” under More makes pieces of them.",
  "sheet-cut": "Each was read as a page of its own. A part that is printed twice is in the reading once.",
  "page-failed": "For a cover, a list of instruments or an empty page that is as it should be. If there is music on it, that music is missing from the reading.",
  "drum-notation": "Every staff on it has a percussion clef. Crosses that are not on the original may have been read.",
  "noteheads-from-second-engine": "Look at the crosses and other special noteheads: some may not be on the original.",
  "detections-differ": "Something seen on the original did not end up in the reading, or the other way round.",
  "cut-off-line": "The picture ends in the middle of a line of music.",
  "second-engine-wrote": "The usual reader divided the staves into players in another way on each page, so the whole reading is the second engine's, and nothing has checked it.",
  "printed-signature": "Compare the time signature or key signature on the original with the reading's.",
  "rest-count-unread": "The original has the thick line of a long rest here, and the number over it could not be read. Every bar after it has too low a number in the reading.",
  "drawing-differs": "The notes drawn in the original were compared with the reading one by one, and this bar did not match.",
  "repeat-sign-in-notes": "It may mean that a beat is to be played again, which the reading does not have.",
  "bar-put-in": "Only one of two readings had it, and the barlines on the original show room for it. The bars after it were renumbered.",
  "one-line-staff": "Check that the notes of these staves are the ones the original prints.",
  "roll-not-written": "Look for strokes across the stems.",
};

const ASKS: Record<string, string> = {
  "page-failed": "Is it right that the reading has nothing from this page?",
  "rest-and-notes": "Does the original print both the rest and the notes?",
  "voice-rests-alone": "Does the original print both the notes and the rest?",
  "bar-put-in": "Is this bar on the original?",
  "nothing-read": "Are these bars empty on the original too?",
};
/** Bars under a repeat sign that stand for this one (`Doubt.repeats`): they have no question of their own. */
const AGAIN = /\.\s+Repeated under a sign, and right when this is: (bars? [\d, -]+\d)\.?/;

// One cause in many bars: what is said of a bar, said of them all.
const HAND = "The number over it is written by hand, or in a type that is hard to read, and such a 3 is easily read as a 5.";
const ALL: Record<string, (n: number, d: string) => Said> = {
  "bar-length": (n) => ({ title: `These ${n} bars do not add up to their time signature.`,
    text: "They are all off by the same. Where so many are, the time signature itself was most often read wrong, or a change of it was missed.", ask: "Does the original print these bars as the reading has them?" }),
  "repeat-sign-two-slashes": twoSlashes, "pitched-under-percussion-clef": noClef,
  "voice-rests-alone": (n) => ({ title: `A whole-bar rest beside another voice's notes, in ${n} bars.`, ask: "Does the original print both the notes and the rest in them?" }),
  "rest-count-differs": (n, d) => (/written by hand/.test(d) ? { title: `Are these ${n} rests the right length?`, text: HAND.replace("The number over it is", "The numbers over them are"),
    ask: "Does the original print the same numbers as the reading?" } : { title: `Are these ${n} rests the right length?` }),
  "key-change-late": (n) => ({ title: `A new key may begin earlier than the reading has it, in ${n} places.`, ask: "Does the reading change key where the original does?" }),
};

// What was done by itself about a doubt of any kind, by how its `resolved` begins.
const DONE: [RegExp, string][] = [
  [/^this bar stands under a sign that repeats a bar which is asked about/, "It stands under a repeat sign, and the bar it repeats is asked about: the answer there holds here too."],
  [/^there is no staff on this page/, "There is no staff on this page, so it was taken for a cover or a page of text."],
  [/same for the instruments in this piece/, "They differ only in the notes of instruments that are not in this piece. There should be nothing to do."],
  [/own drawing agrees/, "The notes drawn in the original were then compared with the reading one by one, and they agree. There should be nothing to do."],
  [/holds every bar the (?:page|original) draws/, "The barlines drawn in the original were then counted, and the reading now has every bar. There should be nothing to do."],
  [/values the (?:page|original) draws|(?:page|original) draws in this bar is written|note is written as/, "It was then put right from the notes drawn in the original."],
  [/written where the (?:page|original) draws|written from the (?:page|original)'s own text|are the ones the (?:page|original) draws/, "It was then put right from what is drawn in the original."],
  [/second reading/, "The bar as it was read the second time was taken, because more speaks for it."],
  [/audiveris/, "The second engine's reading of this bar was taken, because more speaks for it."],
  [/^put in/, "It was put in."],
  [/^used the reading at/, "The version of this bar that fills it was taken."],
];
const ITS_OWN = new Set(["written-as-printed", "front-matter", "staff-text", "metre", "rehearsal-marks", "repeat-signs", "structural-repair",
  "noteheads-as-printed", "text", "one-instrument", "bar-put-in"]);

/** What to say of a doubt.  Nothing here needs the reader's source to be understood. */
export function about(doubt: Asked): About {
  let said: Said = {};
  const again = AGAIN.exec(doubt.detail ?? "");
  if (again) doubt = { ...doubt, detail: doubt.detail!.replace(AGAIN, "") };
  try { said = SAY[doubt.kind]?.(doubt.detail ?? "", doubt) ?? {}; } catch { /* the kind's own sentences stand */ }
  const bars = doubt.bars?.length ?? 0;
  if (bars > 1 && doubt.kind !== "notehead-differs" && doubt.kind !== "not-decided") {
    const all = ALL[doubt.kind]?.(bars, doubt.detail ?? "");
    said = all ?? { title: `${(KINDS[doubt.kind] ?? "Something to check.").replace(/[.?]$/, "")}, in ${bars} bars.`, text: join(said.text || PLAIN[doubt.kind] || "Compare these with the original.", "It is the same in all of them."), ask: "Does the reading match the original in these bars?" };
  }
  const text = said.text || PLAIN[doubt.kind] || "Compare this with the original.";
  const done = doubt.resolved && !ITS_OWN.has(doubt.kind) ? DONE.find(([how]) => how.test(doubt.resolved))?.[1] ?? "" : "";
  return {
    title: said.title || KINDS[doubt.kind] || "Something to check.",
    text: join(text, again ? `${capital(again[1])} repeat${again[1].startsWith("bar ") ? "s" : ""} it under a repeat sign: your answer holds there too.` : "", done, doubt.others ? "The original also has instruments here that are not in this piece: look at yours only." : ""),
    ask: said.ask && !done ? said.ask : doubt.resolved && !ASKS[doubt.kind] ? "Does the reading match the original now?" : ASKS[doubt.kind] ?? MATCHES,
  };
}

/** The reading's warnings, once each and without the names of its parts. */
export function warningsSaid(warnings: string[]): string[] {
  return [...new Set(warnings.map((one) => {
    const none = /^page (\d+)\b.* found no music/.exec(one);
    if (none) return `No music was found on page ${none[1]}.`;
    return capital(one.replace(/ \([\w-]+ reading\)/g, "").replace(/\bcopisteria\b/gi, "the first engine").replace(/\baudiveris\b/gi, "the second engine"));
  }))];
}
