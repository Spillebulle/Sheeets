"""The small signs of a drawn page on the notes they are drawn at (`drawn_signs`).

The page is drawn by `drawn_page.Page`; the file is the one the first engine
would have written.  No PDF and no score.  What each case was on real paper is
in `NOTES.md`, "Small signs from the page's own drawing".
"""

from xml.etree import ElementTree as ET

from drawn_page import LEFT, MUSIC, SPACE, TOP, WIDE, Page
from test_drawn_bars import FOUR, measures, note, rest, score

from sheeets import drawn_signs, staff_text, texts, vector
from sheeets.transcribe import PageRead

ACCENT, DOT, FLAG, WAVE = 62, 46, 106, 8719


def head_x(bar, n, of=4):
    """Where `Page.line` draws head `n` of a bar of `of`: its left edge."""
    return LEFT + WIDE * bar + 80 + n * 200 / of


def sign(page, code, name, x, y, boxed=True, size=56.0):
    page.glyph(MUSIC, code, x, y, size)
    if boxed:
        page.boxes.append((name, [x, y - 6, x + 16, y + 6]))


def accent(page, x, y, boxed=True):
    sign(page, ACCENT, "artic_acc", x, y, boxed)


def write(page, tree, items=()):
    bars = len(measures(tree))
    return drawn_signs.as_printed(tree, [PageRead(page=1, first_measure=0, measures=bars, parts=1)],
                                  {1: page.reading()}, {1: page.layer}, {1: page.boxes}, items)


def with_signs(*tags, of=None):
    """A note of a file with articulations."""
    return (of or note()).replace("</note>", "<notations><articulations>" + "".join(
        f"<{tag}/>" for tag in tags) + "</articulations></notations></note>")


def held(measure):
    return [[a.tag for a in n.findall("notations/articulations/*")] for n in measure.findall("note")]


def four_lines(page, last=4):
    """Three bars a line, proved by their numbers; the middles of the lines."""
    return [page.line(0, [4, 4, last], first=(4, 4)), page.line(1, [4, 4], number=4),
            page.line(2, [4], number=6)]


# ------------------------------------------------------------ the words

def text(words, x0, y, measure, x1=None, kind="tempo"):
    return {"text": words, "kind": kind, "page": 1, "box": [x0, y - 12, x1 or x0 + 50, y + 12],
            "placement": "above", "measure": measure, "written": True}


def said(words, kind="tempo"):
    return (f'<direction placement="above" id="text-{kind}-1"><direction-type><words>{words}'
            "</words></direction-type></direction>")


def test_words_that_start_just_before_a_barline_are_the_next_bars():
    """The first engine's box of the bar ended past the barline drawn."""
    page = Page()
    y = four_lines(page)[0]
    tree = score([said("sempre piano", "expression") + FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    items = [text("sempre piano", LEFT + WIDE - SPACE, y - 60, 0, kind="expression")]
    found = write(page, tree, items)
    assert measures(tree)[0].find("direction") is None
    assert measures(tree)[1].findtext("direction/direction-type/words") == "sempre piano"
    assert items[0]["measure"] == 1 and found[0]["resolved"] == drawn_signs.MOVED
