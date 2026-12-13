"""Where lines begin: line starts kept clear of multi-bar rests (`breaks`)."""

import re
from xml.etree import ElementTree as ET

from sheeets import breaks, edits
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


def _edited(music: str, *ops: dict) -> ET.ElementTree:
    tree = edits.begin(ET.ElementTree(ET.fromstring(music)))
    for op in ops:
        edits.apply(tree, op)
    return edits.finish(tree)


def test_a_new_line_is_a_print_of_its_own_and_the_same_again_takes_it_out():
    tree = _edited(part(12, set()), {"op": "break", "measure": 5, "kind": "line"})
    measure = tree.getroot().find("part").findall("measure")[5]
    assert breaks.chosen_at(measure) == "line"
    node = measure.find("print")
    assert node.get("new-system") == "yes" and node.get("id", "").startswith(breaks.CHOSEN)
    again = _edited(ET.tostring(tree.getroot(), encoding="unicode"), {"op": "break", "measure": 5, "kind": "line"})
    assert again.getroot().find("part").findall("measure")[5].find("print") is None


def test_a_chosen_break_takes_the_place_of_the_readings_own():
    tree = _edited(part(12, {5}), {"op": "break", "measure": 5, "kind": "page"})
    prints = tree.getroot().find("part").findall("measure")[5].findall("print")
    assert len(prints) == 1 and prints[0].get("new-page") == "yes" and breaks.chosen(prints[0])


def test_each_chosen_break_has_an_id_of_its_own():
    tree = _edited(part(12, set()), *({"op": "break", "measure": k, "kind": "line"} for k in (3, 6, 9)))
    ids = [n.get("id") for n in tree.getroot().iter("print")]
    assert len(ids) == 3 and len(set(ids)) == 3


def test_bars_kept_on_the_line_before_begin_a_line_after_them():
    """The owner's case: the first four bars of a page are to go back to the
    page before, to be joined with the six there into one rest."""
    tree = _edited(part(16, {4, 8, 12}), {"op": "break", "measure": 8, "to_measure": 11, "kind": "keep"})
    measures = tree.getroot().find("part").findall("measure")
    assert [breaks.chosen_at(m) for m in measures[8:13]] == ["keep"] * 4 + ["line"]
    assert not any(breaks.breaking(n) for m in measures[8:12] for n in m.findall("print"))


def test_a_break_is_refused_inside_a_multi_bar_rest_and_at_the_first_bar():
    music = part(16, set(), {4: 6})
    for op in ({"op": "break", "measure": 6, "kind": "line"}, {"op": "break", "measure": 0, "kind": "page"}):
        try:
            _edited(music, op)
        except edits.Refused:
            continue
        raise AssertionError(f"{op} was not refused")


def test_the_bars_model_says_which_break_was_chosen():
    tree = edits.begin(ET.ElementTree(ET.fromstring(part(12, set()))))
    edits.apply(tree, {"op": "break", "measure": 4, "kind": "page"})
    assert [b["break"] for b in edits.model(tree)][3:6] == [None, "page", None]


def test_a_chosen_new_page_begins_a_page_whatever_the_movements_are_set_to():
    tree = _edited(part(12, set()), {"op": "break", "measure": 7, "kind": "page"})
    for movements in viewer.MOVEMENTS:
        assert 7 in viewer.page_breaks(tree, [], movements)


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


ALL_PLAYED = set(range(40))


def _play_lines(tree: ET.ElementTree, how: viewer.Print) -> list[int]:
    """The first bar of every line of every page, as Play draws the file."""
    return [line[0] for svg in how.pages(tree, "") for line in _lines(svg) if line]


def test_a_chosen_line_is_kept_where_the_engraver_would_have_run_on():
    """A reading's break where its line would be short is dropped
    (`breaksSmartSb`); a person's never is."""
    how = viewer.Print.of("page")
    music = part(40, set(), None, ALL_PLAYED)
    plain = _play_lines(ET.ElementTree(ET.fromstring(music)), how)
    at = plain[1] + 1                              # one bar into the second line
    assert at not in plain
    with_reading = _play_lines(ET.ElementTree(ET.fromstring(part(40, {at}, None, ALL_PLAYED))), how)
    assert at not in with_reading                  # the reading's own: dropped
    chosen = _play_lines(_edited(music, {"op": "break", "measure": at, "kind": "line"}), how)
    assert at in chosen and plain[1] in chosen


def test_a_chosen_new_page_begins_a_page_in_play():
    how = viewer.Print.of("page")
    tree = _edited(part(40, set(), None, ALL_PLAYED), {"op": "break", "measure": 9, "kind": "page"})
    pages = how.pages(tree, "")
    assert len(pages) == 2 and _lines(pages[1])[0][0] == 9


def test_bars_kept_on_the_line_before_are_drawn_on_it():
    how = viewer.Print.of("page")
    music = part(40, set(), None, ALL_PLAYED)
    second = _play_lines(ET.ElementTree(ET.fromstring(music)), how)[1]
    tree = _edited(music, {"op": "break", "measure": second, "to_measure": second + 1, "kind": "keep"})
    lines = [line for svg in how.pages(tree, "") for line in _lines(svg)]
    assert lines[0][-1] == second + 1 and lines[1][0] == second + 2


def test_a_line_chosen_in_the_editor_begins_there_on_its_page():
    """The editor keeps the lines of the page it opened on; a chosen one is
    added to them, whichever way the page is drawn."""
    music = part(40, set(), None, ALL_PLAYED)
    for how in (viewer.Print.of("page"), viewer.Print.of("s2100x3350")):
        shelf, work = Shelf(music, how), desk.Desk()
        plain = [line[0] for line in _lines(work.preview(shelf, [], page=1, view={"profile": how.profile})["svg"])]
        at = plain[1] + 2
        ops = [{"op": "break", "measure": at, "kind": "line"}]
        lines = [line[0] for line in _lines(work.preview(shelf, ops, page=1, view={"profile": how.profile})["svg"])]
        assert at in lines and plain[1] in lines, (plain, lines)


def test_a_page_break_taken_out_shows_its_bar_on_the_page_that_now_holds_it():
    """The owner's report (2026-12-12, the web app): a page break taken out,
    and its bars were on "end of page 3 and start of page 4".  The page the
    bar began was drawn first, from that bar, and only the page before drawn
    after it said the page now began 36 bars later."""
    how = viewer.Print.of("page")
    music = part(160, set(), None, set(range(160)))
    plain = desk.Desk().preview(Shelf(music, how), [], page=1)["starts"]
    at = (plain[1] + plain[2]) // 2
    tree = ET.ElementTree(ET.fromstring(music))
    edits.apply(tree, {"op": "break", "kind": "page", "measure": at})
    shelf = Shelf(ET.tostring(tree.getroot(), encoding="unicode"), how)
    work = desk.Desk()
    for page in (1, 2, 3):
        work.preview(shelf, [], page=page)
    assert at in work.preview(shelf, [], page=1)["starts"]
    ops = [{"op": "break", "kind": "page", "measure": at}]
    got = work.preview(shelf, ops)
    shown = {k for line in _lines(got["svg"]) for k in line}
    assert at in shown and min(shown) < at, (got["page"], sorted(shown)[:3])
    after = work.preview(shelf, ops, page=got["page"] + 1)
    assert not shown & {k for line in _lines(after["svg"]) for k in line}


def test_a_bar_kept_on_the_page_before_is_drawn_on_that_page_only():
    """The owner's report (2026-12-11): bars taken back onto the page before
    were drawn on both pages.  The page the bar was on is drawn first, and
    its start was put right only by drawing the page before it."""
    how = viewer.Print.of("page")
    music = part(160, set(), None, set(range(160)))
    shelf = Shelf(music, how)
    starts = desk.Desk().preview(shelf, [], page=1)["starts"]
    assert len(starts) > 2
    at = starts[1]
    for kept in ([at], [at, at + 1]):
        ops = [{"op": "break", "measure": at, "to_measure": kept[-1], "kind": "keep"}]
        for order in ((2, 1), (1, 2)):
            work = desk.Desk()
            for page in order:
                work.preview(shelf, [], page=page)
            shown = {page: {k for line in _lines(work.preview(shelf, ops, page=page)["svg"]) for k in line}
                     for page in order}
            assert not shown[1] & shown[2], (kept, order, sorted(shown[1] & shown[2]))
            assert set(kept) <= shown[1] and min(shown[2]) == kept[-1] + 1, (kept, order)


def test_a_line_start_inside_a_sign_goes_to_its_nearer_end():
    # A four-bar sign over bars 8 to 11: a start at 10 is as near either end
    # and sends the sign on whole; one at 11 brings the last bar back.
    assert breaks.apart_from({4, 10, 16}, [(8, 11)], 20) == {4, 8, 16}
    assert breaks.apart_from({4, 11, 16}, [(8, 11)], 20) == {4, 12, 16}
    # A sign that begins its line already keeps its bars there.
    assert breaks.apart_from({8, 10, 16}, [(8, 11)], 20) == {8, 12, 16}
    assert breaks.apart_from({4, 9}, [(8, 11)], 12) == {4, 8}


def _signed_part(bars: int, lines: set[int], sign: int, many: int) -> str:
    """`part` with every bar played and a sign over `many` bars from `sign`."""
    root = ET.fromstring(part(bars, lines, None, set(range(bars))))
    measures = root.find("part").findall("measure")
    for k, kind in ((sign, "start"), (sign + many, "stop")):
        style = ET.Element("measure-style")
        node = ET.SubElement(style, "measure-repeat", type=kind)
        if kind == "start":
            node.text = str(many)
        attributes = measures[k].find("attributes")
        if attributes is None:
            attributes = ET.Element("attributes")
            measures[k].insert(1 if measures[k].find("print") is not None else 0, attributes)
        attributes.append(style)
    return ET.tostring(root, encoding="unicode")


def test_a_sign_over_four_bars_is_drawn_on_one_line_where_the_reading_began_one_inside_it():
    """The owner, 2026-12-13 (bar 287 of a real part): the line began two
    bars into a four-bar sign, and the sign was said in words instead."""
    how = viewer.Print.of("page")
    for start in (9, 10, 11):
        music = _signed_part(40, {4, start, 16, 24, 32}, 8, 4)
        pages = how.pages(ET.ElementTree(ET.fromstring(music)), "")
        lines = [line for svg in pages for line in _lines(svg) if line]
        assert any({8, 9, 10, 11} <= set(line) for line in lines), (start, lines)
        assert not any("Repeat the last" in svg for svg in pages)


def test_a_chosen_line_is_refused_inside_a_sign_over_several_bars():
    music = _signed_part(16, set(), 4, 4)
    try:
        _edited(music, {"op": "break", "measure": 6, "kind": "line"})
    except edits.Refused as no:
        assert "repeats several bars" in str(no)
    else:
        raise AssertionError("a line was begun inside the sign")
    _edited(music, {"op": "break", "measure": 4, "kind": "line"})
