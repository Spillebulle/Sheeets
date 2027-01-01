"""`two_slashes`: a repeat sign of two slashes in every bar goes on with the two bars before."""

from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from sheeets import signs, two_slashes

SPACE = 20


def drawn(slashes: int, run: float = 1.0) -> tuple[np.ndarray, tuple]:
    """A staff with a repeat sign of so many slashes, and the sign's box."""
    page = np.full((200, 400), 255, np.uint8)
    for k in range(5):
        page[60 + k * SPACE:62 + k * SPACE] = 0
    left, wide = 150, 2 * SPACE
    for s in range(slashes):
        for y in range(80, 121):
            x = int(left + 12 + s * 0.9 * SPACE + (120 - y) * run)
            page[y, x:x + 10] = 0
    right = int(left + 12 + (slashes - 1) * 0.9 * SPACE + 40 * run + 10)
    page[86:95, left:left + 9] = 0
    page[106:115, right - 9:right] = 0
    assert wide
    return page, (left, 80, right, 120)


@pytest.mark.parametrize("slashes", [1, 2])
def test_the_slashes_of_a_repeat_sign_are_counted_along_their_slant(slashes):
    page, box = drawn(slashes)
    assert two_slashes.count(page, box, SPACE) == slashes


def part(bars: str, sign: tuple[int, int]) -> ET.ElementTree:
    """One letter a bar, its one note; a one-bar sign marked over bars sign[0]..sign[1]."""
    root = ET.Element("score-partwise")
    p = ET.SubElement(root, "part", id="P1")
    for k, step in enumerate(bars):
        m = ET.SubElement(p, "measure", number=str(k + 1))
        n = ET.SubElement(m, "note")
        pitch = ET.SubElement(n, "pitch")
        ET.SubElement(pitch, "step").text, ET.SubElement(pitch, "octave").text = step, "4"
        ET.SubElement(n, "duration").text = "4"
    signs._sign_bars(p.findall("measure"), set(range(sign[0], sign[1] + 1)), [])
    return ET.ElementTree(root)


def steps(tree):
    return "".join(n.text for n in tree.iter("step"))


PAGE = [SimpleNamespace(page=1, first_measure=0, measures=20)]


def test_signs_of_two_slashes_go_on_with_the_two_bars_before_and_are_asked_about_once():
    """A mallet part of two-bar patterns: the bar before was copied 14 times,
    half of them wrong, with no question."""
    tree, doubts = part("CDDDDDE", (2, 5)), []
    assert two_slashes.write_out(tree, PAGE, doubts, {("P1", 2): (2, .9), ("P1", 4): (2, .8)}) == 4
    assert steps(tree) == "CDCDCDE"
    assert [(d.kind, d.measure, d.bars, d.resolved) for d in doubts] == [(two_slashes.KIND, 2, [2, 3, 4, 5], "")]
    assert signs._signed(tree.getroot().find("part").findall("measure")) == (set(), [(2, 4, 2), (4, 6, 2)])


@pytest.mark.parametrize("seen", [{("P1", 2): (1, .9)}, {("P1", 2): (2, .9), ("P1", 3): (1, .9)}, {}])
def test_a_run_with_any_sign_of_one_slash_is_left(seen):
    tree, doubts = part("CDDDE", (2, 3)), []
    assert two_slashes.write_out(tree, PAGE, doubts, seen) == 0
    assert steps(tree) == "CDDDE" and not doubts


def test_two_bars_before_that_are_the_same_leave_nothing_to_ask():
    tree, doubts = part("CCCCE", (2, 3)), []
    assert two_slashes.write_out(tree, PAGE, doubts, {("P1", 2): (2, .9)}) == 0
    assert not doubts


def test_what_was_noted_on_the_measures_is_taken_off():
    tree = part("CD", (1, 1))
    tree.getroot().find("part").findall("measure")[1].set(two_slashes.NOTE, "2:0.910")
    assert two_slashes.noted(tree) == {("P1", 1): (2, 0.91)}
    assert all(two_slashes.NOTE not in m.attrib for m in tree.iter("measure"))
