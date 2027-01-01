"""Each bar of the file held against what a drawn page draws in it (`confirm`).

Each test draws a page (`drawn_page`) with its stems, beams, dots, rests and
accidentals, and writes the file that goes with it or one that is wrong in one
way.  No PDF and no score.  The figures are in `NOTES.md`, "The page's own
drawing against the file"; `tools/plant.py` is the same on real pages.
"""

from fractions import Fraction
from xml.etree import ElementTree as ET

import pytest
from drawn_page import DOWN, LEFT, MUSIC, SPACE, TOP, WIDE, Page

from sheeets import (confirm, drawn_bars, review, rhythm, ruled, transcribe, two_engines,
                     vector, witness)
from sheeets.transcribe import Doubt, PageRead, TranscribeResult

HALF, DOT, SHARP, FLAT, EIGHTH_REST, QUARTER_REST, GCLEF, FLAG, THREE = range(300, 309)
LETTERS = "CDEFGAB"
QUARTERS = {"16th": 0.25, "eighth": 0.5, "quarter": 1, "half": 2, "whole": 4}
DIVISIONS = 24


def height(name):
    """How many steps a note stands over the middle line under a G clef."""
    return LETTERS.index(name[0]) + 7 * int(name[-1]) - (6 + 7 * 4)


class Drawn(Page):
    """A page with its characters as the PDF draws them, in G."""

    def __init__(self):
        super().__init__()
        # Enough of every character elsewhere on the page for it to be known.
        self.rows = 0

    def glyph(self, font, code, x, y, size=56.0, wide=16.0):
        super().glyph(font, code, x, y, size, wide)
        self.layer.marks.append(self.layer.glyphs[-1])

    def sign(self, code, name, x, y, wide=10.0, tall=12.0):
        self.glyph(MUSIC, code, x, y, wide=wide)
        self.boxes.append((name, [x, y - tall, x + wide, y + tall]))

    def chord(self, x, y, names, value="quarter", beams=0, dot=False, sharp=False):
        """Heads on one stem going up; returns the stem's (x, top)."""
        ys = [y - height(n) * SPACE / 2 for n in names]
        for at in ys:
            self.glyph(MUSIC, HALF if value == "half" else 207, x, at)
            self.boxes.append((f"note_{value}", [x, at - 7, x + 16, at + 7]))
            if dot:
                self.sign(DOT, "dots_1", x + 22, at - (SPACE / 2 if height(names[0]) % 2 == 0
                                                       else 0), 4.0, 4.0)
        if sharp:
            self.sign(SHARP, "accid_sharp", x - 14, ys[0])
        top = min(ys) - 3.2 * SPACE
        self.layer.strokes.append(vector.Stroke(x + 15, top, x + 15, max(ys), 1.0))
        return x + 15, top

    def beam(self, a, b, level=0):
        at = level * 0.75 * SPACE + 0.25 * SPACE
        self.layer.slabs.append(vector.Slab(a[0], b[0], a[1] + at, b[1] + at, 0.5 * SPACE))

    def rested(self, x, y, value="quarter"):
        self.sign({"quarter": QUARTER_REST, "eighth": EIGHTH_REST}[value], f"rest_{value}", x, y)

    def staff_of(self, *bars):
        """One line of `bars`, each a function that draws from (x, y)."""
        y = TOP + self.rows * DOWN
        self.rows += 1
        self.staff(y, LEFT, LEFT + WIDE * len(bars))
        self.sign(GCLEF, "clef_G2", LEFT + 4, y + SPACE, 20.0, 30.0)
        if self.rows == 1:
            self.metre(LEFT + 40, y, 4, 4)
        for k, bar in enumerate(bars):
            x = LEFT + WIDE * k
            self.upright(x + WIDE, y - 2 * SPACE, y + 2 * SPACE)
            bar(self, x + 90, y)
        return y


def known(page, x, y):
    """A bar with the signs the others use: a quarter with a dot, a sharp, a
    half note, an eighth rest.  3/8 + ... = 4/4."""
    page.chord(x, y, ["G4"], dot=True, sharp=True)
    page.rested(x + 50, y, "eighth")
    page.chord(x + 100, y, ["A4"], "half")


KNOWN = [("G4", "quarter", dict(dot=1, alter=1)), (None, "eighth", {}), ("A4", "half", {})]


def fours(page, x, y):
    for k, name in enumerate(("G4", "A4", "B4", "C5")):
        page.chord(x + 50 * k, y, [name])


FOURS = [("G4", "quarter", {}), ("A4", "quarter", {}), ("B4", "quarter", {}), ("C5", "quarter", {})]


def mixed(page, x, y):
    """Two beamed eighths, a chord, a quarter rest, a quarter with a sharp."""
    a, b = page.chord(x, y, ["G4"], "eighth"), page.chord(x + 35, y, ["G4"], "eighth")
    page.beam(a, b)
    page.chord(x + 75, y, ["G4", "B4"])
    page.rested(x + 110, y)
    page.chord(x + 165, y, ["F4"], sharp=True)


MIXED = [("G4", "eighth", {}), ("G4", "eighth", {}), ("G4 B4", "quarter", {}), (None, "quarter", {}),
         ("F4", "quarter", dict(alter=1))]


def bar_of(notes):
    out = ""
    for names, value, more in notes:
        ticks = int(QUARTERS[value] * DIVISIONS * (1.5 if more.get("dot") else 1))
        for k, name in enumerate((names or "-").split()):
            alter = f"<alter>{more['alter']}</alter>" if more.get("alter") else ""
            what = "<rest/>" if names is None else \
                f"<pitch><step>{name[0]}</step>{alter}<octave>{name[-1]}</octave></pitch>"
            out += ("<note>" + ("<chord/>" if k else "") + what
                    + f"<duration>{ticks}</duration><voice>1</voice><type>{value}</type>"
                    + "<dot/>" * more.get("dot", 0) + "</note>")
    return out


def score(*bars):
    head = (f"<attributes><divisions>{DIVISIONS}</divisions><key><fifths>0</fifths></key>"
            "<time><beats>4</beats><beat-type>4</beat-type></time>"
            "<clef><sign>G</sign><line>2</line></clef></attributes>")
    body = "".join(f'<measure number="{k + 1}">{"" if k else head}{bar_of(bar)}</measure>'
                   for k, bar in enumerate(bars))
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list>'
        f'<part id="P1">{body}</part></score-partwise>'))


def held(page, tree):
    bars = len(tree.getroot().find("part").findall("measure"))
    return confirm.check(tree, [PageRead(page=1, first_measure=0, measures=bars, parts=1)],
                         {1: page.layer}, {1: page.boxes})


@pytest.fixture
def page():
    """Two bars to look at, on a page whose signs are all known."""
    out = Drawn()
    out.staff_of(mixed, fours, known)
    out.staff_of(known, known, known)
    out.staff_of(mixed, mixed, fours)
    return out


def file(first=MIXED, second=FOURS):
    return score(first, second, KNOWN, KNOWN, KNOWN, KNOWN, MIXED, MIXED, FOURS)


def test_a_bar_that_is_what_the_page_draws_is_confirmed(page):
    found = held(page, file())
    assert [(v.measure, v.what, v.why) for v in found] \
        == [(k, confirm.AGREES, []) for k in range(9)]


def change(bar, at, **to):
    out = [list(one) for one in bar]
    for name, value in to.items():
        out[at][{"names": 0, "value": 1, "more": 2}[name]] = value
    return [tuple(one) for one in out]


@pytest.mark.parametrize("wrong, says", [
    (change(MIXED, 0, names="A4"), "1 step(s) lower"),
    (change(MIXED, 4, more={}), "sharp by the signs drawn"),
    (change(MIXED, 2, names="G4"), "5 head(s) in this bar and the reading has 4"),
    (change(change(MIXED, 0, value="quarter"), 2, value="eighth"), "at beat 1 the original draws"),
    (change(change(MIXED, 0, more=dict(dot=1)), 1, value="16th"), "a dotted eighth"),
    (change(MIXED, 3, names="B4"), "head(s) in this bar"),
    ([MIXED[0], MIXED[1], MIXED[3], MIXED[2], MIXED[4]], "a quarter rest"),
    (MIXED[:-1], "head(s) in this bar"),
])
def test_a_bar_wrong_in_one_thing_is_not_confirmed_and_the_thing_is_said(page, wrong, says):
    """`tools/plant.py` plants twenty-four kinds of error in every confirmed
    bar of real drawn pages; `NOTES.md` has how many are still confirmed."""
    found = held(page, file(wrong))
    assert found[0].what == confirm.DIFFERS
    assert says in "; ".join(found[0].why)
    assert all(v.what == confirm.AGREES for v in found[1:])


def test_a_bar_with_a_sign_nobody_has_named_is_not_checked(page):
    """A character the detector saw nowhere may be a note in a font of its
    own."""
    page.glyph("Other", 77, LEFT + 110, TOP)
    found = held(page, file())
    assert found[0].what == confirm.UNCHECKED and "no name" in found[0].why[0]
    assert found[1].what == confirm.AGREES


def test_a_stem_without_a_head_is_not_checked(page):
    """Otherwise a note whose head is drawn as a shape, not a character,
    would be missing from the page and from the file alike."""
    page.layer.strokes.append(vector.Stroke(LEFT + 250, TOP - 40, LEFT + 250, TOP + 5, 1.0))
    assert held(page, file())[0].what == confirm.UNCHECKED


def test_a_head_the_engine_misread_is_still_the_head_its_character_is(page):
    """A character is what the detector calls it over the whole piece, so one
    black head it boxed as a half note stays a black head."""
    for k, (name, box) in enumerate(page.boxes):
        if name == "note_quarter":
            page.boxes[k] = ("note_half", box)
            break
    assert held(page, file())[0].what == confirm.AGREES


def test_a_page_with_another_number_of_bars_confirms_nothing_it_cannot_place(page):
    """Four quarters could be any bar of four quarters: a bar is held against
    a bar only where the counts say which one it is."""
    short = file()
    part = short.getroot().find("part")
    part.remove(part.findall("measure")[4])
    assert all(v.what != confirm.AGREES for v in held(page, short))


def test_a_scan_has_no_drawing_and_nothing_is_said():
    tree = file()
    assert confirm.check(tree, [PageRead(page=1, first_measure=0, measures=9, parts=1)], {}, {}) == []


def test_a_note_tied_over_the_barline_keeps_an_accidental_its_bar_does_not_draw(page):
    """The signs of the bar alone say F natural.  With a tie from a sharp one
    the file is right, so the bar is not checked, not contradicted."""
    tree = file(second=change(FOURS, 0, more=dict(alter=1)))
    assert held(page, tree)[1].what == confirm.DIFFERS
    tree.getroot().find("part").findall("measure")[1].find("note").append(
        ET.Element("tie", type="stop"))
    assert held(page, tree)[1].what == confirm.UNCHECKED


def test_a_bar_s_rest_of_another_length_than_the_metre_is_not_confirmed():
    """The one planted error that stood on the owner's part before this was
    asked: 16 of 3,114, every one a whole bar's rest given half the length."""
    page = Drawn()
    page.staff_of(lambda p, x, y: p.rest(x + 60, y), fours, known)
    page.staff_of(*[lambda p, x, y: p.rest(x + 60, y)] * 2, known)
    page.staff_of(lambda p, x, y: p.rest(x + 60, y), known, fours)
    rest = [(None, "whole", {})]
    tree = score(rest, FOURS, KNOWN, rest, rest, KNOWN, rest, KNOWN, FOURS)
    assert held(page, tree)[0].what == confirm.AGREES
    note = tree.getroot().find("part").find("measure").find("note")
    note.find("rest").set("measure", "yes")
    assert held(page, tree)[0].what == confirm.AGREES
    note.find("duration").text = str(2 * DIVISIONS)
    assert held(page, tree)[0].what == confirm.UNCHECKED


# ------------------------------------------------------ the doubts it answers

def verdict(measure, what=confirm.AGREES, why=(), staff=1):
    return confirm.Verdict("P1", staff, measure, 1, what, list(why))


def doubt(kind=confirm.DIFFERING[0], detail="read twice", measure=3, **more):
    return Doubt(kind, detail, page=1, part="P1", measure=measure, **more)


NUMBERS = {"P1": [str(k + 1) for k in range(9)]}


def test_the_kinds_answered_are_the_names_the_readers_use():
    assert confirm.DIFFERING == (two_engines.ENGINES_DIFFER, two_engines.REREAD_DIFFERS,
                                 transcribe.READINGS_DISAGREE)
    assert confirm.RHYTHM == rhythm.KIND and confirm.SAW == witness.KIND
    assert confirm.VOICES == (transcribe.VOICE_RESTS, transcribe.REST_AND_NOTES)
    assert confirm.HEADS == drawn_bars.HEAD_UNREAD and confirm.ROLL == rhythm.ROLL_UNPLACED
    assert confirm.FLICKER == transcribe.SIGNATURE


def test_a_confirmed_bar_s_doubt_is_settled_and_keeps_what_it_offers():
    """Of 199 open `engines-differ` bars on the owner's part 165 are confirmed
    by the drawing, and none of the 13 bars known wrong is."""
    one = doubt(suggestions=["the second engine's bar: C5@0/1"], staff=1)
    fresh, sure = confirm.settle([one], [verdict(3)], NUMBERS)
    assert one.resolved == "the original's own drawing agrees with the reading"
    assert one.suggestions == ["the second engine's bar: C5@0/1"]
    assert fresh == [] and sure == {("P1", 3)}


@pytest.mark.parametrize("one", [
    doubt(witness.KIND, "the page draws a fermata in this bar and its file has none"),
    doubt("notehead-differs", "the page prints a cross notehead"),
    doubt("key-change-late", "the key signature changes"),
    doubt("text", "words"), doubt("missing-bars", "the page draws 4 bars in line 2"),
])
def test_a_doubt_about_what_the_drawing_was_not_read_for_stays_open(one):
    confirm.settle([one], [verdict(3)], NUMBERS)
    assert one.resolved == ""


def test_a_doubt_on_both_staves_needs_both_confirmed():
    both = doubt()
    confirm.settle([both], [verdict(3), verdict(3, confirm.UNCHECKED, ["x"], staff=2)], NUMBERS)
    assert both.resolved == ""
    confirm.settle([both], [verdict(3), verdict(3, staff=2)], NUMBERS)
    assert both.resolved


def test_a_rest_of_several_bars_needs_every_one_of_them_confirmed():
    many = doubt(detail="this file has 3 bars of rest here where the reading at x has no bar at all")
    confirm.settle([many], [verdict(3), verdict(4)], NUMBERS)
    assert many.resolved == ""
    confirm.settle([many], [verdict(3), verdict(4), verdict(5)], NUMBERS)
    assert many.resolved


def test_bars_missing_before_this_one_need_the_one_before_confirmed_too():
    gone = doubt(detail="the reading at x has 2 bar(s) just before this one that this file does not")
    confirm.settle([gone], [verdict(3)], NUMBERS)
    assert gone.resolved == ""
    confirm.settle([gone], [verdict(2), verdict(3)], NUMBERS)
    assert gone.resolved


def test_a_contradicted_bar_s_doubt_stays_and_says_what_is_different():
    one, lower = doubt(), doubt(rhythm.KIND, "the heads fill it")
    fresh, sure = confirm.settle([lower, one], [verdict(3, confirm.DIFFERS, ["a head more"])], NUMBERS)
    assert not one.resolved and one.drawing_differs and one.detail.endswith("a head more")
    assert lower.drawing_differs is None and fresh == [] and sure == set()


def test_a_contradicted_bar_nothing_doubted_gets_a_doubt_of_its_own():
    """Bar 7 of the owner's part: a flat drawn three notes earlier, a natural
    in the file, and both engines agreed on it."""
    done = doubt(resolved="taken")
    fresh, _sure = confirm.settle([done], [verdict(3, confirm.DIFFERS, ["sounds flat"])], NUMBERS)
    (one,) = [Doubt(**fields) for fields in fresh]
    assert one.kind == confirm.DRAWN and one.number == "4" and "sounds flat" in one.detail
    assert review.group(one) == review.DRAWING


def result(tmp_path, doubts, confirmed):
    out = tmp_path / "x.musicxml"
    file().write(out)
    return TranscribeResult("x.pdf", "e", out, out, None, [{"id": "P1"}], 9, [], doubts, [],
                            confirmed=confirmed)


def test_a_confirmed_bar_is_not_among_the_bars_to_check_unless_a_doubt_on_it_is_open(tmp_path):
    """A settled doubt counts a bar as one to check everywhere else, because
    it records a change somebody should see."""
    doubts = [doubt(measure=1, resolved=confirm.RESOLVED), doubt(measure=2, resolved="taken"),
              doubt(measure=3), doubt(measure=3, resolved=confirm.RESOLVED)]
    assert result(tmp_path, doubts, set()).flagged() == {("P1", 1), ("P1", 2), ("P1", 3)}
    sure = result(tmp_path, doubts, {("P1", 1), ("P1", 3)})
    assert sure.flagged() == {("P1", 2), ("P1", 3)}
    assert sure.flagged_bars() == {(0, 2), (0, 3)}


def test_the_hook_reads_the_file_and_touches_no_note_of_it(page, tmp_path, monkeypatch):
    from sheeets import drawn, noteheads

    monkeypatch.setattr(drawn, "layers", lambda *a: {1: page.layer})
    monkeypatch.setattr(noteheads, "page_images", lambda *a: {})
    monkeypatch.setattr(two_engines, "seen_boxes", lambda *a: {1: page.boxes})
    tree = file(change(MIXED, 0, names="A4"))
    before = ET.tostring(tree.getroot())
    spans = [PageRead(page=1, first_measure=0, measures=9, parts=1)]
    doubts, warnings, said = [doubt(measure=0), doubt(measure=1)], [], []
    count, sure = two_engines.held_against_drawing(tree, tmp_path, spans, "x.pdf", doubts,
                                                   warnings, said.append)
    assert ET.tostring(tree.getroot()) == before and warnings == []
    assert count == {"agrees": 8, "differs": 1, "unchecked": 0} and len(sure) == 8
    assert [bool(d.resolved) for d in doubts] == [False, True]


def test_the_bars_are_held_against_the_page_after_every_step_that_writes():
    """A step put after it would change bars already confirmed.  A new step
    goes before `held_against_drawing`; after it only doubts are put together
    (`grouped`) and the file itself is written."""
    import inspect

    body = inspect.getsource(two_engines.read_with_two_engines)
    after = body.split("held_against_drawing(", 1)[1]
    assert after[after.index("say)") + 4:].strip().startswith("# And the doubts of one cause")
    last = after.split("grouped.together(tree, doubts)", 1)[1].strip()
    assert last.startswith("doubts = grouped.headings(grouped.with_repeats(tree, doubts))")
    assert last.split("\n", 1)[1].strip().startswith("tree.write(out")


def test_a_page_that_cannot_be_held_against_costs_only_that(tmp_path, monkeypatch):
    from sheeets import drawn

    monkeypatch.setattr(drawn, "layers", lambda *a: 1 / 0)
    doubts, warnings = [doubt()], []
    assert two_engines.held_against_drawing(file(), tmp_path, [], "x.pdf", doubts, warnings,
                                            print) == (None, set())
    assert not doubts[0].resolved and len(warnings) == 1


def test_after_a_sign_nobody_has_named_before_the_notes_the_rest_of_the_line_is_not_checked(page):
    """It may be a clef or a key signature.  On an engraved vibraphone part a
    lone natural, seen twice in the piece and so without a name, took the one
    sharp back, and the next bar's F was said to be drawn sharp: the file was
    right.  The other way round it would have been a wrong bar confirmed."""
    page.glyph(MUSIC, 999, LEFT + WIDE + 20, TOP)
    found = held(page, file())
    assert [v.what for v in found[:4]] == [confirm.AGREES, confirm.UNCHECKED, confirm.UNCHECKED,
                                           confirm.AGREES]


def test_a_line_that_opens_under_an_unknown_clef_and_changes_it_costs_only_its_own_bar(page):
    """A bar of rest with a signature, between a clef that is not
    certain (an 8 stands under it) and a G clef for the bar after: the check stopped with an
    error, and two pages of a printed part were held against nothing
    (sv-116, 2027-01-01)."""
    def odd(page, x, y):
        page.glyph("Text", ord("8"), LEFT + 8, y + 4 * SPACE, size=20.0)
        page.sign(SHARP, "accid_sharp", LEFT + 30, y - 2 * SPACE)
        page.rested(x, y)
        page.sign(GCLEF, "clef_G2", x + 120, y + SPACE, 20.0, 30.0)

    page.staff_of(odd, fours)
    rest = [(None, "whole", {})]
    tree = score(MIXED, FOURS, KNOWN, KNOWN, KNOWN, KNOWN, MIXED, MIXED, FOURS, rest, FOURS)
    found = held(page, tree)
    assert [v.what for v in found[:9]] == [confirm.AGREES] * 9
    assert found[9].what == confirm.UNCHECKED and "clef is not certain" in found[9].why[0]


def test_the_rest_of_a_silent_voice_that_the_file_leaves_out_contradicts_nothing(page):
    """One drum-kit part of the second engraved set draws a whole rest over
    the hands in 46 bars whose every note is right; each was a doubt, and they
    stood first in the review order.  The bar is not checked instead."""
    for x, y in ((LEFT, TOP), (LEFT + WIDE, TOP), (LEFT, TOP + 2 * DOWN)):
        page.rest(x + 170, y - 3 * SPACE)
    found = held(page, file())
    assert [v.what == confirm.UNCHECKED for v in found] == [k in (0, 1, 6) for k in range(9)]
    assert "voice of rest" in found[1].why[0]


def test_a_dot_far_over_its_staff_goes_with_its_head_and_not_with_the_line_above(page):
    """On an engraved vibraphone part the dot of a note six spaces over its
    staff was nearer the staff above, and the page was said to draw none."""
    layer = page.layer
    lines = [type("Line", (), dict(y=TOP, top=TOP - 2 * SPACE, bottom=TOP + 2 * SPACE, space=SPACE)),
             type("Line", (), dict(y=TOP + 10.8 * SPACE, top=TOP + 8.8 * SPACE,
                                   bottom=TOP + 12.8 * SPACE, space=SPACE))]
    at = TOP + 5.6 * SPACE                      # nearer the line below, and its dot the line above
    layer.marks = [vector.Glyph(MUSIC, 207, 500, at, 56, 516),
                   vector.Glyph(MUSIC, DOT, 522, at - 0.5 * SPACE, 56, 526)]
    signs = confirm.Signs(names={(MUSIC, 207): "black", (MUSIC, DOT): "dot"}, fonts={MUSIC})
    assert len(confirm._share(layer, lines, 1, signs)[id(lines[1])]) == 2


def test_the_strokes_of_a_roll_drawn_as_shapes_under_a_whole_note_are_counted():
    """LilyPond draws them so.  Not counted, a whole note that the page rolls
    agreed with a file that had no roll (and, once the roll was written, was
    said to have none on the page)."""
    page = Drawn()

    def whole(p, x, y):
        p.glyph(MUSIC, 400, x, y + SPACE)
        p.boxes.append(("note_whole", [x, y + SPACE - 7, x + 16, y + SPACE + 7]))

    page.staff_of(whole, fours, known)
    page.staff_of(whole, whole, known)
    page.staff_of(fours, known, fours)
    note = [("G4", "whole", {})]
    tree = score(note, FOURS, KNOWN, note, note, KNOWN, FOURS, KNOWN, FOURS)
    assert held(page, tree)[0].what == confirm.AGREES
    for k in (2, 3):
        at = TOP + (1 + k) * SPACE
        page.layer.slabs.append(vector.Slab(LEFT + 84, LEFT + 112, at + 4, at - 4, 0.4 * SPACE))
    found = held(page, tree)
    assert found[0].what == confirm.DIFFERS and "2 stroke(s) of a roll" in found[0].why[0]
    assert all(v.what == confirm.AGREES for v in found[1:])


def test_a_bar_all_in_small_heads_is_a_bar_of_notes_and_not_of_grace_notes(page):
    """One publisher sets the drums smaller than the mallets on the same staff
    (2026-12-04): 22 bars were said to have no note on the page."""
    from dataclasses import replace

    in_second = lambda m: LEFT + WIDE < m.x < LEFT + 2 * WIDE and abs(m.y - TOP) < 40  # noqa: E731
    page.layer.marks[:] = [replace(m, size=0.7 * m.size) if in_second(m) and m.code == 207 else m
                           for m in page.layer.marks]
    assert [v.what for v in held(page, file())][:2] == [confirm.AGREES, confirm.AGREES]
    assert held(page, file(second=FOURS[:-1]))[1].what == confirm.DIFFERS


def test_one_character_that_is_all_the_strokes_of_a_roll_counts_as_that_many(page):
    """Its pen stands on the stem and its outline is in three pieces."""
    layers = {1: page.layer}
    stems = [s for s in ruled._upright(page.layer) if s.y1 - s.y0 < 4 * SPACE][:3]
    for s in stems:
        page.layer.marks.append(vector.Glyph(MUSIC, 500, s.x0, (s.y0 + s.y1) / 2, 56.0,
                                             s.x0 + 8, "M0 0Z" * 3))
    signs = confirm.learn(layers, {1: page.boxes})
    assert signs.names[(MUSIC, 500)] == "stroke" and signs.strokes[(MUSIC, 500)] == 3


def test_the_number_of_a_line_s_first_bar_standing_on_its_clef_is_no_clef(page):
    """"7", "9" and "0" of a text font stood in the clef's box on enough lines
    to be named treble clefs, and then no clef on those lines was certain."""
    for row in range(3):
        y = TOP + row * DOWN
        page.boxes.append(("clef_G2", [LEFT + 2, y - 3.5 * SPACE, LEFT + 36, y + 2 * SPACE]))
        page.glyph("Times", 55, LEFT + 10, y - 2.6 * SPACE, size=30.0, wide=8.0)
    names = confirm.learn({1: page.layer}, {1: page.boxes}).names
    assert ("Times", 55) not in names and names[(MUSIC, GCLEF)] == "clef_G2"


def test_two_strokes_boxed_as_a_double_barline_are_a_percussion_clef_where_one_was_seen(page):
    """The clef of a bass drum part, a character of the music font, was boxed
    as a double barline at five line heads of six."""
    for row in range(3):
        y = TOP + row * DOWN
        page.glyph(MUSIC, 47, LEFT + 50, y + SPACE, size=56.0, wide=SPACE)
        page.boxes.append(("clef_perc" if row == 0 else "barLine_double",
                           [LEFT + 48, y - SPACE, LEFT + 52 + SPACE, y + SPACE + 2]))
    assert confirm.learn({1: page.layer}, {1: page.boxes}).names[(MUSIC, 47)] == "clef_perc"


# ------------------------------------------------- naming a character by its shape

def _shaped(code, outline):
    from sheeets import vector
    return vector.Glyph("Music", code, 0.0, 0.0, 20.0, 5.0, outline=outline)


SHAPE_DOT = "M0 .05C0 .02 .02 0 .05 0 .08 0 .10 .02 .10 .05 .10 .08 .08 .10 .05 .10 .02 .10 0 .08 0 .05Z"
SHAPE_DOT_HIGHER = "M0 .55C0 .52 .02 .5 .05 .5 .08 .5 .10 .52 .10 .55 .10 .58 .08 .60 .05 .60 .02 .60 0 .58 0 .55Z"
SHAPE_STROKE = "M0 0L.28 .16V.28L0 .12Z"
SHAPE_STROKES = SHAPE_STROKE + "M0 .2L.28 .36V.48L0 .32Z" + "M0 .4L.28 .56V.68L0 .52Z"
SHAPE_SHARP = "M.1 0H.12V.6H.1ZM.2 0H.22V.6H.2Z"
SHAPE_BRACKET_L = "M0 0C-.1 .2 -.1 .4 0 .6H.02C-.07 .4 -.07 .2 .02 0Z"
SHAPE_BRACKET_R = "M.5 0C.6 .2 .6 .4 .5 .6H.48C.57 .4 .57 .2 .48 0Z"


def test_a_character_seen_too_seldom_to_vote_on_takes_the_name_of_the_same_shape():
    """A staccato's dot drawn as its own character, twice in a real part,
    was never named, and every bar it stood in was left unread."""
    from types import SimpleNamespace
    signs = confirm.Signs(names={("Music", 1): "dot", ("Music", 2): "stroke", ("Music", 3): "accid_sharp"},
                          strokes={("Music", 2): 3})
    layer = SimpleNamespace(marks=[_shaped(1, SHAPE_DOT), _shaped(2, SHAPE_STROKES), _shaped(3, SHAPE_SHARP),
                                   _shaped(10, SHAPE_DOT_HIGHER), _shaped(11, SHAPE_STROKE + "M0 .2L.28 .36V.48L0 .32Z"),
                                   _shaped(12, SHAPE_BRACKET_L + SHAPE_SHARP + SHAPE_BRACKET_R), _shaped(13, SHAPE_BRACKET_L),
                                   _shaped(14, "M0 0L.3 0L.15 .4Z")])
    confirm._same_shapes({1: layer}, signs)
    assert signs.names[("Music", 10)] == "dot"
    assert signs.names[("Music", 11)] == "stroke" and signs.strokes[("Music", 11)] == 2
    assert signs.names[("Music", 12)] == "accid_sharp"            # a cautionary sharp
    assert signs.names[("Music", 13)] == "harmless"                # its bracket alone
    assert ("Music", 14) not in signs.names                        # a shape nobody named


def test_a_character_seen_too_seldom_to_vote_on_takes_the_name_its_font_gives_it():
    """LilyPond's music font names its characters ("rests.1", "dots.dot")
    though it gives them no code.  A half rest seen twice and a quarter rest
    seen once (an engraved vibraphone piece) and a dot seen once (a snare
    piece) were too few for the vote, and every bar they stood in was left
    unread.  The font's name is taken only where the detector boxed the
    character at least once and every box was that sort of sign; a digit of
    a text font only where every box was a tuplet's number (a 6 printed once)."""
    from collections import Counter
    from types import SimpleNamespace

    from sheeets import vector

    def mark(code, name, font="Emmentaler-20"):
        return vector.Glyph(font, code, 0.0, 0.0, 20.0, 5.0, name=name)

    layer = SimpleNamespace(marks=[mark(1, "rests.1"), mark(2, "rests.2"), mark(3, "dots.dot"),
                                   mark(4, "rests.2"), mark(5, "rests.3"), mark(6, "glyph6"),
                                   mark(54, "", "C059-Italic"), mark(55, "", "C059-Italic"),
                                   mark(9, "noteheads.s2")])
    votes = {("Emmentaler-20", 1): Counter({"rest_half": 2}),
             ("Emmentaler-20", 2): Counter({"rest_quarter": 1, None: 3}),
             ("Emmentaler-20", 3): Counter({"dots_1": 1}),
             ("Emmentaler-20", 4): Counter({None: 2}),                       # never boxed
             ("Emmentaler-20", 5): Counter({"rest_quarter": 1}),             # boxed as another rest
             ("Emmentaler-20", 6): Counter({"rest_half": 1}),                # the font names it nothing known
             ("C059-Italic", 54): Counter({"tupletNum": 1}),
             ("C059-Italic", 55): Counter({"tupletNum": 1, "dynam_f": 1})}
    signs = confirm.Signs(names={("Emmentaler-20", 9): "black"})
    confirm._font_names({1: layer}, votes, signs)
    assert signs.names == {("Emmentaler-20", 9): "black", ("Emmentaler-20", 1): "rest_half",
                           ("Emmentaler-20", 2): "rest_quarter", ("Emmentaler-20", 3): "dot",
                           ("C059-Italic", 54): "number"}


# ------------------------------------- characters with no single name (round 9)

CROSS = 450
HALF_BAR = [("G4", "half", {}), (None, "quarter", {}), (None, "quarter", {})]


def _cross(p, x, y, name, box):
    """A cross head on a stem going up, boxed by the detector as `box`."""
    at = y - height(name) * SPACE / 2
    p.glyph(MUSIC, CROSS, x, at)
    p.boxes.append((box, [x, at - 7, x + 16, at + 7]))
    p.layer.strokes.append(vector.Stroke(x + 15, at - 3.2 * SPACE, x + 15, at, 1.0))


def crosses(p, x, y):
    for k, name in enumerate(("G4", "A4", "B4", "C5")):
        _cross(p, x + 50 * k, y, name, "note_quarter")


def cross_half(p, x, y):
    _cross(p, x, y, "G4", "note_half")
    p.rested(x + 70, y)
    p.rested(x + 120, y)


def cross_two(p, x, y):
    """Two cross heads and a quarter rest: a half and a quarter either way round."""
    _cross(p, x, y, "G4", "note_half")
    _cross(p, x + 60, y, "A4", "note_quarter")
    p.rested(x + 120, y)


def _crossed(third=cross_half):
    out = Drawn()
    out.staff_of(crosses, cross_half, third)
    out.staff_of(known, known, known)
    out.staff_of(mixed, mixed, fours)
    return out


def test_a_head_drawn_alike_for_a_half_and_a_quarter_takes_the_value_that_fills_the_bar():
    """A notation program draws one cross head for half notes and quarters;
    on a timpani part the detector called it half 38 times, quarter 17 and
    eighth 16, so it had no name and 18 bars were never held against the
    drawing.  Each sighting is now the value with which its bar fills the
    metre, where only one way of choosing does: on that part 4 more bars
    agree and 11 differ, each a half the reading has where a quarter is
    drawn (2026-12-09)."""
    page = _crossed()
    signs = confirm.learn({1: page.layer}, {1: page.boxes})
    assert signs.names[(MUSIC, CROSS)] == "either"
    assert signs.kinds[(MUSIC, CROSS)] == frozenset({"black", "half"})
    tree = score(FOURS, HALF_BAR, HALF_BAR, KNOWN, KNOWN, KNOWN, MIXED, MIXED, FOURS)
    assert [v.what for v in held(page, tree)] == [confirm.AGREES] * 9
    wrong = [("G4", "quarter", {}), (None, "quarter", {}), (None, "half", {})]
    tree = score(FOURS, wrong, HALF_BAR, KNOWN, KNOWN, KNOWN, MIXED, MIXED, FOURS)
    found = held(page, tree)
    assert found[1].what == confirm.DIFFERS and "draws a half" in found[1].why[0]


def test_a_head_of_two_values_that_fills_the_bar_two_ways_is_not_checked():
    """A half and a quarter, or a quarter and a half: the metre cannot say."""
    page = _crossed(cross_two)
    two = [("G4", "half", {}), ("A4", "quarter", {}), (None, "quarter", {})]
    found = held(page, score(FOURS, HALF_BAR, two, KNOWN, KNOWN, KNOWN, MIXED, MIXED, FOURS))
    assert found[2].what == confirm.UNCHECKED and found[2].why == [confirm.TWO_VALUES]
    assert found[1].what == confirm.AGREES


def test_a_sign_with_no_name_the_detector_called_something_else_stops_only_its_own_bar(page):
    """Before, one nameless character before a bar's notes made the clef
    unknown for the rest of its line; 265 bars of the owner's backup said
    "the clef is not certain", most after a roll's strokes, a multi-bar
    rest's sign or a slash head.  What the detector boxed as another sort
    of sign, or what stands in copies one over another, is no clef."""
    page.glyph(MUSIC, 998, LEFT + WIDE + 20, TOP)
    page.boxes.append(("flag", [LEFT + WIDE + 18, TOP - 8, LEFT + WIDE + 40, TOP + 8]))
    found = held(page, file())
    assert [v.what for v in found[:3]] == [confirm.AGREES, confirm.UNCHECKED, confirm.AGREES]
    page = Drawn()
    page.staff_of(mixed, fours, known)
    page.staff_of(known, known, known)
    page.staff_of(mixed, mixed, fours)
    for k in range(3):                      # three strokes one over another, never boxed
        page.glyph(MUSIC, 997, LEFT + WIDE + 20, TOP - SPACE + 1.5 * k * SPACE / 2)
    found = held(page, file())
    assert [v.what for v in found[:3]] == [confirm.AGREES, confirm.UNCHECKED, confirm.AGREES]


def test_a_standard_music_font_s_character_seen_too_seldom_takes_the_name_its_code_has():
    """Finale's newer Maestro, Bravura and Leland follow the standard layout
    (SMuFL).  A treble clef, a quarter rest and naturals seen once or twice
    stopped 20 bars of five Finale parts.  Taken only in a font whose named
    characters the layout already names alike, and only where the detector
    boxed the character once as that sort (a stroke of a roll excepted: it
    has no word for one)."""
    from collections import Counter
    from types import SimpleNamespace

    def mark(font, code):
        return vector.Glyph(font, code, 0.0, 0.0, 20.0, 5.0)

    fin, other = "FinaleMaestro", "OpusSpecialStd"
    codes = (0xE050, 0xE4E5, 0xE261, 0xE222, 0xE4E4)
    layer = SimpleNamespace(marks=[mark(fin, c) for c in codes] + [mark(other, 0xE4E5)])
    signs = confirm.Signs(
        names={(fin, 0xE0A4): "black", (fin, 0xE262): "accid_sharp", (fin, 0xE4E6): "rest_eighth",
               (other, 0xE0A4): "flag", (other, 0xE262): "dot", (other, 0xE4E6): "black"},
        boxed={(fin, 0xE050): Counter(clef_G2=2), (fin, 0xE4E5): Counter(rest_quarter=1),
               (fin, 0xE261): Counter(accid_natural=3, accid_sharp=3), (fin, 0xE4E4): Counter(),
               (other, 0xE4E5): Counter(rest_quarter=1)})
    confirm._smufl({1: layer}, signs)
    assert signs.names[(fin, 0xE050)] == "clef_G2" and signs.names[(fin, 0xE4E5)] == "rest_quarter"
    assert signs.names[(fin, 0xE261)] == "accid_natural"
    assert signs.names[(fin, 0xE222)] == "stroke" and signs.strokes[(fin, 0xE222)] == 3
    assert (fin, 0xE4E4) not in signs.names            # never boxed
    assert (other, 0xE4E5) not in signs.names          # a font that does not follow the layout


def test_an_older_music_font_s_rare_character_takes_the_name_its_layout_has():
    """Opus, Inkpen, Maestro and the copies a browser prints keep the layout
    of the first music font, by a character's byte on a Mac (`U+F0xx` or the
    letter).  Signs seen once or twice stopped about 60 bars of 25 pieces,
    among them eight of a shaker read under a bass clef."""
    from collections import Counter

    opus, copy, other = "OpusStd", "TT218t00", "TT9"
    signs = confirm.Signs(
        names={(copy, 0xF0CF): "black", (copy, 0xF0FA): "half", (copy, 0xF0EE): "rest_half",
               (other, 0xF0CF): "dot", (other, 0xF0FA): "half", (other, 0xF0EE): "flag"},
        boxed={(opus, ord("Œ")): Counter(rest_quarter=1),       # 0xCE on a Mac
               (opus, 0x2F): Counter(clef_perc=1), (opus, 0x4A): Counter(flag=1),
               (opus, 0x40): Counter(harmless=1), ("OpusSpecialStd", 0x3C): Counter(accid_flat=1),
               (opus, 0x23): Counter(accid_natural=1), (opus, 0x6E): Counter(),
               ("OpusSpecialStd", 0xE6): Counter(harmless=2), ("OpusTextStd", 0x2F): Counter(clef_perc=1),
               (copy, 0xF077): Counter(head=1), (other, 0xF077): Counter(head=1)})
    confirm._sonata({}, signs)
    assert signs.names[(opus, ord("Œ"))] == "rest_quarter" and signs.names[(opus, 0x2F)] == "clef_perc"
    assert signs.names[(opus, 0x4A)] == "flag" and signs.flags[(opus, 0x4A)] == 1
    assert signs.names[("OpusSpecialStd", 0xE6)] == "stroke"    # a layout of its own
    assert signs.names[("OpusSpecialStd", 0x3C)] == "harmless"  # a bracket of a cautionary flat, boxed with it
    assert signs.names[(opus, 0x40)] == "stroke" and signs.strokes[(opus, 0x40)] == 2
    assert signs.names[(copy, 0xF077)] == "whole"
    assert (opus, 0x23) not in signs.names             # the detector saw another sign
    assert (opus, 0x6E) not in signs.names             # never boxed
    assert ("OpusTextStd", 0x2F) not in signs.names    # a font of letters
    assert (other, 0xF077) not in signs.names          # its known characters are not this layout


def test_a_tempo_mark_over_the_staff_is_text_and_a_number_alone_is_not():
    """"q = 108", its note in one font and its number in another, stood half
    a space over the staff and stopped three bars of a timpani part."""
    from types import SimpleNamespace

    def mark(font, char, x, size=30.0, y=100.0):
        return vector.Glyph(font, ord(char), x, y, size, x + 0.5 * size)

    tempo = [mark("OpusTextStd", "q", 0), mark("Arial", "=", 22), mark("Arial", "1", 44),
             mark("Arial", "0", 59), mark("Arial", "8", 74)]
    alone = mark("Arial", "3", 300)
    layer = SimpleNamespace(marks=tempo + [alone])
    signs = confirm.Signs(fonts={"Opus"})
    assert all(confirm._in_text(m, layer, signs) for m in tempo)
    assert not confirm._in_text(alone, layer, signs)


def test_a_natural_boxed_inside_a_key_signature_is_still_the_natural_its_own_boxes_say(page):
    """A signature's box holds the naturals that cancel the old key: a
    natural boxed 8 times as one and 3 times inside a signature of flats had
    no name and stopped 10 bars of a part."""
    for k in range(11):
        x, y = LEFT + 60 * k, TOP + 4 * DOWN
        page.glyph(MUSIC, 600, x, y)
        page.boxes.append(("accid_natural" if k < 8 else "keySig_2f", [x - 2, y - 12, x + 12, y + 12]))
    assert confirm.learn({1: page.layer}, {1: page.boxes}).names[(MUSIC, 600)] == "accid_natural"


def test_a_character_that_is_always_a_link_of_a_chain_of_its_copies_is_a_line():
    """A glissando's wavy line drawn as a row of one short wave stopped 15
    bars of a percussion part.  Copies set apart are not a line, nor digits."""
    from types import SimpleNamespace

    def mark(code, x, y=100.0, wide=6.0):
        return vector.Glyph("Opus", code, x, y, 40.0, x + wide)

    wave = [mark(126, 100 + 6 * k, 100 + 2 * k) for k in range(8)]
    apart = [mark(127, 100 + 40 * k) for k in range(5)]
    ones = [mark(ord("1"), 100 + 6 * k, 300) for k in range(4)]
    signs = confirm.Signs()
    confirm._chains({1: SimpleNamespace(marks=wave + apart + ones)}, signs)
    assert signs.names == {("Opus", 126): "harmless"}


# ------------------------------------------------------- tuplets in `lay`

def _row(values, step=30.0, beam=None):
    """Events of these values left to right; `beam` gives each a stem crossed
    by that drawn beam (one index for all, or None)."""
    out = []
    for k, value in enumerate(values):
        stem = None if beam is None else confirm.Stem(k * step, 0.0, 10.0, slabs=[beam])
        out.append(confirm.Event(k * step, False, value, at=k * step, stem=stem))
    return out


def test_seven_eighths_under_a_7_that_fill_three_quarters_are_seven_in_the_time_of_six():
    """The owner's second percussion part: the usual 7:4 left the bar unread."""
    row = _row(["eighth"] * 7, beam=0) + [confirm.Event(240.0, True, "quarter", at=240.0)]
    laid = confirm.lay(row, [(7, 90.0)], confirm.Fraction(4), 10.0)
    assert laid is not None
    assert sum(long for _e, _at, long, group in laid if group == 0) == 3


def test_the_usual_span_is_taken_where_it_fills_the_bar():
    row = _row(["16th"] * 5, beam=0) + [confirm.Event(200.0, True, "quarter", at=200.0),
                                       confirm.Event(240.0, True, "half", at=240.0)]
    laid = confirm.lay(row, [(5, 60.0)], confirm.Fraction(4), 10.0)
    assert sum(long for _e, _at, long, group in laid if group == 0) == 1


def test_another_span_is_not_given_to_part_of_a_beam():
    """Five of six beamed sixteenths under a 5 fill 4/4 as 5:3 with the sixth plain."""
    row = _row(["16th"] * 6, beam=0) + [confirm.Event(220.0, True, "quarter", at=220.0),
                                       confirm.Event(260.0, True, "half", at=260.0)]
    assert confirm.lay(row, [(5, 60.0)], confirm.Fraction(4), 10.0) is None


# ------------------------------------------- a line the page and file part on

def _line(counts):
    return [ruled.Bar(float(k), float(k + 1), count=c) for k, c in enumerate(counts)]


def _held(rests, longer=()):
    """File bars of 4/4: a rest of N starts a run of N measures; one in
    `longer` adds up to 17/4."""
    out = []
    for k, n in enumerate(rests):
        bar = confirm.FileBar(length=confirm.Fraction(4), metre=(4, 4), rests=n)
        bar.streams = [(confirm.Fraction(0), confirm.Fraction(17, 4) if k in longer else confirm.Fraction(4))]
        out.append(bar)
    return out


def given(bars, held):
    return [tuple(confirm._ends(bars, range(len(held)), held).get(id(bar), ())) for bar in bars]


def test_a_line_with_a_rest_of_another_count_is_lined_up_from_both_ends_to_where_they_part():
    """The owner's second part, the line 562-568: the page draws three bars,
    a rest of 3 and bar 568; the reading held a rest of 4 for the last four.
    The whole line was left out, and with it 562, a sixteenth triplet that
    had lost its middle head (written as drawn once lined up)."""
    bars = _line([1, 1, 1, 3, 1])
    assert given(bars, _held([1, 1, 1, 4, 1, 1, 1])) == [(0,), (1,), (2,), (), ()]
    bars = _line([1, 3, 1, 1])                       # and from the end back
    assert given(bars, _held([1, 1, 3, 1, 1, 1])) == [(0,), (), (), (5,)]


def test_a_line_where_two_printed_bars_are_one_bar_too_long_is_lined_up_before_and_after_it():
    """The owner's second part, the line 597-599: 598 and 599 read as one bar
    of 17/4 in 4/4.  597, before it, had lost a head of its triplet; the bar
    too long is given to neither printed bar (written as one of them, the
    other's three fermatas would go)."""
    bars = _line([1, 1, 1, 1])
    assert given(bars, _held([1, 1, 1], longer={1})) == [(0,), (), (), (2,)]


def _rows(*rows):
    """A part whose lines hold these bar numbers."""
    body = "".join(f'<measure number="{n}">' + ('<print new-system="yes"/>' if k == 0 else "") + "</measure>"
                   for row in rows for k, n in enumerate(row))
    return ET.fromstring(f'<part id="P1">{body}</part>')


def _page(*lines):
    """Lines of a page: (printed number at the head, bar counts)."""
    return [ruled.Line(1, 100.0 * k, 10.0, 0.0, 500.0, bars=_line(counts), number=number)
            for k, (number, counts) in enumerate(lines)]


def test_a_page_with_a_line_not_found_is_lined_up_by_the_numbers_printed_at_the_lines():
    """Two engraved snare pieces (`dev45` snare-05, unseen `h4-new3`
    u-snare-05): a line whose staff was not found, with words close over it,
    left the page one line short of the file, and none of the page's bars was
    held against the drawing (18 and 32 bars).  Lined up by the numbers,
    with a bass drum piece, 17 bars were written as drawn, 10 of them with
    heads lost: all 17 better against the key, none worse on 106 pieces."""
    part = _rows([1, 2, 3], [4, 5], [6, 7, 8], [9, 10])
    span = PageRead(page=1, first_measure=0, measures=10, parts=1)
    lines = _page((None, [1, 1, 1]), (6, [1, 1, 1]), (9, [1, 1]))
    out = confirm._given(lines, _held([1] * 10), part, span)
    assert [[out.get(id(bar)) for bar in line.bars] for line in lines] == [
        [None] * 3, [(5,), (6,), (7,)], [(8,), (9,)]]
    lines = _page((None, [1, 1, 1]), (6, [1, 1]), (9, [1, 1]))      # 6 + 2 is not 9
    out = confirm._given(lines, _held([1] * 10), part, span)
    assert [bar for bar in lines[1].bars if id(bar) in out] == []
    lines = _page((None, [1, 1, 1]), (4, [1, 1, 1]), (7, [1, 1, 1]))   # the file's line 4 holds 2
    out = confirm._given(lines, _held([1] * 10), part, span)
    assert [bar for bar in lines[1].bars if id(bar) in out] == []


def test_a_line_with_a_bar_lost_and_nothing_too_long_is_not_lined_up():
    """A bar lost from the middle of a line leaves no mark on either side:
    the bars after it would each be given the next printed bar's notes."""
    assert given(_line([1, 1, 1]), _held([1, 1])) == [(), (), ()]
    assert given(_line([1, 1]), _held([1, 1, 1])) == [(), ()]
    assert given(_line([1, 1, 1]), _held([1, 1], longer={0, 1})) == [(), (), ()]   # two for one


def test_a_bar_of_only_the_repeat_sign_is_as_sure_as_the_bar_it_repeats():
    """246 bars of the drawn pieces were not checked for "a sign that changes
    what is played"; nearly all print the sign that repeats the bar before."""
    def bar(place):
        return confirm.FileBar([confirm.Note(Fraction(0), Fraction(1), False, "quarter", 0, Fraction(1), 1,
                                             [(place, 0, "percussion")], 0)])
    held = [bar(3), bar(4), bar(4), bar(3), bar(1)]
    assert confirm._again(2, held, 1, confirm.AGREES) == (confirm.AGREES, [])
    assert confirm._again(2, held, 1, confirm.UNCHECKED)[0] == confirm.UNCHECKED
    assert confirm._again(3, held, 1, confirm.AGREES)[0] == confirm.UNCHECKED      # two bars before: a longer sign
    assert confirm._again(4, held, 1, confirm.AGREES)[0] == confirm.DIFFERS
    assert confirm._again(0, held, None, "")[0] == confirm.UNCHECKED


def octave_page(figures=(0, 1, 2)):
    """The page of these tests in a font whose clef with an 8 over it is two
    characters, which the detector boxes as one: the figure on the rows named."""
    out = Drawn()
    for row, bars in enumerate(((mixed, fours, known), (known, known, known), (mixed, mixed, fours))):
        out.staff_of(*bars)
        y = TOP + row * DOWN
        if row in figures:
            out.sign(THREE + 1, "clef_G2_8a", LEFT + 8, y - 3 * SPACE, 8.0, 10.0)
    out.boxes = [("clef_G2_8a" if name == "clef_G2" else name, box) for name, box in out.boxes]
    return out


def octave_up(tree, change="1"):
    """The same places on the staff under a clef that sounds an octave higher."""
    for octave in tree.iter("octave"):
        octave.text = str(int(octave.text) + 1)
    for clef in tree.iter("clef"):
        ET.SubElement(clef, "clef-octave-change").text = change
    return tree


def test_a_bar_under_a_clef_with_an_8_is_held_against_the_page():
    """A glockenspiel's clef: 153 bars of the drawn pieces said "the clef is
    not certain", most of them under a G clef with an 8 or a 15 over it."""
    found = held(octave_page(), octave_up(file()))
    assert [v.what for v in found] == [confirm.AGREES] * 9


def test_a_file_an_octave_off_the_clef_drawn_is_not_confirmed():
    assert not any(v.what == confirm.AGREES for v in held(octave_page(), file()))


def test_a_clef_of_two_characters_standing_without_its_figure_is_not_certain():
    """Clef and figure are called the same: the clef alone is another clef."""
    from sheeets import vector

    clef, figure = (vector.Glyph(MUSIC, code, x, 0.0, 56.0, x + 20) for code, x in ((1, 10.0), (2, 14.0)))
    both = confirm.Signs(names={clef.key: "clef_G2_8a", figure.key: "clef_G2_8a"})
    assert confirm._with_figure(clef, "G2_8a", [clef, figure], both) == "G2+1"
    assert confirm._with_figure(clef, "G2_8a", [clef], both) is None
    one = confirm.Signs(names={clef.key: "clef_G2_8a"})             # a font with the two in one character
    assert confirm._with_figure(clef, "G2_8a", [clef], one) == "G2+1"
