"""Where a bar is on the page (`places`) and what a page's own drawing prints
(`drawn`): rehearsal marks, hairpins, noteheads, fermatas, double barlines
and a clef read as a repeat.

The page is built in each test: a reading with bar boxes, barlines and note
heads at known places, as the first engine writes one, a MusicXML file of
those bars, and a layer of lines, boxes and letters as `vector.read` hands
them out.  No PDF and no score.  Counts in the docstrings are from
`NOTES.md`, "Marks from the page's own drawing (2026-12-02)".
"""

from xml.etree import ElementTree as ET

import numpy as np

from sheeets import drawn, places, vector
from sheeets.transcribe import PageRead

TOP, BOTTOM = 100.0, 156.0        # a staff: 14 px to the space, as a part at 300 dpi
LINE = 300.0                      # from one line of the page to the next
BAR = 400.0                       # the width of a bar
LEFT = 200.0


def _measure(clef=False):
    return {"cls": {"v": "measure", "det": "measure"}, "real": {"p": 1.0},
            "clef": {"v": "perc" if clef else None}}


def _sign(kind, x, y, width=16.0, height=14.0):
    return {"cls": {"v": kind, "det": kind}, "real": {"p": 1.0, "det": 1.0},
            "grace": {"v": "none"},
            "box": [x - width / 2, y - height / 2, x + width / 2, y + height / 2]}


def _reading(lines, boxed=True, notes=4):
    """`lines` bars to each line of the page; every bar holds `notes` quarter
    heads and ends in a barline.  `boxed` False: no bar has a box (the first
    engine writes such bars from its barlines)."""
    tokens, i = {}, 0
    for row, count in enumerate(lines):
        top = TOP + row * LINE
        for bar in range(count):
            x0 = LEFT + bar * BAR
            measure = _measure(clef=bar == 0)
            if boxed:
                measure["box"] = [x0, top, x0 + BAR, top + 56.0]
            tokens[str(i)] = measure
            i += 1
            for n in range(notes):
                tokens[str(i)] = _sign("note_quarter", x0 + 50 + n * (BAR - 60) / notes, top + 28)
                i += 1
            tokens[str(i)] = _sign("barLine_single", x0 + BAR, top + 28, 4.0, 56.0)
            i += 1
    return {"tokens": tokens, "staves": len(lines), "systems": len(lines)}


def _score(*bars):
    body = "".join(f'<measure number="{n}">{bar}</measure>' for n, bar in enumerate(bars, 1))
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list><part id="P1">'
        + body + "</part></score-partwise>"))


QUARTERS = "".join("<note><unpitched><display-step>C</display-step><display-octave>5"
                   "</display-octave></unpitched><duration>4</duration><voice>1</voice>"
                   "<type>quarter</type></note>" for _ in range(4))


def _spans(count):
    return [PageRead(page=1, first_measure=0, measures=count, parts=1)]


def _mark(text, x, y, size=46.0):
    """A boxed letter as a layer has one: the outline and the character in it."""
    box = vector.Box(x - size / 2, y - size / 2, x + size / 2, y + size / 2)
    return box, [vector.Glyph("Sans-Bold", ord(c), x - size / 3 + k * 14, y + size / 3, 30.0)
                 for k, c in enumerate(text)]


def _layer(marks=(), strokes=()):
    layer = vector.Layer(scale=300 / 72)
    for box, glyphs in marks:
        layer.boxes.append(box)
        layer.glyphs.extend(glyphs)
    layer.strokes.extend(strokes)
    return layer


def _hairpin(x0, x1, y, grows=True, left=0.0, right=20.0):
    """Two lines over one stretch, `left` and `right` apart at their ends."""
    if not grows:
        left, right = right, left
    return [vector.Stroke(x0, y - left / 2, x1, y - right / 2, 2.0),
            vector.Stroke(x0, y + left / 2, x1, y + right / 2, 2.0)]


def _marks(tree):
    return {i: mark.text for i, m in enumerate(tree.getroot().find("part").findall("measure"))
            for mark in m.iter("rehearsal")}


def _wedges(tree):
    out = []
    for index, measure in enumerate(tree.getroot().find("part").findall("measure")):
        before = 0
        for child in measure:
            if child.tag == "note":
                before += 1
            for wedge in child.iter("wedge"):
                out.append((index, before, wedge.get("type")))
    return out


# ------------------------------------------------------------ where a bar is


def test_each_bar_box_is_the_bar_of_the_file_whose_signs_stand_in_it():
    tree = _score(*[QUARTERS] * 5)
    found = places.on_page(tree, _spans(5)[0], _reading([3, 2]))
    assert [(bar.index, bar.x0, bar.top) for bar in found] == [
        (0, 200.0, 100.0), (1, 600.0, 100.0), (2, 1000.0, 100.0),
        (3, 200.0, 400.0), (4, 600.0, 400.0)]
    assert [[bar.index for bar in row] for row in places.lines(found)] == [[0, 1, 2], [3, 4]]


def test_a_bar_the_detector_drew_no_box_round_runs_between_its_barlines():
    """On a drawn part one bar in five has no box of its own: the first
    engine wrote it from its barlines.  It runs from the barline before it
    (or, opening a line, from its first sign) to its own, and 99 % of the
    part's bars are then known where 69 % were."""
    tree = _score(*[QUARTERS] * 4)
    found = places.on_page(tree, _spans(4)[0], _reading([2, 2], boxed=False))
    assert [bar.index for bar in found] == [0, 1, 2, 3]
    assert (found[1].x0, found[1].x1) == (600.0, 1000.0)
    assert found[0].x1 == 600.0 and found[0].x0 < 260.0
    assert found[2].top == 400.0 and found[2].bottom == 456.0


def test_a_place_is_given_the_line_of_the_nearest_staff_and_never_a_far_one():
    tree = _score(*[QUARTERS] * 4)
    found = places.on_page(tree, _spans(4)[0], _reading([2, 2]))
    assert places.line_at(found, 60.0, above=True)[0].index == 0
    assert places.line_at(found, 370.0, above=True)[0].index == 2    # over the second staff
    assert places.line_at(found, 200.0, above=False)[0].index == 0   # under the first
    assert places.line_at(found, 1500.0) is None


# ------------------------------------------------------------ rehearsal marks


def test_a_boxed_letter_is_put_on_the_bar_that_starts_under_it():
    """A part's 30 marks were read off the picture and placed by counting
    barlines in it; the end strokes of a multi-bar rest count as barlines, and
    5 of the 18 placed were in the right bar.  From the drawing, on the bar
    box that starts under the mark: 28 of 30 in the right bar, the other two
    over bars the file does not have."""
    tree = _score(*[QUARTERS] * 5)
    layer = _layer([_mark("A", 1000.0, 50.0), _mark("B", 610.0, 350.0)])
    found = drawn.place_rehearsal_marks(tree, _spans(5), {1: _reading([3, 2])}, {1: layer})
    assert _marks(tree) == {2: "A", 4: "B"}
    (doubt,) = found
    assert doubt["kind"] == drawn.MARKS and doubt["resolved"] and doubt["page"] == 1


def test_a_mark_the_file_had_in_another_bar_is_moved_not_doubled():
    tree = _score(QUARTERS, QUARTERS, QUARTERS)
    part = tree.getroot().find("part")
    part.findall("measure")[2].insert(0, drawn._rehearsal("A"))
    found = drawn.place_rehearsal_marks(tree, _spans(3), {1: _reading([3])},
                                        {1: _layer([_mark("A", 600.0, 50.0)])})
    assert _marks(tree) == {1: "A"}
    assert "The file had 1" in found[0]["detail"] and "0 of them on that bar" in found[0]["detail"]


def test_a_mark_at_the_head_of_a_line_is_the_lines_first_bar():
    """There is no barline to stand over at the head of a line: the mark is
    drawn over the clef, or pushed right by a word beside it."""
    tree = _score(*[QUARTERS] * 4)
    layer = _layer([_mark("C", 140.0, 350.0), _mark("B", 320.0, 50.0)])
    drawn.place_rehearsal_marks(tree, _spans(4), {1: _reading([2, 2])}, {1: layer})
    assert _marks(tree) == {0: "B", 2: "C"}


def test_a_mark_over_the_middle_of_a_bar_is_not_placed_and_is_said():
    """The file held two printed bars as one, and the mark over the second
    stood over the middle of it.  A letter in the wrong bar is worse than
    none: it is listed, with the marks that could be placed put in."""
    tree = _score(*[QUARTERS] * 3)
    layer = _layer([_mark("A", 600.0, 50.0), _mark("B", 1210.0, 50.0)])
    found = drawn.place_rehearsal_marks(tree, _spans(3), {1: _reading([3])}, {1: layer})
    assert _marks(tree) == {1: "A"}
    assert [bool(d["resolved"]) for d in found] == [True, False]
    assert "B" in found[1]["detail"] and found[1]["suggestions"]


def test_marks_that_would_come_out_of_order_are_all_refused():
    """Marks ascend through a piece.  Two on one bar means the bars are not
    where they were taken to be, and the file is left as it was."""
    tree = _score(*[QUARTERS] * 3)
    tree.getroot().find("part").findall("measure")[0].insert(0, drawn._rehearsal("A"))
    layer = _layer([_mark("A", 590.0, 50.0), _mark("B", 615.0, 50.0)])
    found = drawn.place_rehearsal_marks(tree, _spans(3), {1: _reading([3])}, {1: layer})
    assert _marks(tree) == {0: "A"}
    assert len(found) == 1 and not found[0]["resolved"]


def test_a_box_of_words_is_not_a_rehearsal_mark():
    """A boxed instruction ("Kick drum remains a constant mf.") is a box too."""
    box = vector.Box(300.0, 20.0, 730.0, 60.0)
    words = [vector.Glyph("Sans", ord(c), 305.0 + 14 * k, 52.0, 30.0)
             for k, c in enumerate("Kickdrumremains")]
    layer = _layer([(box, words), _mark("12", 1000.0, 50.0)])
    assert [mark.text for mark in drawn.rehearsal_marks(layer)] == ["12"]


# ------------------------------------------------------------ hairpins


def test_two_lines_from_one_point_are_a_hairpin_and_parallel_lines_are_not():
    staff = [vector.Stroke(200.0, y, 1400.0, y, 2.0) for y in (100.0, 114.0, 128.0)]
    layer = _layer(strokes=[*staff, *_hairpin(300.0, 500.0, 200.0),
                            *_hairpin(700.0, 900.0, 200.0, grows=False)])
    found = drawn.hairpin_pieces(layer)
    assert [(piece.grows, piece.x0, piece.x1) for piece in found] == [
        (True, 300.0, 500.0), (False, 700.0, 900.0)]


def test_a_hairpin_broken_over_a_line_end_is_one_hairpin():
    """A crescendo over eight bars and three lines was three pieces on the
    page: one from a point, two already open at their left.  The detector
    boxed none of the open pieces, and the file had no crescendo at all."""
    layer = _layer(strokes=[*_hairpin(900.0, 1400.0, 200.0, right=14.0),
                            *_hairpin(200.0, 1400.0, 500.0, left=8.0, right=16.0),
                            *_hairpin(200.0, 700.0, 800.0, left=8.0, right=20.0),
                            *_hairpin(900.0, 1000.0, 800.0)])
    found = drawn.hairpins({1: layer})
    assert [(h.grows, h.pieces) for h in found] == [(True, 3), (True, 1)]
    assert found[0].start == (1, 900.0, 200.0) and found[0].stop == (1, 700.0, 800.0)


def test_a_diminuendo_that_has_not_closed_runs_on_into_the_next_piece():
    layer = _layer(strokes=[*_hairpin(900.0, 1400.0, 200.0, grows=False, left=9.0, right=20.0),
                            *_hairpin(200.0, 260.0, 500.0, grows=False, right=9.0)])
    (found,) = drawn.hairpins({1: layer})
    assert not found.grows and found.pieces == 2 and found.stop[1] == 260.0


def _seen(*boxes):
    return {1: [("hairpin_cres", list(box)) for box in boxes]}


def test_the_drawn_hairpins_are_written_in_place_of_the_files():
    """Starts at the note its tip stands beside, stops before the note
    after its end; the file's own, a bar late, is taken out."""
    tree = _score(QUARTERS, QUARTERS, QUARTERS)
    late = tree.getroot().find("part").findall("measure")[2]
    late.insert(0, drawn._wedge("crescendo"))
    late.append(drawn._wedge("stop"))
    # heads stand at 250, 335, 420, 505 in the first bar and 650... in the second
    layer = _layer(strokes=_hairpin(330.0, 760.0, 200.0))
    found = drawn.write_hairpins(tree, _spans(3), {1: _reading([3])}, {1: layer},
                                 _seen((330.0, 190.0, 760.0, 210.0)))
    assert _wedges(tree) == [(0, 1, "crescendo"), (1, 2, "stop")]
    (doubt,) = found
    assert doubt["kind"] == drawn.KIND and doubt["resolved"] == drawn.HAIRPINS_DRAWN
    assert "in place of the 1 the file had" in doubt["detail"]


def test_a_hairpin_over_three_lines_starts_and_stops_in_the_bars_it_is_drawn_under():
    tree = _score(*[QUARTERS] * 6)
    layer = _layer(strokes=[*_hairpin(640.0, 1000.0, 200.0, right=14.0),
                            *_hairpin(200.0, 1000.0, 500.0, left=8.0, right=16.0),
                            *_hairpin(200.0, 500.0, 800.0, left=8.0, right=20.0)])
    drawn.write_hairpins(tree, _spans(6), {1: _reading([2, 2, 2])}, {1: layer},
                         _seen((640.0, 190.0, 1000.0, 210.0)))
    assert _wedges(tree) == [(1, 0, "crescendo"), (4, 3, "stop")]


def test_the_files_hairpins_are_left_where_the_drawing_is_not_shown_to_draw_any():
    """A program may draw a hairpin as a filled shape: the layer then shows
    none, and taking the file's out on its word would lose every one.  The
    detector's hairpins must lie on the drawn pieces, four in five of them."""
    tree = _score(QUARTERS, QUARTERS)
    first = tree.getroot().find("part").find("measure")
    first.insert(0, drawn._wedge("crescendo"))
    first.append(drawn._wedge("stop"))
    was = _wedges(tree)
    layer = _layer(strokes=_hairpin(700.0, 900.0, 200.0))
    for seen in ({}, _seen((250.0, 190.0, 500.0, 210.0)),
                 _seen((700.0, 190.0, 900.0, 210.0), (250.0, 190.0, 400.0, 210.0),
                       (420.0, 190.0, 500.0, 210.0))):
        assert drawn.write_hairpins(tree, _spans(2), {1: _reading([2])}, {1: layer}, seen) == []
        assert _wedges(tree) == was


def test_a_hairpin_under_a_line_the_file_has_no_bars_for_is_listed_not_written():
    tree = _score(QUARTERS, QUARTERS)
    layer = _layer(strokes=[*_hairpin(300.0, 500.0, 200.0), *_hairpin(300.0, 500.0, 2000.0)])
    found = drawn.write_hairpins(tree, _spans(2), {1: _reading([2])}, {1: layer},
                                 _seen((300.0, 190.0, 500.0, 210.0)))
    assert [w[2] for w in _wedges(tree)] == ["crescendo", "stop"]
    assert [bool(d["resolved"]) for d in found] == [True, False]


def test_a_hairpin_stops_before_the_dynamic_it_leads_to():
    tree = _score(QUARTERS)
    measure = tree.getroot().find("part").find("measure")
    loud = ET.Element("direction")
    ET.SubElement(ET.SubElement(ET.SubElement(loud, "direction-type"), "dynamics"), "f")
    measure.insert(3, loud)                                   # before the fourth note
    layer = _layer(strokes=_hairpin(250.0, 470.0, 200.0))     # ends short of the fourth head
    drawn.write_hairpins(tree, _spans(1), {1: _reading([1])}, {1: layer},
                         _seen((250.0, 190.0, 470.0, 210.0)))
    kinds = [next(iter(child.iter("wedge")), None) is not None and "wedge"
             or child.find("direction-type/dynamics") is not None and "f" or child.tag
             for child in measure]
    assert kinds == ["wedge", "note", "note", "note", "wedge", "f", "note"]


def test_nothing_is_done_to_a_piece_no_page_of_which_is_drawn():
    tree = _score(QUARTERS)
    tree.getroot().find("part").find("measure").insert(0, drawn._rehearsal("A"))
    assert drawn.as_printed(tree, _spans(1), {1: _reading([1])}, {}, {}) == ([], set())
    assert _marks(tree) == {0: "A"}


