"""A tuplet's bracket written as the original prints it.

Pictures are drawn in each test as arrays; strokes and MusicXML are built
here.  The counts in the docstrings are from `NOTES.md`, "Tuplet brackets and
beams read from the original (2026-12-19)".
"""

from types import SimpleNamespace as NS
from xml.etree import ElementTree as ET

import numpy as np

from sheeets import tuplet_brackets as tb
from sheeets.transcribe import PageRead

HEAD = 20                       # a notehead's width, in pixels
BOX = (190, 92, 204, 112)       # a figure's box: middle row 102


def _page():
    return np.zeros((240, 600), dtype=bool)


def _bracket(ink, left=120, right=280, y=101, hooks=True, thick=2):
    """A bracket's two halves at row `y`, with a gap round the figure."""
    ink[y:y + thick, left:BOX[0] - 6] = True
    ink[y:y + thick, BOX[2] + 6:right] = True
    if hooks:
        ink[y:y + 12, left:left + 2] = True
        ink[y:y + 12, right - 2:right] = True
    return ink


def test_a_figure_between_two_hooked_lines_is_in_a_bracket():
    assert tb.framed(_bracket(_page()), BOX, HEAD) is True


def test_a_figure_with_nothing_level_beside_it_has_no_bracket():
    """The number alone over triplets inside a longer beam: the beam is above
    the number, not level with it."""
    ink = _page()
    ink[60:68, 100:300] = True                  # a beam over the figure
    assert tb.framed(ink, BOX, HEAD) is False


def test_an_italic_figures_own_ink_past_its_box_is_not_a_bracket():
    """Seen on the drawn finding pieces: a 3's tail one pixel past the box
    read as a line on that side, and 207 figures were left unknown."""
    ink = _page()
    ink[100:104, BOX[0] - 2:BOX[0]] = True
    assert tb.framed(ink, BOX, HEAD) is False


def test_a_line_on_one_side_only_is_not_known():
    ink = _page()
    ink[101:103, BOX[2] + 6:280] = True
    assert tb.framed(ink, BOX, HEAD) is None


def test_a_staff_line_through_the_figure_is_not_a_bracket():
    ink = _page()
    ink[101:103, :] = True
    assert tb.framed(ink, BOX, HEAD) is None


def test_lines_without_a_hook_are_not_known():
    assert tb.framed(_bracket(_page(), hooks=False), BOX, HEAD) is None


def test_a_thick_stroke_beside_the_figure_is_a_beam_not_a_bracket():
    assert tb.framed(_bracket(_page(), thick=9), BOX, HEAD) is None


# ------------------------------------------------------------- a drawn page


def _stroke(x0, x1, y):
    return NS(x0=x0, x1=x1, y0=y, y1=y)


def test_a_drawn_number_between_two_level_lines_is_in_a_bracket():
    """A number of 6 at x 434-451, baseline 1166, size 30 (one of the four a
    finding piece draws in brackets, which the bar written again from its
    beams had said had none)."""
    strokes = [_stroke(364, 432, 1155.3), _stroke(460, 528, 1155.3),
               _stroke(364, 364, 1170)]          # the hook is upright
    assert tb.drawn(strokes, 442.8, 1166.3, 30.1, 20) is True


def test_a_drawn_number_with_no_line_beside_it_has_no_bracket():
    assert tb.drawn([_stroke(0, 2000, 1300)], 442.8, 1166.3, 30.1, 20) is False


def test_a_drawn_line_through_the_number_is_not_known():
    assert tb.drawn([_stroke(0, 2000, 1155)], 442.8, 1166.3, 30.1, 20) is None


def test_a_drawn_line_on_one_side_only_is_not_known():
    assert tb.drawn([_stroke(364, 432, 1155.3)], 442.8, 1166.3, 30.1, 20) is None


# ------------------------------------------------------------- into the file


def _note(start=False, stop=False, tuplet=True, staff=None, voice=1, bracket=None):
    marks = ""
    if start:
        marks += '<tuplet type="start"' + (f' bracket="{bracket}"' if bracket else "") + "/>"
    if stop:
        marks += '<tuplet type="stop"/>'
    return ("<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration>"
            f"<voice>{voice}</voice><type>16th</type>"
            + ("<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes>"
               "</time-modification>" if tuplet else "")
            + (f"<staff>{staff}</staff>" if staff else "")
            + (f"<notations>{marks}</notations>" if marks else "") + "</note>")


def _triplet(**kw):
    return _note(start=True, **kw) + _note() + _note(stop=True)


def _score(*measures):
    inner = "".join(f'<measure number="{i + 1}">{m}</measure>' for i, m in enumerate(measures))
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>P1'
        '</part-name></score-part></part-list><part id="P1">' + inner
        + "</part></score-partwise>"))


def _brackets(tree):
    return [m.get("bracket") for m in tree.iter("tuplet") if m.get("type") == "start"]


def test_each_tuplet_of_a_bar_takes_its_figures_bracket_in_order():
    tree = _score(_triplet() + _triplet() + _triplet())
    (doubt,) = tb.write(tree, {0: [False, True, None]}, {0: 3}, "draws")
    assert _brackets(tree) == ["no", "yes", None]
    assert doubt["resolved"] == tb.BRACKETED and doubt["page"] == 3 and doubt["measure"] == 0


def test_a_bar_with_more_figures_than_tuplets_and_figures_that_differ_is_left_alone():
    tree = _score(_triplet())
    assert tb.write(tree, {0: [False, True]}, {}, "draws") == []
    assert _brackets(tree) == [None]


def test_a_bar_whose_figures_all_say_the_same_gives_it_every_tuplet():
    """The owner's part: three triplets printed with the number alone, two of
    them read; they kept Verovio's bracket."""
    tree = _score(_triplet() + _triplet())
    assert tb.write(tree, {0: [False, False, False]}, {}, "draws")
    assert _brackets(tree) == ["no", "no"]


def test_a_figure_not_told_keeps_a_bar_of_other_counts_alone():
    tree = _score(_triplet())
    assert tb.write(tree, {0: [False, None]}, {}, "draws") == []


def test_a_bracket_already_as_printed_is_no_change():
    tree = _score(_triplet(bracket="no"))
    assert tb.write(tree, {0: [False]}, {}, "draws") == []


def test_a_bracket_the_reading_guessed_wrong_is_set_to_the_page():
    """A bar written again from the drawing had its brackets guessed from
    its beams (one beam over two sextuplets: none); the page draws both."""
    tree = _score(_triplet(bracket="no") + _triplet(bracket="no"))
    assert tb.write(tree, {0: [True, True]}, {}, "draws")
    assert _brackets(tree) == ["yes", "yes"]


def test_tuplets_of_two_voices_are_not_paired_with_figures():
    tree = _score(_triplet(voice=1) + _triplet(voice=2))
    assert tb.write(tree, {0: [True, False]}, {}, "draws") == []


def _token(cls, x, **more):
    return {"real": {"det": 1.0, "p": 1.0}, "cls": {"v": cls, "det": cls},
            "box": [x - 6, 10, x + 6, 26], **more}


def _reading(*bars):
    tokens, i = {}, 0
    for b, bar in enumerate(bars):
        tokens[str(i)] = {"cls": {"v": "measure", "det": "measure"},
                          "clef": {"v": "G2" if b == 0 else None}}
        i += 1
        for token in bar:
            tokens[str(i)] = token
            i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1}


def test_a_scans_figures_bracket_is_written_bar_by_bar():
    tree = _score(_triplet() + _triplet(), _triplet())
    reading = _reading([_token("tupletNum", 50, bracket=False), _token("tupletNum", 150, bracket=False)],
                       [_token("tupletNum", 50)])          # not told
    (doubt,) = tb.as_printed(tree, [PageRead(page=1, first_measure=0, measures=2, parts=1)],
                             {1: reading})
    assert _brackets(tree) == ["no", "no", None]
    assert "bar(s) 1." in doubt["detail"]


def test_a_number_and_its_bracket_boxed_at_one_place_are_one_figure():
    figures = tb._figures([_token("tupletNum", 50, bracket=True), _token("tuplet_3", 52),
                           _token("tupletNum", 150, bracket=False)])
    assert figures == [True, False]


def test_two_numbers_at_one_place_are_not_told_apart():
    assert tb._figures([_token("tupletNum", 50), _token("tupletNum", 53)]) is None
