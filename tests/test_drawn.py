"""Where a bar is on the page (`places`) and what a page's own drawing prints
(`drawn`): rehearsal marks, hairpins, noteheads, fermatas, double barlines
and a clef read as a repeat; and, on a scan, boxed letters put on the bar
under them.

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


def test_a_bar_boxed_lower_than_its_line_has_the_height_of_the_bar_beside_it():
    """Distances are in the space of a bar's own staff.  One bar of a one-line
    staff was boxed at a third of the others' height, and all in it stood three
    times as far apart as printed."""
    tree = _score(*[QUARTERS] * 4)
    reading = _reading([2, 2])
    low = [t for t in reading["tokens"].values() if t["cls"]["v"] == "measure"][1]
    low["box"] = [low["box"][0], low["box"][1] + 18, low["box"][2], low["box"][3] - 18]
    found = places.on_page(tree, _spans(4)[0], reading)
    assert [(bar.top, bar.bottom) for bar in found[:2]] == [(100.0, 156.0)] * 2
    assert found[2].top == 400.0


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
    assert "The reading had 1" in found[0]["detail"] and "0 of them on that bar" in found[0]["detail"]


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
    layer = _layer([_mark("A", 560.0, 50.0), _mark("B", 625.0, 50.0)])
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


def test_a_boxed_instrument_is_no_mark_and_a_number_in_a_circle_is_one():
    """2027-01-01: boxed BD and SD were marks, and eleven circled bar numbers
    of one page were in no reading and in no doubt."""
    layer = _layer([_mark("BD", 300.0, 50.0), _mark("AA", 1000.0, 50.0), _mark("A2", 1400.0, 50.0)])
    ring = vector.Box(600.0, 20.0, 640.0, 60.0)
    layer.rings += [ring, ring]
    layer.glyphs += [vector.Glyph("Sans", ord("1"), 606.0, 50.0, 30.0), vector.Glyph("Sans", ord("3"), 620.0, 50.0, 30.0)]
    assert [(m.text, m.round) for m in drawn.rehearsal_marks(layer)] == [("AA", False), ("13", True)]
    layer.lettered = {"A1", "A2"}
    assert "A2" in [m.text for m in drawn.rehearsal_marks(layer)]
    assert drawn._rehearsal("13", True).find("direction-type/rehearsal").get("enclosure") == "circle"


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
    assert "in place of the 1 the reading had" in doubt["detail"]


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


# ------------------------------------------------------------ noteheads

HEAD_W, HEAD_H = 28.0, 24.0       # a head's box, as the detector draws one


def _picture(height=700, width=2000):
    return np.full((height, width), 255, np.uint8)


def _draw_cross(page, box, thick=3.5):
    x1, y1, x2, y2 = box
    x, y = (x1 + x2) / 2, (y1 + y2) / 2
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    inside = (xx >= x1 + 1) & (xx <= x2 - 1) & (yy >= y1 + 1) & (yy <= y2 - 1)
    u, v = (xx - x) / (HEAD_W / 2 - 2), (yy - y) / (HEAD_H / 2 - 2)
    scale = HEAD_W / 2 - 2
    page[inside & ((abs(u - v) * scale < thick) | (abs(u + v) * scale < thick))] = 0


def _draw_round(page, box):
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    page[((xx - x) / (HEAD_W / 2)) ** 2 + ((yy - y) / (HEAD_H / 2.2)) ** 2 <= 1] = 0


def _draw_diamond(page, box, hollow=True):
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    away = abs(xx - x) / (HEAD_W / 2) + abs(yy - y) / (HEAD_H / 2)
    page[(away <= 1.0) & ((away >= 0.7) | (not hollow))] = 0


def _heads(reading):
    """The reading's heads given a head's box; the boxes in order."""
    boxes = []
    for token in reading["tokens"].values():
        if token["cls"]["v"].startswith("note_"):
            x, y = (token["box"][0] + token["box"][2]) / 2, (token["box"][1] + token["box"][3]) / 2
            token["box"] = [x - HEAD_W / 2, y - HEAD_H / 2, x + HEAD_W / 2, y + HEAD_H / 2]
            boxes.append(token["box"])
    return boxes


def _characters(boxes, code=0xBF):
    """One character of a music font at each box, its pen at the box's left."""
    return [vector.Glyph("Opus", code, box[0] + 1, (box[1] + box[3]) / 2, 20.0) for box in boxes]


def _shapes(tree):
    return [[(note.findtext("notehead") or "normal", note.find("notehead").get("filled")
              if note.find("notehead") is not None else None) for note in measure.iter("note")]
            for measure in tree.getroot().find("part").findall("measure")]


def _crossed(bar, but=()):
    """`bar` with a cross on every note but those numbered in `but`."""
    out, parts = "", bar.split("</type>")
    for n, piece in enumerate(parts[:-1]):
        out += piece + "</type>" + ("" if n in but else "<notehead>x</notehead>")
    return out + parts[-1]


def test_a_character_that_is_a_cross_makes_every_head_drawn_with_it_a_cross():
    """One character of the music font is one head.  On a drawn part the
    character of a cross stands 1,257 times and 43 of its heads were ordinary
    in the file; read together they are a cross, and the 43 are written as
    one.  The bars whose heads are all named characters are handed back."""
    reading = _reading([2])
    boxes = _heads(reading)
    page = _picture()
    for box in boxes:
        _draw_cross(page, box)
    layer = _layer()
    layer.glyphs.extend(_characters(boxes))
    seen = {1: [("note_quarter", box) for box in boxes]}
    tree = _score(_crossed(QUARTERS), _crossed(QUARTERS, but=(1, 2)))
    found, settled = drawn.write_heads(tree, _spans(2), {1: reading}, {1: layer}, seen, {1: page})
    assert _shapes(tree) == [[("x", None)] * 4] * 2
    assert [(d["kind"], d["measure"], d["resolved"]) for d in found] == [
        (drawn.HEADS, 1, drawn.HEADS_DRAWN)]
    assert "2 head(s)" in found[0]["detail"] and "8 times" in found[0]["detail"]
    assert settled == {("P1", 0), ("P1", 1)}


def test_a_head_boxed_as_the_figure_of_its_triplet_is_still_named_by_its_character():
    """In a triplet the engine boxes the middle head as `tuplet_3`, so its bar
    could not be paired head for head and kept one ordinary head among
    crosses, silently.  A head the page draws one short says nothing."""
    for drawn_heads, shape in ((8, "x"), (7, "normal")):
        reading = _reading([2])
        boxes = _heads(reading)
        page = _picture()
        for box in boxes:
            _draw_cross(page, box)
        layer = _layer()
        layer.glyphs.extend(_characters(boxes)[:drawn_heads])
        token = [t for t in reading["tokens"].values() if t["cls"]["v"].startswith("note_")][5]
        token["cls"]["v"] = "tuplet_3"
        tree = _score(_crossed(QUARTERS), _crossed(QUARTERS, but=(1,)))
        drawn.write_heads(tree, _spans(2), {1: reading}, {1: layer}, {1: [("note_quarter", box) for box in boxes]}, {1: page})
        assert _shapes(tree) == [[("x", None)] * 4, [("x", None), (shape, None), ("x", None), ("x", None)]]


def test_a_thick_line_is_as_tall_as_its_own_staff():
    """A card printed small has staves of 11 points: its repeat signs were
    taken out as not drawn."""
    layer = _layer()
    point = drawn._pt(layer, 1.0)
    layer.boxes.append(vector.Box(100, 100, 100 + 2 * point, 100 + 11 * point, True))
    assert drawn._thick_uprights(layer, 11 * point / 4) and not drawn._thick_uprights(layer, 5 * point)


def test_a_head_the_file_calls_a_cross_is_ordinary_where_its_character_is():
    reading = _reading([1])
    boxes = _heads(reading)
    page = _picture()
    for box in boxes:
        _draw_round(page, box)
    layer = _layer()
    layer.glyphs.extend(_characters(boxes, code=0xCF))
    tree = _score(_crossed(QUARTERS, but=(0, 1, 2)))
    found, _settled = drawn.write_heads(tree, _spans(1), {1: reading}, {1: layer},
                                        {1: [("note_quarter", box) for box in boxes]}, {1: page})
    assert _shapes(tree) == [[("normal", None)] * 4]
    assert len(found) == 1


def test_a_character_drawn_twice_names_no_head():
    """Fewer than three glyphs are not enough to say what a character is: a
    thin cross under a beam is misjudged one at a time."""
    reading = _reading([1], notes=2)
    boxes = _heads(reading)
    page = _picture()
    for box in boxes:
        _draw_cross(page, box)
    layer = _layer()
    layer.glyphs.extend(_characters(boxes))
    two = QUARTERS.split("</note>")
    tree = _score("</note>".join(two[:2]) + "</note>")
    found, settled = drawn.write_heads(tree, _spans(1), {1: reading}, {1: layer},
                                       {1: [("note_quarter", box) for box in boxes]}, {1: page})
    assert (found, settled) == ([], set())
    assert _shapes(tree) == [[("normal", None)] * 2]


def test_a_hollow_diamond_is_told_from_a_round_head_by_its_empty_corners():
    """Ink in the corners of the box: 0.00 for each of a drawn part's seven
    hollow diamonds, 0.17 at least for a half note's head."""
    page = _picture(200, 400)
    hollow, black, round_ = [50, 50, 78, 74], [150, 50, 178, 74], [250, 50, 278, 74]
    _draw_diamond(page, hollow)
    _draw_diamond(page, black, hollow=False)
    _draw_round(page, round_)
    assert drawn.diamond(page, hollow) == "hollow"
    assert drawn.diamond(page, black) == "filled"
    assert drawn.diamond(page, round_) is None


def test_a_character_that_is_a_hollow_diamond_is_written_as_one():
    reading = _reading([1])
    boxes = _heads(reading)
    page = _picture()
    for box in boxes:
        _draw_diamond(page, box)
    layer = _layer()
    layer.glyphs.extend(_characters(boxes, code=0x4F))
    tree = _score(QUARTERS)
    found, _settled = drawn.write_heads(tree, _spans(1), {1: reading}, {1: layer},
                                        {1: [("note_quarter", box) for box in boxes]}, {1: page})
    assert _shapes(tree) == [[("diamond", "no")] * 4]
    assert "hollow diamond" in found[0]["detail"]


# ------------------------------------------------------------ fermatas

REST = "<note><rest measure=\"yes\"/><duration>16</duration><voice>1</voice></note>"


def _fermatas(tree):
    return [sum(1 for _ in measure.iter("fermata"))
            for measure in tree.getroot().find("part").findall("measure")]


def _fermata_page(bars=3):
    """A line of `bars` bars of one rest each, a fermata drawn over each: the
    reading, the layer, the detector's boxes."""
    reading = _reading([bars], notes=1)
    for token in reading["tokens"].values():
        if token["cls"]["v"].startswith("note_"):
            token["cls"] = {"v": "rest_whole", "det": "rest_whole"}
    boxes = [[LEFT + n * BAR + 30, TOP - 50, LEFT + n * BAR + 70, TOP - 20] for n in range(bars)]
    layer = _layer()
    layer.glyphs.extend(vector.Glyph("Opus", 0x55, box[0] + 2, box[3] - 2, 20.0) for box in boxes)
    return reading, layer, [("fermata", box) for box in boxes]


def test_a_drawn_fermata_over_a_rest_is_written_on_the_rest():
    """The first engine boxes a fermata wherever it stands and writes only
    those over a note: on a drawn part 8 boxed, 1 written.  Where a character
    of the drawing is a fermata by the detector's own boxes, it is written."""
    reading, layer, boxes = _fermata_page()
    tree = _score(REST, REST, REST)
    found = drawn.fermatas(tree, _spans(3), {1: reading}, {1: layer}, {1: boxes})
    assert _fermatas(tree) == [1, 1, 1]
    assert [(d["kind"], d["measure"], d["resolved"]) for d in found] == [
        (drawn.KIND, n, drawn.FERMATA_DRAWN) for n in range(3)]
    note = tree.getroot().find("part/measure/note")
    assert [child.tag for child in note] == ["rest", "duration", "voice", "notations"]


def test_a_fermata_the_file_has_is_not_written_twice():
    reading, layer, boxes = _fermata_page()
    held = REST.replace("</note>", "<notations><fermata/></notations></note>")
    tree = _score(REST, held, REST)
    found = drawn.fermatas(tree, _spans(3), {1: reading}, {1: layer}, {1: boxes})
    assert _fermatas(tree) == [1, 1, 1]
    assert [d["measure"] for d in found] == [0, 2]


def test_a_fermata_only_the_detector_saw_on_a_scan_is_written_over_its_note():
    """Below nine in ten a box is no sighting: on the engraved pieces 22 boxes
    for 20 fermatas printed, the two others (0.51, 0.69) the 2 over a rest of
    two bars.  Over it, all 71 on 56 real scans were fermatas (2027-01-02);
    until then each was a question."""
    assert drawn.sure_of("fermata") == 0.9 and drawn.sure_of("hairpin_cres") == 0.5
    reading, _layer_, boxes = _fermata_page()
    tree = _score(REST, REST, REST)
    found = drawn.fermatas(tree, _spans(3), {1: reading}, {}, {1: boxes[:1]})
    assert _fermatas(tree) == [1, 0, 0]
    assert [(d["kind"], d["measure"], d["resolved"], d["suggestions"]) for d in found] == [
        (drawn.KIND, 0, drawn.FERMATA_SEEN_THERE, [])]
    again = drawn.as_printed(_score(REST, REST, REST), _spans(3), {1: reading}, {},
                             {1: boxes[:1]})
    assert again == (found, set())


def test_a_fermata_over_a_barline_or_a_rest_of_several_bars_is_a_question():
    over_the_barline = [("fermata", [LEFT + BAR - 20, TOP - 50, LEFT + BAR + 16, TOP - 20])]
    over_a_rest = [("fermata", [LEFT + 30, TOP - 50, LEFT + 70, TOP - 20])]
    several = REST.replace("<note>", "<attributes><measure-style><multiple-rest>3</multiple-rest></measure-style>"
                                     "</attributes><note>", 1)
    for bars, boxes, printed in (((REST, REST, REST), over_the_barline, 3), ((several, REST, REST), over_a_rest, 1)):
        tree, (reading, _layer_, _boxes) = _score(*bars), _fermata_page(printed)
        (doubt,) = drawn.fermatas(tree, _spans(3), {1: reading}, {}, {1: boxes})
        assert _fermatas(tree) == [0, 0, 0]
        assert (doubt["kind"], doubt["resolved"]) == (drawn.SEEN_NOT_WRITTEN, "")


# ------------------------------------------------------------ double barlines


def _double(x, top=TOP, bottom=BOTTOM, apart=8.0):
    return [vector.Box(x - apart - 1, top, x - apart + 1, bottom, True),
            vector.Box(x - 1, top, x + 1, bottom, True)]


def _styles(tree):
    return [measure.findtext("barline/bar-style")
            for measure in tree.getroot().find("part").findall("measure")]


def _double_box(x):
    return ("barLine_double", [x - 12, TOP, x + 4, BOTTOM])


def test_a_drawn_double_barline_is_written_at_the_end_of_its_bar():
    """On a drawn part 52 pairs of thin lines, 45 of them double barlines in
    the file already, 4 written as a final barline and 2 as a plain one."""
    layer = _layer()
    layer.boxes.extend(_double(LEFT + BAR) + _double(LEFT + 3 * BAR))
    final = '<barline location="right"><bar-style>light-heavy</bar-style></barline>'
    tree = _score(QUARTERS, QUARTERS, QUARTERS + final)
    found = drawn.write_barlines(tree, _spans(3), {1: _reading([3])}, {1: layer},
                                 {1: [_double_box(LEFT + BAR), _double_box(LEFT + 3 * BAR)]})
    assert _styles(tree) == ["light-light", None, "light-light"]
    assert len(found) == 1 and found[0]["resolved"] == drawn.BARLINES_DRAWN
    assert "bar 1 (was plain), bar 3 (was light-heavy)" in found[0]["detail"]


def test_pairs_of_lines_the_detector_saw_no_double_barline_at_are_not_believed():
    layer = _layer()
    layer.boxes.extend(_double(LEFT + BAR))
    tree = _score(QUARTERS, QUARTERS)
    assert drawn.write_barlines(tree, _spans(2), {1: _reading([2])}, {1: layer}, {1: []}) == []
    assert _styles(tree) == [None, None]


def test_a_thick_second_line_is_a_final_barline_and_a_repeat_is_left_alone():
    layer = _layer()
    thick = _double(LEFT + BAR)
    thick[1] = vector.Box(LEFT + BAR - 3, TOP, LEFT + BAR + 3, BOTTOM, True)
    layer.boxes.extend(thick + _double(LEFT + 2 * BAR) + _double(LEFT + 3 * BAR))
    repeat = ('<barline location="right"><bar-style>light-heavy</bar-style>'
              '<repeat direction="backward"/></barline>')
    tree = _score(QUARTERS, QUARTERS + repeat, QUARTERS)
    drawn.write_barlines(tree, _spans(3), {1: _reading([3])}, {1: layer},
                         {1: [_double_box(LEFT + 2 * BAR), _double_box(LEFT + 3 * BAR)]})
    assert _styles(tree) == ["light-heavy", "light-heavy", "light-light"]


def test_a_double_barline_after_a_rest_of_several_bars_ends_its_last_bar():
    layer = _layer()
    layer.boxes.extend(_double(LEFT + BAR))
    many = ("<attributes><measure-style><multiple-rest>3</multiple-rest></measure-style>"
            "</attributes>" + REST)
    reading = _reading([2], notes=1)
    tree = _score(many, REST, REST, QUARTERS)
    spans = [PageRead(page=1, first_measure=0, measures=4, parts=1)]
    drawn.write_barlines(tree, spans, {1: reading}, {1: layer}, {1: [_double_box(LEFT + BAR)]})
    assert _styles(tree) == [None, None, "light-light", None]


# ------------------------------------------------------------ repeats

OPENS = ('<barline location="left"><bar-style>heavy-light</bar-style>'
         '<repeat direction="forward"/></barline>')


def _repeat_page(sure=0.05):
    """Three lines of two bars, a percussion clef drawn at the head of each
    and seen by the detector; the reading opens a repeat at the third line,
    from a sign its detector was `sure` of."""
    reading = _reading([2, 2, 2])
    clefs = [vector.Glyph("Opus", 0xE00C, LEFT + 6, TOP + n * LINE + 40, 20.0) for n in range(3)]
    layer = _layer()
    layer.glyphs.extend(clefs)
    seen = {1: [("clef_perc", [g.x - 1, g.y - 29, g.x + 20, g.y]) for g in clefs]}
    tokens = list(reading["tokens"].items())
    at = [k for k, (_key, t) in enumerate(tokens) if t["cls"]["v"] == "measure"][4]
    sign = {"cls": {"v": "barLine_repeat_start", "det": "barLine_repeat_start"},
            "real": {"p": 0.5, "det": sure}, "grace": {"v": "none"}}
    tokens.insert(at + 1, ("sign", sign))
    reading["tokens"] = {str(k): t for k, (_key, t) in enumerate(tokens)}
    return reading, layer, seen


def _repeats(tree):
    return [[r.get("direction") for r in measure.iter("repeat")]
            for measure in tree.getroot().find("part").findall("measure")]


def test_a_repeat_opened_where_the_page_draws_a_clef_is_taken_out():
    """A percussion clef is two thick strokes, as the thick half of a repeat
    sign is.  On a drawn part the file opened a repeat at two bars from
    sightings of 0.05 and 0.06, each at the head of a line."""
    reading, layer, seen = _repeat_page()
    tree = _score(*[QUARTERS] * 4, OPENS + QUARTERS, QUARTERS)
    found = drawn.clefs_read_as_repeats(tree, _spans(6), {1: reading}, {1: layer}, seen)
    assert _repeats(tree) == [[]] * 6
    assert tree.getroot().find("part").findall("measure")[4].find("barline") is None
    assert [(d["kind"], d["measure"], d["resolved"]) for d in found] == [
        (drawn.KIND, 4, drawn.REPEAT_NOT_DRAWN)]


def test_a_repeat_the_detector_was_sure_of_is_kept():
    reading, layer, seen = _repeat_page(sure=0.9)
    tree = _score(*[QUARTERS] * 4, OPENS + QUARTERS, QUARTERS)
    assert drawn.clefs_read_as_repeats(tree, _spans(6), {1: reading}, {1: layer}, seen) == []
    assert _repeats(tree)[4] == ["forward"]


def test_a_faintly_seen_repeat_whose_thick_line_is_drawn_is_kept():
    """Faintness alone says nothing: of 48 repeats in the files of 44
    engraved pieces one was seen below a half, and the key has it."""
    reading, layer, seen = _repeat_page()
    layer.boxes.append(vector.Box(LEFT + 40, TOP + 2 * LINE, LEFT + 48, BOTTOM + 2 * LINE, True))
    tree = _score(*[QUARTERS] * 4, OPENS + QUARTERS, QUARTERS)
    assert drawn.clefs_read_as_repeats(tree, _spans(6), {1: reading}, {1: layer}, seen) == []
    assert _repeats(tree)[4] == ["forward"]


def test_a_faintly_seen_repeat_on_a_scan_is_left_alone():
    reading, _layer_, seen = _repeat_page()
    tree = _score(*[QUARTERS] * 4, OPENS + QUARTERS, QUARTERS)
    assert drawn.as_printed(tree, _spans(6), {1: reading}, {}, seen) == ([], set())
    assert _repeats(tree)[4] == ["forward"]


# ------------------------------------------------------------ rehearsal letters on a scan


def _letter(text, bar, row=0, into=0.0):
    """A boxed letter found in the picture over the start of `bar` of line
    `row` (or `into` px into it)."""
    return drawn.Mark(text, LEFT + bar * BAR + into, TOP + row * LINE - 40, 46.0, 46.0)


def _with_marks(tree, held):
    for index, text in held.items():
        tree.getroot().find("part").findall("measure")[index].insert(0, drawn._rehearsal(text))
    return tree


def test_a_letter_found_in_the_picture_is_put_on_the_bar_that_starts_under_it():
    """Counting barlines along the line put 18 letters into a part of 30
    and 11 of them on the right bar: a multi-bar rest's end strokes count
    as barlines.  The bar under the box: 23, all on the right bar."""
    tree = _with_marks(_score(*[QUARTERS] * 6), {2: "A", 5: "C"})
    found = {1: [_letter("A", 1), _letter("B", 0, row=1), _letter("C", 2, row=1)]}
    out = drawn.place_letters(tree, _spans(6), {1: _reading([3, 3])}, found)
    assert _marks(tree) == {1: "A", 3: "B", 5: "C"}
    assert [(d["kind"], d["page"], d["resolved"]) for d in out] == [
        (drawn.MARKS, 1, drawn.MARKS_PLACED)]
    assert "put in: B at bar 4" in out[0]["detail"]
    assert "A from bar 3 to bar 2" in out[0]["detail"]


def test_the_letters_of_two_movements_are_placed_each_among_its_own_bars():
    """The second movement's A to G were written and the first one's G to L
    lost, with nothing said (2027-01-01)."""
    from dataclasses import replace

    tree = _with_marks(_score(*[QUARTERS] * 6), {1: "A"})
    found = {1: [_letter("A", 0), _letter("B", 2), replace(_letter("A", 1, row=1), run=1),
                 replace(_letter("B", 2, row=1), run=1)]}
    out = drawn.place_letters(tree, _spans(6), {1: _reading([3, 3])}, found)
    assert _marks(tree) == {0: "A", 2: "B", 4: "A", 5: "B"}
    assert len(out) == 2 and all(d["resolved"] for d in out)


def _numbered(*marks, bars=6):
    """A part with boxed numbers put on their bars: (number, bar, line)."""
    tree = _score(*[QUARTERS] * bars)
    for index, measure in enumerate(tree.getroot().find("part").findall("measure")):
        measure.set("number", str(index + 1))
    drawn.numbers_under(tree, _spans(bars), {1: _reading([3, bars - 3])},
                        [(1, _letter(text, bar, row=row)) for text, bar, row in marks])
    return tree, drawn.numbers_proved(tree)


def test_boxed_numbers_of_their_own_bars_are_rehearsal_marks():
    """Seven of seven read right, and said to be boxes nothing could be read in."""
    tree, out = _numbered(("2", 1, 0), ("4", 0, 1), ("6", 2, 1))
    assert _marks(tree) == {1: "2", 3: "4", 5: "6"}
    assert [d["resolved"] for d in out] == [drawn.NUMBERS_PLACED]
    assert not any(d.get("id") for d in tree.iter("direction"))


def test_a_bar_the_reading_has_as_several_does_not_lose_the_page():
    """A rest read in three pieces and made one left the page's other bars
    with no place, and seven boxed numbers over no known bar (2027-01-01)."""
    tree = _score(*[QUARTERS] * 4)
    tree.getroot().find("part").find("measure").set("id", "read-as-3-0")
    bars = places.on_page(tree, _spans(4)[0], _reading([3, 3]))
    assert [b.index for b in bars] == [0, 1, 2, 3]
    assert bars[0].x1 - bars[0].x0 > 2 * (bars[1].x1 - bars[1].x0)
    found = [(1, _letter(text, bar, row=1)) for text, bar in (("2", 0), ("3", 1), ("4", 2))]
    drawn.numbers_under(tree, _spans(4), {1: _reading([3, 3])}, found)
    assert _marks(tree) == {1: "2", 2: "3", 3: "4"}


def test_boxed_numbers_that_are_not_their_bars_numbers_are_taken_out_and_said():
    tree, out = _numbered(("12", 1, 0), ("14", 0, 1), ("16", 2, 1))
    assert _marks(tree) == {} and "12 14 16" in out[0]["detail"] and not out[0]["resolved"]


def test_a_boxed_number_over_the_middle_of_a_bar_says_that_a_bar_is_missing():
    """Seven printed bars read as six: 63 stood over the middle of bar 62, was
    read right, and was neither written nor said (2027-01-01)."""
    tree = _score(*[QUARTERS] * 6)
    for index, measure in enumerate(tree.getroot().find("part").findall("measure")):
        measure.set("number", str(index + 1))
    found = [(1, _letter("2", 1)), (1, _letter("3", 2)), (1, _letter("4", 0, row=1)),
             (1, _letter("6", 1, row=1, into=BAR / 2))]
    drawn.numbers_under(tree, _spans(6), {1: _reading([3, 3])}, found)
    out = drawn.numbers_proved(tree)
    assert _marks(tree) == {1: "2", 2: "3", 3: "4"}
    assert [(d.get("number"), bool(d["resolved"])) for d in out] == [("5", False), (None, True)]
    assert "boxed number 6" in out[0]["detail"] and not any(d.get("id") for d in tree.iter("direction"))


def test_one_misread_boxed_number_does_not_lose_the_others():
    """A 71 read as 7 after eight right ones: none was written, nothing said."""
    tree, out = _numbered(("2", 1, 0), ("3", 2, 0), ("4", 0, 1), ("5", 1, 1), ("1", 2, 1))
    assert _marks(tree) == {1: "2", 2: "3", 3: "4", 4: "5"}
    assert [(d.get("number"), bool(d["resolved"])) for d in out] == [("6", False), (None, True)]


def test_one_boxed_number_over_another_bar_says_that_bars_are_missing_before_it():
    tree, out = _numbered(("1", 0, 0), ("2", 1, 0), ("3", 2, 0), ("9", 1, 1))
    assert _marks(tree)[4] == "9"
    assert [(d.get("number"), bool(d["resolved"])) for d in out] == [("5", False), (None, True)]


def test_a_letter_the_file_has_that_was_not_found_is_left_where_it_is():
    tree = _with_marks(_score(*[QUARTERS] * 6), {0: "A", 2: "B"})
    out = drawn.place_letters(tree, _spans(6), {1: _reading([3, 3])},
                              {1: [_letter("C", 1, row=1)]})
    assert _marks(tree) == {0: "A", 2: "B", 4: "C"}
    assert len(out) == 1


def test_letters_already_on_their_bars_are_not_said():
    tree = _with_marks(_score(*[QUARTERS] * 6), {1: "A", 4: "B"})
    out = drawn.place_letters(tree, _spans(6), {1: _reading([3, 3])},
                              {1: [_letter("A", 1), _letter("B", 1, row=1)]})
    assert out == [] and _marks(tree) == {1: "A", 4: "B"}


def test_letters_that_would_not_ascend_with_the_files_own_change_nothing():
    """Rehearsal letters ascend through a piece; a place that puts B before
    an A the file holds is wrong, whichever of the two is."""
    tree = _with_marks(_score(*[QUARTERS] * 6), {4: "A"})
    out = drawn.place_letters(tree, _spans(6), {1: _reading([3, 3])}, {1: [_letter("B", 1)]})
    assert _marks(tree) == {4: "A"}
    assert [(d["resolved"], d["suggestions"]) for d in out] == [
        ("", ["write in the rehearsal letters B"])]


def test_a_letter_over_the_middle_of_a_bar_is_taken_off_and_said():
    """Where the file holds two of the page's bars as one, the letter over
    the second has no bar to stand on: on another bar it would be wrong."""
    tree = _with_marks(_score(*[QUARTERS] * 6), {0: "A", 2: "B"})
    found = {1: [_letter("A", 0), _letter("B", 1, into=BAR / 2)]}
    out = drawn.place_letters(tree, _spans(6), {1: _reading([3, 3])}, found)
    assert _marks(tree) == {0: "A"}
    assert [d["resolved"] for d in out] == [drawn.MARKS_PLACED, ""]
    assert "B taken off bar 3" in out[0]["detail"]
    assert out[1]["suggestions"] == ["write in the rehearsal letter(s) B"]


def test_no_letter_is_looked_for_above_a_staff_of_a_system():
    """One part of one staff only: above the lower staff of a system is the
    upper one, and its notes."""
    two = ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/><score-part id="P2"/></part-list>'
        f'<part id="P1"><measure number="1">{QUARTERS}</measure></part>'
        f'<part id="P2"><measure number="1">{QUARTERS}</measure></part></score-partwise>'))
    assert drawn.letters_in_picture(two, _spans(1), {1: _reading([1])},
                                    {1: _picture()}) == {}



def test_a_doubt_that_letters_were_left_out_is_answered_when_all_are_in_or_said_anew():
    tree = _with_marks(_score(*[QUARTERS] * 3), {0: "A", 2: "B"})
    said = "2 rehearsal mark(s) are in a system whose bars could not be lined up"
    assert drawn.letters_all_in(tree, said + " (the page has: A B)")
    assert not drawn.letters_all_in(tree, said + " (the page has: A B C)")
    anew = [{"kind": drawn.MARKS, "page": 1, "resolved": "",
             "suggestions": ["write in the rehearsal letter(s) C"]}]
    assert drawn.refused(anew, 1) == {"C"} and drawn.refused(anew, 2) == set()
    assert drawn.letters_all_in(tree, said + " (the page has: A B C)", drawn.refused(anew, 1))
    assert not drawn.letters_all_in(tree, said)


def test_the_letters_a_reading_names_as_on_its_page_are_read_in_both_wordings(monkeypatch):
    """`transcribe._place_letters` writes "(the original has: ...)" since the
    two names; a doubt stored before says "(the page has: ...)".  Both are
    read, and the new one straight from the writer's own output: when the
    reader missed it, every placed letter left a false open doubt."""
    from sheeets import retype, transcribe

    tree = _with_marks(_score(*[QUARTERS] * 3), {0: "A", 2: "B"})
    said = "2 rehearsal mark(s) are in a system whose bars could not be lined up"
    monkeypatch.setattr(retype, "_place_marks", lambda *_a, **_k: (0, said))
    doubts: list = []
    transcribe._place_letters(tree, [(0, 0, "A"), (0, 2, "B")], set(), [], 0, doubts, lambda _line: None)
    assert len(doubts) == 1 and "(the original has: A B)" in doubts[0].detail
    assert drawn.letters_all_in(tree, doubts[0].detail)
    assert drawn.letters_all_in(tree, said + " (the page has: A B)")

# ------------------------------------------------------------ the hook


def test_a_scan_with_nothing_seen_keeps_its_file_and_its_doubts(tmp_path):
    """`two_engines.drawn_as_printed` on a piece that is a picture: no
    drawing, no fermata box, so the file and the doubts are as they were and
    nothing is said."""
    from sheeets import two_engines

    tree = _score(QUARTERS)
    tree.getroot().find("part").find("measure").insert(0, drawn._rehearsal("A"))
    before = ET.tostring(tree.getroot())
    held = [two_engines.Doubt(kind=drawn.MARKS, detail="read off the picture", page=1)]
    warnings, said = [], []
    out = two_engines.drawn_as_printed(tree, tmp_path, _spans(1), tmp_path / "scan.png",
                                       list(held), warnings, said.append)
    assert (out, warnings, said) == (held, [], [])
    assert ET.tostring(tree.getroot()) == before


def test_a_fermata_over_the_second_rest_of_a_bar_of_rests_is_written_on_that_rest():
    """A real part's 9/8 bar: a dotted half rest, a dotted quarter rest with a
    fermata over it, and a rest the first engine filled the bar with."""
    from xml.etree import ElementTree as ET
    from sheeets import places, vector
    measure = ET.fromstring(
        "<measure><note><rest/><duration>6</duration><type>half</type></note>"
        "<note><rest/><duration>3</duration><type>quarter</type></note>"
        "<note print-object='no'><rest/><duration>3</duration></note></measure>")
    bar = places.Bar(row=0, index=0, x0=100, x1=300, top=50, bottom=90)
    layer = vector.Layer(glyphs=[vector.Glyph("Music", 1, 140, 70, 20, 150), vector.Glyph("Music", 2, 230, 70, 20, 240)])
    classes = {("Music", 1): ("rest_half", [0, -5, 10, 5]), ("Music", 2): ("rest_quarter", [0, -10, 10, 10])}
    note = drawn._rest_under(measure, 1, bar, 236, layer, classes)
    assert note is measure.findall("note")[1]


def test_one_drawn_sign_alone_in_a_fermata_box_confirms_it_and_a_word_does_not():
    from sheeets import vector
    box = [100, 40, 120, 60]
    alone = vector.Layer(glyphs=[vector.Glyph("Other", 85, 104, 58, 20, 116)])
    word = vector.Layer(glyphs=[vector.Glyph("Text", 85, 104, 58, 20, 116),
                                vector.Glyph("Text", 110, 117, 58, 20, 126)])
    assert drawn._drawn_alone_in(box, alone)
    assert not drawn._drawn_alone_in(box, word)


def _draw_up(page, box, hollow=False):
    """A triangle point up filling the head's box; `hollow`: its outline only."""
    x1, y1, x2, y2 = box
    x = (x1 + x2) / 2
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    t = (yy - y1) / (y2 - y1)
    inside = (t >= 0) & (t <= 1) & (abs(xx - x) <= t * (x2 - x1) / 2)
    if hollow:
        inner = (t >= 0.3) & (t <= 0.82) & (abs(xx - x) <= t * (x2 - x1) / 2 - 4)
        inside &= ~inner
    page[inside] = 0


def test_a_character_that_is_a_triangle_point_up_is_written_as_one():
    """A drawn part's triangle (the instrument) prints its heads as triangles
    point up, black for a quarter and hollow for a half: 43 and 14 heads, all
    read ordinary until a triangle point up had a name (2026-12-20)."""
    for hollow, value in ((False, "quarter"), (True, "half")):
        reading = _reading([1])
        boxes = _heads(reading)
        page = _picture()
        for box in boxes:
            _draw_up(page, box, hollow=hollow)
        layer = _layer()
        layer.glyphs.extend(_characters(boxes, code=0x50))
        tree = _score(QUARTERS.replace("quarter", value))
        found, _settled = drawn.write_heads(tree, _spans(1), {1: reading}, {1: layer},
                                            {1: [("note_quarter", box) for box in boxes]},
                                            {1: page})
        assert _shapes(tree) == [[("triangle", None)] * 4], hollow
        assert "triangle (point up)" in found[0]["detail"]


def test_a_hollow_diamond_on_half_notes_is_written_and_says_nothing_of_filling():
    """The drawn part's hollow diamonds were all half notes, and a half note
    was never touched: 8 printed, 0 written.  On a half note the head is
    hollow anyway, so no `filled` is written."""
    reading = _reading([1])
    boxes = _heads(reading)
    page = _picture()
    for box in boxes:
        _draw_diamond(page, box)
    layer = _layer()
    layer.glyphs.extend(_characters(boxes, code=0x4F))
    tree = _score(QUARTERS.replace("quarter", "half"))
    drawn.write_heads(tree, _spans(1), {1: reading}, {1: layer},
                      {1: [("note_quarter", box) for box in boxes]}, {1: page})
    assert _shapes(tree) == [[("diamond", None)] * 4]


def test_an_ordinary_or_black_character_on_a_half_note_is_left_alone():
    """A half note's ordinary head is another character than a quarter's and
    says nothing; a black character on a note read as a half is the reader's
    value in doubt, not a head to write."""
    for draw in (_draw_round, lambda page, box: _draw_up(page, box)):
        reading = _reading([1])
        boxes = _heads(reading)
        page = _picture()
        for box in boxes:
            draw(page, box)
        layer = _layer()
        layer.glyphs.extend(_characters(boxes, code=0x51))
        tree = _score(QUARTERS.replace("quarter", "half"))
        found, _settled = drawn.write_heads(tree, _spans(1), {1: reading}, {1: layer},
                                            {1: [("note_quarter", box) for box in boxes]},
                                            {1: page})
        assert found == [] and _shapes(tree) == [[("normal", None)] * 4]


def test_a_tie_through_one_diamonds_corner_does_not_unname_the_character():
    """A drawn part's black diamonds: 6 read as diamonds and 2 as a shape of
    no name, where a tie starts in the box's corner.  A glyph of no name says
    nothing against a diamond or a triangle; the four are diamonds."""
    reading = _reading([1])
    boxes = _heads(reading)
    page = _picture()
    for box in boxes:
        _draw_diamond(page, box, hollow=False)
    x1, y1, x2, y2 = (int(v) for v in boxes[0])
    page[y2 - 6:y2, x2 - 9:x2 - 3] = 0          # a tie's end in the bottom right corner
    layer = _layer()
    layer.glyphs.extend(_characters(boxes, code=0x52))
    seen = {1: [("note_quarter", box) for box in boxes]}
    assert drawn.head_characters({1: layer}, seen, {1: page}) == {("Opus", 0x52): ("diamond", None)}
    tree = _score(QUARTERS)
    drawn.write_heads(tree, _spans(1), {1: reading}, {1: layer}, seen, {1: page})
    assert _shapes(tree) == [[("diamond", None)] * 4]
