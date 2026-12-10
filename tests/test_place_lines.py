"""Copisteria's lines from where its bars stand, where its clef heads lose one
(`recognize.engines.place_lines`, scan round s6)."""
import json
from xml.etree import ElementTree as ET

from sheeets.recognize.engines import (LINE, lines_by_place, mark_systems, opens_line,
                                       place_lines, systems_from_reading)
from tests.test_transcribe import BAR, page


def _page(*rows, heads=None, staves=None, unboxed=()):
    """A reading and its detections: `rows` holds the bars of each line, every
    bar a measure box 85 px tall on its line (lines 340 px apart) with a head
    in it.  `heads` (line, bar) pairs carry a clef head (default: each line's
    first bar); bars in `unboxed` (line, bar) have no box of their own, as
    the bars the reader makes up, and stand only over their head."""
    heads = {(line, 0) for line in range(len(rows))} if heads is None else set(heads)
    tokens, boxes = {}, []
    made = 1000                                  # keys of bars with no box, after the boxes

    def box(cls, xyxy, conf):
        boxes.append({"cls": cls, "conf": conf, "xyxy": xyxy})
        return str(len(boxes) - 1)

    for line, count in enumerate(rows):
        top = 400 + 340 * line
        for bar in range(count):
            x0 = 160 + 400 * bar
            clef = {"v": "perc" if (line, bar) in heads else None, "p": 0.99}
            if (line, bar) in unboxed:
                key = str(made)
                made += 1
                tokens[key] = {"cls": {"v": "measure", "det": "measure"}, "clef": clef,
                               "real": {"det": 0.5, "p": 0.99}}
            else:
                key = box("measure", [x0, top, x0 + 390, top + 85], 0.97)
                tokens[key] = {"cls": {"v": "measure", "det": "measure"}, "clef": clef,
                               "real": {"det": 0.97, "p": 1.0}}
            key = box("note_quarter", [x0 + 100, top + 30, x0 + 125, top + 52], 0.9)
            tokens[key] = {"cls": {"v": "note_quarter", "det": "note_quarter"},
                           "real": {"det": 0.9, "p": 1.0}}
    reading = {"tokens": tokens, "staves": len(rows) if staves is None else staves,
               "systems": len(rows) if staves is None else staves}
    return reading, boxes


def test_a_clef_head_not_read_at_a_line_s_first_bar_is_found_from_where_the_bars_stand():
    """On a picture with mild scan damage the reader missed the clef head at
    the first bar of one line in ten, ran the two lines into one, and the
    page got no line breaks: its printed bar numbers and rehearsal letters
    could not be used and none of its 109 bars was lined up with the page
    (101 agreed on the clean picture).  Of 861 page readings whose clef heads
    give their lines, the places give the same lines on 833 and other lines
    of that count on none."""
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)])
    assert systems_from_reading(reading) is None
    assert lines_by_place(reading, boxes) == [3, 4, 2]
    assert place_lines(reading, boxes, 1, [9])
    assert systems_from_reading(reading) == [3, 4, 2]


def test_a_clef_head_read_inside_a_line_does_not_cut_it():
    """The other way round: a head read on a bar inside a line made eleven
    lines of a page of nine, and again no breaks."""
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (1, 0), (1, 2), (2, 0)])
    assert systems_from_reading(reading) is None
    assert place_lines(reading, boxes, 1, [9])
    assert systems_from_reading(reading) == [3, 4, 2]


def test_a_bar_with_no_box_stands_over_what_is_written_in_it():
    """A line whose first bar the reader made with no box of its own, and no
    clef head read: the heads written in it stand at the line's head."""
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)], unboxed=[(1, 0)])
    assert place_lines(reading, boxes, 1, [9])
    assert systems_from_reading(reading) == [3, 4, 2]


def _empty(reading, *made):
    """Take out what is written in the bars with no box at `made` (their
    order among those bars): they then have no place at all."""
    keys = list(reading["tokens"])
    unboxed = [k for k in keys if int(k) >= 1000]
    for index in made:
        del reading["tokens"][keys[keys.index(unboxed[index]) + 1]]


def test_bars_with_no_place_between_two_lines_go_with_the_line_before_until_a_clef_head():
    reading, boxes = _page(3, 4, 2, unboxed=[(0, 2), (1, 0)])
    _empty(reading, 0, 1)
    assert lines_by_place(reading, boxes) == [3, 4, 2]


def test_a_bar_with_no_box_is_not_stood_by_a_dynamic_under_the_staff():
    """A bar of rests with an 'mf' under it stood by the middle of what it held
    on a line of its own, and the page was refused (raster pages: 809 -> 833 of
    861 readings given their own lines once only what stands on the staff
    counts)."""
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)], unboxed=[(1, 2)])
    keys = list(reading["tokens"])
    made = next(k for k in keys if int(k) >= 1000)
    after = keys[keys.index(made) + 1]
    x0, top, x1, _bottom = boxes[int(after)]["xyxy"]
    tokens = list(reading["tokens"].items())
    at = [k for k, _t in tokens].index(after) + 1
    for kind in ("dynam_mf", "hairpin_cresc"):
        boxes.append({"cls": kind, "conf": 0.8, "xyxy": [x0, top + 120, x1, top + 150]})
        tokens.insert(at, (str(len(boxes) - 1), {"cls": {"v": kind, "det": kind},
                                                 "real": {"det": 0.8, "p": 1.0}}))
    reading["tokens"] = dict(tokens)
    assert lines_by_place(reading, boxes) == [3, 4, 2]


def test_bars_with_no_place_and_no_clef_head_between_two_lines_refuse_the_page():
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)], unboxed=[(1, 0)])
    _empty(reading, 0)
    assert lines_by_place(reading, boxes) is None
    assert not place_lines(reading, boxes, 1, [9])
    assert not any(LINE in t for t in reading["tokens"].values())


def test_places_are_not_used_where_the_clef_heads_give_the_reading_s_own_lines():
    reading, boxes = _page(3, 4, 2)
    assert not place_lines(reading, boxes, 1, [9])
    assert not any(LINE in t for t in reading["tokens"].values())


def test_lines_that_do_not_make_up_the_measures_written_are_not_used():
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)])
    assert not place_lines(reading, boxes, 1, [10])
    assert not any(LINE in t for t in reading["tokens"].values())
    # nor more lines than the reading's own count of staves
    reading, boxes = _page(3, 4, 2, heads=[(0, 0)], staves=2)
    assert not place_lines(reading, boxes, 1, [9])


def test_a_token_is_placed_by_a_box_only_where_its_confidence_is_the_box_s():
    """Bars the reader made with no box take keys after its own boxes, and
    those can be the indices of boxes it set aside: one such key named a
    measure box at 0.052 two lines further down the page.  Of the tokens
    of the picture sets whose key is inside the detections file, 383,873 of
    386,466 have their box's class and confidence."""
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)], unboxed=[(1, 0)])
    key = next(k for k, t in reading["tokens"].items() if int(k) >= 1000)
    # a set-aside measure box at that index, down on the last line
    while len(boxes) < int(key):
        boxes.append({"cls": "rest_quarter", "conf": 0.05, "xyxy": [0, 0, 1, 1]})
    boxes.append({"cls": "measure", "conf": 0.052, "xyxy": [160, 1080, 900, 1165]})
    assert lines_by_place(reading, boxes) == [3, 4, 2]


def test_a_sliver_of_a_measure_box_stands_on_its_own_line():
    """A measure box set aside can be 30 px tall where the staff's are 87; a
    line is told by the middles of the bars and the staff's height, not by
    two boxes' edges."""
    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)])
    measure = [b for b in boxes if b["cls"] == "measure"][4]       # line 2, bar 2
    x0, top = measure["xyxy"][0], measure["xyxy"][1]
    measure["xyxy"] = [x0, top + 50, x0 + 40, top + 80]
    assert lines_by_place(reading, boxes) == [3, 4, 2]


def test_every_walk_of_the_reading_s_lines_follows_the_places(tmp_path):
    """`mark_systems` writes the breaks and tells the reading, so the
    walks after it (`witness.tokens_by_bar` and the others) find the same
    lines."""
    from sheeets import witness

    reading, boxes = _page(3, 4, 2, heads=[(0, 0), (2, 0)])
    xml = tmp_path / "page001.musicxml"
    page([BAR] * 9).write(xml)
    (tmp_path / "page001.dets_v7_2048.json").write_text(json.dumps(boxes))
    (tmp_path / "page001.reading.json").write_text(json.dumps(reading))
    assert mark_systems(xml)
    starts = [i for i, m in enumerate(ET.parse(xml).getroot().find("part").findall("measure"))
              if m.find("print") is not None and m.find("print").get("new-system") == "yes"]
    assert starts == [3, 7]
    stored = json.loads((tmp_path / "page001.reading.json").read_text(encoding="utf-8"))
    measures = [t for t in stored["tokens"].values() if t["cls"]["v"] == "measure"]
    assert [i for i, t in enumerate(measures) if opens_line(t)] == [0, 3, 7]
    found = witness.tokens_by_bar(stored, 1, list(range(9)))
    assert found is not None and sorted(found) == [(0, i) for i in range(9)]
    # marked again from the cache, the same
    assert mark_systems(xml)
