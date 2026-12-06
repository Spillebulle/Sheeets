"""The PDF holds the whole piece, or says that it does not.

A preview of a real part of 353 bars stopped at bar 154 and nothing said so:
the file opened two repeats and closed none, and `musicxml2ly` puts what
follows such a sign in a repeat less its last element.
"""

import copy
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from sheeets.engrave import Engraved, LilyPondEngraver, close_repeats, without_dashes

FORWARD = '<barline location="left"><bar-style>heavy-light</bar-style><repeat direction="forward"/></barline>'
BACKWARD = '<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>'


def ending(kind, side="left"):
    return f'<barline location="{side}"><ending number="1" type="{kind}"/></barline>'


def part(count, signs):
    """`count` bars of one whole note each; `signs` {bar, from 1: what is in it}."""
    out = ""
    for n in range(1, count + 1):
        head = ('<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>'
                '<clef><sign>G</sign><line>2</line></clef></attributes>') if n == 1 else ""
        out += (f'<measure number="{n}">{head}{signs.get(n, "")}<note><pitch><step>C</step>'
                '<octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type>'
                '</note></measure>')
    return ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name>P</part-name>'
                         f'</score-part></part-list><part id="P1">{out}</part></score-partwise>')


def opened(root):
    return [m.get("number") for m in root.iter("measure") if m.find("barline/repeat") is not None]


def test_a_repeat_that_is_never_closed_is_taken_out_and_its_line_kept():
    root = part(9, {3: FORWARD, 6: FORWARD})
    said = close_repeats(root)
    assert said == ["2 repeat sign(s) the reading opens and never closes are drawn as a plain barline"]
    assert opened(root) == []
    assert len(root.findall(".//bar-style")) == 2


def test_a_repeat_that_is_closed_stays_and_so_does_one_closed_from_the_start():
    root = part(9, {2: BACKWARD, 3: FORWARD, 5: FORWARD, 7: BACKWARD})
    assert len(close_repeats(root)) == 1            # bar 3 is opened again at bar 5
    assert opened(root) == ["2", "5", "7"]
    whole = part(9, {3: FORWARD, 5: ending("start") + BACKWARD.replace("<repeat", '<ending number="1" type="stop"/><repeat'),
                     6: ending("start"), 7: ending("discontinue", "right")})
    before = ET.tostring(whole)
    assert close_repeats(whole) == [] and ET.tostring(whole) == before


def test_an_ending_that_is_never_closed_is_taken_out():
    root = part(5, {3: ending("start")})
    assert close_repeats(root) == ["1 ending bracket(s) the reading opens and never closes are not drawn"]
    assert root.find(".//ending") is None


def test_a_pdf_that_lacks_bars_of_the_file_says_so_first():
    def said(bars, measures=353):
        return Engraved(pdf=Path("x"), lilypond=Path("x"), log=f"sheeets-bars {bars + 1}\n",
                        measures=measures).complaints()
    assert said(154) == ["LilyPond: only 154 of the reading's 353 bars are on the paper; the rest is "
                         "missing from it"]
    assert said(353) == said(352) == said(370) == []          # a pickup; a grid that is off
    assert Engraved(pdf=Path("x"), lilypond=Path("x"), log="", measures=353).complaints() == []


@pytest.mark.skipif(not LilyPondEngraver().available(), reason="LilyPond is not installed")
def test_every_bar_of_a_file_with_open_repeats_is_engraved_and_a_lost_one_is_counted(tmp_path, monkeypatch):
    """With the two signs left in, the PDF has the bars up to the second."""
    root = part(40, {10: FORWARD, 20: FORWARD})
    kept = copy.deepcopy(root)
    ET.ElementTree(root).write(tmp_path / "a.musicxml")
    made = LilyPondEngraver().engrave(tmp_path / "a.musicxml", tmp_path / "a.pdf")
    assert (made.bars, made.measures) == (40, 40)
    assert len(made.complaints()) == 1 and "plain barline" in made.complaints()[0]
    assert not list(tmp_path.glob("*closed*"))
    assert ET.tostring(ET.parse(tmp_path / "a.musicxml").getroot()) == ET.tostring(kept)

    monkeypatch.setattr("sheeets.engrave.close_repeats", lambda root: [])
    short = LilyPondEngraver().engrave(tmp_path / "a.musicxml", tmp_path / "b.pdf")
    assert short.bars < 25 and "are on the paper" in short.complaints()[0]


LINE = ('<direction>{}<direction-type><dashes type="{}" number="1"/></direction-type></direction>')


def test_the_dashed_line_after_a_rall_is_no_trill_and_its_words_stay():
    """The converter made a trill sign with a wavy line of each."""
    root = part(4, {2: LINE.format("<direction-type><words>rall.</words></direction-type>", "start"),
                    4: LINE.format("", "stop")})
    assert without_dashes(root) == ["1 dashed line(s) after a change of tempo are not drawn"]
    assert [w.text for w in root.iter("words")] == ["rall."] and len(list(root.iter("direction"))) == 1
    assert without_dashes(root) == []
