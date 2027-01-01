"""Accidentals the reading lost and those it made up, told by the page's own.

No engine: each test draws a page (staff lines, round heads, sharps and flats
as a few strokes) and builds the tokens and the MusicXML as Copisteria writes
them.  Counts are from `NOTES.md`, "Right bars, not fewer questions".
"""
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np

from sheeets import accidental_ink as ink

SPACE, TOP = 20, 100           # a staff space, the top line (F5)
STEPS = "CDEFGAB"


def _y(pitch):
    """The middle of a head on `pitch` ("C5") under a treble clef."""
    return TOP - ((int(pitch[1]) - 5) * 7 + STEPS.index(pitch[0]) - 3) * SPACE / 2


def _page():
    page = np.full((300, 1000), 255, np.uint8)
    for k in range(5):
        page[TOP + k * SPACE - 1:TOP + k * SPACE + 1, :] = 0
    return page


def _head(page, x, pitch):
    y = _y(pitch)
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    page[((xx - x) / 13) ** 2 + ((yy - y) / 10) ** 2 <= 1] = 0
    return [x - 13, y - 10, x + 13, y + 10]


def _sign(page, x, pitch, kind):
    """The sign before a head at `x`; returns its box."""
    y, right = int(_y(pitch)), x - 17
    if kind == "sharp":
        box = [right - 18, y - 28, right, y + 28]
        for at in (box[0] + 4, box[2] - 7):
            page[box[1]:box[3], at:at + 3] = 0
        for at in (y - 11, y + 6):
            page[at:at + 6, box[0]:box[2]] = 0
    else:
        box = [right - 15, y - 36, right, y + 14]
        page[box[1]:box[3], box[0]:box[0] + 3] = 0
        yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
        ring = ((xx - box[0] - 4) / 10) ** 2 + ((yy - y) / 12) ** 2
        page[(ring <= 1) & (ring >= .4) & (xx >= box[0])] = 0
    return box


def _token(cls, box, pos=0, conf=.99):
    return {"cls": {"v": cls, "p": 1.0, "det": cls}, "real": {"v": True, "p": 1.0, "det": conf},
            "pos": {"v": pos, "p": 1.0}, "box": box}


def _score(bars, key=0):
    """One part; a note is (pitch, alter, printed sign or "", tie type or "")."""
    root = ET.Element("score-partwise")
    ET.SubElement(ET.SubElement(root, "part-list"), "score-part", id="P1")
    part = ET.SubElement(root, "part", id="P1")
    for k, notes in enumerate(bars):
        measure = ET.SubElement(part, "measure", number=str(k + 1))
        if k == 0:
            measure.append(ET.fromstring(
                f"<attributes><divisions>1</divisions><key><fifths>{key}</fifths></key>"
                "<clef><sign>G</sign><line>2</line></clef></attributes>"))
        for pitch, alter, sign, tie in notes:
            measure.append(ET.fromstring(
                f"<note><pitch><step>{pitch[0]}</step>"
                + (f"<alter>{alter}</alter>" if alter else "")
                + f"<octave>{pitch[1]}</octave></pitch><duration>1</duration>"
                + (f'<tie type="{tie}"/>' if tie else "") + "<voice>1</voice><type>quarter</type>"
                + (f"<accidental>{sign}</accidental>" if sign else "") + "</note>"))
    return ET.ElementTree(root)


def _run(monkeypatch, notes, drawn, boxed, key=0, lost=(), percussion=False):
    """`notes`: the file's bars; `drawn`: note index -> the sign on the page;
    `boxed`: the indices of those the detector has; `lost`: indices of notes
    the page has and the file has not."""
    page, tokens, x, index, bars = _page(), [], 120, 0, []
    for bar in notes:
        mine = []
        for pitch, *_rest in bar:
            if index in drawn:
                box = _sign(page, x, pitch, drawn[index])
                if index in boxed:
                    mine.append(_token("accid_" + drawn[index], box))
            head = _head(page, x, pitch)
            if index not in lost:
                mine.append(_token("note_quarter", head, int(pitch[1]) * 7 + STEPS.index(pitch[0])))
            x, index = x + 80, index + 1
        bars.append(mine)
    kept, index = [], 0
    for bar in notes:
        kept.append([n for k, n in enumerate(bar, index) if k not in lost])
        index += len(bar)
    tree = _score(kept, key)
    for note in tree.getroot().iter("note") if percussion else ():
        old = note.find("pitch")
        note.remove(old)
        note.insert(0, ET.fromstring(f"<unpitched><display-step>{old.findtext('step')}</display-step>"
                                     f"<display-octave>{old.findtext('octave')}</display-octave></unpitched>"))
    from sheeets import witness

    monkeypatch.setattr(witness, "tokens_by_bar",
                        lambda *a, **k: {(0, n): found for n, found in enumerate(bars)})
    reading = {"tokens": {str(k): t for k, t in enumerate(t for b in bars for t in b)}}
    span = SimpleNamespace(page=1, first_measure=0, measures=len(notes), parts=1)
    found = ink.as_printed(tree, [span], {1: reading}, {1: page})
    return tree, found


def _sounds(tree):
    return [n.findtext("pitch/step") + {"1": "#", "-1": "b", None: ""}[n.findtext("pitch/alter")]
            for n in tree.getroot().iter("note")]


def test_a_sign_the_page_prints_and_the_reading_lost_is_written(monkeypatch):
    """19 heads of 10,684 with no sign read looked like one of the page's own
    (0.85 and up; none of the rest over 0.75), and each was a printed sign."""
    tree, (doubt,) = _run(monkeypatch, [[("A4", 1, "sharp", ""), ("C5", 0, "", ""), ("E5", 0, "", "")]],
                          {0: "sharp", 1: "sharp"}, {0})
    assert _sounds(tree) == ["A#", "C#", "E"]
    assert [n.findtext("accidental") for n in tree.getroot().iter("note")] == ["sharp", "sharp", None]
    assert doubt["resolved"] and "a sharp before C5" in doubt["detail"]


def test_a_later_note_on_the_line_follows_the_sign_put_in(monkeypatch):
    tree, (doubt,) = _run(monkeypatch, [[("A4", 1, "sharp", ""), ("C5", 0, "", "")],
                                        [("C5", 0, "", ""), ("E5", 0, "", ""), ("C5", 0, "", "")],
                                        [("C5", 0, "", "")]],
                          {0: "sharp", 2: "sharp"}, {0})
    assert _sounds(tree) == ["A#", "C", "C#", "E", "C#", "C"]
    assert doubt["measure"] == 1


def test_a_flat_with_nothing_behind_it_is_taken_off_before_clear_paper(monkeypatch):
    """A flat or sharp with no sign, key or tie was wrong in 18 of 20 bars
    the drawing could judge, nearly all said by nothing."""
    tree, (doubt,) = _run(monkeypatch, [[("B4", -1, "flat", ""), ("E5", -1, "", ""), ("B4", -1, "", "")]],
                          {0: "flat"}, {0})
    assert _sounds(tree) == ["Bb", "E", "Bb"]
    assert doubt["resolved"] and "E5" in doubt["detail"]


def test_what_the_key_says_is_left_alone(monkeypatch):
    tree, found = _run(monkeypatch, [[("A4", 1, "sharp", ""), ("B4", -1, "", "")]],
                       {0: "sharp"}, {0}, key=-1)
    assert _sounds(tree) == ["A#", "Bb"] and found == []


def test_a_tie_that_may_be_lost_is_asked_about(monkeypatch):
    """An F sharp held over the barline whose tie the reading lost looks the
    same as one made up: the bar before ends on that very sound."""
    tree, (doubt,) = _run(monkeypatch, [[("A4", 1, "sharp", ""), ("F4", 1, "sharp", "")],
                                        [("F4", 1, "", "")]],
                          {0: "sharp", 1: "sharp"}, {0, 1})
    assert _sounds(tree) == ["A#", "F#", "F#"]
    assert doubt["kind"] == ink.UNSURE and not doubt["resolved"] and doubt["measure"] == 1


def test_a_sign_whose_own_note_is_lost_may_hold_for_this_one(monkeypatch):
    tree, (doubt,) = _run(monkeypatch, [[("A4", 1, "sharp", ""), ("B4", -1, "", ""), ("E5", 0, "", ""),
                                         ("B4", -1, "", "")]],
                          {0: "sharp", 1: "flat"}, {0, 1}, lost={1})
    assert _sounds(tree) == ["A#", "E", "Bb"] and not doubt["resolved"]


def test_the_change_is_carried_across_a_tie(monkeypatch):
    tree, found = _run(monkeypatch, [[("B4", -1, "flat", ""), ("G4", 1, "", "start")],
                                     [("G4", 1, "", "stop")]], {0: "flat"}, {0})
    assert _sounds(tree) == ["Bb", "G", "G"] and len(found) == 1


def test_a_pattern_that_fits_most_heads_is_no_sign(monkeypatch):
    """In a part written by hand the one flat the detector was sure of was
    none: it was the stave itself, and matched the paper before 60 notes."""
    bars = [[("B4", -1, "flat", "")] + [("G4", 0, "", "")] * 7]
    tree, found = _run(monkeypatch, bars, {k: "flat" for k in range(8)}, {0})
    assert _sounds(tree) == ["Bb"] + ["G"] * 7 and found == []


def test_a_sign_with_no_note_after_it_is_asked_about(monkeypatch):
    """Seven bars of ten with one were wrong: the note was lost, its sign not."""
    tree, (doubt,) = _run(monkeypatch, [[("A4", 1, "sharp", ""), ("B4", -1, "flat", ""), ("E5", 0, "", "")]],
                          {0: "sharp", 1: "flat"}, {0, 1}, lost={1})
    assert _sounds(tree) == ["A#", "E"] and not doubt["resolved"]
    assert "no note read after it" in doubt["detail"]


def test_an_unexplained_note_that_got_its_tie_later_is_no_longer_asked():
    """One bar of the drawn pieces: the tie was written from the drawing,
    after the question."""
    def tree(tie):
        return ET.ElementTree(ET.fromstring(
            '<score-partwise><part id="P1"><measure number="1"><attributes><divisions>1</divisions><key><fifths>0</fifths>'
            '</key></attributes><note><pitch><step>F</step><alter>1</alter><octave>4</octave></pitch><duration>4</duration>'
            '<tie type="start"/><accidental>sharp</accidental></note></measure><measure number="2"><note><pitch><step>F</step>'
            f'<alter>1</alter><octave>4</octave></pitch><duration>4</duration>{tie}</note></measure></part></score-partwise>'))

    def asked():
        return SimpleNamespace(kind=ink.UNSURE, resolved="", part="P1", staff=None, measure=1,
                               detail="F4 is sharp or flat in the reading with no sign in the bar")
    still, gone = asked(), asked()
    assert ink.settled(tree(""), [still]) == 0 and not still.resolved
    assert ink.settled(tree('<tie type="stop"/>'), [gone]) == 1 and gone.resolved == ink.EXPLAINED


def test_signs_before_notes_of_a_percussion_staff_are_written_and_asked_once(monkeypatch):
    """Bells under a percussion clef with their flats: 39 bars of two
    publishers' parts, every sign dropped and nothing said.  The note keeps
    no pitch."""
    bars = [[("A4", 0, "", ""), ("B4", 0, "", ""), ("C5", 0, "", "")], [("E5", 0, "", ""), ("D5", 0, "", "")]]
    tree, (asked,) = _run(monkeypatch, bars, {1: "flat", 3: "flat"}, {1, 3}, percussion=True)
    notes = list(tree.getroot().iter("note"))
    assert [n.findtext("accidental") for n in notes] == [None, "flat", None, "flat", None]
    assert all(n.find("unpitched") is not None and n.find("pitch") is None for n in notes)
    assert (asked["kind"], asked["resolved"], asked["bars"], asked["number"]) == (ink.UNPITCHED, "", [0, 1], "1")
    # a sign nothing but the paper hints at is left alone there
    tree, found = _run(monkeypatch, bars, {1: "flat", 3: "flat"}, {1}, percussion=True)
    assert [n.findtext("accidental") for n in tree.getroot().iter("note")][3] is None and len(found) == 1
