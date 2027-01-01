"""Octave lines and octave clefs held against the figure the original has.

The digits are the free fonts' own shapes (`digit_shapes`); "Ped." is drawn
as a broad sign with a solid bracket after it.  Figures in `NOTES.md`,
"Pedal marks read as octave lines".
"""

import base64
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from sheeets import frame, octave_ink
from sheeets.digit_shapes import SHAPES
from sheeets.transcribe import PageRead
from tests.test_waved import GAP, TOP, _head, _page, _reading, _score

STEPS = "CDEFGAB"
UNDER = TOP + 4 * GAP + 50


def _digit(page, x, y, digit, tall=24):
    """One digit, `tall` high at most, its left top corner at (x, y)."""
    packed = next(p for _f, d, p in SHAPES if d == digit)
    bits = np.unpackbits(np.frombuffer(base64.b64decode(packed), np.uint8))[:576].reshape(24, 24)
    _ys, xs = np.nonzero(bits)
    cut = bits[:, xs.min():xs.max() + 1].astype(bool)
    page[y:y + tall, x:x + cut.shape[1]][cut] = 0
    return x + cut.shape[1]


def _dashes(page, x0, x1, y):
    for x in range(x0, x1, 24):
        page[y:y + 2, x:min(x + 12, x1)] = 0


def _ped(page, x, y, end):
    """A broad sign with holes in it, a dot, and a solid line that turns up."""
    page[y:y + 4, x:x + 34] = 0
    page[y:y + 26, x + 6:x + 10] = 0
    page[y + 12:y + 15, x:x + 44] = 0
    page[y + 4:y + 26, x + 30:x + 33] = 0
    page[y + 22:y + 26, x + 14:x + 44] = 0
    page[y + 24:y + 26, x + 52:end] = 0
    page[y + 8:y + 26, end - 2:end] = 0
    return [x - 2.0, y - 2.0, end + 2.0, y + 28.0]


def _note(place, octave=0):
    at = 4 * 7 + 6 + place + 7 * octave             # the middle line of a treble clef is B4
    return (f"<note><pitch><step>{STEPS[at % 7]}</step><octave>{at // 7}</octave></pitch>"
            "<duration>2</duration><voice>1</voice><type>half</type></note>")


def _shift(kind):
    return (f'<direction><direction-type><octave-shift type="{kind}" size="8"/></direction-type>'
            "</direction>")


def _octaves(tree):
    return [n.findtext("pitch/octave") for n in tree.getroot().iter("note")]


def _read(page, tree, reading, bars):
    span = PageRead(page=1, first_measure=0, measures=bars, parts=1)
    return octave_ink.as_printed(tree, [span], {1: reading}, {1: page})


def _two_bars(page, sign, name="octave_8b"):
    heads = [_head(page, x, 0) for x in (200, 400, 700, 900)]
    tree = _score(_shift("up") + _note(0, -1) + _note(0, -1) + _shift("stop"),
                  _note(0) + _note(0))
    reading = _reading([(name, sign, 0)] + [("note_half", b, 0) for b in heads[:2]],
                       [("note_half", b, 0) for b in heads[2:]])
    return tree, reading


def test_a_pedal_mark_read_as_an_octave_line_is_a_pedal_and_its_notes_go_back():
    # 44 such signs on the owner's server, and not one real line among them
    page = _page()
    sign = _ped(page, 190, UNDER, 430)
    tree, reading = _two_bars(page, sign)
    found = _read(page, tree, reading, 2)
    assert _octaves(tree) == ["4"] * 4
    assert tree.getroot().find(".//octave-shift") is None
    assert [n.get("type") for n in tree.getroot().iter("pedal")] == ["start", "stop"]
    assert [d["resolved"] for d in found] == [octave_ink.UNDONE]
    assert "pedal mark, and 2 note(s)" in found[0]["detail"]


def test_a_line_with_an_8_at_its_head_stays():
    page = _page()
    end = _digit(page, 190, UNDER, 8)
    _dashes(page, end + 8, 430, UNDER + 12)
    tree, reading = _two_bars(page, [188.0, UNDER - 2.0, 432.0, UNDER + 26.0])
    was = ET.tostring(tree.getroot())
    assert _read(page, tree, reading, 2) == [] and ET.tostring(tree.getroot()) == was


def test_dashes_with_no_sign_are_a_line_that_goes_on():
    # the second staff of a long 8va line may have no number
    page = _page()
    _dashes(page, 190, 430, UNDER + 12)
    tree, reading = _two_bars(page, [188.0, UNDER - 2.0, 432.0, UNDER + 26.0])
    assert _read(page, tree, reading, 2) == [] and _octaves(tree) == ["3", "3", "4", "4"]


def test_a_note_under_two_signs_that_overlap_goes_back_twice():
    # "Ped." after "Ped.": the boxes overlap by a space, and the engine's
    # writer moves a note under both by two octaves
    page = _page()
    first, second = _ped(page, 190, UNDER, 395), _ped(page, 395, UNDER, 620)
    heads = [_head(page, x, 0) for x in (200, 405)]
    tree = _score(_shift("up") + _note(0, -1) + _shift("up") + _note(0, -2)
                  + _shift("stop") + _shift("stop"))
    reading = _reading([("octave_8b", first, 0), ("octave_8b", second, 0)]
                       + [("note_half", b, 0) for b in heads])
    assert len(_read(page, tree, reading, 1)) == 2
    assert _octaves(tree) == ["4", "4"] and tree.getroot().find(".//octave-shift") is None


def test_a_sign_between_two_lines_of_music_is_over_the_notes_of_its_own():
    """A trill's wave over bar 264 of a timpani part, read as an 8va, stood
    within nine spaces of the line above too: its notes were looked for in
    bar 255, whose note is over the same place, and the reading went on
    sounding an octave off."""
    page = _page()
    above = [_head(page, x, 0) for x in (200, 400)]
    above = [[x0, y0 - 13 * GAP, x1, y1 - 13 * GAP] for x0, y0, x1, y1 in above]
    heads = [_head(page, x, 0) for x in (200, 400)]
    y = TOP - 5 * GAP
    sign = _ped(page, 190, y, 430)
    tree = _score(_note(0) + _note(0), _shift("down") + _note(0, 1) + _note(0, 1) + _shift("stop"))
    reading = _reading([("note_half", b, 0) for b in above],
                       [("octave_8a", sign, 0)] + [("note_half", b, 0) for b in heads])
    found = _read(page, tree, reading, 2)
    assert _octaves(tree) == ["4"] * 4 and tree.getroot().find(".//octave-shift") is None
    assert [(d["measure"], d["resolved"]) for d in found] == [(1, octave_ink.UNDONE)]


def test_a_sign_the_engine_filed_under_a_bar_of_another_line_is_still_its_own_lines():
    """Ten pedals of sv-071 stood in the engine's list under bars lines away."""
    page = _page()
    above = [_head(page, x, 0) for x in (200, 400)]
    above = [[x0, y0 - 13 * GAP, x1, y1 - 13 * GAP] for x0, y0, x1, y1 in above]
    heads = [_head(page, x, 0) for x in (200, 400)]
    sign = _ped(page, 190, TOP - 7 * GAP, 430)          # under the upper line
    tree = _score(_shift("up") + _note(0, -1) + _note(0, -1) + _shift("stop"), _note(0) + _note(0))
    reading = _reading([("note_half", b, 0) for b in above],
                       [("octave_8b", sign, 0)] + [("note_half", b, 0) for b in heads])
    found = _read(page, tree, reading, 2)
    assert _octaves(tree) == ["4"] * 4
    assert [(d["measure"], d["resolved"]) for d in found] == [(0, octave_ink.UNDONE)]


def test_a_page_that_cannot_be_lined_up_is_put_right_by_the_files_own_line():
    page = _page()
    tree, reading = _two_bars(page, _ped(page, 190, UNDER, 430))
    reading["tokens"] = {k: t for k, t in reading["tokens"].items() if k != "m1"}
    found = _read(page, tree, reading, 2)
    assert _octaves(tree) == ["4"] * 4 and [d["resolved"] for d in found] == [octave_ink.UNDONE]


def _clef(page, numbers):
    """A treble clef's box at a line's head, its ink a plain S-shape's two
    strokes, and the numbers over it; touching it where there are two."""
    page[TOP - 24:TOP + 4 * GAP + 30, 92:96] = 0
    page[TOP + 20:TOP + 24, 80:112] = 0
    x = 88 - 6 * len(numbers)
    for digit in numbers:
        x = _digit(page, x, TOP - 52 + (4 if len(numbers) > 1 else 0), digit) + 2
    return [78.0, TOP - 52.0, 114.0, TOP + 4 * GAP + 30.0]


@pytest.mark.parametrize("numbers, name, change, octaves", [
    ((8,), "clef_G2_8a", 1, "5"), ((1, 5), "clef_G2_15a", 2, "6")])
def test_the_number_over_a_clef_is_read_off_the_original(numbers, name, change, octaves):
    # a glockenspiel's 15 came back as an 8 on every line of two parts
    page = _page()
    box = _clef(page, numbers)
    page[TOP:TOP + 4 * GAP, 600:603] = 0
    heads = [_head(page, x, 0) for x in (300, 450)]
    clef = ("<attributes><clef><sign>G</sign><line>2</line><clef-octave-change>1"
            "</clef-octave-change></clef></attributes>")
    tree = _score(clef + _note(0, 1) + _note(0, 1))
    attributes = tree.getroot().findall(".//attributes")
    attributes[0].remove(attributes[0].find("clef"))
    reading = _reading([("clef_G2_8a", box, 0)] + [("note_half", b, 0) for b in heads]
                       + [("barLine_single", [600.0, TOP, 603.0, TOP + 4.0 * GAP], 0)])
    _read(page, tree, reading, 1)
    assert [t["cls"]["det"] for t in reading["tokens"].values()
            if t["cls"]["det"].startswith("clef")] == [name]
    span = PageRead(page=1, first_measure=0, measures=1, parts=1)
    found = frame.as_printed(tree, [span], {1: reading})
    assert tree.getroot().findtext(".//clef-octave-change") == str(change)
    assert _octaves(tree) == [octaves] * 2
    assert frame.OCTAVE_CLEF not in [d["kind"] for d in found]      # it was looked at


def test_a_clef_the_detector_doubted_with_no_number_by_it_is_a_plain_one():
    # a boxed letter over the clef, an "mp." under it: 0.50 to 0.60
    page = _page()
    box = _clef(page, ())
    page[TOP:TOP + 4 * GAP, 600:603] = 0
    reading = _reading([("clef_G2_8a", box, 0), ("note_half", _head(page, 300, 0), 0),
                        ("barLine_single", [600.0, TOP, 603.0, TOP + 4.0 * GAP], 0)])
    clef = next(t for t in reading["tokens"].values() if "clef" in t["cls"]["det"])
    octave_ink.clefs_as_read(reading, page)
    assert clef["cls"]["det"] == "clef_G2_8a"           # one it was sure of stays
    clef["real"]["det"] = 0.6
    octave_ink.clefs_as_read(reading, page)
    assert clef["cls"]["det"] == "clef_G2"


def test_a_damaged_number_over_a_clef_is_known_by_the_same_number_at_another_line():
    # three damaged pictures: a 15 the detector had as an 8 or not at all on
    # 7 lines of 18, whole lines one and two octaves low without a word.
    # The same number scored 0.80 or more, a clef with none 0.30 or less.
    down = 300
    page = np.vstack([_page(), _page(), _page()])[:TOP + 2 * down + 200]
    page = np.full_like(page, 255)
    box = _clef(page, (1, 5))
    lines, tokens = [TOP + k * down for k in range(3)], []
    ink = page[TOP - 60:TOP + 140, 70:120].copy()
    for k, top in enumerate(lines):
        page[top - 60:top + 140, 70:120] = ink
        for line in range(5):
            page[top + line * GAP:top + line * GAP + 2] = 0
        page[top:top + 4 * GAP, 600:603] = 0
        tokens.append((f"clef_G2{'_8a' if k == 0 else ''}",
                       [box[0], box[1] + k * down, box[2], box[3] + k * down], 0))
        tokens += [("barLine_single", [600.0, top, 603.0, top + 4.0 * GAP], 0),
                   ("note_half", _head(page, 300 + 20 * k, 0), 0)]
    page[lines[1] - 38:lines[1] - 36, 70:120] = 0           # a scratch runs the two together
    page[lines[2] - 60:lines[2] - 26, 70:120] = 255         # this line has no number
    reading = _reading(tokens)
    clefs = [t for t in reading["tokens"].values() if "clef" in t["cls"]["det"]]
    alone = octave_ink.figure_by(page, clefs[1]["box"], lines[1], lines[1] + 4 * GAP, True, GAP)
    assert alone == ""
    octave_ink.clefs_as_read(reading, page)
    assert [t["cls"]["det"] for t in clefs] == ["clef_G2_15a", "clef_G2_15a", "clef_G2"]
    assert clefs[1]["like"] >= octave_ink.SAME and clefs[2]["like"] < 0.4
