"""Where lines begin: line starts kept clear of multi-bar rests (`breaks`)."""

import re
from xml.etree import ElementTree as ET

from sheeets import breaks
from sheeets.server import desk, viewer

REST = "<note><rest measure='yes'/><duration>4</duration><voice>1</voice></note>"
NOTE = ("<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration><voice>1</voice>"
        "<type>quarter</type></note>")


def part(bars: int, lines: set[int], rests: dict[int, int] | None = None, played: set[int] = frozenset()) -> str:
    """One part of `bars` bars of 4/4, a line beginning at each of `lines`,
    the bars in `played` holding four quarters and the rest silent; `rests`
    joins bars into multi-bar rests (first bar: bars)."""
    rests = rests or {}
    out = []
    for k in range(bars):
        head = "<print new-system='yes'/>" if k in lines else ""
        attrs = "<divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>" if k == 0 else ""
        if k in rests:
            attrs += f"<measure-style><multiple-rest>{rests[k]}</multiple-rest></measure-style>"
        body = NOTE * 4 if k in played else REST
        out.append(f"<measure number='{k + 1}'>{head}" + (f"<attributes>{attrs}</attributes>" if attrs else "")
                   + body + "</measure>")
    return ("<score-partwise version='4.0'><part-list><score-part id='P1'><part-name>Perc.</part-name>"
            "</score-part></part-list><part id='P1'>" + "".join(out) + "</part></score-partwise>")


def starts_of(root: ET.Element) -> list[int]:
    return [k for k, m in enumerate(root.find("part").findall("measure"))
            if any(breaks.breaking(n) for n in m.findall("print"))]


def test_a_line_start_inside_a_joined_rest_moves_to_the_nearer_end_of_it():
    """Lines of six bars, bars 4 to 9 joined: the start at bar 6 was inside
    the rest and the two lines ran together.  It goes to the rest's first bar,
    which leaves the lines nearer the widths they had."""
    root = ET.fromstring(part(18, {6, 12}, {3: 6}))
    assert breaks.off_rests(root)
    assert starts_of(root) == [3, 12]


def test_a_line_start_nearer_the_end_of_a_rest_goes_to_the_bar_after_it():
    root = ET.fromstring(part(18, {6, 12}, {1: 6}))
    assert breaks.off_rests(root)
    assert starts_of(root) == [7, 12]


def test_breaks_outside_every_rest_are_left_as_they_are():
    """What every unedited reading the owner has is: 167 of 169 pieces had
    no break inside a rest, and the drawing of the other two is unchanged."""
    music = part(18, {6, 12}, {1: 4, 13: 5})
    root = ET.fromstring(music)
    assert not breaks.off_rests(root)
    assert ET.tostring(root, encoding="unicode") == ET.tostring(ET.fromstring(music), encoding="unicode")


def test_a_line_left_with_one_rest_and_nothing_else_is_joined_by_the_line_after():
    """Lines of four single bars, the owner joining all of them into rests of
    four: with each start moved to its rest the page would be a line of one
    rest stretched across it after another."""
    root = ET.fromstring(part(24, {4, 8, 12, 16, 20}, {2: 4, 6: 4, 10: 4, 14: 4, 18: 4}))
    breaks.off_rests(root)
    starts = starts_of(root)
    runs = {2, 6, 10, 14, 18}
    lines = list(zip([0, *starts], [*starts, 24]))
    drawn = [sum(1 for k in range(a, b) if k in runs or not any(r < k < r + 4 for r in runs)) for a, b in lines]
    assert all(n > 1 for n in drawn), (starts, drawn)


def test_a_rest_running_to_the_end_of_the_piece_takes_the_break_to_its_first_bar():
    root = ET.fromstring(part(12, {10}, {8: 4}))
    breaks.off_rests(root)
    assert starts_of(root) == [8]


def _lines(svg: str) -> list[list[int]]:
    """The file's bars (`m-0-N`) on each line of a drawn page."""
    cuts = [m.start() for m in re.finditer(r'<g [^>]*class="system"', svg)] + [len(svg)]
    return [sorted({int(x) for x in re.findall(r'id="m-0-(\d+)"', svg[a:b])}) for a, b in zip(cuts, cuts[1:])]


class Shelf:
    """A version with bars of notes and of rest, and the lines it was drawn
    with: what the editor opens on."""
    id = "v1"

    def __init__(self, music: str, how: viewer.Print) -> None:
        self.music, tree = music, ET.ElementTree(ET.fromstring(music))
        self._index = viewer.index_of(how.pages(tree, ""), tree)

    def source(self):
        return ET.ElementTree(ET.fromstring(self.music))

    def spans(self):
        return []

    def index(self, how):
        return self._index

    def page(self, how, page):
        return None

    def title(self):
        return ""


def test_rests_joined_in_the_editor_leave_its_lines_apart():
    """The owner's report (2026-12-11): joining empty bars into rests made a
    line of the editor's page hold the bars of three, squeezed narrow, because
    its line starts were inside the joined rests.  A bar of notes every eight
    bars, lines beginning halfway between, then the empty bars joined."""
    played = {0, 8, 16, 24, 32, 40}
    music = part(44, {4, 12, 20, 28, 36}, None, played)
    how = viewer.Print.of("page")
    shelf, work = Shelf(music, how), desk.Desk()
    work.preview(shelf, [], page=1)
    ops = [{"op": "multi-rest", "measure": a + 1, "to_measure": a + 7} for a in (0, 8, 16, 24, 32)]
    after = _lines(work.preview(shelf, ops, page=1)["svg"])
    # No line runs into the next: each holds one or two of the bars of notes.
    assert max(sum(1 for k in line if k in played) for line in after) <= 2, after
