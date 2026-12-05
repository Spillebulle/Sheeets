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
type Asked = Pick<Doubt, "kind" | "detail" | "resolved" | "suggestions">;

const MATCHES = "Does the file match the page here?";

const many = (n: number | string, one: string, more = `${one}s`) => `${n} ${Number(n) === 1 ? one : more}`;
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const stop = (text: string) => (/[.!?…]$/.test(text) ? text : `${text}.`);
const list = (items: string[]) => items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
const join = (...parts: string[]) => parts.filter(Boolean).join(" ");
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
    return `${a.length > b.length ? "The file" : capital(other)} has ${many(more, "note")} more than ${a.length > b.length ? other : "the file"}.`;
  }
  const same = (of: (n: Note) => string) => a.map(of).sort().join(" ") === b.map(of).sort().join(" ");
  if (same((n) => n.pitch)) {
    if (same((n) => `${n.at} ${n.long}`)) return "The notes are the same, with another notehead.";
    return same((n) => n.at) ? "The pitches are the same and the note lengths differ." : "The pitches are the same and the rhythm differs.";
  }
  return same((n) => `${n.at} ${n.long}`) ? `The rhythm is the same and the pitch of ${many(a.length, "note")} differs.` : "Both pitches and rhythm differ.";
}

const ACCIDENTAL = /^at beat ([\d.]+) the note sounds (.+?) by the signs drawn and the file has it (.+)$/;
const VALUE: Record<string, string> = { "16th": "sixteenth", "32nd": "thirty-second", "64th": "sixty-fourth" };
const value = (name: string) => VALUE[name] ?? name;
const values = (text: string) => list(text.split(", ").map((one) => {
  const m = /^(\d+) (.+)$/.exec(one.trim());
  return m ? many(m[1], `${value(m[2])} note`) : one;
}));

/** One difference between the page's own drawing and the file. */
function drawn(one: string): string {
  let m = /^the page draws (\d+) head\(s\) in this bar and the file has (\d+) note\(s\)$/.exec(one);
  if (m) return `the page has ${many(m[1], "note")} in this bar and the file has ${m[2]}`;
  m = /^the page draws (\d+) rest\(s\) in this bar and the file has (\d+)$/.exec(one);
  if (m) return `the page has ${many(m[1], "rest")} in this bar and the file has ${m[2]}`;
  m = /^the page draws (\d+) small head\(s\) in this bar and the file has (\d+) grace note\(s\)$/.exec(one);
  if (m) return `the page has ${many(m[1], "grace note")} in this bar and the file has ${m[2]}`;
  m = ACCIDENTAL.exec(one);
  if (m) return `the note at beat ${m[1]} is ${m[2]} on the page and ${m[3]} in the file`;
  return one.replace("head(s) on one stem", "notes on one stem").replace("a head is drawn", "the page has a note")
    .replace(/(\d+) step\(s\)/g, (_all, n) => many(n, "place on the staff", "places on the staff"))
    .replace(/(no|\d+) stroke\(s\) of a roll/g, (_all, n) => (n === "no" ? "no roll strokes" : many(n, "roll stroke")))
    .replace(/the page draws/g, "the page has").replace(/(\w+)\(s\)/g, "$1s")
    .replace(/\b(16th|32nd|64th)\b/g, (name) => value(name));
}
/** Every difference the check against the page's own drawing found, as a sentence. */
function drawnAll(detail: string): string {
  const m = /(?:drawing differs from the file|and the file has another): (.+)$/s.exec(detail);
  return m ? capital(stop(m[1].split("; ").map(drawn).join("; "))) : "";
}

const TWICE = "The page was read twice, and the two readings of this bar are not the same.";

/** A bar two readings have differently, or only one of them has. */
function differing(d: string, other: string): Said {
  const rests = /this file has (a bar's rest|(\d+) bars of rest) here where the reading at \S+ has (no bar at all|(\d+) bars of rest|a bar's rest)/.exec(d);
  if (rests) return {
    title: "Is this rest the right length?",
    text: `The file has ${rests[2] ? `a rest of ${many(rests[2], "bar")}` : "one bar of rest"} here, and ${other} has ${rests[4] ? many(rests[4], "bar") : rests[3] === "no bar at all" ? "none" : "one"}.`,
  };
  if (/has no bar here at all/.test(d)) return {
    title: "Only one of the two readings has this bar.",
    text: `The file has a bar here and ${other} has none.`, ask: "Is this bar on the page?",
  };
  const more = /(?:has|found) (\d+) (?:more )?bar\(s\)/.exec(d);
  if (more) return {
    title: `${capital(many(more[1], "bar"))} may be missing from the file.`,
    text: `${capital(other)} has ${many(more[1], "bar")} ${/just before/.test(d) ? "just before this one" : "on this page"} that the file does not have.`,
    ask: "Are all the bars in the file?",
  };
  const m = /main reading has (.+?) where the reading at \S+ has (.+?)(?:;|$)/.exec(d);
  return { text: join(m ? difference(m[1], m[2], other) : "", drawnAll(d)) };
}

const SAY: Record<string, (detail: string, doubt: Asked) => Said> = {
  "bar-length": (d, doubt) => {
    const m = /adds up to (\S+) of a whole note where the metre asks for (\S+)/.exec(d);
    if (!m) return {};
    if (m[1] === "0") return {
      title: "Nothing was read in this bar.",
      text: "The file has an empty bar here. If the page prints notes or rests, they are still to be written.",
      ask: "Is this bar empty on the page too?",
    };
    if (/reading/.test(doubt.resolved)) return { title: `The first reading had too ${number(m[1]) > number(m[2]) ? "many" : "few"} beats in this bar.`, text: "It did not fill the bar as the time signature asks." };
    const long = number(m[1]) > number(m[2]), has = quarters(m[1]), wants = quarters(m[2]);
    return {
      title: long ? "Too many beats in this bar." : "Too few beats in this bar.",
      text: join(has && wants ? `What the file has here lasts ${has}, and the time signature asks for ${wants}.` : "",
        long ? "Look for a note or rest that is too long, or that is not on the page."
          : "Look for a note or rest that is missing, or that is too short."),
    };
  },
  "second-reading-differs": (d) => {
    const m = /this file has (.+?) where its second reading has (.+?)(?:;|$)/.exec(d);
    return { text: join(m ? difference(m[1], m[2]) : "", drawnAll(d)) };
  },
  "engines-differ": (d, doubt) => /^used/.test(doubt.resolved) ? {} : differing(d, "the second engine"),
  "readings-disagree": (d) => differing(d, "the second reading"),
  "detections-differ": (d) => {
    const more = drawnAll(d);
    let m = /read and not written ([^;]+)/.exec(d);
    if (m) return {
      title: "Notes on the page may be missing from the file.",
      text: join(`${capital(values(m[1]))} seen in this bar on the page did not end up in the file.`, more),
      ask: "Are all the notes of this bar in the file?",
    };
    m = /written and not read ([^;]+)/.exec(d);
    if (m) return {
      title: "The file may have notes that are not on the page.",
      text: join(`The file has ${values(m[1])} in this bar that were not seen on the page.`, more),
    };
    m = /saw a tuplet bracket marked (\S+) in this bar/.exec(d);
    if (m) return {
      title: `Is there a ${m[1]} over some of these notes?`,
      text: join(`The page seems to mark a group of notes with a ${m[1]}${m[1] === "3" ? " (a triplet)" : ""}, and the file has no such group. Check the rhythm.`, more),
    };
    if (/writes a tuplet in this bar/.test(d)) return {
      title: "Is this really a triplet?",
      text: join("The file has a triplet or another such group here, and no number or bracket for one was seen on the page. Check the rhythm.", more),
    };
    if (/fermata/.test(d)) return {
      title: "A fermata on the page is missing from the file.",
      text: "It was seen in this bar, and it could not be told which note it stands over.", ask: "Is it right that the file has no fermata here?",
    };
    if (/clef/.test(d)) return {
      title: "Is this the right clef?",
      text: "The clef seen on the page does not fit the notes in the file. Under a wrong clef every note has the wrong pitch.",
    };
    return { text: more };
  },
  "drawing-differs": (d) => {
    const all = drawnAll(d), found = /and the file has another: (.+)$/s.exec(d)?.[1].split("; ") ?? [];
    const m = found.length === 1 ? ACCIDENTAL.exec(found[0]) : null;
    if (m) return {
      title: `A note is ${m[3]} in the file and ${m[2]} on the page.`,
      text: `It is the note at beat ${m[1]}. Look for a sharp, flat or natural before it, or earlier in the bar.`,
    };
    if (found.length && found.every((one) => ACCIDENTAL.test(one))) return { title: "Sharps, flats or naturals differ from the page.", text: all };
    if (found.length === 1 && /rest\(s\) in this bar/.test(found[0])) return { title: "The file has another number of rests than the page.", text: all };
    if (found.length === 1 && /head\(s\) in this bar/.test(found[0])) return { title: "The file has another number of notes than the page.", text: all };
    return { text: all };
  },
  "head-not-read": (d, doubt) => {
    const m = /the page draws (\d+) heads? in this bar and the file has (\d+) notes?: (.+?) from the left/.exec(d);
    if (!m) return {};
    const which = [...m[3].matchAll(/head (\d+)/g)].map((x) => x[1]), one = which.length === 1;
    const kind = /small/.test(m[3]) ? "grace note" : "note";
    const at = doubt.suggestions.map((s) => /: (\S+) at beat ([\d.]+)/.exec(s)).find(Boolean);
    return {
      title: one ? `A ${kind} on the page is missing from the file.` : `${which.length} ${kind}s on the page are missing from the file.`,
      text: join(`The page has ${many(m[1], "note")} in this bar and the file has ${m[2]}.`,
        `Counted from the left, number ${list(which)} on the page ${one ? "is" : "are"} not in the file.`,
        at ? `It seems to be ${/^e/.test(value(at[1])) ? "an" : "a"} ${value(at[1])} note at beat ${at[2]}.` : ""),
      ask: "Are all the notes of this bar in the file?",
    };
  },
  "rhythm-as-printed": (d) => ({
    text: `The notes are the same, but the noteheads and beams on the page seem to spell another rhythm than the file has${/tuplet|triplet/.test(d) ? ", with a triplet or a similar group in it" : ""}.`,
  }),
  "bar-count": (d) => {
    let m = /page (\d+) system (\d+): (\d+) bar\(s\) the page has and the recognition does not/.exec(d);
    if (m) return {
      title: `${capital(many(m[3], "bar"))} missing from this line.`,
      text: `By the bar numbers printed on the page, line ${m[2]} of page ${m[1]} has ${many(m[3], "bar")} more than the file. Every bar after it has too low a number in the file.`,
      ask: "Are all the bars of this line in the file?",
    };
    m = /system (\d+): the printed bar numbers give this system (\d+) bar\(s\) \(it starts at bar (\d+)\) and (\d+) were read/.exec(d);
    if (m) return {
      title: `This line should have ${many(m[2], "bar")}, and the file has ${m[4]}.`,
      text: `So say the bar numbers printed at the start of line ${m[1]} (bar ${m[3]}) and of the line after it.`,
    };
    m = /bar number (\d+) on page (\d+)/.exec(d);
    if (m) return { title: `The bar number ${m[1]} was not used.`, text: `It was read on page ${m[2]} and does not fit the numbers of the lines around it, so it was taken for a misreading.` };
    m = /bar (\d+) is a (\d+)-bar rest on the page/.exec(d);
    if (m) return { title: `A rest of ${m[2]} bars was put back at bar ${m[1]}.`, text: "The page prints it, and it had not been read as a long rest." };
    m = /scan shows (\d+) system\(s\) on this page and the reading (\d+)/.exec(d);
    if (m) return {
      title: `The page has ${many(m[1], "line")} of music, and ${m[2]} were read.`,
      text: "The bars of this page could therefore not be counted against the printed bar numbers. Look for a line that is missing from the file.",
      ask: "Are all the lines of this page in the file?",
    };
    m = /one multi-bar rest could not be read; the bar numbers make it (\d+)/.exec(d);
    if (m) return { title: `A rest was set to ${many(m[1], "bar")}.`, text: "Its own number could not be read. The bar numbers printed on this line and the next leave room for that many.", ask: `Does the page print ${m[1]} over the rest?` };
    return {};
  },
  "missing-bars": (d) => {
    let m = /barlines count (\d+) bars? in line (\d+) of page (\d+) and the file holds (\d+)/.exec(d);
    if (m) return {
      title: `${capital(many(Number(m[1]) - Number(m[4]), "bar"))} may be missing from this line.`,
      text: `Line ${m[2]} of page ${m[3]} seems to have ${many(m[1], "bar")} on the page, and the file has ${m[4]}.`,
      ask: "Are all the bars of this line in the file?",
    };
    m = /holds (\d+) bars? from page (\d+), and its own detections show (\d+)/.exec(d);
    if (!m) return {};
    const lines = [...d.matchAll(/line (\d+) \(bars? ([\d-]+)\) holds (\d+) and the page shows (\d+)/g)];
    return {
      title: `${capital(many(Number(m[3]) - Number(m[1]), "bar"))} may be missing from page ${m[2]} of the scan.`,
      text: join(`Page ${m[2]} of the scan seems to have ${many(m[3], "bar")}, and the file has ${m[1]} from it. The bar marked in the reading is where that page begins.`,
        lines.length ? `Look at ${list(lines.map((l) => `line ${l[1]} (bars ${l[2].replace("-", " to ")})`))}.`
          : "Compare the bars of each line of the scan with the reading."),
      ask: "Are all the bars of this page in the file?",
    };
  },
  "rest-count-differs": (d) => {
    const m = /has a rest of (\d+) bars? here and the number over it on the page reads (\d+)/.exec(d);
    return m ? {
      title: `Is this rest ${m[1]} or ${many(m[2], "bar")} long?`,
      text: `The file has a rest of ${many(m[1], "bar")}. The number over it on the page was read as ${m[2]}.`,
      ask: `Does the page print ${m[1]}, as the file has?`,
    } : {};
  },
  "rest-count-unread": (d) => {
    const m = /line (\d+) of this page shows .* with (\d+) over it/.exec(d);
    return m ? {
      title: `A rest of ${many(m[2], "bar")} may be missing.`,
      text: `Line ${m[1]} of this page shows a long rest with ${m[2]} over it, and the file has one bar there or none. Every bar after it has too low a number in the file.`,
    } : {};
  },
  "printed-signature": (d) => {
    let m = /the page prints an? (\S+) time signature on page (\d+), line (\d+) that the file does not have/.exec(d);
    if (m) return { title: `The time signature ${m[1]} is missing from the file.`, text: `The page seems to print it on line ${m[3]} of page ${m[2]}.` };
    m = /the page prints a key signature of (.+?) on page (\d+), line (\d+),? that the file does not have/.exec(d);
    if (m) return { title: `A key signature is missing from the file: ${m[1]}.`, text: `The page seems to print it on line ${m[3]} of page ${m[2]}. Without it the notes after it are wrong in the file.` };
    m = /here and the page prints (\S+): the file now has that/.exec(d) ?? /the page prints an? (\S+) time signature here, which the file did not have/.exec(d)
      ?? /the page prints no change, and (\S+) is still in force: the file now has/.exec(d);
    if (m) return { title: `The time signature was set to ${m[1]}.`, text: "The file had another one here, or none, and the page prints this one.", ask: `Is this bar in ${m[1]} on the page?` };
    m = /the file ha[sd] an? (\S+) time signature here(?: and|;) the page prints ([^\s:;]+)/.exec(d);
    if (m) return { title: `Is the time signature ${m[1]} or ${m[2]}?`, text: `The file has ${m[1]} here, and the page seems to print ${m[2]}.` };
    m = /the file (?:changes the time to|prints an?) (\S+) .*?and the page prints no change(?: of time)? here; (\S+) is still in force/.exec(d);
    if (m) return {
      title: `The file goes to ${m[1]} here, and the page prints no change.`,
      text: `By the page it is still ${m[2]}. A misread rhythm can cause this: check that the bar fills ${m[2]}.`,
      ask: `Is this bar in ${m[1]} on the page?`,
    };
    m = /on page (\d+) and the page (?:does|prints it) on page (\d+): a bar may be on the wrong page/.exec(d);
    if (m) return {
      title: "Is this bar on the right page?",
      text: `A ${/key/.test(d) ? "key" : "time"} signature that the file has on page ${m[1]} is printed on page ${m[2]}. One of the pages may have a bar too few or too many in the file.`,
    };
    return {};
  },
  "signature-flicker": (d) => {
    const q = quoted(d).map(/the clef/.test(d) ? clefSaid : keySaid);
    return q.length < 2 ? {} : {
      title: `Does this line really have ${q[1]}?`,
      text: `The lines before and after it have ${q[0]}, and the file has ${q[1]} on this line alone. If the page shows no change, every note of the line is wrong in the file.`,
      ask: `Does the page print ${q[1]} on this line?`,
    };
  },
  "key-change-late": (d) => {
    const q = quoted(d).map(keySaid), m = /next system, bar (\d+)/.exec(d);
    return q.length < 2 ? {} : {
      title: "Does the key change already on this line?",
      text: `The file goes from ${q[0]} to ${q[1]}${m ? ` at bar ${m[1]}` : ""}, at the start of the next line. If the page prints the new key signature earlier, the bars after it are in the wrong key in the file.`,
      ask: "Is this bar still in the old key on the page?",
    };
  },
  "metre": (_d, doubt) => {
    const m = /the file says (\S+) from this bar/.exec(doubt.resolved);
    return m ? {
      title: `The time signature was set to ${m[1]}.`,
      text: `Another one was read here, and most of the bars from here on do not fill it: they last ${m[1]}.`, ask: `Does the page print ${m[1]} here?`,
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
      text: join("It was read from the picture and did not look right, so it was left out of the file.",
        /file's name spells/.test(d) && words.length > 1 ? `The name of the file you uploaded suggests “${words.at(-1)}”.` : "",
        "You can write it in the piece's details."),
      ask: "Is it right to leave it out?",
    };
    if (/words at the head of the page that were not placed/.test(d) && words.length) return {
      title: words.length === 1 ? `What is “${words[0]}”?` : "What are these words at the top of the page?",
      text: `${words.length === 1 ? "It" : inQuotes(words)} could be part of the title, a name or a heading. Nothing on the page says which, so ${words.length === 1 ? "it is" : "they are"} not in the file. You can write ${words.length === 1 ? "it" : "them"} in the piece's details.`,
      ask: words.length === 1 ? "Is it right to leave it out?" : "Is it right to leave them out?",
    };
    m = /a tempo over bar (\d+) read as '(.+?)'/.exec(d);
    if (m) return { title: `Is the tempo “${m[2]}”?`, text: `It was read from the picture over bar ${m[1]}, but not surely enough to write it in the file.`, ask: "Is it right to leave it out?" };
    m = /^(\w+) '(.+?)' written/.exec(d);
    if (m) return { title: `${m[1] === "part" ? "Name of the part" : capital(m[1])}: “${m[2]}”.`, text: "It was written in the file as the page has it." };
    m = /movement starts at bar (\d+) \('(.+?)'/.exec(d);
    if (m) return { title: `A movement starts at bar ${m[1]}: “${stop(m[2]).slice(0, -1)}”.`, text: "Its heading was found on the page and written in the file." };
    return {};
  },
  "staff-text": (d, doubt) => {
    const words = quoted(d), one = words.length === 1;
    if (!words.length) return {};
    if (doubt.resolved) return {
      title: `${capital(many(words.length, "text"))} over or under the staff.`,
      text: `Written in the file at the bar each stands at on the page: ${inQuotes(words)}.`, ask: "Are the words right, and at the right bars?",
    };
    return {
      title: one ? `“${words[0]}” is not in the file.` : `${words.length} texts on the page are not in the file.`,
      text: `${one ? "It is" : `${inQuotes(words)} are`} printed on the page, and it could not be told which bar ${one ? "it belongs" : "they belong"} to. Words that are not part of the music, such as an order number, can stay out.`,
      ask: one ? "Is it right to leave it out?" : "Is it right to leave them out?",
    };
  },
  "text": (d) => {
    let m = /^text beside the staff read as ['"](.*)['"], which/.exec(d);
    if (m) return { title: `“${m[1]}” does not look like words.`, text: "The file has this beside the staff. It is usually a sign or a smudge that was read as letters.", ask: "Does the page print this?" };
    m = /^read as lyrics under this bar: '(.*)'; if/.exec(d);
    if (m) return { title: `Is “${m[1]}” really sung here?`, text: "The file has it as words to sing. It may be a copyright line or something else printed near the staff.", ask: "Is it sung, by the page?" };
    m = /none of them checked — (.+)$/s.exec(d);
    if (m) return { title: "Titles and names in the file.", text: `They are as they were read, and nothing has checked them: ${stop(m[1])}` };
    return {};
  },
  "rehearsal-marks": (d, doubt) => {
    const m = /^(\d+) box-like shape/.exec(d);
    if (m) return {
      title: "Are there rehearsal letters on the page?",
      text: `${capital(many(m[1], "box", "boxes"))} over the staves could be rehearsal letters, and could not be read as a series such as A, B, C. The file has none of them.`,
      ask: "Is it right that the file has none?",
    };
    const letters = /\((?:the page has: )?((?:[A-Z]{1,2}|\d+)(?: (?:[A-Z]{1,2}|\d+))*)\)/.exec(d)?.[1] ?? /rehearsal (?:mark|letter)\(s\) (.+?) (?:are drawn|stand)/.exec(d)?.[1];
    if (!letters) return {};
    return doubt.resolved ? { title: "Rehearsal letters were written in.", text: `Each stands over the bar the page shows it at: ${letters}.`, ask: "Are they over the right bars?" } : {
      title: `Rehearsal letters missing from the file: ${letters}.`,
      text: "They are on the page, and it could not be told which bars all of them belong to. They can be added in the editor.",
      ask: "Is it right to leave them out?",
    };
  },
  "parts-changed": (d) => {
    let m = /read as (\d+) part\(s\) .* where page (\d+) has (\d+)/.exec(d);
    if (m) return { title: `This page was read as ${many(m[1], "part")}, and page ${m[2]} as ${m[3]}.`, text: "The staves were matched from the top, so music may be in the wrong part. Check which staff is which on this page.", ask: "Is every staff in the right part?" };
    m = /found (\d+) staves on this page where the main reading found (\d+)/.exec(d);
    return m ? { title: `Are there ${m[2]} or ${m[1]} staves on a line?`, text: `The file has ${m[2]} on this page, and another reading found ${m[1]}.` } : {};
  },
  "one-instrument": (d, doubt) => {
    if (doubt.resolved) return { title: "The lines were joined into one part.", text: `Each line has one staff, and the names at the start can be the same player's: ${inQuotes(quoted(d))}.` };
    const names = (/labels differ: (.+)$/.exec(d)?.[1] ?? "").split(" / ").filter(Boolean);
    return names.length ? { title: "Are all these lines the same player?", text: `The names at the start of the lines differ: ${inQuotes(names)}. They were kept as separate parts.`, ask: "Are they different players, as in the file?" } : {};
  },
  "split-bar": (d) => {
    const m = /bars (\d+) to (\d+)/.exec(d);
    return m ? { title: `Are bars ${m[1]} to ${m[2]} one bar on the page?`, text: "Each begins where the one before it stopped, and no barline was seen between them.", ask: "Does the page have a barline between them?" } : {};
  },
  "structural-repair": (d) => {
    const m = /^measure (\d+)/.exec(d);
    return { title: `A repair of the file${m ? ` in bar ${m[1]}` : ""}.`, text: "Something would have stopped other programs from opening the file, and was put right. No notes were changed." };
  },
  "repeat-sign-unread": (_d, doubt) => doubt.resolved ? {} : {
    title: "Is this empty bar a repeat sign?",
    text: "Nothing was read in this bar, and other bars of this page are printed as a repeat sign (a slanted line with two dots), which means: play the bar before again.",
    ask: "Is this bar empty on the page too?",
  },
  "two-bar-repeat": (_d, doubt) => ({
    title: "A sign here repeats the last two bars.",
    text: doubt.resolved ? "It is marked in the file over the bars it stands for."
      : "The file has only one bar for it, so a bar is missing here and every bar after it has too low a number.",
  }),
  "multi-bar-repeat": (d) => {
    const m = /a sign with (\d+) over it here, across bars (\d+)-(\d+)/.exec(d);
    return m ? { title: `A sign here repeats the last ${m[1]} bars.`, text: `It stands over bars ${m[2]} to ${m[3]} and means that the ${m[1]} bars before them are played again. The sign is in the file; the notes are not written out.` } : {};
  },
  "notehead-differs": (d) => {
    const where = new Set([...d.matchAll(/@[\d.]+/g)].map((m) => m[0])).size, some = where > 1 ? `${where} notes` : "a note";
    if (/ordinary head where the file has a cross/.test(d)) return { title: `Should ${some} here really have a cross?`, text: "The file has a cross for a notehead, and the page seems to print an ordinary one." };
    const shape = /triangle/.test(d) ? "a triangle" : /prints a cross/.test(d) ? "a cross" : "";
    return shape ? { title: where > 1 ? `Do ${where} notes here have ${shape} for a head?` : `Does a note here have ${shape} for a head?`, text: `The page seems to print ${shape}, and the file has an ordinary notehead. The shape can mean another instrument or way of playing.` }
      : { title: where > 1 ? `Do ${where} notes here have special noteheads?` : "Does a note here have a special notehead?", text: "The page prints something that is neither an ordinary notehead nor a cross." };
  },
  "noteheads-as-printed": (d) => ({
    title: "Noteheads were set to the shape on the page.",
    text: /cross/.test(d) && !/circle/.test(d) ? "The file had ordinary noteheads where the page prints crosses." : "The file had another shape here.",
  }),
  "roll-not-written": (d) => {
    const n = Number(/^(\d+) notes? /.exec(d)?.[1] ?? 1), page = /on this page/.test(d), one = n === 1;
    return {
      title: one ? "A roll on the page is missing from the file." : `${n} rolls on the page are missing from the file.`,
      text: `${page ? "On this page" : "In this bar"}, ${many(n, "note")} ${one ? "has" : "have"} strokes across the stem, and it could not be told which ${one ? "note of the file that is" : "notes of the file those are"}. Add ${one ? "it" : "them"} in the editor.`,
      ask: one ? "Is the roll in the file after all?" : "Are the rolls in the file after all?",
    };
  },
  "engines-write-differently": () => ({
    text: "Both have the notes on the same lines, but under different clefs, so they sound different. The clef on the page settles it.",
    ask: "Is the clef in the file the one on the page?",
  }),
  "octave-clef": (d) => {
    const m = /clef with an? (\d+)/.exec(d);
    return m ? { title: `Is the small number at the clef really ${m[1]}?`, text: "An 8 means one octave and a 15 two, and one can be taken for the other. Then every note of this staff is an octave out.", ask: `Does the page print ${m[1]}?` } : {};
  },
  "not-checked": (d) => {
    const m = /^bars (\d+) to (\d+)/.exec(d) ?? /^bar (\d+)/.exec(d);
    return m ? { title: m[2] ? `Bars ${m[1]} to ${m[2]} were only read once.` : `Bar ${m[1]} was only read once.`, text: "There is nothing to hold them against, so a mistake would not show. Nothing says that anything is wrong." } : {};
  },
  "repeat-signs": (d) => {
    const m = /: bars? ([\d, ]+\d)/.exec(d);
    return { title: "Repeat signs were written out.", text: `The page prints these bars as a sign that means “the bar before again”, and the file has its notes written out${m ? `: ${m[1]}` : ""}.` };
  },
  "written-as-printed": (d, doubt) => {
    if (!doubt.resolved) return /hairpin/.test(d) ? { title: "A hairpin on the page is missing from the file.", text: "It could not be told which bar it starts or ends in. Add it in the editor.", ask: "Is it right to leave it out?" } : {};
    const m = /^a rest of (\d+) bars/.exec(d);
    if (m) return { title: `A rest of ${many(m[1], "bar")}.`, text: `The number ${m[1]} over it was read off the page. If it is wrong, every bar after it has the wrong number.`, ask: `Does the page print ${m[1]}?` };
    return { title: `Changed to what the page prints: ${doubt.resolved}.`, text: "The file had something else here at first." };
  },
};

// What stands where the detail has no shape known here: true of every doubt of
// the kind.  Its line in the list is `KINDS`, in lib/doubts.ts.
const PLAIN: Record<string, string> = {
  "bar-length": "Look for a note or rest that is missing, too long or too short.",
  "readings-disagree": TWICE,
  "second-reading-differs": TWICE,
  "engines-differ": "Two different programs read this bar, and they do not agree.",
  "rest-and-notes": "The file has a rest that fills the whole bar together with notes. Either the bar is empty on the page, or the rest should not be there.",
  "voice-rests-alone": "That can be right. It can also be a bar that is empty on the page, where notes were read that are not there.",
  "signature-flicker": "If the page shows no change, every note of this line is wrong in the file.",
  "instrument": "It decides which sound the notes are played back with.",
  "key-change-late": "Look for a new key signature earlier, on the line before.",
  "parts-changed": "Music may be in the wrong part. Check which staff is which on this page.",
  "page-failed": "For a cover, a list of instruments or an empty page that is as it should be. If there is music on it, that music is missing from the file.",
  "drum-notation": "Every staff on it has a percussion clef. Crosses that are not on the page may have been read.",
  "noteheads-from-second-engine": "Look at the crosses and other special noteheads: some may not be on the page.",
  "detections-differ": "Something seen on the page did not end up in the file, or the other way round.",
  "cut-off-line": "The picture ends in the middle of a line of music.",
  "second-engine-wrote": "The usual reader divided the staves into players in another way on each page, so the whole file is the second engine's reading, and nothing has checked it.",
  "printed-signature": "Compare the time signature or key signature on the page with the file's.",
  "rest-count-unread": "The page has the thick line of a long rest here, and the number over it could not be read. Every bar after it has too low a number in the file.",
  "drawing-differs": "The notes drawn in this PDF were compared with the file one by one, and this bar did not match.",
  "repeat-sign-in-notes": "It may mean that a beat is to be played again, which the file does not have.",
  "bar-put-in": "Only one of two readings had it, and the barlines on the page show room for it. The bars after it were renumbered.",
  "one-line-staff": "Check that the notes of these staves are the ones the page prints.",
  "roll-not-written": "Look for strokes across the stems.",
};

const ASKS: Record<string, string> = {
  "page-failed": "Is it right that the file has nothing from this page?",
  "rest-and-notes": "Does the page print both the rest and the notes?",
  "voice-rests-alone": "Does the page print both the notes and the rest?",
  "bar-put-in": "Is this bar on the page?",
};

// What was done by itself about a doubt of any kind, by how its `resolved` begins.
const DONE: [RegExp, string][] = [
  [/^there is no staff on this page/, "There is no staff on the page, so it was taken for a cover or a page of text."],
  [/own drawing agrees/, "The notes drawn in the PDF were then compared with the file one by one, and they agree. There should be nothing to do."],
  [/holds every bar the page draws/, "The barlines drawn in the PDF were then counted, and the file now has every bar. There should be nothing to do."],
  [/values the page draws|page draws in this bar is written|note is written as/, "It was then put right from the notes drawn in the PDF."],
  [/written where the page draws|written from the page's own text|are the ones the page draws/, "It was then put right from what is drawn in the PDF."],
  [/second reading/, "The second reading was used in the file, because more speaks for it."],
  [/audiveris/, "The second engine's reading was used in the file, because more speaks for it."],
  [/^put in/, "It was put in."],
  [/^used the reading at/, "The reading that fills the bar was used in the file."],
];
const ITS_OWN = new Set(["written-as-printed", "front-matter", "staff-text", "metre", "rehearsal-marks", "repeat-signs", "structural-repair",
  "noteheads-as-printed", "text", "one-instrument", "bar-put-in"]);

/** What to say of a doubt.  Nothing here needs the reader's source to be understood. */
export function about(doubt: Asked): About {
  let said: Said = {};
  try { said = SAY[doubt.kind]?.(doubt.detail ?? "", doubt) ?? {}; } catch { /* the kind's own sentences stand */ }
  const text = said.text || PLAIN[doubt.kind] || "Compare this with the page.";
  const done = doubt.resolved && !ITS_OWN.has(doubt.kind) ? DONE.find(([how]) => how.test(doubt.resolved))?.[1] ?? "" : "";
  return {
    title: said.title || KINDS[doubt.kind] || "Something to check.",
    text: join(text, done),
    ask: said.ask && !done ? said.ask : doubt.resolved && !ASKS[doubt.kind] ? "Does the file match the page now?" : ASKS[doubt.kind] ?? MATCHES,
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
