"""Clefs, note values, tuplets and beams off a page's own drawing
(`stems`, `drawn_notes`).

Each test draws a page (`drawn_page`) with stems, beams, flags and numbers on
it, says what the first engine read and writes the file it would have written.
No PDF and no score.  What each case was on a real part, with its figures, is
in `NOTES.md`, "The notes a drawn page draws".
"""

import copy
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest
from drawn_page import DOWN, HEAD, LEFT, MUSIC, SPACE, TOP, WIDE, Page

from sheeets import drawn, drawn_bars, drawn_notes, vector, witness
from sheeets import notes as notes_mod
from sheeets.transcribe import Doubt, PageRead

FIGURES = "Figures"
HOLLOW, FLAG, TREBLE, PERC, SHARP, FERMATA = 300, 301, 302, 47, 303, 304
RESTS = {"quarter": 310, "eighth": 311, "half": 312}
BEAMS = {"eighth": 1, "16th": 2, "32nd": 3}
LENGTH = {"32nd": 0.125, "16th": 0.25, "eighth": 0.5, "quarter": 1, "half": 2}
DIVISIONS = 48


class Score(Page):
    """Bars of columns at given places, with the first engine's reading."""

    def box(self, name, x, y, read=True):
        box = [x, y - 7, x + 16, y + 7]
        self.boxes.append((name, box))
        if read:
            self.token(name, box)

    def note(self, x, y, value="quarter", flag=False, read=True):
        """A head on the middle line with its stem up; returns the stem's x."""
        self.glyph(MUSIC, HOLLOW if value == "half" else HEAD, x, y)
        stem = x + 16
        self.upright(stem, y - 4 * SPACE, y, 0.3)
        if flag:
            self.glyph(MUSIC, FLAG, stem, y - 2 * SPACE)
            self.boxes.append(("flag", [stem, y - 2 * SPACE - 8, stem + 14, y - 2 * SPACE + 8]))
        if read:
            self.box(f"note_{value}", x, y)
        return stem

    def silent(self, x, y, value):
        self.glyph(MUSIC, RESTS[value], x, y)
        self.box(f"rest_{value}", x, y)

    def beam(self, x0, x1, y, level=0, height=-4.0):
        at = y + (height + 0.75 * level) * SPACE
        self.layer.slabs.append(vector.Slab(x0, x1, at, at, 0.5 * SPACE))

    def beamed(self, x, y, values, step=28.0, unread=()):
        """A group under one beam; returns its stems' places."""
        places = [self.note(x + k * step, y, value, read=k not in unread)
                  for k, value in enumerate(values)]
        for level in range(min(BEAMS[v] for v in values)):
            self.beam(places[0], places[-1], y, level)
        return places

    def figure(self, middle, y, number):
        self.glyph(FIGURES, ord(str(number)), middle - 5, y - 5 * SPACE, 28.0, 10.0)
        self.boxes.append(("tupletNum", [middle - 6, y - 5 * SPACE - 12, middle + 6,
                                         y - 5 * SPACE + 2]))

    def bracket(self, a, b, y):
        middle, at = (a + b) / 2, y - 5 * SPACE - 0.35 * 28
        self.layer.strokes += [vector.Stroke(a, at, middle - 12, at, 1.0),
                               vector.Stroke(middle + 12, at, b, at, 1.0)]
        self.figure(middle, y, 3)

    def clef(self, x, y, treble):
        self.glyph(MUSIC, TREBLE if treble else PERC, x, y)
        self.boxes.append(("clef_G2" if treble else "clef_perc", [x - 2, y - 20, x + 18, y + 20]))

    def row(self, row, bars, number=None, first=None, treble=False):
        """A line whose bars are functions of their left end and height."""
        y = TOP + row * DOWN
        self.staves += 1
        self.staff(y, LEFT, LEFT + WIDE * len(bars))
        self.clef(LEFT + 4, y, treble)
        if number:
            self.number(y, number)
        if first:
            self.metre(LEFT + 30, y, *first)
        for k, bar in enumerate(bars):
            x = LEFT + WIDE * k
            self.bar_read(k == 0)
            self.upright(x + WIDE, y - 2 * SPACE, y + 2 * SPACE)
            bar(x, y)
            self.barline_read(x + WIDE, y)

    def plain(self, x, y):
        for k in range(4):
            self.note(x + 80 + 50 * k, y)

    def mixed(self, x, y):
        self.note(x + 70, y, "eighth", flag=True)
        self.silent(x + 100, y, "eighth")
        self.silent(x + 150, y, "quarter")
        self.silent(x + 220, y, "half")

    def build(self, second, third=None, opens=None, treble=(False, False)):
        """Three lines of three bars: the first holds the bars tested, the
        others enough of every sign for its character to be known.  So do the
        signs along the top, over no staff."""
        for n in range(4):
            self.figure(LEFT + 20 + 30 * n, 60.0, 3)
            self.clef(LEFT + 150 + 40 * n, 60.0, True)
            for code, name, at in ((SHARP, "accid_sharp", 320), (FERMATA, "fermata", 480),
                                   (HOLLOW, "note_half", 640)):
                self.glyph(MUSIC, code, LEFT + at + 40 * n, 60.0)
                self.box(name, LEFT + at + 40 * n, 60.0, read=False)
        self.row(0, [opens or self.plain, second, third or self.plain], first=(4, 4),
                 treble=treble[0])
        self.row(1, [self.mixed] * 3, number=4, treble=treble[1])
        self.row(2, [self.mixed] * 3, number=7, treble=treble[1])
        return self


def ticks(value):
    return round(LENGTH[value] * DIVISIONS)


def note(value="quarter", beams=(), length=None, pitch=None):
    place = pitch or ("<unpitched><display-step>B</display-step>"
                      "<display-octave>4</display-octave></unpitched>")
    return (f"<note>{place}<duration>{length or ticks(value)}</duration><voice>1</voice>"
            f"<type>{value}</type>" + "".join(f'<beam number="{k + 1}">{b}</beam>'
                                              for k, b in enumerate(beams)) + "</note>")


def rest(value, hidden=False):
    start = '<note print-object="no">' if hidden else "<note>"
    return (f"{start}<rest/><duration>{ticks(value)}</duration><voice>1</voice>"
            + ("" if hidden else f"<type>{value}</type>") + "</note>")


def gap(length):
    return f"<forward><duration>{length}</duration></forward>"


FOUR = note() * 4
FLAT = note(pitch="<pitch><step>B</step><alter>-1</alter><octave>4</octave></pitch>") * 4
MIXED = note("eighth") + rest("eighth") + rest("quarter") + rest("half")


def score(second, third=FOUR, first=FOUR, sign="percussion", fifths=None, then=""):
    """The file: `then` is the clef the engine wrote at the head of line 2."""
    body = ""
    for k, bar in enumerate([first, second, third] + [MIXED] * 6):
        head = '<print new-system="yes"/>' if k in (3, 6) else ""
        if k == 3 and then:
            head += f"<attributes><clef><sign>{then}</sign><line>2</line></clef></attributes>"
        if not k:
            head = (f"<attributes><divisions>{DIVISIONS}</divisions>"
                    + (f"<key><fifths>{fifths}</fifths></key>" if fifths is not None else "")
                    + "<time><beats>4</beats><beat-type>4</beat-type></time>"
                    f"<clef><sign>{sign}</sign><line>2</line></clef></attributes>")
        body += f'<measure number="{k + 1}">{head}{bar}</measure>'
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list>'
        f'<part id="P1">{body}</part></score-partwise>'))


def write(page, tree):
    return drawn_notes.as_drawn(tree, [PageRead(page=1, first_measure=0, measures=9, parts=1)],
                                {1: page.reading()}, {1: page.layer}, {1: page.boxes})


def measure(tree, number):
    return tree.getroot().find("part").findall("measure")[number - 1]


def written(tree, number):
    return [n.findtext("type") for n in measure(tree, number).findall("note")]


def unbeamed(bar):
    """The bar as text without its beams."""
    bar = copy.deepcopy(bar)
    for n in bar.findall("note"):
        for b in n.findall("beam"):
            n.remove(b)
    return ET.tostring(bar)


def told(found, resolved):
    return [d for d in found if d["resolved"] == resolved]


def events(tree, number):
    bar = notes_mod.staves(tree)[0].bars[number - 1]
    return [(float(e.onset), float(e.duration)) for e in bar.events if e.pitch != "rest"]


# ------------------------------------------------------------ values and rests

def test_a_file_that_is_as_the_page_draws_it_is_left_alone():
    page = Score()
    page.build(page.plain)
    tree = score(FOUR)
    before = ET.tostring(tree.getroot())
    assert write(page, tree) == []
    assert ET.tostring(tree.getroot()) == before


def test_a_quarter_rest_beside_a_half_rest_is_written_with_the_fermata_over_the_half():
    """The file had a hidden rest behind the half rest, which filled the bar
    up, so nothing that adds bars up could see that a rest was missing."""
    page = Score()

    def bar(x, y):
        page.mixed(x, y)
        page.glyph(MUSIC, FERMATA, x + 220, y - 4 * SPACE)

    page.build(bar)
    tree = score(note("eighth") + rest("eighth") + rest("half") + rest("quarter", hidden=True))
    found = write(page, tree)
    now = measure(tree, 2).findall("note")
    assert written(tree, 2) == ["eighth", "eighth", "quarter", "half"]
    assert all(n.get("print-object") is None for n in now)
    assert [n.find("notations/fermata") is not None for n in now] == [False, False, False, True]
    assert len(told(found, drawn_notes.VALUED)) == len(told(found, drawn.FERMATA_DRAWN)) == 1


def test_a_silent_gap_where_a_rest_is_drawn_is_that_rest():
    page = Score()

    def bar(x, y):
        page.note(x + 70, y)
        page.silent(x + 150, y, "quarter")
        page.silent(x + 220, y, "half")

    page.build(bar)
    tree = score(note() + gap(DIVISIONS) + rest("half"))
    write(page, tree)
    assert measure(tree, 2).find("forward") is None
    assert written(tree, 2) == ["quarter", "quarter", "half"]


# ------------------------------------------------------------------- tuplets

def test_a_bar_with_a_sign_nobody_has_named_on_it_is_left_alone():
    """Seventeen bars of a second engraved set were rewritten and nine of them
    made worse: an eighth rest and the flag after it were drawn in characters
    the detector had seen too seldom to name, and without them the bar was
    four quarters and filled its metre."""
    page = Score()

    def bar(x, y):
        page.note(x + 70, y)
        page.glyph(MUSIC, 399, x + 120, y)                 # an eighth rest
        page.glyph(MUSIC, 398, page.note(x + 150, y), y - 2 * SPACE)    # its note's flag
        page.note(x + 200, y)
        page.note(x + 250, y)

    page.build(bar)
    tree = score(note() + rest("eighth") + note("eighth") + note() * 2)
    before = ET.tostring(tree.getroot())
    assert write(page, tree) == []
    assert ET.tostring(tree.getroot()) == before


def group(page, number, notes=5, unread=()):
    def bar(x, y):
        stems = page.beamed(x + 60, y, ["16th"] * notes, 22.0, unread)
        page.figure((stems[0] + stems[-1]) / 2, y, number)
        page.silent(x + 200, y, "quarter")
        page.silent(x + 250, y, "half")
    return bar


def test_five_notes_under_a_drawn_5_are_five_in_the_time_of_four():
    """The file had them as sixes with a hole: the first engine has no 5."""
    page = Score()
    page.build(group(page, 5))
    tree = score(note("16th", length=8) * 3 + gap(8) + note("16th", length=8) * 2
                 + rest("quarter") + rest("half"))
    write(page, tree)
    now = measure(tree, 2).findall("note")
    assert [(round(at, 3), length) for at, length in events(tree, 2)] == [
        (0, 0.2), (0.2, 0.2), (0.4, 0.2), (0.6, 0.2), (0.8, 0.2)]
    assert {(n.findtext("time-modification/actual-notes"),
             n.findtext("time-modification/normal-notes")) for n in now[:5]} == {("5", "4")}
    assert [[t.get("type") for t in n.iter("tuplet")] for n in now[:5]] == [
        ["start"], [], [], [], ["stop"]]


@pytest.mark.parametrize("number, notes", [(5, 6), (6, 5), (7, 5)])
def test_a_number_that_does_not_count_the_notes_under_it_changes_nothing(number, notes):
    """Quintuplets were invented once: the digit printed and the heads under
    it have to agree."""
    page = Score()
    page.build(group(page, number, notes))
    tree = score(note("16th", length=8) * notes + rest("quarter") + rest("half"))
    before = unbeamed(measure(tree, 2))
    write(page, tree)
    assert unbeamed(measure(tree, 2)) == before         # the beams drawn are written (2026-12-19)


def test_seven_eighths_that_fill_three_quarters_are_seven_in_the_time_of_six():
    """The owner's second percussion part: a bar of seven beamed eighths under
    a 7 where the usual 7:4 leaves the bar short.  It was left unread and the
    file kept the first engine's triplets."""
    page = Score()

    def bar(x, y):
        stems = page.beamed(x + 40, y, ["eighth"] * 7, 26.0)
        page.figure((stems[0] + stems[-1]) / 2, y, 7)
        page.silent(x + 250, y, "quarter")

    page.build(bar)
    tree = score(note("eighth", length=16) * 6 + note("eighth", length=24) + rest("quarter"))
    write(page, tree)
    now = measure(tree, 2).findall("note")
    assert {(n.findtext("time-modification/actual-notes"),
             n.findtext("time-modification/normal-notes")) for n in now[:7]} == {("7", "6")}
    assert sum(length for _at, length in events(tree, 2)) == pytest.approx(3)


def test_five_quarters_in_a_bracket_that_fill_three_quarters_are_five_in_the_time_of_three():
    page = Score()

    def bar(x, y):
        for k in range(5):
            page.note(x + 40 + 34 * k, y)
        a, b = x + 40, x + 40 + 34 * 4 + 16
        middle, at = (a + b) / 2, y - 5 * SPACE - 0.35 * 28
        page.layer.strokes += [vector.Stroke(a, at, middle - 12, at, 1.0),
                               vector.Stroke(middle + 12, at, b, at, 1.0)]
        page.figure(middle, y, 5)
        page.silent(x + 250, y, "quarter")

    page.build(bar)
    tree = score(note(length=32) * 3 + note(length=24) * 2 + rest("quarter"))
    write(page, tree)
    now = measure(tree, 2).findall("note")
    assert {(n.findtext("time-modification/actual-notes"),
             n.findtext("time-modification/normal-notes")) for n in now[:5]} == {("5", "3")}


def test_a_number_over_part_of_a_beam_is_not_given_another_span():
    """Five of six beamed sixteenths under a 5 would fill the bar as 5:3 with
    the sixth plain; a group given a span other than the usual one has to be
    all that its beam ties."""
    page = Score()

    def bar(x, y):
        stems = page.beamed(x + 60, y, ["16th"] * 6, 22.0)
        page.figure((stems[0] + stems[4]) / 2, y, 5)
        page.silent(x + 200, y, "quarter")
        page.silent(x + 250, y, "half")

    page.build(bar)
    tree = score(note("16th", length=12) * 6 + rest("quarter") + rest("half"))
    before = unbeamed(measure(tree, 2))
    write(page, tree)
    assert unbeamed(measure(tree, 2)) == before


def test_a_head_no_reading_holds_is_written_where_the_bar_is_whole_with_it():
    page = Score()
    page.build(group(page, 5, unread=(3,)))
    tree = score(note("16th", length=8) * 3 + gap(8) + note("16th", length=8)
                 + rest("quarter") + rest("half"))
    found = write(page, tree)
    assert len(events(tree, 2)) == 5 and len(told(found, drawn_notes.NOTE_PUT_IN)) == 1
    fourth = measure(tree, 2).findall("note")[3]
    assert fourth.findtext("unpitched/display-step") == "B" and fourth.findtext("type") == "16th"
    doubts = [Doubt(drawn_bars.HEAD_UNREAD, "a head", page=1, part="P1", measure=1)]
    drawn_notes.settle(doubts, found)
    assert doubts[0].resolved


def test_a_head_no_reading_holds_is_not_written_where_the_bar_is_not_whole():
    page = Score()

    def bar(x, y):
        for k in range(3):                 # three quarters in a bar of four
            page.note(x + 80 + 50 * k, y, read=k != 1)

    page.build(bar)
    tree = score(note() * 2 + gap(2 * DIVISIONS))
    assert not told(write(page, tree), drawn_notes.NOTE_PUT_IN)
    assert len(measure(tree, 2).findall("note")) == 2


def test_two_brackets_of_three_are_two_tuplets():
    """A quarter and an eighth in one bracket, three quarters in the next; the
    file had one tuplet from the first note to the fifth."""
    page = Score()

    def bar(x, y):
        page.note(x + 60, y)
        page.note(x + 90, y, "eighth", flag=True)
        page.bracket(x + 60, x + 106, y)
        for k in range(3):
            page.note(x + 130 + 35 * k, y)
        page.bracket(x + 130, x + 216, y)
        page.silent(x + 250, y, "quarter")

    page.build(bar)
    tree = score(note(length=32) + note("eighth", length=16) + note(length=32) * 3
                 + rest("quarter"))
    write(page, tree)
    marks = [[t.get("type") for t in n.iter("tuplet")] for n in measure(tree, 2).findall("note")]
    assert marks == [["start"], ["stop"], ["start"], [], ["stop"], []]




# ---------------------------------------------------------------------- beams

def test_a_line_with_a_bar_put_in_is_still_held_against_its_drawing():
    """A bar put in for a repeat sign, once given to its printed bar, had the
    whole line refused, and with it a head the drawing had written in
    (2027-01-01)."""
    bars = [ET.Element("measure", {"id": f"{witness.PUT_IN}1"} if k == 1 else {}) for k in range(3)]
    for index in (1, None):
        placed = [SimpleNamespace(index=at, cut=0, bar=SimpleNamespace(count=1)) for at in (0, index, 2)]
        assert drawn_notes._indices(placed, bars) == [0, 1, 2]
    placed[2].index = None                 # no bar put in there
    assert drawn_notes._indices(placed, bars) is None


def test_a_beam_drawn_across_a_barline_is_one_beam():
    page, held = Score(), []

    def second(x, y):
        page.silent(x + 40, y, "half")
        page.silent(x + 120, y, "quarter")
        page.silent(x + 180, y, "eighth")
        held.append(page.note(x + 260, y, "eighth"))

    def third(x, y):
        held.append(page.note(x + 30, y, "eighth"))
        page.beam(held[0], held[1], y)
        page.silent(x + 70, y, "eighth")
        page.silent(x + 130, y, "quarter")
        page.silent(x + 200, y, "half")

    page.build(second, third)
    tree = score(rest("half") + rest("quarter") + rest("eighth") + note("eighth"), MIXED)
    found = write(page, tree)
    assert [b.text for b in measure(tree, 2).iter("beam")] == ["begin"]
    assert [b.text for b in measure(tree, 3).iter("beam")] == ["end"]
    assert len(told(found, drawn_notes.BEAMED)) == 1
    assert write(page, tree) == []


def test_a_grace_note_under_the_beam_of_the_notes_round_it_is_not_on_it():
    """Its stem ends just under the lowest of their beams."""
    page = Score()

    def bar(x, y):
        page.beamed(x + 60, y, ["16th"] * 4, 40.0)
        for k in (1, 2):
            page.glyph(MUSIC, HEAD, x + 80 + 40 * k, y, 36.0, 10.0)
            page.upright(x + 90 + 40 * k, y - 2.9 * SPACE, y, 0.3)
            page.glyph(MUSIC, FLAG, x + 90 + 40 * k, y - 2 * SPACE, 36.0)
            page.box("note_eighth", x + 80 + 40 * k, y)
        page.silent(x + 220, y, "quarter")
        page.silent(x + 260, y, "half")

    page.build(bar)
    grace = note("eighth").replace("<note>", "<note><grace/>").replace("<duration>24</duration>", "")
    tree = score(note("16th") + (note("16th") + grace) * 2 + note("16th") + rest("quarter")
                 + rest("half"))
    write(page, tree)
    beams = [[b.text for b in n.findall("beam")] for n in measure(tree, 2).findall("note")[:6]]
    assert beams == [["begin"] * 2, ["continue"] * 2, [], ["continue"] * 2, [], ["end"] * 2]


def test_no_beam_is_left_open():
    """A beam begun and never ended was drawn on through eight bars."""
    tree = score(note("eighth", ["begin"]),
                 note("eighth", ["begin"]) + note("eighth", ["continue"]),
                 first=note("16th", ["begin", "begin"]) + note("16th", ["end", "continue"])
                 + note("eighth", ["end"]))
    part = tree.getroot().find("part")
    assert drawn_notes.close_open(part)
    assert [[b.text for b in measure(tree, k).iter("beam")] for k in (1, 2, 3)] == [
        ["begin", "begin", "end", "end"], [], ["begin", "end"]]
    assert not drawn_notes.close_open(part)


# ---------------------------------------------------------------------- clefs

def turning(to_treble):
    """A clef at the end of the first line's first bar."""
    page = Score()

    def opens(x, y):
        page.plain(x, y)
        page.clef(x + 275, y, to_treble)

    return page.build(page.plain, opens=opens, treble=(not to_treble, to_treble))


def test_a_percussion_clef_in_the_middle_of_a_line_holds_from_the_next_bar():
    """The first engine writes a clef at the head of a line only."""
    page = turning(False)
    tree = score(FLAT, FLAT, FLAT, sign="G", fifths=-2, then="percussion")
    found = write(page, tree)
    assert len(told(found, drawn_notes.CLEF)) == 1
    assert measure(tree, 2).findtext("attributes/clef/sign") == "percussion"
    assert measure(tree, 4).find("attributes/clef") is None
    key = measure(tree, 2).find("attributes/key")
    assert key.findtext("fifths") == "0" and key.get("print-object") == "no"
    assert len(measure(tree, 1).findall("note/pitch")) == 4
    for bar in (2, 3):
        assert [n.findtext("unpitched/display-step") for n in measure(tree, bar).findall("note")] \
            == ["B"] * 4


def test_a_treble_clef_in_the_middle_of_a_line_gives_the_notes_their_accidentals_back():
    page = turning(True)
    page.glyph(MUSIC, SHARP, LEFT + WIDE + 112, TOP)       # before bar 2's second note
    tree = score(FOUR, fifths=-2, then="G")
    found = write(page, tree)
    assert len(told(found, drawn_notes.CLEF)) == 1
    spelled = [(n.findtext("pitch/step"), n.findtext("pitch/alter"), n.findtext("accidental"))
               for n in measure(tree, 2).findall("note")]
    # The key's flat, the sharp drawn, and that sharp to the end of the bar.
    assert spelled == [("B", "-1", None), ("B", "1", "sharp"), ("B", "1", None), ("B", "1", None)]
    assert [n.findtext("pitch/alter") for n in measure(tree, 3).findall("note")] == ["-1"] * 4


def test_a_clef_is_not_changed_where_the_notes_are_not_the_heads_drawn():
    page = turning(True)
    tree = score(note() * 3 + gap(DIVISIONS), then="G")
    found = write(page, tree)
    assert not told(found, drawn_notes.CLEF)
    assert [d for d in found if not d["resolved"] and "treble clef" in d["detail"]]
    assert measure(tree, 2).find("attributes") is None


# ----------------------------------------------------------------- the drawing

def test_a_scan_is_not_touched():
    assert drawn_notes.as_drawn(score(FOUR), [PageRead(1, 0, 9, 1)], {}, {}, {}) == []


def test_a_beams_height_is_read_along_its_slope():
    beam = vector.slab([(0, 0), (40, 10), (40, 16), (0, 6), (0, 0)])
    assert beam == vector.Slab(0, 40, 3, 13, 6) and beam.at(20) == 8


# ------------------------------------------------- beams and brackets as drawn

def test_beams_are_drawn_in_a_bar_whose_values_are_not_read_whole():
    """Four beamed eighths and a quarter: the bar drawn is a beat short, so no
    value of it is read whole, but every note of the file is a head drawn in
    order and the beam over them is the page's."""
    page = Score()

    def bar(x, y):
        page.beamed(x + 40, y, ["eighth"] * 4, 30.0)
        page.note(x + 200, y)

    page.build(bar)
    tree = score(note("eighth") * 4 + note())
    found = write(page, tree)
    beams = [[b.text for b in n.findall("beam")] for n in measure(tree, 2).findall("note")]
    assert beams == [["begin"], ["continue"], ["continue"], ["end"], []]
    assert len(told(found, drawn_notes.BEAMED)) == 1


def test_beams_are_left_where_the_files_notes_are_not_the_heads_drawn():
    page = Score()

    def bar(x, y):
        page.beamed(x + 40, y, ["eighth"] * 4, 30.0)
        page.note(x + 200, y)

    page.build(bar)
    tree = score(note("eighth") * 3 + note())          # a head drawn is not in the file
    write(page, tree)
    assert not list(measure(tree, 2).iter("beam"))


def _triplet_bar(bracketed):
    page = Score()

    def bar(x, y):
        stems = page.beamed(x + 40, y, ["eighth"] * 3, 30.0)
        if bracketed:
            page.bracket(stems[0] - 16, stems[-1], y)
        else:
            page.figure((stems[0] + stems[-1]) / 2, y, 3)
        page.silent(x + 160, y, "quarter")
        page.silent(x + 220, y, "half")

    return page.build(bar)


def _triplets():
    out = ""
    for beam, mark in (("begin", "start"), ("continue", None), ("end", "stop")):
        out += ("<note><unpitched><display-step>B</display-step><display-octave>4</display-octave>"
                "</unpitched><duration>16</duration><voice>1</voice><type>eighth</type>"
                "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes>"
                f'</time-modification><beam number="1">{beam}</beam>'
                + (f'<notations><tuplet type="{mark}"/></notations>' if mark else "") + "</note>")
    return out + rest("quarter") + rest("half")


@pytest.mark.parametrize("bracketed", [False, True])
def test_a_tuplets_bracket_is_the_one_drawn_in_a_bar_already_right(bracketed):
    """A bar the reading has right kept no `bracket`, and Verovio then drew
    one wherever the tuplet's notes are not one beam of their own."""
    from sheeets import tuplet_brackets

    page = _triplet_bar(bracketed)
    tree = score(_triplets())
    write(page, tree)
    seen = drawn_notes.brackets(tree, [PageRead(page=1, first_measure=0, measures=9, parts=1)],
                                {1: page.reading()}, {1: page.layer}, {1: page.boxes})
    assert seen == {1: [bracketed]}
    (doubt,) = tuplet_brackets.write(tree, seen, {1: 1}, "draws")
    (start,) = [t for t in measure(tree, 2).iter("tuplet") if t.get("type") == "start"]
    assert start.get("bracket") == ("yes" if bracketed else "no")
    assert doubt["resolved"] == tuplet_brackets.BRACKETED


def test_a_bar_whose_beams_were_not_seen_keeps_the_readings():
    """A finding piece: twelve bars of dotted eighths and sixteenths lost
    every beam when the columns, with no beam seen on their stems, were
    taken at their word.  A column is worth a quarter there, not the
    reading's eighth, and the bar is left."""
    page = Score()

    def bar(x, y):
        for k in range(4):
            page.note(x + 40 + 30 * k, y)            # drawn without a beam
        page.note(x + 200, y)

    page.build(bar)
    tree = score(note("eighth", ["begin"]) + note("eighth", ["continue"]) * 2
                 + note("eighth", ["end"]) + note())
    write(page, tree)
    beams = [[b.text for b in n.findall("beam")] for n in measure(tree, 2).findall("note")]
    assert beams == [["begin"], ["continue"], ["continue"], ["end"], []]
