"""Copisteria's own reading of the page, held against the file it wrote.

No engine here: the MusicXML and the `.reading.json` are built in each test,
shaped the way Copisteria writes them.
"""

from pathlib import Path
from xml.etree import ElementTree as ET

from sheeets import witness
from sheeets.transcribe import PageRead


def _n(value="quarter", dots=0, tuplet=None, rest=False, staff=None, chord=False):
    """A note as Copisteria writes one: a type, its dots, and a tuplet's ratio."""
    return ("<note>" + ("<chord/>" if chord else "")
            + ("<rest/>" if rest else "<pitch><step>C</step><octave>5</octave></pitch>")
            + "<duration>1</duration><voice>1</voice>"
            + f"<type>{value}</type>" + "<dot/>" * dots
            + (f"<time-modification><actual-notes>{tuplet}</actual-notes>"
               f"<normal-notes>2</normal-notes></time-modification>" if tuplet else "")
            + (f"<staff>{staff}</staff>" if staff else "") + "</note>")


def _score(*parts, staves=1):
    body = []
    for n, measures in enumerate(parts, start=1):
        inner = []
        for i, m in enumerate(measures):
            head = ("<attributes><divisions>2</divisions>"
                    + (f"<staves>{staves}</staves>" if staves > 1 else "")
                    + "</attributes>") if i == 0 else ""
            inner.append(f'<measure number="{i + 1}">{head}{m}</measure>')
        body.append(f'<part id="P{n}">{"".join(inner)}</part>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list>'
        + "".join(f'<score-part id="P{n}"><part-name>P{n}</part-name></score-part>'
                  for n in range(1, len(parts) + 1))
        + "</part-list>" + "".join(body) + "</score-partwise>"))


def _note(value="quarter", dots=0, real=1.0, det=1.0, read_as=None):
    """A note token: what the detector said (`det`), what the reading made of
    it (`read_as`), and how sure the reading is that it is there at all."""
    return {"real": {"det": det, "p": real},
            "cls": {"v": f"note_{read_as or value}", "p": 1.0, "det": f"note_{value}"},
            "dots": {"v": dots, "p": 1.0}, "pos": {"v": 0, "p": 1.0}, "onset_p": 1.0}


def _mark(cls, det=1.0, real=1.0):
    return {"real": {"det": det, "p": real}, "cls": {"v": cls, "p": 1.0, "det": cls}}


def _reading(*lines, staves=None, systems=None):
    """Each line a list of bars, each bar a list of tokens.  Measure tokens come
    first in each bar, in Copisteria's order (system, staff, bar), with the
    clef head read on the first bar of every line."""
    tokens, i = {}, 0
    for bars in lines:
        for b, bar in enumerate(bars):
            tokens[str(i)] = {"cls": {"v": "measure", "p": 1.0},
                              "clef": {"v": "G2" if b == 0 else None}}
            i += 1
            for token in bar:
                tokens[str(i)] = token
                i += 1
    return {"tokens": tokens, "staves": len(lines) if staves is None else staves,
            "systems": len(lines) if systems is None else systems}


def _one_page(count):
    return [PageRead(page=1, first_measure=0, measures=count, parts=1)]


FOUR = _n() * 4


def test_a_tuplet_bracket_copisteria_saw_and_set_aside_is_a_doubt():
    """Its detector saw a tuplet bracket (a `tuplet_N` box at 0.5 or more) and
    its reading judged it not there (`real` under 0.5).  Measured against the
    answer keys of 44 engraved percussion pieces read clean and as a simulated
    photocopy, and 100 real piano systems (2026-11-11): 23 bars, all wrong,
    clean; 19 of 19 photocopy; 1 of 1 piano.  The bars are mostly tuplet bars
    with their rhythm read wrong, and a tuplet bar is wrong about 0.6 of the
    time, so the bracket set aside is what says which."""
    tree = _score([FOUR, _n("eighth", tuplet=3) * 3 + _n() * 3])
    reading = _reading([[_note()] * 4,
                        [_mark("tuplet_3", det=0.56, real=0.07), _mark("tupletNum")]
                        + [_note("eighth")] * 3 + [_note()] * 3])
    found = witness.reading_doubts(tree, _one_page(2), {1: reading})
    assert [(d["kind"], d["page"], d["measure"], d["number"]) for d in found] == \
        [(witness.KIND, 1, 1, "2")]
    assert "tuplet" in found[0]["detail"] and "3" in found[0]["detail"]


def test_a_tuplet_bracket_kept_or_hardly_seen_is_not_a_doubt():
    tree = _score([_n("eighth", tuplet=3) * 3 + _n() * 3] * 2)
    bar = [_mark("tupletNum")] + [_note("eighth")] * 3 + [_note()] * 3
    reading = _reading([[_mark("tuplet_3", det=0.7, real=0.66)] + bar,
                        [_mark("tuplet_3", det=0.3, real=0.02)] + bar])
    assert witness.reading_doubts(tree, _one_page(2), {1: reading}) == []


def test_a_tuplet_written_where_no_tuplet_sign_was_seen_is_a_doubt():
    """The file has a tuplet in the bar and nothing in the bar was detected as
    a tuplet number or bracket, at any confidence.  Measured the same way:
    percussion 26 of 31 clean and 24 of 29 photocopy, piano 12 of 16, six
    quartet pages 12 of 18 -- where a tuplet bar is wrong 0.56, 0.62, 0.65
    and 0.60 of the time.  Real music leaves numbers off after the first few
    bars, so this one is the likeliest to be wrong on paper nobody keyed."""
    tree = _score([FOUR, _n("eighth", tuplet=3) * 3 + _n() * 3])
    reading = _reading([[_note()] * 4, [_note("eighth")] * 3 + [_note()] * 3])
    found = witness.reading_doubts(tree, _one_page(2), {1: reading})
    assert [d["measure"] for d in found] == [1]
    assert "no tuplet" in found[0]["detail"]
    assert found[0]["suggestions"] == []


def test_notes_read_that_the_file_does_not_write_are_a_doubt_with_what_was_read():
    """The values and dots of the notes Copisteria's reading kept, against the
    notes its file writes in the bar.  They differ where the writing dropped,
    split or re-valued a note the reading had.  Measured the same way:
    percussion 7 of 7 clean and 11 of 11 photocopy, piano 6 of 7, quartets
    14 of 14."""
    tree = _score([FOUR, _n("eighth") * 2 + _n() * 2])
    reading = _reading([[_note()] * 4,
                        [_note("eighth")] * 2 + [_note(), _note("quarter", dots=1)]])
    found = witness.reading_doubts(tree, _one_page(2), {1: reading})
    assert [d["measure"] for d in found] == [1]
    assert "dotted quarter" in found[0]["detail"]
    assert found[0]["suggestions"] == ["note values as read: 1 quarter, 1 dotted quarter, 2 eighth"]


def test_a_note_the_reading_set_aside_is_not_counted_as_read():
    tree = _score([FOUR])
    reading = _reading([[_note()] * 4 + [_note("eighth", real=0.2)]])
    assert witness.reading_doubts(tree, _one_page(1), {1: reading}) == []


def test_a_note_value_the_reading_changed_from_the_detector_is_not_a_doubt():
    """Rejected: where the detector said one value and the reading wrote
    another, 0.64 and 0.51 of bars were wrong on percussion, 0 of 2 on
    quartets, and one held-out half of the photocopies was 8 of 16."""
    tree = _score([FOUR])
    reading = _reading([[_note()] * 3 + [_note("eighth", read_as="quarter")]])
    assert witness.reading_doubts(tree, _one_page(1), {1: reading}) == []


def test_a_page_whose_reading_does_not_hold_the_file_s_bars_is_not_checked():
    """The file is not always Copisteria's page: a rest count set to what the
    page prints adds measures.  Bars are not lined up at a guess."""
    tree = _score([FOUR, _n("eighth") * 2 + _n() * 2, FOUR])
    reading = _reading([[_note()] * 4, [_note("eighth")] * 2 + [_note("half")]])
    assert witness.reading_doubts(tree, _one_page(3), {1: reading}) == []
    assert witness.reading_doubts(tree, _one_page(3), {}) == []


def _rest_of(bars):
    return (f"<attributes><measure-style><multiple-rest>{bars}</multiple-rest>"
            "</measure-style></attributes>" + _n("whole", rest=True))


def test_a_multi_bar_rest_written_as_its_measures_is_one_printed_bar():
    """MusicXML writes a rest of N bars as N measures, and the reading has one
    bar for it.  On the real Holy Night part that put 49 measures in the file
    against 31 bars in the reading of page 1, and no bar of the page could be
    checked; counted as the page prints them, the two are 31 and 31."""
    tree = _score([FOUR, _rest_of(3), _n("whole", rest=True), _n("whole", rest=True),
                   _n("eighth") * 2 + _n() * 2])
    reading = _reading([[_note()] * 4, [_mark("multiRest")],
                        [_note("eighth")] * 2 + [_note(), _note("half")]])
    found = witness.reading_doubts(tree, _one_page(5), {1: reading})
    assert [(d["measure"], d["number"]) for d in found] == [(4, "5")]


def test_a_lower_staff_s_bar_is_named_with_its_part_and_staff():
    """A piano system is two lines in the reading, one per staff; the second
    line's bars are the file's notes marked `<staff>2</staff>`."""
    upper, lower = _n(staff=1) * 4, _n("half", staff=2) * 2
    tree = _score([upper + lower, upper + _n("half", staff=2) + _n(staff=2)], staves=2)
    reading = _reading([[_note()] * 4, [_note()] * 4],
                       [[_note("half")] * 2, [_note("half")] * 2], systems=1)
    found = witness.reading_doubts(tree, _one_page(2), {1: reading})
    assert [(d["part"], d["staff"], d["measure"]) for d in found] == [("P1", 2, 1)]


def test_the_check_changes_nothing_in_the_file():
    tree = _score([FOUR, _n("eighth") * 2 + _n() * 2])
    before = ET.tostring(tree.getroot())
    reading = _reading([[_note()] * 4, [_note("whole")]])
    assert witness.reading_doubts(tree, _one_page(2), {1: reading})
    assert ET.tostring(tree.getroot()) == before


def test_readings_are_found_beside_copisteria_s_pages(tmp_path):
    import json

    (tmp_path / "page002.reading.json").write_text(json.dumps(_reading([[_note()]])))
    (tmp_path / "page003.reading.json").write_text("not json")
    spans = [PageRead(page=n, first_measure=n - 1, measures=1, parts=1) for n in (1, 2, 3)]
    assert list(witness.readings(tmp_path, spans)) == [2]


# ------------------------------------------------ inside the two-engine read


class _Writes:
    """A first engine that writes a page and, beside it, its reading."""

    name = "canned"

    def __init__(self, tree, reading):
        self.tree, self.reading = tree, reading

    def available(self):
        return True

    def recognize_page(self, image, out_dir):
        import json

        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"{image.stem}.musicxml"
        self.tree.write(path, encoding="UTF-8", xml_declaration=True)
        path.with_name(f"{image.stem}.reading.json").write_text(json.dumps(self.reading))
        return path


class _Fails(_Writes):
    def __init__(self):
        super().__init__(None, None)

    def recognize_page(self, image, out_dir):
        raise RuntimeError("the engine gave up")


def _scan(tmp_path):
    import numpy as np
    from PIL import Image

    folder = tmp_path / "scan"
    folder.mkdir()
    Image.fromarray(np.full((120, 90), 255, dtype="uint8")).save(folder / "a.png")
    return folder


def _read(tmp_path, second):
    from sheeets import two_engines

    tree = _score([FOUR, _n("eighth") * 2 + _n() * 2])
    reading = _reading([[_note()] * 4, [_note("eighth")] * 2 + [_note(), _note("half")]])
    return two_engines.read_with_two_engines(
        _scan(tmp_path), tmp_path / "out.musicxml", first=_Writes(tree, reading),
        second=second, readings=["plain"], workdir=tmp_path / "work", preview=False)


def test_a_page_the_second_engine_could_not_read_is_still_checked_against_the_reading(tmp_path):
    """Audiveris crashed on page 1 of a real percussion part: before this, no
    bar of that page carried a doubt however wrong it was."""
    result = _read(tmp_path, _Fails())
    listed = [d for d in result.doubts if d.kind == witness.KIND]
    assert [(d.page, d.measure, d.number) for d in listed] == [(1, 1, "2")]
    assert listed[0].suggestions == ["note values as read: 1 half, 1 quarter, 2 eighth"]


def test_a_reading_check_that_breaks_costs_a_warning_not_the_reading(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("no such token")
    monkeypatch.setattr(witness, "reading_doubts", broken)
    result = _read(tmp_path, _Fails())
    assert Path(result.musicxml).exists()
    assert any("no such token" in w for w in result.warnings)
