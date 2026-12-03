"""One page of a score drawn without the rest (`server/one_page.py`)."""

import copy
import re
from xml.etree import ElementTree as ET

import pytest

pytest.importorskip("verovio")

from sheeets import edits  # noqa: E402
from sheeets.server import one_page, render  # noqa: E402
from sheeets.server.viewer import Print  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}g"


def _score(bars: int, per_line: int = 4, clef_at: int | None = None) -> ET.ElementTree:
    out = []
    for n in range(1, bars + 1):
        opening = ""
        if n == 1:
            opening = ("<attributes><divisions>1</divisions><key><fifths>-3</fifths></key><time>"
                       "<beats>3</beats><beat-type>4</beat-type></time><clef><sign>F</sign>"
                       "<line>4</line></clef></attributes>")
        elif n == clef_at:
            opening = "<attributes><clef><sign>G</sign><line>2</line></clef></attributes>"
        line = '<print new-system="yes"/>' if n > 1 and n % per_line == 1 else ""
        note = ("<note><pitch><step>E</step><alter>-1</alter><octave>3</octave></pitch>"
                "<duration>1</duration><type>quarter</type></note>") * 3
        out.append(f'<measure number="{n}">{line}{opening}{note}</measure>')
    return edits.begin(ET.ElementTree(ET.fromstring(
        "<score-partwise><part-list><score-part id='P1'><part-name>Tuba</part-name></score-part>"
        f"</part-list><part id='P1'>{''.join(out)}</part></score-partwise>")))


def _draw(tree, starts, at):
    return Print().page(tree, "", starts, at)


def _bars(svg: str) -> list[int]:
    return sorted({int(m) for m in re.findall(r'id="m-0-(\d+)"', svg)})


def _whole(tree) -> list[str]:
    return Print().pages(edits.finish(copy.deepcopy(tree)), "")


def test_every_page_alone_holds_the_bars_it_holds_in_the_whole_score():
    tree = _score(300)
    pages = _whole(tree)
    assert len(pages) > 2
    starts = [one_page.bar_of(svg) for svg in pages]
    for at, svg in enumerate(pages):
        alone, after = _draw(tree, starts, at)
        assert _bars(alone) == _bars(svg)
        assert after == starts


def test_a_page_that_is_not_the_first_has_its_clef_and_key_and_prints_no_time():
    tree = _score(120, clef_at=3)
    starts = [one_page.bar_of(svg) for svg in _whole(tree)]
    svg, _ = _draw(tree, starts, 1)
    groups = list(ET.fromstring(svg).iter(SVG))
    kinds = [g.get("class") for g in groups]
    assert "clef" in kinds and "keySig" in kinds
    assert not [g for g in groups if (g.get("class") or "").startswith("meterSig") and len(g)]
    assert "Tuba" not in svg


def test_no_bar_falls_between_two_pages_however_wrong_the_starts_were():
    """The starts are only where the pages were thought to begin: each drawing
    puts the next one where the bars really stopped."""
    tree = _score(300)
    starts, seen, at = [0, 90], [], 0
    while at < len(starts):
        svg, starts = _draw(tree, starts, at)
        seen += _bars(svg)
        at += 1
    assert sorted(set(seen)) == list(range(300))


def test_the_starts_follow_the_bars_put_in_and_taken_out():
    was = list(range(10))
    assert one_page.moved([0, 4, 8], was, was) == [0, 4, 8]
    assert one_page.moved([0, 4, 8], was, [0, 1, None, *range(2, 10)]) == [0, 5, 9]
    assert one_page.moved([0, 4, 8], was, [0, 1, *range(3, 10)]) == [0, 3, 7]
    assert one_page.moved([0, 4, 8], was, [0, 1, 2, 3]) == [0]
    assert [one_page.page_of([0, 4, 8], m) for m in (0, 3, 4, 9)] == [0, 0, 1, 2]


def test_a_score_is_drawn_the_same_in_a_process_of_its_own():
    music = ET.tostring(edits.with_ids(_score(8)).getroot(), encoding="unicode")
    here = _bars(render.draw_pages(music)[0])
    render.draw_apart(1)
    try:
        assert _bars(render.draw_pages(music)[0]) == here
        with pytest.raises(Exception):
            render.draw_pages("this is no score")
        assert _bars(render.draw_pages(music)[0]) == here       # and it goes on drawing
    finally:
        render.draw_apart(0)


def test_the_editors_first_page_has_the_head_the_viewer_prints():
    """The player's instruments were printed twice, over the first line of music."""
    tree = _score(8)
    root, name = tree.getroot(), "Glockenspiel, Tam-tam"
    root.find("part-list/score-part/part-name").text = name
    credit = ET.Element("credit", page="1")
    ET.SubElement(credit, "credit-type").text = "part name"
    ET.SubElement(credit, "credit-words", justify="left", valign="top").text = name
    root.insert(0, credit)
    bare = render.draw_pages(ET.tostring(root, encoding="unicode"))[0]
    svg, _ = Print(instruments="lines").page(tree, "The piece", [0], 0)

    def texts(drawn):
        return [" ".join("".join(t.itertext()).split()) for t in ET.fromstring(drawn).iter("{http://www.w3.org/2000/svg}text")]

    assert texts(bare).count(name) == 2
    assert [texts(svg).count(t) for t in (name, "Glockenspiel", "Tam-tam", "The piece")] == [0, 1, 1, 1]
    assert _bars(svg) == list(range(8))
    assert root.find("part-list/score-part/part-name").get("print-object") is None     # the file is as it was


def _places(svg):
    from sheeets.server import viewer
    return [[round(x, 2) for x in box] for box in viewer.page_boxes(svg, 1)[0]]


def _lines(pages):
    from sheeets.server import viewer
    out, last = [], None
    for page, svg in enumerate(pages):
        for _, bar, staff, left, *_rest in viewer.page_boxes(svg, 1)[0]:
            if staff == 0 and (last is None or last[0] != page or left < last[1]):
                out.append(bar)
            last = (page, left)
    return out


@pytest.mark.parametrize("how", [Print("s2100x3350"), Print("wide", texts="above"),
                                 Print("s1500x2400", head="title.l.2.l", movements="page")])
def test_a_page_being_edited_is_the_page_that_is_read(how):
    """Every bar stands where the viewer has it, on every page: the editor
    had a paper, a head and lines of its own."""
    tree = _score(300)
    # a movement in the middle, and a title no credit states
    part = tree.getroot().find("part")
    part[69].append(ET.fromstring("<barline location='right'><bar-style>light-heavy</bar-style></barline>"))
    tree.getroot().insert(0, ET.fromstring("<work><work-title>Suite</work-title></work>"))
    pages = how.pages(edits.finish(copy.deepcopy(tree)), "")
    starts = [one_page.bar_of(svg) for svg in pages]
    assert len(starts) > 2 and (70 in starts or how.movements != "page")
    for at, svg in enumerate(pages):
        alone, after = how.page(tree, "", starts, at, _lines(pages))
        assert _places(alone) == _places(svg)
        assert after == starts


def test_bars_of_rest_are_joined_where_a_player_need_not_see_them():
    from sheeets.server.viewer import joined_rests
    silent = "<note><rest measure='yes'/><duration>4</duration><voice>1</voice></note>"
    played = "<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note>"
    words = "<direction><direction-type><words>Solo</words></direction-type></direction>"
    double = "<barline><bar-style>light-light</bar-style></barline>"
    opening = "<attributes><divisions>1</divisions></attributes>"
    key = "<attributes><key><fifths>2</fifths></key></attributes>"
    bars = [opening + played, silent, silent, silent, words + silent, silent + double, silent, silent,
            key + silent, silent, played, silent]
    tree = ET.ElementTree(ET.fromstring(
        "<score-partwise><part id='P1'>" + "".join(f"<measure>{b}</measure>" for b in bars)
        + "</part></score-partwise>"))
    joined_rests(tree)
    assert [(k, m.findtext(".//multiple-rest")) for k, m in enumerate(tree.getroot().iter("measure"))
            if m.find(".//multiple-rest") is not None] == [(1, "3"), (4, "2"), (6, "2"), (8, "2")]
