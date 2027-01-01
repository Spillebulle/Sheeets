"""A file of several printed parts read as the parts it holds.  The reader is
a stand-in: what is held down is which pages it is given and what becomes of
its answers."""

import json
import xml.etree.ElementTree as ET

import pymupdf
import pytest

from sheeets import printed_parts, several_parts
from sheeets.transcribe import Doubt, PageRead, TranscribeResult

PAGE = pymupdf.Rect(0, 0, 595, 842)


def staves(page, top, count, left=50, right=545, space=6.0):
    for k in range(count):
        for line in range(5):
            y = top + 60 * k + space * line
            page.draw_line((left, y), (right, y), width=0.6)
        for x in (left, (left + right) / 2, right):
            page.draw_line((x, top + 60 * k), (x, top + 60 * k + 4 * space), width=0.8)


def words(page, x, y, text, size):
    page.insert_text((x, y), text, fontsize=size, fontname="tiro")


def title_page(document, name):
    page = document.new_page(width=PAGE.width, height=PAGE.height)
    words(page, 210, 70, "The Glass Harbour", 24)
    words(page, 460, 105, "Anna Example", 11)
    words(page, 50, 80, name, 13)
    staves(page, 180, 8)
    return page


def next_page(document, name):
    page = document.new_page(width=PAGE.width, height=PAGE.height)
    words(page, 265, 50, name, 12)
    staves(page, 110, 8)
    return page


@pytest.fixture
def heads(monkeypatch):
    """What stands over the first staff, from the PDF's own text: finding the
    staff takes seconds a page, and one test does it."""
    def head(source, index, dpi=300.0):
        page = source._doc[index]
        first = min((d["rect"].y0 for d in page.get_drawings() if len(d["items"]) == 1
                     and d["rect"].height < 1), default=180)
        left = min(d["rect"].x0 for d in page.get_drawings() if len(d["items"]) == 1
                   and d["rect"].height < 1)
        lines = []
        for block in page.get_text("dict")["blocks"]:
            for row in block.get("lines", []):
                span, box = row["spans"][0], row["bbox"]
                lines.append(printed_parts.Line(span["text"], span["size"] / 12, box[0] / page.rect.width,
                                                box[2] / page.rect.width, (first - box[3]) / 6))
        return printed_parts.Head(index, tuple(lines), left / page.rect.width)
    monkeypatch.setattr(several_parts, "head_of", head)


@pytest.fixture
def book(tmp_path, heads):
    document = pymupdf.open()
    title_page(document, "Timpani")
    next_page(document, "Timpani")
    title_page(document, "Percussion 1")
    document.save(tmp_path / "book.pdf")
    return tmp_path / "book.pdf"


def music(bars, name="Part 1", divisions=2):
    root = ET.Element("score-partwise", version="4.0")
    entry = ET.SubElement(ET.SubElement(root, "part-list"), "score-part", id="P1")
    ET.SubElement(entry, "part-name").text = name
    ET.SubElement(entry, "score-instrument", id="P1-I1")
    part = ET.SubElement(root, "part", id="P1")
    for k in range(bars):
        measure = ET.SubElement(part, "measure", number=str(k + 1))
        if k == 0:
            attributes = ET.SubElement(measure, "attributes")
            ET.SubElement(attributes, "divisions").text = str(divisions)
            time = ET.SubElement(attributes, "time")
            ET.SubElement(time, "beats").text, ET.SubElement(time, "beat-type").text = "4", "4"
        note = ET.SubElement(measure, "note")
        ET.SubElement(note, "rest")
        ET.SubElement(note, "duration").text = str(4 * divisions)
        ET.SubElement(note, "instrument", id="P1-I1")
    return ET.ElementTree(root)


class Reader:
    """Two bars a page; notes what it was asked."""

    def __init__(self, fail=()):
        self.asked, self.fail = [], fail

    def __call__(self, source, out, workdir=None, pages=None, preview=True, progress=None, **more):
        self.asked.append((str(source), pages, str(workdir), more))
        if pages is not None and pages[0] in self.fail:
            raise RuntimeError("nothing read")
        pages = pages if pages is not None else range(pymupdf.open(source).page_count)
        spans = [PageRead(p + 1, 2 * k, 2, 1) for k, p in enumerate(pages)]
        tree = music(2 * len(spans), divisions=2 + len(self.asked))
        out.parent.mkdir(parents=True, exist_ok=True)
        tree.write(out)
        result = TranscribeResult(
            str(source), "stand-in", out, out.with_suffix(".doubts.json"), None, [{"id": "P1"}], 2 * len(spans),
            spans, [Doubt("bar", "too short", page=spans[-1].page, part="P1", measure=0)], [],
            compared=5, agreed=4, confirmed={("P1", 1)})
        result.report.write_text(json.dumps(result.as_dict()), encoding="utf-8")
        return result


def test_a_file_of_one_part_is_handed_on_as_it_came(tmp_path, heads):
    document = pymupdf.open()
    title_page(document, "Timpani")
    next_page(document, "Timpani")
    document.save(tmp_path / "one.pdf")
    reader = Reader()
    result = several_parts.read(tmp_path / "one.pdf", reader, tmp_path / "o.musicxml",
                                workdir=tmp_path / "w", preview=False, title="T")
    assert reader.asked == [(str(tmp_path / "one.pdf"), None, str(tmp_path / "w"), {"title": "T"})]
    assert "part" not in result.as_dict()["pages"][0] and "box" not in result.as_dict()["pages"][0]


def test_each_printed_part_is_read_on_its_own_and_they_stand_under_one_another(book, tmp_path):
    reader = Reader()
    result = several_parts.read(book, reader, tmp_path / "o.musicxml", workdir=tmp_path / "w",
                                preview=False)
    assert [pages for _s, pages, _w, _m in reader.asked] == [[0, 1], [2]]
    assert {w for _s, _p, w, _m in reader.asked} == {str(tmp_path / "w")}
    root = ET.parse(result.musicxml).getroot()
    assert [e.findtext("part-name") for e in root.iter("score-part")] == ["Timpani", "Percussion 1"]
    assert [p.get("id") for p in root.findall("part")] == ["P1", "P2"]
    assert [len(p.findall("measure")) for p in root.findall("part")] == [4, 4]
    second = root.findall("part")[1]
    assert {i.get("id") for i in second.iter("instrument")} == {"P2-I1"}
    # one divisions for the file, no length changed
    assert {d.text for d in root.iter("divisions")} == {"12"}
    assert {d.text for d in root.iter("duration")} == {"48"}
    sidecar = json.loads(result.report.read_text(encoding="utf-8"))
    assert [(s["page"], s["part"], s["first_measure"]) for s in sidecar["pages"]] == \
        [(1, "P1", 0), (2, "P1", 2), (3, "P2", 0)]
    kinds = [(d["kind"], d["part"], d["page"]) for d in sidecar["doubts"]]
    assert kinds == [("several-parts", None, 1), ("bar", "P1", 2), ("bar", "P2", 3), ("bar-count", "P2", 3)]
    said = sidecar["doubts"][0]
    assert "Timpani (pages 1 to 2, 4 bars); Percussion 1 (page 3, 2 bars)" in said["detail"]
    assert "filled with empty bars" in said["detail"] and said["resolved"]
    assert sidecar["readings"]["bars_compared"] == 10
    assert result.confirmed == {("P1", 1), ("P2", 1)}


def test_a_part_that_is_not_read_does_not_cost_the_others(book, tmp_path):
    result = several_parts.read(book, Reader(fail=(0,)), tmp_path / "o.musicxml",
                                workdir=tmp_path / "w", preview=False)
    assert result.measures == 2 and len(result.parts) == 1
    failed = [d for d in result.doubts if d.kind == "page-failed"]
    assert len(failed) == 1 and "Timpani on pages 1 to 2" in failed[0].detail
    with pytest.raises(RuntimeError):
        several_parts.read(book, Reader(fail=(0, 2)), tmp_path / "p.musicxml",
                           workdir=tmp_path / "x", preview=False)


def card(page, top, name):
    page.draw_rect(pymupdf.Rect(40, top, 555, top + 380), width=1.2)
    words(page, 230, top + 40, "Glass Harbour", 20)
    words(page, 60, top + 45, name, 12)
    staves(page, top + 90, 4, left=60, right=535)


def test_a_card_printed_twice_is_in_the_reading_once(tmp_path, heads):
    """The owner, 2027-01-01: "just when it's actually split"."""
    document = pymupdf.open()
    for name in ("Snare Drum", "Bass Drum"):
        page = document.new_page(width=PAGE.width, height=PAGE.height)
        card(page, 25, name)
        card(page, 435, name)
    document.save(tmp_path / "cards.pdf")
    reader = Reader()
    result = several_parts.read(tmp_path / "cards.pdf", reader, tmp_path / "o.musicxml",
                                workdir=tmp_path / "w", preview=False, thorough=True)
    assert [p["name"] for p in result.parts] == ["Snare Drum", "Bass Drum"]
    cut = [d for d in result.doubts if d.kind == "sheet-cut"]
    assert [(d.page, d.resolved) for d in cut] == [(1, "the copy left out"), (2, "the copy left out")]
    assert all("it is in the reading once" in d.detail for d in cut)
    # the other print is read too, without the slow second engine
    assert [(pages, more["thorough"]) for _s, pages, _w, more in reader.asked] == [
        ([0], True), ([1], False), ([2], True), ([3], False)]
    spans = result.as_dict()["pages"]
    assert [(s["page"], s["part"]) for s in spans] == [(1, "P1"), (2, "P2")]
    assert spans[0]["box"][3] < 0.55
    assert result.source == str(tmp_path / "cards.pdf")


def test_two_copies_of_a_part_of_two_sheets_are_one_part_of_two_pages(tmp_path, heads):
    document = pymupdf.open()
    page = document.new_page(width=PAGE.width, height=PAGE.height)
    card(page, 25, "Snare Drum"), card(page, 435, "Snare Drum")
    page = document.new_page(width=PAGE.width, height=PAGE.height)
    for top in (25, 435):                       # the second page: the name alone, small
        page.draw_rect(pymupdf.Rect(40, top, 555, top + 380), width=1.2)
        words(page, 265, top + 30, "Snare Drum", 11)
        staves(page, top + 90, 3, left=60, right=535)
    document.save(tmp_path / "cards.pdf")
    reader = Reader()
    result = several_parts.read(tmp_path / "cards.pdf", reader, tmp_path / "o.musicxml",
                                workdir=tmp_path / "w", preview=False)
    assert [pages for _s, pages, _w, _m in reader.asked] == [[0, 2], [1, 3]]
    assert len(result.parts) == 1


def test_two_cards_of_one_name_and_other_music_stay_two_parts(tmp_path, heads):
    document = pymupdf.open()
    page = document.new_page(width=PAGE.width, height=PAGE.height)
    card(page, 25, "Snare Drum"), card(page, 435, "Snare Drum")
    page.draw_circle((300, 560), 3, fill=(0, 0, 0))             # a note the first does not have
    document.save(tmp_path / "cards.pdf")
    reader = Reader()
    result = several_parts.read(tmp_path / "cards.pdf", reader, tmp_path / "o.musicxml",
                                workdir=tmp_path / "w", preview=False)
    assert [pages for _s, pages, _w, _m in reader.asked] == [[0], [1]]
    assert [p["name"] for p in result.parts] == ["Snare Drum", "Snare Drum (2)"]
    (cut,) = [d for d in result.doubts if d.kind == "sheet-cut"]
    assert "'Snare Drum' stands on more than one of them" in cut.detail


def test_looking_first_never_stops_a_reading(tmp_path, monkeypatch, book):
    monkeypatch.setattr(several_parts, "look", lambda *a, **k: 1 / 0)
    reader = Reader()
    several_parts.read(book, reader, tmp_path / "o.musicxml", workdir=tmp_path / "w", preview=False)
    assert reader.asked[0][1] is None


def test_a_pages_head_is_what_stands_over_its_first_staff(tmp_path):
    from sheeets.sources import open_source

    document = pymupdf.open()
    title_page(document, "Percussion 1")
    document.save(tmp_path / "one.pdf")
    head = several_parts.head_of(open_source(tmp_path / "one.pdf"), 0)
    assert head.systems >= 3 and abs(head.margin - 50 / 595) < 0.01
    assert printed_parts.names_of(head) == ["Percussion 1"]
    title, size = printed_parts.title_of(head)
    assert title == "The Glass Harbour" and size > 1.55


def test_a_page_of_two_line_drum_staves_has_a_head_too(tmp_path):
    # Nothing here knows a staff of two lines, so the page had no staff, its
    # heading was not read, and a third player's part went on the second's.
    from sheeets.sources import open_source

    document = pymupdf.open()
    page = document.new_page(width=PAGE.width, height=PAGE.height)
    words(page, 210, 70, "The Glass Harbour", 24)
    words(page, 460, 105, "Anna Example", 11)
    words(page, 50, 80, "Percussion 3", 13)
    for y in range(180, 700, 90):
        for line in (y - 4.3, y + 4.3):
            page.draw_line((50, line), (545, line), width=0.5)
        for x in (57, 61):                              # the clef's two bars
            page.draw_rect(pymupdf.Rect(x, y - 4.3, x + 2, y + 4.3), color=None, fill=(0, 0, 0))
        for x in range(100, 540, 60):
            page.draw_oval(pymupdf.Rect(x, y + 2, x + 6, y + 6.5), fill=(0, 0, 0))
    document.save(tmp_path / "two.pdf")
    head = several_parts.head_of(open_source(tmp_path / "two.pdf"), 0)
    assert head.systems == 6
    assert printed_parts.names_of(head) == ["Percussion 3"]
    assert printed_parts.title_of(head)[0] == "The Glass Harbour"


@pytest.mark.parametrize("second, names", [
    ("The Glass Harhour", ["Timpani", "Xylophone"]),        # one title, a letter misread
    ("Winter Roads", ["The Glass Harbour: Timpani", "Winter Roads: Xylophone"])])
def test_a_title_read_a_letter_apart_is_not_another_piece(tmp_path, second, names):
    # every part of one file was called by the piece's title and not by its player
    read = []
    for at, (title, name) in enumerate([("The Glass Harbour", "Timpani"), (second, "Xylophone")]):
        out = tmp_path / f"{at}.musicxml"
        music(2).write(out)
        read.append((printed_parts.Part([at], [name], title, 2.0),
                     TranscribeResult("s", "stand-in", out, out.with_suffix(".json"), None,
                                      [{"id": "P1"}], 2, [PageRead(at + 1, 0, 2, 1)], [], [])))
    tree, *_rest = several_parts.under_one_another(read)
    assert [e.findtext("part-name") for e in tree.getroot().iter("score-part")] == names


def test_a_part_whose_first_page_is_not_here_begins_at_the_bar_it_prints(tmp_path, heads, monkeypatch):
    """A loose page 3 of Percussion 2 under the whole of Percussion 1
    (2027-01-01): it was numbered from 1 and stood against the other's bar 1."""
    document = pymupdf.open()
    title_page(document, "Percussion 1")
    next_page(document, "Percussion 1")
    next_page(document, "Percussion 2")
    document.save(tmp_path / "book.pdf")
    monkeypatch.setattr(several_parts, "begins_at", lambda source, part: (4, False))
    reader = Reader()
    result = several_parts.read(tmp_path / "book.pdf", reader, tmp_path / "o.musicxml",
                                workdir=tmp_path / "w", preview=False)
    one, two = ET.parse(result.musicxml).getroot().findall("part")
    numbers = [m.get("number") for m in two.findall("measure")]
    assert numbers == ["1", "2", "3", "4", "5"] and [m.get("number") for m in one.findall("measure")] == numbers
    filled = [[k for k, m in enumerate(p.findall("measure"))
               if (m.get("id") or "").startswith("filled-")] for p in (one, two)]
    assert filled == [[4], [0, 1, 2]]
    assert two.find("measure").findtext("attributes/divisions") == "12"
    assert [{k: p[k] for k in ("parts", "pages", "first", "bars", "number")} for p in result.printed_parts] == [
        {"parts": ["P1"], "pages": [1, 2], "first": 0, "bars": 4, "number": 1},
        {"parts": ["P2"], "pages": [3], "first": 3, "bars": 2, "number": 4}]
    assert json.loads(result.report.read_text())["printed_parts"] == result.printed_parts
    (field,) = ET.parse(result.musicxml).getroot().findall("identification/miscellaneous/miscellaneous-field")
    assert field.get("name") == "sheeets-printed-parts" and json.loads(field.text) == [
        {"parts": ["P1"], "title": "The Glass Harbour", "number": 1}, {"parts": ["P2"], "title": "", "number": 4}]
    later = [d for d in result.doubts if d.kind == "part-begins-later"]
    assert [(d.part, d.measure, d.number, d.resolved) for d in later] == [("P2", 3, "4", "")]
    (said,) = [d for d in result.doubts if d.kind == "bar" and d.part == "P2"]
    assert said.measure == 3 and [s.first_measure for s in result.pages] == [0, 2, 3]
    assert ("P2", 4) in result.confirmed


def test_a_next_tune_s_numbers_are_the_page_s_whatever_bar_the_part_begins_at():
    """A part that begins at bar 60 and has a second tune: the tune's bar 1 would have been bar 60 again (2027-01-01)."""
    part = ET.Element("part")
    for number in ("1", "2", "3", "1", "2"):
        ET.SubElement(part, "measure", number=number)
    assert several_parts._begins_again(part) == 3
    for measure in part[3:]:
        part.remove(measure)
    assert several_parts._begins_again(part) == 3


def test_a_titled_part_is_read_as_one_that_begins_at_its_bar_1(tmp_path, heads, book):
    reader = Reader()
    several_parts.read(book, reader, tmp_path / "o.musicxml", workdir=tmp_path / "w", preview=False)
    assert [more for *_rest, more in reader.asked] == [{}, {"opens": True}]


def test_a_doubt_of_one_part_that_names_none_is_that_parts():
    """The list of its titles and names: taken out of a book of 55 as a piece
    of its own, a part would otherwise be handed all 55 of them."""
    doubt = several_parts.Doubt("text", "the titles and names read")
    assert several_parts._moved(doubt, {"P1": "P7", "P2": "P8"}, 0, 0).part == "P7"


def _lengths(*parts):
    from sheeets.printed_parts import Part
    from sheeets.transcribe import TranscribeResult

    read = [(Part([k], [name], title), TranscribeResult("", "", "", "", None, [], bars, [], [], []))
            for k, (name, title, bars) in enumerate(parts)]
    return several_parts.length_doubts(read, [bars for _n, _t, bars in parts], [None] * len(parts),
                                       [f"P{k + 1}" for k in range(len(parts))])


def test_parts_of_one_movement_that_end_at_different_bars_are_said():
    found = _lengths(("One", "Morning", 73), ("Two", "Morning", 86), ("Three", "Morning", 84), ("Four", "Morning", 84),
                     ("Five", "Evening", 12))
    assert [d.part for d in found] == ["P1", "P3", "P4"] and not any(d.resolved for d in found)
    found = _lengths(("One", "Morning", 84), ("Two", "Morning", 84), ("Three", "Morning", 86))
    assert [d.part for d in found] == ["P3"]
    assert _lengths(("One", "Morning", 84), ("Two", "Morning", 84), ("Four", "Evening", 12)) == []


def test_a_count_of_barlines_is_answered_where_every_part_is_equally_long():
    """"About 5 bars of this page may be missing" stood on a part as long as its two neighbours."""
    from sheeets.printed_parts import Part
    from sheeets.transcribe import TranscribeResult

    def left(*bars, more=()):
        read = [(Part([k], [str(k)], "Morning"), TranscribeResult("", "", "", "", None, [], n, [], [], []))
                for k, n in enumerate(bars)]
        said = [several_parts.Doubt("missing-bars", "about 5 bars of this page may be missing", page=2, part="P2"), *more]
        several_parts.settle_lengths(read, bars, [None] * len(bars), ["P1", "P2", "P3"], said)
        return said[0].resolved

    assert left(55, 55, 55) == several_parts.EQUALLY_LONG
    assert left(55, 50, 55) == "" and left(55) == ""
    assert left(55, 55, 55, more=[several_parts.Doubt("bar-count", "2 bars missing", part="P2")]) == ""
