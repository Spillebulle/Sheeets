import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { about, difference, keySaid, warningsSaid } from "./about";

const of = (kind: string, detail = "", resolved = "", suggestions: string[] = []) => about({ kind, detail, resolved, suggestions });
const all = (a: { title: string; text: string; ask: string }) => `${a.title} ${a.text} ${a.ask}`;

describe("what a doubt is about, in words", () => {
  const kinds: string[] = JSON.parse(readFileSync("../tests/doubt_kinds.json", "utf8"));

  it("every kind says something whatever its detail is, and asks a question", () => {
    for (const kind of [...kinds, "something-new"]) for (const resolved of ["", "done somehow"]) {
      const said = of(kind, "words of a shape nothing here knows", resolved);
      expect(said.title, kind).toMatch(/^[A-Z“].*[.?”]$/);
      expect(said.text, kind).toMatch(/[.”]$/);
      expect(said.ask, kind).toMatch(/^[A-Z].*\?$/);
      expect(all(said), kind).not.toMatch(/—|undefined|NaN|engine's own|detector|\(s\)/);
    }
  });

  it("the reader's own language is never shown", () => {
    // Shapes taken from real readings.  Each of them was shown as it stands.
    const real: [string, string, string?, string[]?][] = [
      ["bar-length", "adds up to 5/4 of a whole note where the metre asks for 3/4", "", ["voice 1 was 2/3 of a bar too long; 2/3 of rest was taken out"]],
      ["second-reading-differs", "copisteria read this bar twice, the second time with its other detector, and the two differ: this file has D#5@0+0.5 Bb4@1.5+0.25 where its second reading has D5@0+0.5 B4@1.5+0.25 Bb4@1.75+0.25; the page's own drawing differs from the file: the page draws 15 head(s) in this bar and the file has 14 note(s)"],
      ["engines-differ", "read twice and the two differ: main reading has Bb4@0+1.33333 where the reading at audiveris has Bb4@0+2 Gb4@2+2; copisteria, reading the page again with its other detector, read this bar differently from its first reading"],
      ["detections-differ", "copisteria's reading of the page has different notes here from its file: read and not written 1 eighth, 4 16th", "", ["note values as read: 2 eighth, 8 16th"]],
      ["missing-bars", "copisteria's own barlines count 5 bars in line 4 of page 1 and the file holds 4; audiveris has 5 there, and a bar before bar 27 that the file has not: x:C5@0+0.5.  Not put in: as audiveris read it, it does not add up"],
      ["notehead-differs", "the page prints a triangle notehead, point down, that nothing else here confirms at B4@0.25, B4@0.75; the file was not changed"],
      ["bar-count", "page 4 system 8: 4 bar(s) the page has and the recognition does not; nothing was put in, so every bar after this system is numbered 4 too low"],
      ["two-bar-repeat", "copisteria saw a two-bar repeat sign here (multiRpt 0.96) and wrote one bar"],
    ];
    for (const [kind, detail, resolved, suggestions] of real) {
      expect(all(of(kind, detail, resolved, suggestions)), kind).not.toMatch(/copisteria|audiveris|detector|@\d|\(s\)|whole note|voice 1|multiRpt|system|recognition|head\(/i);
    }
  });

  it("a file of several printed parts names them, and a copy left out is said", () => {
    const several = of("several-parts", "the original holds 2 printed parts, one after another: Timpani (pages 1 to 2, 84 bars); Percussion 1 (page 3, 63 bars). Each was read on its own and they stand under one another, all from their own bar 1; the shorter ones are filled with empty bars at the end", "read as 2 parts");
    expect(several.title).toBe("The original holds 2 printed parts.");
    expect(several.text).toContain("Timpani (pages 1 to 2, 84 bars); Percussion 1 (page 3, 63 bars).");
    expect(several.text).toContain("Split into separate pieces");
    const twice = of("sheet-cut", "this sheet holds 2 separate cards, both with the same name and the same music; it is in the reading once", "the copy left out");
    expect(twice.title).toBe("The same part is printed more than once on this sheet.");
    expect(twice.text).toContain("in the reading once");
    expect(of("sheet-cut", "this sheet holds 2 separate cards, read from the top; 'Snare Drum' stands on more than one of them, not with the very same music, so each is a part of its own", "read apart").title).toContain("the same name");
    const print = "the same music is printed twice on this sheet and the two were not read the same: ";
    expect(of("second-reading-differs", print + "this file has C5@0+1 where its second reading has D5@0+1").text).toBe("This part is printed twice on the sheet, and each print was read. The rhythm is the same and the pitch of 1 note differs.");
    expect(of("second-reading-differs", print + "the notes are the same, with 1 of them rolled in this file and 0 in the second reading").text).toContain("The reading has 1 roll here, and the second reading has 0.");
    expect(of("sheet-cut", "this sheet holds two facing pages, read left, then right", "read apart").text).toContain("left one first");
  });

  it("a part whose first page was not added says where it begins", () => {
    const later = of("part-begins-later", "Percussion 2 begins at bar 60 in the original: its first 59 bar(s) are on a page that is missing from the original, and they are not in the reading");
    expect(later.title).toBe("Percussion 2 begins at bar 60.");
    expect(later.ask).toContain("the number 60");
    expect(of("part-begins-later", "Percussion 2 begins on a later page of its own in the original, and no number was read over its first bar; it is numbered from 1").ask).toContain("bar 1");
  });

  it("a bar that does not add up says how long it is and which way to look", () => {
    const long = of("bar-length", "adds up to 5/4 of a whole note where the metre asks for 3/4");
    expect(long.title).toBe("Too many beats in this bar.");
    expect(long.text).toContain("lasts 5 quarter notes, and the time signature asks for 3 quarter notes");
    expect(of("bar-length", "adds up to 3/8 of a whole note where the metre asks for 1/2").text).toContain("lasts 1½ quarter notes");
    expect(of("bar-length", "adds up to 1/4 of a whole note where the metre asks for 1/2").text).toContain("lasts 1 quarter note,");
    expect(of("bar-length", "adds up to 1/3 of a whole note where the metre asks for 1/2").text).toBe("Look for a note or rest that is missing, or that is too short.");
    expect(of("bar-length", "adds up to 0 of a whole note where the metre asks for 1/2").ask).toBe("Is this bar empty on the original too?");
  });

  it("two readings are told apart by what a person would look for", () => {
    expect(difference("C5@0+1", "D5@0+1")).toBe("The rhythm is the same and the pitch of 1 note differs.");
    expect(difference("C5@0+1 D5@1+1", "C5@0+0.5 D5@0.5+1")).toBe("The pitches are the same and the rhythm differs.");
    expect(difference("C5@0+1", "C5@0+2")).toBe("The pitches are the same and the note lengths differ.");
    expect(difference("(empty)", "C5@0+1 D5@1+1")).toBe("The second reading has 2 notes more.");
    expect(difference("x:C5@0+1", "C5@0+1")).toBe("The notes are the same, with another notehead.");
    expect(difference("C5@0+1", "(empty)", "the second engine")).toBe("The reading has 1 note more than the second engine.");
    expect(difference("(empty)", "(empty)")).toBe("");
  });

  it("what the page's own drawing has is said in words", () => {
    const one = of("drawing-differs", "this bar was read from the page's own drawing and the file has another: at beat 4 the note sounds natural by the signs drawn and the file has it flat");
    expect(one.title).toBe("A note is flat in the reading and natural on the original.");
    expect(one.text).toContain("beat 4");
    const two = of("drawing-differs", "this bar was read from the page's own drawing and the file has another: the page draws 1 rest(s) in this bar and the file has 2");
    expect(two.text).toBe("The original has 1 rest in this bar and the reading has 2.");
  });

  it("a note that is missing is pointed at", () => {
    const said = of("head-not-read", "the page draws 12 heads in this bar and the file has 11 notes: head 8 from the left, in the PDF's own drawing, has no note here.  No reading holds it, so nothing was put in", "",
      ["write the missing note in from the page: 16th at beat 2.75, with which the bar fills 3/4"]);
    expect(said.title).toBe("A note on the original is missing from the reading.");
    expect(said.text).toContain("number 8 on the original");
    expect(said.text).toContain("a sixteenth note at beat 2.75");
    const more = of("head-not-read", "the page draws 9 heads in this bar and the file has 6 notes: head 2, head 5, head 8 from the left, in the PDF's own drawing, has no note here");
    expect(more.title).toBe("3 notes on the original are missing from the reading.");
    expect(more.text).toContain("number 2, 5 and 8 on the original are not");
  });

  it("keys and clefs have their names", () => {
    expect([keySaid("0"), keySaid("-1"), keySaid("3")]).toEqual(["no sharps or flats", "1 flat", "3 sharps"]);
    expect(of("signature-flicker", "the clef changes for this one system and changes back at the next ('F 4' -> 'G 2' -> 'F 4'); if the page does not print a change, …").title)
      .toBe("Does this line really have the treble clef?");
    expect(of("key-change-late", "the key signature changes ('-2' -> '0') at the head of the next system, bar 38, and no change was read on this line").text)
      .toContain("from 2 flats to no sharps or flats at bar 38");
  });

  it("words are quoted whole, with an apostrophe in the sentence round them", () => {
    const said = of("staff-text", "3 text(s) above and below the staff written at their bars as the file's own text has them: bar 63 'Slower'; bar 70 'con l'arco'; bar 71 'To Tri.'", "written as the page prints them");
    expect(said.text).toContain("“Slower”, “con l'arco” and “To Tri.”.");
    const title = of("front-matter", "title read as 'Grnad Mrach' (read from the image, 0 % sure) and not written: the words were not read cleanly; the file's name spells those words 'Grand March'");
    expect(title.title).toBe("Is the title “Grnad Mrach”?");
    expect(title.text).toContain("suggests “Grand March”");
  });

  it("every question is answered by yes where the file is right", () => {
    // "Yes" is stored as right and "No" as wrong, so no question may be the other way round.
    expect(of("missing-bars", "copisteria's file holds 54 bars from page 1, and its own detections show 56 on the page").ask).toBe("Are all the bars of this page in the reading?");
    expect(of("engines-differ", "the reading at audiveris has 3 bar(s) just before this one that this file does not: a bar's rest").ask).toBe("Are all the bars in the reading?");
    expect(of("split-bar", "bars 34 to 35 look like one printed bar cut in 2 pieces").ask).toBe("Does the original print a barline between them?");
    expect(of("rest-count-differs", "the file has a rest of 4 bars here and the number over it on the page reads 1; the file is unchanged").ask).toBe("Does the original print 4, as the reading has?");
  });

  it("a doubt the drawing settled says so", () => {
    const said = of("engines-differ", "the reading at audiveris has no bar here at all", "the page's own drawing agrees with the file");
    expect(said.text).toContain("nothing to do");
    expect(said.ask).toBe("Does the reading match the original now?");
  });

  it("a change to what the page prints says which change it was", () => {
    expect(of("written-as-printed", "", "fermata written as the page draws it").title).toBe("Changed to what the original prints: fermata written as the original draws it.");
  });

  it("a doubt written in the two names is said as one written before them", () => {
    // The server writes "the original" and "the reading" since Task 17; a piece
    // read before keeps "the page" and "the file" until it is read again.
    const old = of("drawing-differs", "this bar was read from the page's own drawing and the file has another: the page draws 1 rest(s) in this bar and the file has 2");
    const now = of("drawing-differs", "this bar was read from the original's own drawing and the reading has another: the original draws 1 rest(s) in this bar and the reading has 2");
    expect(now).toEqual(old);
    expect(now.text).toBe("The original has 1 rest in this bar and the reading has 2.");
    const hand = "the number over this long rest is written by hand, or in a type only one of the two number readers knows, and such a 3 is easily read as a 5: hold the rest's length against the original";
    expect(of("rest-count-differs", `the reading has a rest of 5 bars here: ${hand}`)).toMatchObject({ title: "Is this rest 5 bars long?", ask: "Does the original print 5, as the reading has?" });
    expect(about({ kind: "rest-count-differs", detail: hand, resolved: "", suggestions: [], bars: [3, 9, 20, 31] }).title).toBe("Are these 4 rests the right length?");
    expect(of("rest-count-differs", "the reading has a rest of 4 bars here and the number over it on the original reads 1; the reading is unchanged").ask)
      .toBe("Does the original print 4, as the reading has?");
    expect(of("metre", "", "the reading says 3/4 from this bar").title).toBe("The time signature was set to 3/4.");
    // front_matter.py writes "; the original's file name spells those words '...'" since the two names
    expect(of("front-matter", "title read as 'Grnad Mrach' (read from the image, 0 % sure) and not written: the words were not read cleanly; the original's file name spells those words 'Grand March'").text)
      .toContain("The original's file name suggests “Grand March”");
  });

  it("a warning is said once, without engines' names", () => {
    expect(warningsSaid(["page 1 (deskew reading): copisteria found no music on page001-deskew.png", "page 1 (again reading): copisteria found no music on x.png", "audiveris was not run"]))
      .toEqual(["No music was found on page 1.", "The second engine was not run"]);
  });
});

describe("one cause in many bars, and where the music goes on", () => {
  const ask = (kind: string, detail: string, more = {}) => about({ kind, detail, resolved: "", suggestions: [], ...more });
  it("asks of a run of signs with two slashes, and of pitches under a percussion clef, where yes leaves it as it is", () => {
    const signs = ask("repeat-sign-two-slashes", "", { bars: [4, 5, 6, 7] }), clef = ask("pitched-under-percussion-clef", "", { bars: [0, 1] });
    expect(signs.title).toBe("Do the signs in these 4 bars repeat two bars by turns?");
    expect(signs.ask).toMatch(/^Are the two bars played by turns here\?/);
    expect(clef.ask).toMatch(/^Is it right that these notes have no pitch\?/);
  });
  it("says how many bars it is, and asks once of all", () => {
    const heads = [0, 1, 2, 3, 4].map((k) => [k, "G5", 1] as [number, string, number]);
    expect(ask("notehead-differs", "the original prints crosses.  Bars: 1-4.", { bars: [0, 1, 2, 3], heads, shape: "x" }).title).toBe("Do 5 notes in 4 bars have a cross for a head?");
    expect(ask("notehead-differs", "", { bars: [0, 1, 2, 3], heads, shape: null }).title).toBe("Do 5 notes in 4 bars have special noteheads?");
    expect(ask("bar-length", "these bars all add up to 1/2 of a whole note where the metre asks for 3/4.  Bars: 1-4.", { bars: [0, 1, 2, 3] }).title).toBe("These 4 bars do not add up to their time signature.");
    const other = ask("second-reading-differs", "another clef.  Bars: 1-4.", { bars: [0, 1, 2, 3] });
    expect([other.title, other.ask]).toEqual(["Two readings of this bar differ, in 4 bars.", "Does the reading match the original in these bars?"]);
  });
  it("says which bars repeat it under a sign, and asks as of the bar itself", () => {
    const said = ask("nothing-read", "nothing was read from beat 3 to 5 of this bar, no note and no rest.  Repeated under a sign, and right when this is: bars 5, 6", { repeats: [4, 5] });
    expect(said).toMatchObject({ title: "Part of this bar was not read.", ask: "Is it right that nothing stands there?" });
    expect(said.text).toBe("Nothing was read from beat 3 to 5. The original may print a note or a rest there. Bars 5, 6 repeat it under a repeat sign: your answer holds there too.");
    expect(ask("bar-length", "off.", { resolved: "this bar stands under a sign that repeats a bar which is asked about: the answer there is the answer here" }).text).toContain("the answer there holds here too");
  });
  it("words the questions of 1 January 2027: accidentals, framed numbers, a bar filled from its like, a rest drawn by hand", () => {
    const t = (kind: string, d: string) => ask(kind, d).title;
    expect([
      t("accidental-unexplained", "F4, C5 is sharp or flat in the reading with no sign in the bar, in the key or across a tie, and the original does not settle it: something stands before the note"),
      t("accidental-unexplained", "the original prints a sharp, flat or natural in this bar with no note read after it: a note may be missing"),
      t("rehearsal-marks", "the original has the boxed number 33 over this bar, and no bar of the reading begins there: a bar is missing or run together with this one; the number is not written"),
      t("rehearsal-marks", "the original has the boxed number 33 over this bar, and the reading counts it as bar 31: bars before it are missing or too many"),
      t("rehearsal-marks", "the original has a boxed number over this bar that was read as 7, out of order with the others: it is not written"),
      t("rehearsal-marks", "5 boxed number(s) stand over the staves (9, 17, 25, 33, 41), and the bars under them have other numbers in the reading: bars may be missing or too many; none was written"),
      t("nothing-read", "nothing was read from beat 3 to 5 of this bar, no note and no rest; bars 2, 9 of the piece hold the rest of it and C5 there, and that is written in.  Look at it: it was not seen in this bar"),
      t("rest-count-unread", "the original draws a rest of several bars here by hand, as two small blocks with a number between them, and the number was not read"),
    ]).toEqual(["Is F4 or C5 really sharp or flat here?", "A note may be missing in this bar.", "No bar of the reading begins under the framed number 33.", "The original numbers this bar 33, and the reading 31.",
      "Is the number in the frame here really 7?", "The framed numbers do not fit the reading's bars.", "Part of this bar was filled from a bar like it.", "A rest of several bars is drawn here by hand."]);
  });
  it("says what is missing of a Dal Segno", () => {
    const said = (d: string) => ask("playing-order", d).title;
    expect([
      said("the original has \u201cDal Segno\u201d, or nearly that, above the staff here: it says where to go on from, and it was not read surely enough to write"),
      said("the original says at bar 40 to go back to the sign (segno), and the reading has no such sign before it: until it is written, this is played from the beginning"),
      said("the original says at bar 40 to go on to the coda, and the reading has no coda sign after it: until it is written, the music is played straight on"),
      said("a coda stands at bar 60, and nothing that was read says to go to it (To Coda, D.S., D.C.): the music is played straight on"),
      said("a segno the original has at bar 7 had been missed: written in by its shape"),
      said("a coda was read at bar 7, and what the original has there does not have that sign's shape (most often a number, in a circle or over a rest): taken out"),
      said("what the original has over bar 7 has the shape of a segno, and nothing else in this part says to go there: it was not written"),
    ]).toEqual(["Does it say \u201cDal Segno\u201d here?", "Where is the segno sign this goes back to?", "Where does the coda begin?", "What sends the player to this coda sign?",
      "A segno sign was put in at bar 7.", "A coda sign was taken out at bar 7.", "Is this a segno sign?"]);
    expect([
      said("the original has a bracket over bars 4, 6 and the number in it was not read: written as the first time's, and no bracket for another time was read after it"),
      said("the bracket over bars 4, 6 is time 1, 2, 3 and runs to its repeat sign"),
      said("the bracket over bar 7 is time 2"),
      said("a bracket for the first time stands at bar 4 and no end of a repeat was read after it: these bars are played once"),
      said("a bracket for the first time stands at bar 4 and none for the second was read after its repeat"),
      said("the bracket of the first time written over bars 4, 6: the words there begin with its number, and the second one follows the repeat"),
      said("a bracket for time 2, 3 stands at bar 7 and none for the time before it was read: the bars that belong to that time alone are played every time"),
    ]).toEqual(["Which time is this bracket for?", "The bracket over bars 4, 6 was set to times 1, 2 and 3.", "The bracket over bar 7 was set to time 2.", "Where does this first ending go back?",
      "Where is the second ending?", "A bracket for the first time was put in over bars 4, 6.", "Where is the ending before this one?"]);
    expect(ask("written-as-printed", "the original does not count its first bar: the numbers it prints at its lines run from the bar after it", { resolved: "not counted: bar 0" }).title).toBe("The first bar is not counted.");
    expect(ask("nothing-read", "nothing was read in bars 4, 9, no note and no rest: what the original prints there is not known").title).toBe("Nothing was read in bars 4, 9.");
  });
});
