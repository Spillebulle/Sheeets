"""Rolls and trills drawn as a wavy line: found on the page, tied to their notes.

The page is drawn in each test (staff lines, heads, "tr" as two strokes, a
wave); the tokens and the MusicXML are built as Copisteria writes them.
Figures in `NOTES.md`, "Rolls written as a wave".
"""

from xml.etree import ElementTree as ET

import numpy as np

from sheeets import waved
from sheeets.detect import wavy
from sheeets.transcribe import PageRead

GAP = 20
TOP = 200                                   # the staff's top line
W, H = 26, 20


def _page(width=1200, height=520):
    page = np.full((height, width), 255, np.uint8)
    for k in range(5):
        page[TOP + k * GAP - 1:TOP + k * GAP + 1, 60:width - 60] = 0
    return page


def _wave(page, x0, x1, y, period=18, deep=4, thick=3):
    for x in range(x0, x1):
        at = y + deep * np.sin(2 * np.pi * (x - x0) / period)
        page[int(round(at - thick / 2)):int(round(at + thick / 2)) + 1, x] = 0


def _tr(page, x, y):
    """Two upright letters, a space tall, side by side."""
    page[y - 14:y + 8, x:x + 4] = 0
    page[y - 6:y - 3, x:x + 12] = 0
    page[y - 8:y + 8, x + 16:x + 20] = 0
    page[y - 8:y - 5, x + 16:x + 28] = 0


def _hairpin(page, x0, x1, y):
    for x in range(x0, x1):
        off = int(10 * (x - x0) / (x1 - x0))
        page[y - off - 1:y - off + 1, x] = 0
        page[y + off - 1:y + off + 1, x] = 0


def _head(page, x, place):
    y = TOP + 2 * GAP - place * GAP // 2
    page[y - 7:y + 8, x - 11:x + 12] = 0
    return [x - W / 2, y - H / 2, x + W / 2, y + H / 2]


def _token(cls, box=None, pos=0):
    token = {"real": {"det": 0.99, "p": 0.99}, "cls": {"v": cls, "p": 0.99, "det": cls},
             "pos": {"v": pos, "p": 0.99}, "voice": {"v": 1, "p": 0.99},
             "grace": {"v": "none", "p": 0.99}}
    if box is not None:
        token["box"] = box
    return token


STEPS = "CDEFGAB"


def _note(place, tie="", voice=1, octave=0):
    at = 3 * 7 + 1 + place + 7 * octave             # the middle line of a bass clef is D3
    ties = "".join(f'<tie type="{t}"/>' for t in tie.split())
    return (f"<note><pitch><step>{STEPS[at % 7]}</step><octave>{at // 7}</octave></pitch>"
            f"<duration>4</duration>{ties}<voice>{voice}</voice><type>whole</type></note>")


def _score(*bars):
    head = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type>"
            "</time><clef><sign>F</sign><line>4</line></clef></attributes>")
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"><part-name>x</part-name></score-part>'
        '</part-list><part id="P1">' + "".join(
            f'<measure number="{k}">{head if k == 1 else ""}{bar}</measure>'
            for k, bar in enumerate(bars, 1)) + "</part></score-partwise>"))


def _reading(*bars):
    """Each bar a list of (class, box, pos)."""
    tokens = {}
    for k, bar in enumerate(bars):
        tokens[f"m{k}"] = {**_token("measure"), "clef": {"v": None if k else "F4"}}
        for n, (cls, box, pos) in enumerate(bar):
            tokens[f"{k}-{n}"] = _token(cls, box, pos)
    return {"tokens": tokens, "staves": 1, "systems": 1}


def _written(page, tree, reading, bars):
    span = PageRead(page=1, first_measure=0, measures=bars, parts=1)
    return waved.as_printed(tree, [span], {1: reading}, {1: page})


def _marks(tree):
    return [[(o.tag, o.get("type")) for o in note.iterfind("notations/ornaments/*")]
            for note in tree.getroot().iter("note")]


def test_a_wave_is_found_and_a_hairpin_and_a_level_line_are_not():
    page = _page()
    _wave(page, 300, 500, 150)
    _hairpin(page, 600, 800, 150)
    page[148:151, 850:1000] = 0
    assert [(w.x0, w.x1) for w in wavy.find(page, GAP)] == [(300, 500)]


def test_tr_and_a_wave_over_tied_notes_are_a_trill_from_the_first_to_the_last():
    page = _page()
    one, two = _head(page, 200, 1), _head(page, 600, 1)
    _tr(page, 190, 170)
    _wave(page, 222, 640, 170)
    tree = _score(_note(1, "start"), _note(1, "stop"))
    found = _written(page, tree, _reading([("note_whole", one, 1)], [("note_whole", two, 1)]), 2)
    assert _marks(tree) == [[("trill-mark", None), ("wavy-line", "start")], [("wavy-line", "stop")]]
    assert [bool(d["resolved"]) for d in found] == [True] and '"tr"' in found[0]["detail"]


def test_a_hands_bare_wave_is_written_without_a_sign_that_is_not_there():
    page = _page()
    one, after = _head(page, 300, 1), _head(page, 700, 1)
    _wave(page, 296, 640, 170)
    tree = _score(_note(1), _note(1))
    _written(page, tree, _reading([("note_whole", one, 1)], [("note_whole", after, 1)]), 2)
    assert _marks(tree) == [[("wavy-line", "start"), ("wavy-line", "stop")], []]


def test_a_wave_a_barline_cuts_is_one_wave():
    page = _page()
    one, two = _head(page, 200, 1), _head(page, 600, 1)
    _tr(page, 190, 170)
    _wave(page, 222, 400, 170)
    _wave(page, 440, 700, 170)
    tree = _score(_note(1), _note(1))
    assert len(_written(page, tree, _reading([("note_whole", one, 1)],
                                             [("note_whole", two, 1)]), 2)) == 1
    assert _marks(tree)[1] == [("wavy-line", "stop")]


def test_two_voices_on_a_staff_a_wave_over_it_is_the_upper_ones():
    page = _page()
    high, low = _head(page, 300, 1), _head(page, 300, -3)
    _tr(page, 290, 170)
    _wave(page, 322, 500, 170)
    tree = _score(_note(1) + "<backup><duration>4</duration></backup>" + _note(-3, voice=2))
    _written(page, tree, _reading([("note_whole", high, 1), ("note_whole", low, -3)]), 1)
    marks = _marks(tree)
    assert ("trill-mark", None) in marks[0] and marks[1] == []


def test_tr_read_as_an_octave_line_puts_its_notes_back_where_they_are_printed():
    # one timpani part: "tr" boxed as `octave_8a`, three bars an octave up
    page = _page()
    one, two = _head(page, 200, 1), _head(page, 600, 1)
    _tr(page, 190, 170)
    _wave(page, 222, 640, 170)
    shift = ('<direction><direction-type><octave-shift type="{}" size="8"/></direction-type>'
             "</direction>")
    tree = _score(shift.format("down") + _note(1, "start", octave=1),
                  _note(1, "stop", octave=1) + shift.format("stop"))
    sign = [188.0, 154.0, 222.0, 180.0]
    _written(page, tree, _reading([("octave_8a", sign, 0), ("note_whole", one, 1)],
                                  [("note_whole", two, 1)]), 2)
    assert [n.findtext("pitch/octave") for n in tree.getroot().iter("note")] == ["3", "3"]
    assert tree.getroot().find(".//octave-shift") is None


def test_a_wave_whose_notes_cannot_be_paired_is_said_and_not_written():
    page = _page()
    one, two = _head(page, 200, 1), _head(page, 400, 1)
    _tr(page, 190, 170)
    _wave(page, 222, 640, 170)
    tree = _score(_note(1))
    found = _written(page, tree, _reading([("note_whole", one, 1), ("note_whole", two, 1)]), 1)
    assert _marks(tree) == [[]]
    assert [(d["kind"], d["resolved"], d["measure"]) for d in found] == [("roll-not-written", "", 0)]


def test_a_wave_far_from_any_staff_is_no_roll():
    # "www." in a publisher's line at the foot of a page
    page = _page(height=900)
    one = _head(page, 300, 1)
    _wave(page, 290, 500, 700)
    tree = _score(_note(1))
    assert _written(page, tree, _reading([("note_whole", one, 1)]), 1) == []
