"""Bars in Copisteria's file that the page does not print.

No engine here: the MusicXML is built in each test, shaped the way Copisteria
writes a bar it has cut in pieces -- the first piece's music then a hidden rest
to the end of the bar, each later piece starting with a `<forward>` as far
into the bar as its music really is.
"""

import json

import numpy as np
from PIL import Image
from xml.etree import ElementTree as ET

from sheeets import extra_bars
from sheeets.transcribe import PageRead


def _n(staff=None, chord=False, duration=1):
    return ("<note>" + ("<chord/>" if chord else "")
            + "<unpitched><display-step>C</display-step><display-octave>5</display-octave>"
              f"</unpitched><duration>{duration}</duration><voice>1</voice><type>16th</type>"
            + (f"<staff>{staff}</staff>" if staff else "") + "</note>")


def _r(duration, hidden=False, staff=None, whole=False):
    return (f'<note{" print-object=\"no\"" if hidden else ""}>'
            + ('<rest measure="yes"/>' if whole else "<rest/>")
            + f"<duration>{duration}</duration><voice>1</voice>"
            + (f"<staff>{staff}</staff>" if staff else "") + "</note>")


def _f(duration):
    return f"<forward><duration>{duration}</duration><voice>1</voice></forward>"


def _back(duration):
    return f"<backup><duration>{duration}</duration></backup>"


FULL = _n() * 16                     # a bar of sixteenths in 4/4, divisions 4


def _score(*measures, staves=1):
    body = []
    for i, m in enumerate(measures):
        head = ("<attributes><divisions>4</divisions>"
                + (f"<staves>{staves}</staves>" if staves > 1 else "")
                + "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
                ) if i == 0 else ""
        body.append(f'<measure number="{i + 1}">{head}{m}</measure>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        "<part-name>P1</part-name></score-part></part-list>"
        f'<part id="P1">{"".join(body)}</part></score-partwise>'))


def test_a_bar_cut_in_three_pieces_whose_music_follows_on_is_one_doubt_to_merge():
    """The shape of the commonest extra bar on a simulated photocopy: of 89
    bars Copisteria wrote that the answer key has not, 53 are pieces of one
    printed bar like these (2026-11-11)."""
    tree = _score(FULL,
                  _n() * 5 + _r(11, hidden=True),          # music to 5/4, then nothing
                  _f(5) + _n() * 2 + _r(9, hidden=True),   # starts at 5/4, ends at 7/4
                  _f(8) + _n(duration=2) * 4,              # starts at 2, to the end
                  FULL)
    found = extra_bars.split_doubts(tree, [PageRead(1, 0, 5, 1)])
    assert len(found) == 1
    doubt = found[0]
    assert (doubt["kind"], doubt["page"], doubt["measure"], doubt["number"]) == \
        (extra_bars.SPLIT, 1, 1, "2")
    assert doubt["suggestions"] == ["merge bars 2 to 4 into one bar"]


def test_an_empty_piece_between_two_pieces_belongs_to_the_split():
    tree = _score(_n() * 7 + _r(9, hidden=True), _f(16), _f(8) + _n() * 8, FULL)
    assert extra_bars.split_bars(tree) == [(0, 2)]


def test_a_bar_that_starts_late_after_a_full_bar_is_not_a_split():
    """A bar starting with a `<forward>` is also what a missed opening rest
    looks like; on its own it fired on 60 photocopy bars, 43 of them near an
    extra bar, and on real piano 10 of 32."""
    tree = _score(FULL, _f(4) + _n() * 12, FULL)
    assert extra_bars.split_bars(tree) == []


def test_a_piece_that_starts_before_the_last_one_ended_is_not_a_split():
    tree = _score(_n() * 7 + _r(9, hidden=True), _f(4) + _n() * 12)
    assert extra_bars.split_bars(tree) == []


def test_two_ordinary_bars_are_not_a_split():
    assert extra_bars.split_bars(_score(FULL, FULL, FULL)) == []


def test_a_whole_bar_rest_is_never_part_of_a_split():
    tree = _score(_n() * 4 + _r(12, hidden=True), _r(16, whole=True), _f(8) + _n() * 8)
    assert extra_bars.split_bars(tree) == []


def test_on_two_staves_every_staff_has_to_follow_on():
    """The lower staff starting at the beginning of the bar is a bar of its own."""
    tree = _score(_n(1) * 4 + _r(12, hidden=True, staff=1) + _back(16) + _n(2) * 16,
                  _f(8) + _n(1) * 8 + _back(16) + _n(2) * 16, staves=2)
    assert extra_bars.split_bars(tree) == []
    tree = _score(_n(1) * 4 + _r(12, hidden=True, staff=1) + _back(16)
                  + _n(2) * 4 + _r(12, hidden=True, staff=2),
                  _f(8) + _n(1) * 8 + _back(16) + _f(8) + _n(2) * 8, staves=2)
    assert extra_bars.split_bars(tree) == [(0, 1)]


def test_a_split_carries_no_change_to_the_file():
    tree = _score(_n() * 5 + _r(11, hidden=True), _f(5) + _n() * 11)
    before = ET.tostring(tree.getroot())
    extra_bars.split_doubts(tree, [PageRead(1, 0, 2, 1)])
    assert ET.tostring(tree.getroot()) == before


# ------------------------------------------------- a line cut by the edge


def _measure(x, y, h, conf=0.99):
    return {"cls": "measure", "conf": conf, "xyxy": [x, y, x + 300, y + h]}


def test_a_short_line_of_bars_at_the_bottom_edge_of_the_image_is_a_cut_off_line():
    """On 100 real piano systems (one system per image) Copisteria read a staff
    of the next system cut by the image edge on 14 images, and those images
    hold 29 of the 36 bars it wrote that the key has not; it fired on none of
    the other 86 images, nor on any of 174 engraved percussion pages."""
    dets = [_measure(100, 130, 74), _measure(400, 130, 74), _measure(100, 320, 74),
            _measure(100, 508, 37), _measure(400, 509, 36, conf=0.3)]
    assert extra_bars.cut_lines(dets, height=534) == ["bottom"]


def test_a_short_line_in_the_middle_of_a_page_is_not_cut_off():
    """Measured on a clean percussion page: two tiny measure boxes inside a
    line made it 'short' when the image edge was not asked about."""
    dets = [_measure(100, 220, 83), _measure(1000, 248, 29, conf=0.6),
            _measure(1300, 249, 27, conf=0.3), _measure(100, 515, 80)]
    assert extra_bars.cut_lines(dets, height=3300) == []


def test_a_line_of_ordinary_height_at_the_edge_is_not_cut_off():
    dets = [_measure(100, 0, 74), _measure(100, 300, 74)]
    assert extra_bars.cut_lines(dets, height=534) == []


def test_a_cut_off_line_is_a_doubt_on_its_page(tmp_path):
    pages = tmp_path / "pages"
    pages.mkdir()
    Image.fromarray(np.full((534, 300), 255, dtype="uint8")).save(pages / "page001.png")
    (pages / "page001.dets_v7_1.json").write_text(json.dumps(
        [_measure(100, -1, 36), _measure(100, 130, 74), _measure(100, 320, 74)]))
    found = extra_bars.cut_line_doubts(pages, [PageRead(1, 0, 4, 1), PageRead(2, 4, 3, 1)])
    assert [(d["kind"], d["page"], d["measure"]) for d in found] == [(extra_bars.CUT, 1, None)]
    assert "top" in found[0]["detail"]
