"""One page of a score drawn without the rest (`server/one_page.py`)."""

import re
from xml.etree import ElementTree as ET

import pytest

pytest.importorskip("verovio")

from sheeets import edits  # noqa: E402
from sheeets.server import one_page, render  # noqa: E402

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


def _bars(svg: str) -> list[int]:
    return sorted({int(m) for m in re.findall(r'id="m-0-(\d+)"', svg)})


def _whole(tree) -> list[str]:
    return render.draw_pages(ET.tostring(edits.with_ids(tree).getroot(), encoding="unicode"))


def test_every_page_alone_holds_the_bars_it_holds_in_the_whole_score():
    tree = _score(120)
    pages = _whole(tree)
    assert len(pages) > 2
    starts = [one_page.bar_of(svg) for svg in pages]
    for at, svg in enumerate(pages):
        alone, after = one_page.draw(tree, starts, at, {})
        assert _bars(alone) == _bars(svg)
        assert after == starts


def test_a_page_that_is_not_the_first_has_its_clef_and_key_and_prints_no_time():
    tree = _score(120, clef_at=3)
    starts = [one_page.bar_of(svg) for svg in _whole(tree)]
    svg, _ = one_page.draw(tree, starts, 1, {})
    groups = list(ET.fromstring(svg).iter(SVG))
    kinds = [g.get("class") for g in groups]
    assert "clef" in kinds and "keySig" in kinds
    assert not [g for g in groups if (g.get("class") or "").startswith("meterSig") and len(g)]
    assert "Tuba" not in svg


def test_no_bar_falls_between_two_pages_however_wrong_the_starts_were():
    """The starts are only where the pages were thought to begin: each drawing
    puts the next one where the bars really stopped."""
    tree = _score(120)
    starts, seen, at = [0, 90], [], 0
    while at < len(starts):
        svg, starts = one_page.draw(tree, starts, at, {})
        seen += _bars(svg)
        at += 1
    assert sorted(set(seen)) == list(range(120))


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
    from sheeets.server import viewer

    tree = _score(8)
    root, name = tree.getroot(), "Glockenspiel, Tam-tam"
    root.find("part-list/score-part/part-name").text = name
    credit = ET.Element("credit", page="1")
    ET.SubElement(credit, "credit-type").text = "part name"
    ET.SubElement(credit, "credit-words", justify="left", valign="top").text = name
    root.insert(0, credit)
    bare, _ = one_page.draw(tree, [0], 0, {})
    svg, _ = one_page.draw(tree, [0], 0, {}, lambda t: viewer.as_on_the_stand(t, "The piece"))

    def texts(drawn):
        return [" ".join("".join(t.itertext()).split()) for t in ET.fromstring(drawn).iter("{http://www.w3.org/2000/svg}text")]

    assert texts(bare).count(name) == 2
    assert [texts(svg).count(t) for t in (name, "Glockenspiel", "Tam-tam", "The piece")] == [0, 1, 1, 1]
    assert _bars(svg) == _bars(bare)
    assert root.find("part-list/score-part/part-name").get("print-object") is None     # the file is as it was
