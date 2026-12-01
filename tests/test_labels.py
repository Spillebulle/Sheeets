"""Where every note is, from the SVG LilyPond writes with `tools/lytags.ily`.

No LilyPond here: each test writes the few tagged groups it needs, shaped the
way LilyPond 2.24 writes them (a `<g>` with `data-` attributes round a
translated glyph path whose own transform flips and scales it).
"""
from pathlib import Path
from xml.etree import ElementTree as ET

import labels
import percussion_parts

HEAD = ("M218 136c55 0 108 -28 108 -89c0 -71 -55 -121 -102 -149c-35 -21 -75 -34 -116 -34"
        "c-55 0 -108 28 -108 89c0 71 55 121 102 149c35 21 75 34 116 34z")


def _g(name: str, x: float, y: float, inner: str, **tags) -> str:
    base = {"n": name, "ctx": "Voice:PartPOneVoiceOne", "mom": "0", "gr": "0", "mp": "0", "bar": "1"}
    attrs = " ".join(f'data-{k}="{v}"' for k, v in {**base, **tags}.items())
    return f'<g {attrs}><g transform="translate({x}, {y})">{inner}</g></g>'


def _head(x, y, **tags):
    base = {"log": "2", "dots": "0", "scale": "1", "pitch": "0 0 0", "pos": "0", "style": ""}
    return _g("NoteHead", x, y, f'<path transform="scale(0.0040, -0.0040)" d="{HEAD}"/>', **{**base, **tags})


def _staff(x0, x1, top, lines=5):
    rows = "".join(f'<line stroke-width="0.1" x1="{x0}" y1="{top + i}" x2="{x1}" y2="{top + i}"/>'
                   for i in range(lines))
    return ('<g data-n="StaffSymbol" data-ctx="Staff:" data-mom="0" data-gr="0" data-mp="0" data-bar="1" '
            f'data-lines="{lines}">{rows}</g>')


def _bar(x, top, height=4.0):
    return _g("BarLine", x, top, f'<rect x="0" y="0" width="0.2" height="{height}"/>', ctx="Staff:")


def _page(tmp_path: Path, *groups: str) -> Path:
    svg = tmp_path / "page.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50">' + "".join(groups) + "</svg>",
                   encoding="utf-8")
    return svg


def _of(page: dict, kind: str) -> list[dict]:
    return [e for e in page["elements"] if e["type"] == kind]


def test_a_path_s_box_follows_relative_and_absolute_commands():
    """LilyPond's glyph outlines are written with relative curves (`c`, `l`)
    after one absolute move; reading the numbers as absolute would put every
    notehead's box at the origin."""
    points = labels.path_points("M10 10l5 0c0 5 5 5 5 10z")
    assert points[0] == (10.0, 10.0) and points[1] == (15.0, 10.0)
    assert points[-1] == (20.0, 20.0)
    assert labels.path_points("M0 0H4V-3h1v1")[-1] == (5.0, -2.0)


def test_a_notehead_is_boxed_where_it_is_printed_and_says_what_it_is(tmp_path):
    """The glyph's own transform turns it over (y up in the font, down on the
    page) and scales it; the group's translation places it.  On an engraved
    drum-kit part the boxes so made lay on the PDF's noteheads to the pixel
    (looked at, 2026-11-30)."""
    svg = _page(tmp_path, _staff(10, 90, 10), _bar(50, 10), _bar(89.8, 10),
                _head(20, 12, pos="0", log="3", dots="1", mp="1/4"),
                _head(60, 14, pos="-4", log="2", scale="2/3", mp="0", mom="1"))
    first, second = sorted(_of(labels.page_labels(svg, 1000, 500, "piece"), "note"), key=lambda e: e["bbox"][0])
    assert first["subtype"] == "eighth" and first["src"]["dots"] == 1 and first["src"]["onset"] == "1"
    assert abs(first["bbox"][0] - 200) < 1 and abs(first["bbox"][1] + first["bbox"][3] / 2 - 120) < 3
    assert second["staff_position"] == -4 and second["src"]["tm"] == "3/2"
    assert first["src"]["mi"] == 0 and second["src"]["mi"] == 1      # either side of the barline


def test_a_bar_runs_from_the_staff_s_edge_or_a_barline_to_the_next_barline(tmp_path):
    """Copisteria's detector boxes a bar as the staff's height between two
    barlines, and the first bar of a line from the staff's left edge, clef
    and all (its cached detections of an engraved page: first bars begin
    within 2 px of the staff's edge)."""
    svg = _page(tmp_path, _staff(10, 90, 10), _bar(50, 10), _bar(89.8, 10), _head(20, 12), _head(60, 12))
    bars = _of(labels.page_labels(svg, 1000, 500, "piece"), "measure")
    assert len(bars) == 2
    assert abs(bars[0]["bbox"][0] - 100) < 1 and abs(bars[0]["bbox"][0] + bars[0]["bbox"][2] - 500) < 1
    assert abs(bars[0]["bbox"][3] - 40) < 2


def test_a_start_repeat_after_the_clef_does_not_make_a_bar_of_the_clef(tmp_path):
    svg = _page(tmp_path, _staff(10, 90, 10), _bar(16, 10), _bar(50, 10), _bar(89.8, 10),
                _head(20, 12), _head(60, 12))
    bars = _of(labels.page_labels(svg, 1000, 500, "piece"), "measure")
    assert len(bars) == 2 and abs(bars[0]["bbox"][0] - 100) < 1


def test_a_sextuplet_is_told_from_a_triplet_by_the_figure_that_began_it(tmp_path):
    """LilyPond scales a note's length by 2/3 under a 3 and under a 6 alike.
    The figure's own event says which was printed, and the reader's tuplet
    head has a class for each."""
    figure = _g("TupletNumber", 20, 8, '<rect x="0" y="0" width="1" height="1"/>', tup="6/4", mom="0")
    svg = _page(tmp_path, _staff(10, 90, 10), _bar(89.8, 10), figure,
                _head(20, 12, scale="2/3", log="4"), _head(30, 12, scale="2/3", log="4", mom="1/24"))
    notes = _of(labels.page_labels(svg, 1000, 500, "piece"), "note")
    assert {e["src"]["tm"] for e in notes} == {"6/4"}


def test_voices_are_numbered_among_those_that_sound_in_the_bar(tmp_path):
    """The detector's voice slot is a rank on the staff in that bar, not the
    file's voice number: on an engraved drum-kit part the reader's slots
    agreed with this numbering on 0.999 of 2,716 notes."""
    svg = _page(tmp_path, _staff(10, 90, 10), _bar(50, 10), _bar(89.8, 10),
                _head(20, 12, ctx="Voice:PartPOneVoiceOne"), _head(20, 14, ctx="Voice:PartPOneVoiceTwo"),
                _head(60, 14, ctx="Voice:PartPOneVoiceTwo", mom="1"))
    notes = sorted(_of(labels.page_labels(svg, 1000, 500, "piece"), "note"),
                   key=lambda e: (e["bbox"][0], e["bbox"][1]))
    assert [e["voice_slot"] for e in notes] == [1, 2, 1]


def test_a_one_line_staff_s_bar_is_boxed_two_spaces_either_side_of_the_line(tmp_path):
    """A one-line page is read with four lines drawn round the line, a head
    apart (`render` `oneline`); the bar's box is that drawn staff."""
    svg = _page(tmp_path, _staff(10, 90, 12, lines=1), _bar(89.8, 10), _head(20, 12), _head(40, 12))
    page = labels.page_labels(svg, 1000, 500, "piece")
    bar = _of(page, "measure")[0]
    assert len(page["staves"][0]["lines"]) == 1
    assert bar["bbox"][1] < 120 - 15 and bar["bbox"][1] + bar["bbox"][3] > 120 + 15


SCORE = """<score-partwise><part-list>
<score-part id="P1"><part-name>Flute</part-name></score-part>
<score-part id="P2"><part-name>Snare Drum</part-name></score-part></part-list>
<part id="P1"><measure number="1"><note><pitch><step>C</step><octave>5</octave></pitch>
<type>whole</type></note></measure></part>
<part id="P2">BARS</part></score-partwise>"""
NOTE = ("<note><unpitched><display-step>C</display-step><display-octave>5</display-octave></unpitched>"
        "<type>TYPE</type></note>")


def _bars(pattern: str, count: int) -> str:
    notes = "".join(NOTE.replace("TYPE", t) for t in pattern.split())
    return "".join(f'<measure number="{n}">{notes}</measure>' for n in range(count))


def test_a_percussion_part_is_lifted_out_of_a_score_whole():
    root = ET.fromstring(SCORE.replace("BARS", _bars("quarter quarter eighth eighth quarter", 3)))
    part = percussion_parts.one_part(root, "snare")
    assert [p.get("id") for p in part.findall("part")] == ["P2"]
    assert [p.get("id") for p in part.find("part-list")] == ["P2"]
    assert percussion_parts.count_notes(part) == 15
    assert percussion_parts.one_part(ET.fromstring(SCORE.replace("BARS", "")), "timpani") is None


def test_one_piece_under_two_names_is_told_by_the_bars_they_share():
    """PDMX holds a piece more than once under different ids (a held-out
    snare piece of 2026-11-14 read to the note like a tuning piece).  A piece
    to learn from must not be a piece to be judged on, so two files are the
    same music when the smaller's bars of four notes or more are mostly the
    other's; a bar everybody writes (four quarters) is one bar against a
    piece."""
    patterns = ["quarter quarter eighth eighth quarter", "eighth eighth eighth eighth half",
                "16th 16th 16th 16th quarter half", "quarter eighth eighth quarter quarter",
                "half eighth eighth eighth eighth", "quarter quarter quarter quarter"]
    a = percussion_parts.marks(ET.fromstring(SCORE.replace("BARS", "".join(_bars(p, 1) for p in patterns))))
    b = set(list(a)[:5])
    c = percussion_parts.marks(ET.fromstring(SCORE.replace("BARS", _bars("quarter quarter quarter quarter", 9))))
    assert percussion_parts.same_music(a, b) == 1.0
    assert percussion_parts.same_music(a, c) == 0.0      # one telling bar is too few to say
