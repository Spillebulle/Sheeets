"""Bar numbers and multi-measure rests: the two things a part prints about
itself, and the only outside check on how many bars were recognised."""

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from sheeets.barnum import (
    _framed,
    BarNumber, Candidate, SystemFacts, bars_wanted, choose, multi_rests,
    with_first_bar,
)

SPACE = 18.0


def _italic(size):
    for name in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
                 "/usr/share/fonts/truetype/freefont/FreeSerif.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 # Windows has none of the above, and the fallback below used to
                 # be Pillow's fixed ten-pixel bitmap font whatever size was
                 # asked for: the count was drawn a quarter of the size the
                 # reader looks for and the test failed on every Windows run.
                 "C:/Windows/Fonts/timesbd.ttf", "C:/Windows/Fonts/times.ttf",
                 "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow before 10.1 takes no size
        return ImageFont.load_default()


def _bold(size):
    """A bold roman, as counts are printed in: Times on Windows, its free copy
    on the server.  (DejaVu's digits are like no publisher's.)"""
    for name in ("C:/Windows/Fonts/timesbd.ttf",
                 "/usr/share/fonts/opentype/urw-base35/NimbusRoman-Bold.otf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    pytest.skip("no bold roman font here")


class _Staff:
    def __init__(self, top, space=SPACE, x0=150):
        self.lines = [top + k * space for k in range(5)]
        self.space = space
        self.x0 = x0
        self.x1 = 2200

    @property
    def top(self):
        return self.lines[0]

    @property
    def bottom(self):
        return self.lines[-1]


def page_with_rests(counts=(4, 16), width=2400, height=400, top=200):
    """A staff with multi-measure rests drawn the way an engraving draws them:
    a thick bar centred on the middle line, with the count in bold above."""
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    staff = _Staff(top)
    for y in staff.lines:
        draw.line([(staff.x0, y), (staff.x1, y)], fill=0, width=2)
    middle = staff.lines[2]
    font = _italic(int(SPACE * 1.9))
    for n, count in enumerate(counts):
        x = 400 + n * 700
        draw.rectangle([x, middle - 0.3 * SPACE, x + 200, middle + 0.3 * SPACE], fill=0)
        draw.line([(x, middle - 1.4 * SPACE), (x, middle + 1.4 * SPACE)], fill=0, width=4)
        draw.line([(x + 200, middle - 1.4 * SPACE), (x + 200, middle + 1.4 * SPACE)],
                  fill=0, width=4)
        label = str(count)
        box = draw.textbbox((0, 0), label, font=font)
        draw.text((x + 100 - (box[2] - box[0]) // 2, top - 3.4 * SPACE),
                  label, fill=0, font=font)
    return np.asarray(image), staff


def test_the_thick_bar_is_found_and_a_barline_is_not():
    image, staff = page_with_rests((4, 16))
    found = multi_rests(image, staff)
    assert len(found) == 2, [(r.x0, r.x1) for r in found]
    assert abs(found[0].x0 - 400) <= 6 and abs(found[1].x0 - 1100) <= 6


@pytest.mark.skipif(
    not __import__("shutil").which("tesseract"), reason="tesseract not installed"
)
def test_the_count_over_the_bar_is_read():
    image, staff = page_with_rests((4, 16))
    assert [r.count for r in multi_rests(image, staff)] == [4, 16]


def test_the_numbers_are_chosen_so_the_run_ascends():
    """Each system offers several digit clusters; only one of them can be the
    bar number, and which one is settled by the sequence, not by the reading."""
    per_system = [
        (0, 0, [Candidate(9, 170, 10), Candidate(3, 900, 10)]),
        (0, 1, [Candidate(88, 400, 10), Candidate(27, 168, 10)]),
        (0, 2, [Candidate(41, 166, 10)]),
        (0, 3, []),
        (0, 4, [Candidate(2, 500, 10)]),
        (0, 5, [Candidate(59, 170, 10)]),
    ]
    chosen, notes = choose(per_system)
    assert [c.value for c in chosen] == [9, 27, 41, 59]
    assert any("500" not in n for n in notes)


def test_the_first_system_is_bar_one():
    chosen = [BarNumber(0, 1, 9), BarNumber(0, 2, 27)]
    assert [b.value for b in with_first_bar(chosen, 0, 0)] == [1, 9, 27]


def test_nothing_read_above_the_first_system_of_a_piece_is_its_bar_number():
    """The first system is bar 1 and engravers do not number it.  On a part
    whose tempo mark reads "Andante (c. = 62)" the bracket was read as 11, and
    11, 17, 25 ... tied with 6, 17, 25 ... as the longest run, so the true 6
    over the second system was thrown out (2026-11-11)."""
    per_system = [(0, 0, [Candidate(11, 374, 10)]), (0, 1, [Candidate(6, 270, 10)]),
                  (0, 2, [Candidate(17, 270, 10)]), (0, 3, [Candidate(25, 270, 10)])]
    chosen, _ = choose(per_system, starts_the_piece=True)
    assert [(c.system_index, c.value) for c in chosen] == [(1, 6), (2, 17), (3, 25)]
    chosen, _ = choose([(0, 0, [Candidate(1, 300, 10)])] + per_system[1:],
                       starts_the_piece=True)
    assert [c.value for c in chosen] == [1, 6, 17, 25]


def test_a_span_needs_two_numbers_in_a_row():
    facts = [
        SystemFacts(0, 0, number=1),
        SystemFacts(0, 1, number=9),
        SystemFacts(0, 2, number=None),
        SystemFacts(0, 3, number=41),
    ]
    wanted = bars_wanted(facts)
    assert wanted == {(0, 0): 8}       # 1 -> 9 only; the gap is not attributed


def _boxed_number(label="25"):
    """A bar number in a box, with the proportions of a born-digital part that
    prints them that way: digit tops 5.45 staff spaces above the staff and
    1.75 tall, the box from 2.95 to 6.1 and 3.3 wide, its side 0.47 from the
    first digit."""
    image = Image.new("L", (900, 360), 255)
    draw = ImageDraw.Draw(image)
    staff = _Staff(260, x0=150)
    for y in staff.lines:
        draw.line([(staff.x0, y), (staff.x1, y)], fill=0, width=2)
    left = staff.x0 + 2.6 * SPACE
    draw.rectangle([left, staff.top - 6.1 * SPACE, left + 3.3 * SPACE, staff.top - 2.95 * SPACE],
                   outline=0, width=3)
    font = _italic(int(SPACE * 2.4))
    box = draw.textbbox((0, 0), label, font=font)
    font = _italic(int(SPACE * 2.4 * (1.75 * SPACE) / (box[3] - box[1])))
    box = draw.textbbox((0, 0), label, font=font)
    draw.text((left + 0.47 * SPACE - box[0], staff.top - 5.45 * SPACE - box[1]), label,
              fill=0, font=font)
    return np.asarray(image), staff, box[3] - box[1]


def test_a_bar_number_printed_high_above_the_staff_is_seen_whole():
    """Boxed bar numbers on a born-digital part stand higher than plain ones:
    digit tops 5.3-5.5 staff spaces above the staff where the band read
    stopped at 5.0, so every one came cut off at the top.  With the box's
    side caught in the margin, 25, 39, 50 and 65 read 125, 139, 150 and 165
    and no system of the part could be lined up (2026-11-11)."""
    from sheeets.barnum import _clusters

    image, staff, tall = _boxed_number()
    found = _clusters(image, int(staff.x0 - 7 * SPACE), int(staff.x0 + 12 * SPACE),
                      int(staff.top), SPACE, 160)
    assert len(found) == 1 and found[0][3] >= tall - 2, (found, tall)


def test_ink_running_off_the_edge_of_a_digit_crop_is_not_read():
    """What is read is the digits and a margin.  Anything that leaves the
    margin is not one of them: a box side, a staff line, a stem."""
    from sheeets.barnum import _only_what_is_inside

    crop = np.full((40, 60), 255, dtype=np.uint8)
    crop[:, 2:5] = 0              # a box side, top to bottom
    crop[10:30, 20:28] = 0        # a digit, clear of the edges
    cleaned = _only_what_is_inside(crop, 160)
    assert (cleaned[:, 2:5] == 255).all()
    assert (cleaned[10:30, 20:28] == 0).all()


def test_two_unnumbered_systems_between_numbers_are_split_only_when_the_sum_is_exact():
    """A born-digital part numbers the system at 25 and the one at 39 but not
    the first/second-ending system between them, so neither system got a
    count of bars and the 2-bar and 3-bar rests on them were left as one bar
    each: page 1 three bars short (2026-11-11).  Each system's bars are its
    written bars plus what its rests hide; that is used only where every count
    was read and the systems add up exactly to what the numbers say."""
    facts = [SystemFacts(0, 3, number=25, rests=[2], written=6),
             SystemFacts(0, 4, number=None, rests=[3], written=5),
             SystemFacts(0, 5, number=39, rests=[4, 4], written=5),
             SystemFacts(1, 0, number=50, rests=[], written=4)]
    assert bars_wanted(facts) == {(0, 3): 7, (0, 4): 7, (0, 5): 11}
    facts[1].written = 4                       # one bar short: the sum is 13, not 14
    assert bars_wanted(facts) == {(0, 5): 11}
    facts[1].written, facts[1].rests = 5, [None]   # a count unread: nothing to vouch
    assert bars_wanted(facts) == {(0, 5): 11}


def test_a_number_read_once_is_not_read_again(monkeypatch):
    """The page is read twice and prints the same numbers both times."""
    from types import SimpleNamespace

    import numpy as np

    from sheeets import barnum

    asked = []

    def run(command, **_):
        asked.append(command[4])
        return SimpleNamespace(returncode=0, stdout="36\n" if command[4] == "8" else "3\n")

    monkeypatch.setattr(barnum.shutil, "which", lambda name: name)
    monkeypatch.setattr(barnum.subprocess, "run", run)
    barnum._digits_in.cache_clear()
    page = np.full((60, 60), 255, dtype=np.uint8)
    page[20:40, 20:30] = 0
    first = barnum._ocr_digits(page, (20, 20, 10, 20), 4)
    n = len(asked)
    assert first == "36" and n == 4            # a tie: the first setting tried
    assert barnum._ocr_digits(page.copy(), (20, 20, 10, 20), 4) == "36" and len(asked) == n
    barnum._digits_in.cache_clear()


def page_with_counts_under(counts=(4, 16), hang=0.0, width=2400, height=500, top=120):
    """The same rests with the count printed under the staff, as one
    publisher prints it: the digits hang from the bottom line, `hang` spaces
    of their height inside the staff (the line through them)."""
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    staff = _Staff(top)
    for y in staff.lines:
        draw.line([(staff.x0, y), (staff.x1, y)], fill=0, width=2)
    middle = staff.lines[2]
    font = _italic(int(SPACE * 1.9))
    for n, count in enumerate(counts):
        x = 400 + n * 700
        draw.rectangle([x, middle - 0.3 * SPACE, x + 200, middle + 0.3 * SPACE], fill=0)
        draw.line([(x, middle - 1.4 * SPACE), (x, middle + 1.4 * SPACE)], fill=0, width=4)
        draw.line([(x + 200, middle - 1.4 * SPACE), (x + 200, middle + 1.4 * SPACE)],
                  fill=0, width=4)
        label = str(count)
        box = draw.textbbox((0, 0), label, font=font)
        draw.text((x + 100 - (box[2] - box[0]) // 2,
                   staff.bottom - box[1] - hang * SPACE + 1), label, fill=0, font=font)
    return np.asarray(image), staff


@pytest.mark.skipif(
    not __import__("shutil").which("tesseract"), reason="tesseract not installed"
)
@pytest.mark.parametrize("hang", [0.0, 0.4])
def test_a_count_printed_under_the_staff_is_read(hang):
    """Two of the owner's parts (2026-12-11) print every rest's count under
    the staff, hanging from the bottom line or with the line through its
    top; only the band over the staff was looked at, and none was read."""
    image, staff = page_with_counts_under((4, 16), hang)
    assert [r.count for r in multi_rests(image, staff)] == [4, 16]


def test_the_nearer_side_of_the_staff_gives_the_count():
    from sheeets import barnum

    over, under = [(100, 40, 20, 30)], [(100, 186, 20, 30)]     # 30 over the top line, 6 under the bottom

    def read(boxes, below):
        return (7, boxes[0]) if boxes and not below else (3, boxes[0]) if boxes else (barnum.NOTHING, None)

    assert barnum.count_beside(lambda below: under if below else over, read,
                               100.0, 180.0, 18.0) == 3
    assert barnum.count_beside(lambda below: [] if below else over, read,
                               100.0, 180.0, 18.0) == 7
    assert barnum.count_beside(lambda below: under if below else [], read,
                               100.0, 180.0, 18.0) == 3
    assert barnum.count_beside(lambda below: [], read, 100.0, 180.0, 18.0) is None


def test_digits_that_cannot_be_vouched_for_nearer_the_staff_win_over_a_count_farther():
    from sheeets import barnum

    over, under = [(100, 40, 20, 30)], [(100, 186, 20, 30)]

    def read(boxes, below):
        if not boxes:
            return barnum.NOTHING, None
        return (None, boxes[0]) if below else (7, boxes[0])

    assert barnum.count_beside(lambda below: under if below else over, read,
                               100.0, 180.0, 18.0) is None


def test_a_number_between_two_staves_belongs_to_the_nearer():
    """On a page of several parts the number under one staff is over the
    next: it is the nearer staff's.  Within half a space of the middle it is
    as near both, and neither is denied it: one player's two staves resting
    together print one count between them."""
    from sheeets import barnum

    space = 10.0
    # this staff's bottom line at 200, the next staff's top line at 300
    near_mine = (50, 205, 12, 20)          # 5 under mine, 75 over theirs
    near_theirs = (50, 270, 12, 20)        # 70 under mine, 10 over theirs
    middle = (50, 240, 12, 20)             # 40 and 40
    others = ((300.0, 340.0),)
    assert not barnum.nearer_another(near_mine, 200.0, True, space, others)
    assert barnum.nearer_another(near_theirs, 200.0, True, space, others)
    assert not barnum.nearer_another(middle, 200.0, True, space, others)
    # and from the lower staff's side, looking over it
    assert barnum.nearer_another(near_mine, 300.0, False, space, ((160.0, 200.0),))
    assert not barnum.nearer_another(middle, 300.0, False, space, ((160.0, 200.0),))


@pytest.mark.skipif(
    not __import__("shutil").which("tesseract"), reason="tesseract not installed"
)
def test_the_bars_a_rest_stands_for_printed_under_it_are_not_its_count():
    """A publisher prints "(87-88)" under a rest of 2 (a raster of the
    owner's backup, 2026-12-20): with nothing read over it, 87 was taken."""
    image, staff = page_with_counts_under(("(87-88)",), 0.0)
    assert [r.count for r in multi_rests(image, staff)] == [None]


def page_with_counts_through_the_top_line(counts, low, line=3, speck=False):
    """The rests with each count standing `low` spaces into the staff, the
    top line through it."""
    image, staff = page_with_counts_under((), 0.0)
    picture = Image.fromarray(image)
    draw = ImageDraw.Draw(picture)
    font = _bold(int(SPACE * 3.0))      # digits two spaces tall, as those are
    middle = staff.lines[2]
    for y in staff.lines:
        draw.line([(staff.x0, y), (staff.x1, y)], fill=0, width=line)
    for n, count in enumerate(counts):
        x = 400 + n * 700
        draw.rectangle([x, middle - 0.3 * SPACE, x + 300, middle + 0.3 * SPACE], fill=0)
        if speck:
            draw.rectangle([x + 60, middle - 0.7 * SPACE, x + 80, middle - 0.3 * SPACE], fill=0)
        box = draw.textbbox((0, 0), str(count), font=font)
        draw.text((x + 150 - (box[2] - box[0]) // 2, staff.lines[0] + low * SPACE - box[3]),
                  str(count), fill=0, font=font)
    return np.asarray(picture), staff


@pytest.mark.skipif(
    not __import__("shutil").which("tesseract"), reason="tesseract not installed"
)
@pytest.mark.parametrize("low", [0.3, 0.6, 0.85])
def test_a_count_with_the_top_line_through_it_is_read(low):
    """Eight files of the owner's (2026-12-31) print the count over a rest so
    low that the top line goes through it, its foot nearly on the second
    line: 25 of the 27 counts nobody read on 36 pieces."""
    image, staff = page_with_counts_through_the_top_line((5, 13, 6), low)
    assert [r.count for r in multi_rests(image, staff)] == [5, 13, 6]


def test_a_speck_over_a_long_rest_does_not_cut_it_in_two():
    image, staff = page_with_counts_through_the_top_line((), 0.0)
    whole, staff = page_with_counts_through_the_top_line((8,), 0.6, speck=True)
    assert [r.x1 - r.x0 for r in multi_rests(whole, staff)] == [300]


@pytest.mark.skipif(
    not __import__("shutil").which("tesseract"), reason="tesseract not installed"
)
def test_a_count_standing_on_the_thick_bar_of_a_one_line_staff_is_read():
    """Over one line a publisher sets the number on the bar itself, its foot
    touching it (three parts of the owner's, 2026-12-31)."""
    from sheeets import rest_counts

    image = Image.new("L", (900, 300), 255)
    draw = ImageDraw.Draw(image)
    draw.line([(50, 200), (850, 200)], fill=0, width=3)
    draw.rectangle([200, 200 - 0.4 * SPACE, 600, 200 + 0.4 * SPACE], fill=0)
    font = _bold(int(SPACE * 3.0))
    box = draw.textbbox((0, 0), "14", font=font)
    draw.text((400 - (box[2] - box[0]) // 2, 200 - 0.4 * SPACE - box[3] + 1), "14", fill=0, font=font)
    # the staff drawn round it has its top line two spaces over the one line
    top = 200 - 2 * SPACE
    assert rest_counts.count_over(np.asarray(image), (200, 190, 600, 210), top + SPACE, SPACE,
                                  under=False) == 14


def test_a_number_in_a_box_a_whole_space_off_it_is_a_mark():
    """A boxed rehearsal number 55 between two rests run into one bar was
    written as a rest of 55 bars (2026-12-31): its box stands a space from it."""
    page = np.full((200, 200), 255, dtype=np.uint8)
    page[80:104, 90:114] = 0                         # the number, 24 square
    assert not _framed(page, (90, 80, 24, 24), 8)
    for x in (72, 131):
        page[62:124, x:x + 2] = 0
    for y in (62, 122):
        page[y:y + 2, 72:133] = 0
    assert _framed(page, (90, 80, 24, 24), 8)
    page[62:124, 131:133] = 255                      # three sides are no box
    page[62:64, 72:133] = page[122:124, 72:133] = 255
    assert not _framed(page, (90, 80, 24, 24), 8)


def test_a_rests_bar_a_whole_space_thick_is_one_and_a_notehead_is_not():
    from sheeets.barnum import thick_bars

    page = np.full((300, 1000), 255, dtype=np.uint8)
    staff = _Staff(100.0)
    for y in staff.lines:
        page[int(y) - 1:int(y) + 1, 20:980] = 0
    middle = int(staff.lines[2])
    page[middle - 9:middle + 9, 200:420] = 0         # the rest, twelve spaces long
    page[middle - 9:middle + 9, 600:626] = 0         # a head on the middle line
    page[middle - 9:middle + 9, 626:650] = 0         # and one a second chord's beside it
    found = thick_bars(page, staff)
    assert len(found) == 1 and abs(found[0][0] - 200) <= 1 and abs(found[0][1] - 419) <= 1


@pytest.mark.skipif(
    not __import__("shutil").which("tesseract"), reason="tesseract not installed"
)
def test_the_last_rest_of_a_line_that_bends_is_whole_and_its_number_is_read():
    """Curled paper: the staff leaves its rows at the right edge, and only a
    piece of the last rest's bar answered there.  Its number was looked for
    beside it, found none, and the next printed bar number made a 2 into 17
    and a 4 into 21 in silence (two scanned parts, 2027-01-02)."""
    image, staff = page_with_rests((4, 6))
    bent = image.copy()
    for x in range(1100, image.shape[1]):
        bent[:, x] = np.roll(image[:, x], int((x - 1100) * 0.02))
    found = multi_rests(bent, staff)
    assert [r.count for r in found] == [4, 6]
    assert found[1].x1 - found[1].x0 > 180
