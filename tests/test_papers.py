"""A file of several printed parts drawn like its original: part after part, each on pages of its own."""

import copy
import json
import re
from xml.etree import ElementTree as ET

import pytest

from sheeets import papers, several_parts
from sheeets.server import viewer
from test_part_maps import bar, file_of, music


def marked(lengths, groups=None, leads=None, titles=None, seed=1):
    """Printed parts of these lengths as the reader writes them: the mark in the file, the filling bars named."""
    leads = leads or [0] * len(lengths)
    tree, _ = file_of([[bar(None, 1, empty=True)] * lead + bars for lead, bars in zip(leads, music(lengths, seed))])
    root = tree.getroot()
    for listed in root.iter("score-part"):
        ET.SubElement(listed, "part-name").text = f"Percussion {listed.get('id')[1:]}"
    for part, n, lead in zip(root.findall("part"), lengths, leads):
        for k, measure in enumerate(part.findall("measure")):
            if not lead <= k < lead + n:
                measure.set("id", f"{papers.FILLED}{part.get('id')}-{k}")
    groups = groups or [[f"P{k + 1}"] for k in range(len(lengths))]
    said = [{"parts": ids, "title": (titles or [""] * len(groups))[k], "number": 1} for k, ids in enumerate(groups)]
    holder = ET.Element("identification")
    ET.SubElement(ET.SubElement(holder, "miscellaneous"), "miscellaneous-field", name=papers.IN_FILE).text = json.dumps(said)
    root.insert(0, holder)
    return tree


def bars_of(svg):
    return [int(n) for n in re.findall(r'id="m-0-(\d+)"', svg)]


def words(svg):
    return " ".join(re.findall(r"<tspan[^>]*>([^<]+)</tspan>", svg))


def drawn(tree, title="Invented"):
    tree = copy.deepcopy(tree)
    pages = viewer.Print.of("page").pages(tree, title)
    return pages, viewer.index_of(pages, tree)


def test_the_mark_is_the_reader_s():
    assert (papers.IN_FILE, papers.FILLED) == (several_parts.IN_FILE, several_parts.FILLED)


def test_part_after_part_each_from_a_page_of_its_own():
    pages, index = drawn(marked([60, 50, 9]))
    whose = index["whose"]
    assert whose == sorted(whose) and set(whose) == {0, 1, 2} and len(whose) == len(pages) == index["pages"]
    for k, count in enumerate((60, 50, 9)):
        mine = [svg for svg, w in zip(pages, whose) if w == k]
        assert [b for svg in mine for b in bars_of(svg)] == list(range(count))      # its own bars, none that only fill
        assert f"Percussion {k + 1}" in words(mine[0])
        assert not any(f"Percussion {o + 1}" in words(svg) for svg in mine for o in range(3) if o != k)
        staves = {b[2] for b in index["boxes"] if whose[b[0] - 1] == k}
        assert staves == {k}                                                       # counted over the whole file
        assert f'id="n-{k}-0-0"' in mine[0]


def test_staves_of_one_system_stay_together():
    pages, index = drawn(marked([12, 12, 8], groups=[["P1", "P2"], ["P3"]]))
    assert index["whose"] == [0, 1]
    assert {b[2] for b in index["boxes"] if b[0] == 1} == {0, 1} and {b[2] for b in index["boxes"] if b[0] == 2} == {2}
    assert [s["parts"] for s in index["sheets"]] == [["P1", "P2"], ["P3"]] and [s["staff"] for s in index["sheets"]] == [0, 2]


def test_a_part_that_begins_later_opens_with_its_own_first_bar():
    pages, index = drawn(marked([40, 20], leads=[0, 11]))
    last = pages[index["whose"].index(1)]
    assert bars_of(last) == list(range(11, 31))
    assert index["sheets"][1]["first"] == 11 and index["sheets"][1]["bars"] == 20
    assert "timeSig" not in last or last.count('class="meterSig') <= 1


def test_each_part_has_its_own_title():
    pages, index = drawn(marked([8, 8], titles=["Gallop", "Lament"]))
    assert "Gallop" in words(pages[0]) and "Lament" in words(pages[1]) and "Gallop" not in words(pages[1])
    pages, _ = drawn(marked([8, 8]))
    assert all("Invented" in words(svg) for svg in pages)


@pytest.mark.parametrize("said", [None, "", "no json", "{}", "[]", '[{"parts": ["P1", "P2"]}]', '[{"parts": ["P1"]}, {"parts": ["P1", "P2"]}]',
                                  '[{"parts": ["P1"]}]', '[{"parts": ["P1"]}, {"parts": ["P9"]}]', '[{"parts": "P1"}, {"parts": ["P2"]}]'])
def test_without_a_mark_that_fits_the_file_it_is_drawn_as_ever(said):
    tree = marked([12, 9])
    plain = copy.deepcopy(tree)
    plain.getroot().remove(plain.getroot().find("identification"))
    field = tree.getroot().find(".//miscellaneous-field")
    field.text = said
    assert papers.groups(tree) == []
    a, b = drawn(tree), drawn(plain)
    assert "whose" not in a[1] and a[1]["boxes"] == b[1]["boxes"]


def test_one_printed_part_is_played_alone_from_its_own_first_bar():
    from sheeets import sounding
    tree = marked([6, 9, 5], leads=[0, 0, 3])
    first, last = sounding.sound_of(tree), sounding.sound_of(tree, 2)
    assert [bar[0] for bar in first["bars"]] == list(range(6)) and (first["at"], first["papers"]) == (0, 3)
    assert [bar[0] for bar in last["bars"]] == [3, 4, 5, 6, 7] and last["bars"][0][1] == 0 and last["at"] == 2
    assert [part["name"] for part in last["parts"]] == ["Percussion 3"] and len(last["notes"]) == 20
    assert {note[4] for note in last["notes"]} == {0}


def test_a_repeat_in_one_printed_part_is_not_played_in_another():
    from sheeets import sounding
    tree = marked([4, 4])
    bar = tree.getroot().findall("part")[1].findall("measure")[1]
    ET.SubElement(ET.SubElement(bar, "barline", location="right"), "repeat", direction="backward")
    assert [b[0] for b in sounding.sound_of(tree, 0)["bars"]] == [0, 1, 2, 3]
    assert [b[0] for b in sounding.sound_of(tree, 1)["bars"]] == [0, 1, 0, 1, 2, 3]


def test_a_piece_like_any_other_sounds_as_it_did():
    from sheeets import sounding
    tree = marked([4, 4])
    tree.getroot().remove(tree.getroot().find("identification"))
    assert sounding.sound_of(tree, 1) == sounding.sound(tree)


def test_a_change_in_one_printed_part_draws_that_part_again_and_no_other(monkeypatch):
    monkeypatch.setattr(viewer, "_DRAWN", viewer._Drawn())
    run, asked = viewer.Print._run, []
    monkeypatch.setattr(viewer.Print, "_run", lambda self, tree, title: asked.append(tree.getroot().find("part").get("id")) or run(self, tree, title))
    tree = marked([6, 9, 5])
    first = drawn(tree)[0]
    assert drawn(tree)[0] == first and asked == ["P1", "P2", "P3"]
    tree.getroot().findall("part")[1].find("measure/note/pitch/octave").text = "2"
    assert drawn(tree)[0] != first and asked == ["P1", "P2", "P3", "P2"]
    drawn(tree, "Another title")
    assert asked[4:] == ["P1", "P2", "P3"]
