"""Markings and doubts of a piece of several printed parts, carried to another version of it."""

import copy
import random
import time
from xml.etree import ElementTree as ET

from sheeets import part_maps
from sheeets.server import editing, viewer


def bar(r, number, empty=False):
    measure = ET.Element("measure", number=str(number))
    for _ in range(1 if empty else 4):
        note = ET.SubElement(measure, "note")
        if empty:
            ET.SubElement(note, "rest", {"measure": "yes"})
        else:
            pitch = ET.SubElement(note, "pitch")
            ET.SubElement(pitch, "step").text = r.choice("CDEFGAB")
            ET.SubElement(pitch, "octave").text = r.choice("3456")
        ET.SubElement(note, "duration").text = "4" if empty else "1"
    return measure


def music(lengths, seed=1):
    """The bars of each printed part, none of them filled up."""
    r = random.Random(seed)
    return [[bar(r, k + 1) for k in range(n)] for n in lengths]


def file_of(parts):
    """These parts under one another, the short ones filled up, and the pages."""
    root = ET.Element("score-partwise")
    listing = ET.SubElement(root, "part-list")
    longest, pages = max(map(len, parts)), []
    for p, bars in enumerate(parts, 1):
        ET.SubElement(listing, "score-part", id=f"P{p}")
        part = ET.SubElement(root, "part", id=f"P{p}")
        for k in range(longest):
            made = copy.deepcopy(bars[k]) if k < len(bars) else bar(None, k + 1, empty=True)
            made.set("number", str(k + 1))
            if k == 0:
                attributes = ET.Element("attributes")
                ET.SubElement(attributes, "divisions").text = "1"
                made.insert(0, attributes)
            part.append(made)
        pages.append({"page": p, "first_measure": 0, "measures": len(bars), "parts": 1, "part": f"P{p}"})
    return ET.ElementTree(root), pages


def ordinary(tree_pages):
    tree, pages = tree_pages
    return tree, [{k: v for k, v in span.items() if k != "part"} for span in pages[:1]]


def test_a_bar_less_in_one_printed_part_moves_that_part_only():
    """One map for all parts kept the second part's markings where they were, a bar off from there on."""
    parts = music([40, 32, 24])
    for gone in range(3):
        less = [bars[:5] + bars[6:] if p == gone else bars for p, bars in enumerate(parts)]
        found = part_maps.places(*[x for pair in zip(file_of(parts), file_of(less)) for x in pair])
        for p in range(3):
            n = len(parts[p])
            right = [(p, k) for k in range(n)] if p != gone else \
                [(p, k) for k in range(5)] + [None] + [(p, k - 1) for k in range(6, n)]
            assert found[p][:n] == right
        one = part_maps.for_all(found)
        assert one[:5] == [0, 1, 2, 3, 4]
        assert one[5:24] == [None] * 19            # no wrong bar for an app that knows one map only


def test_a_part_that_comes_no_more_leaves_the_others_their_markings():
    """A part printed twice was two parts and is one (the owner, 2027-01-01)."""
    first, second = music([20, 24])
    old, new = file_of([first, first, second]), file_of([first, second])
    found = part_maps.places(old[0], new[0], old[1], new[1])
    assert found[0][:20] == [(0, k) for k in range(20)]
    assert found[1][:20] == [None] * 20
    assert found[2][:24] == [(1, k) for k in range(24)]


def test_parts_read_one_after_another_before_are_found_under_one_another():
    parts = music([40, 32, 24])
    old = ordinary(file_of([sum(parts, [])]))
    fewer = [parts[0], parts[1][:9] + parts[1][10:], parts[2]]
    new = file_of(fewer)
    found = part_maps.places(old[0], new[0], old[1], new[1])[0]
    assert found[:40] == [(0, k) for k in range(40)]
    assert found[40:72] == [(1, k) for k in range(9)] + [None] + [(1, k) for k in range(9, 31)]
    assert found[72:] == [(2, k) for k in range(24)]
    back = part_maps.places(new[0], old[0], new[1], old[1])
    assert back[2][:24] == [(0, 72 + k) for k in range(24)]
    assert back[2][24:] == [None] * (40 - 24)       # an empty bar that only fills up has no partner


def test_parts_of_other_music_have_no_partner():
    old, new = file_of(music([20, 20])), file_of(music([20, 20], seed=9))
    found = part_maps.places(old[0], new[0], old[1], new[1])
    assert found == [[None] * 20] * 2


def test_an_ordinary_score_keeps_its_one_map():
    tree, pages = ordinary(file_of(music([12, 12])))
    assert part_maps.places(tree, tree, pages, pages) is None
    assert viewer.bar_map(tree, tree) == list(range(12))


def test_what_is_sent_holds_the_staff_and_the_bar():
    assert part_maps.sent("v", [[(0, 0), None], [(0, 0), (1, 3)]]) == {
        "v": [None, None], "v/0": [0, 0, None, None], "v/1": [0, 0, 1, 3]}


def test_a_file_brought_in_keeps_each_part_s_doubts_on_their_bars():
    parts = music([20, 16])
    (old, pages), (new, _) = file_of(parts), file_of([parts[0], parts[1][:3] + parts[1][4:]])
    doubts = [{"part": p, "measure": 10, "number": "11", "detail": ""} for p in ("P1", "P2")]
    out = editing.carried({"doubts": doubts, "pages": pages, "measures": 20}, old, new)
    assert [(d["measure"], d["number"]) for d in out["doubts"]] == [(10, "11"), (9, "10")]


def test_a_book_of_many_parts_is_lined_up_in_reasonable_time():
    """Held loosely: 55 parts take 4 s here either way (2027-01-01), most of it reading the two
    files, and the server keeps what came of it."""
    parts = music([90 - (7 * k) % 45 for k in range(16)])
    old, new = file_of(parts), file_of([parts[0][1:], *parts[1:]])
    row = ordinary(file_of([sum(parts, [])]))
    began = time.perf_counter()
    found = part_maps.places(old[0], new[0], old[1], new[1])
    long = part_maps.places(row[0], old[0], row[1], old[1])
    assert found[15][3] == (15, 3) and found[0][3] == (0, 2)
    assert long[0][len(parts[0]) + 2] == (1, 2)
    assert time.perf_counter() - began < 30
