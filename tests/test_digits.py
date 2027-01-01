"""The digits of a count told by their shape (`digits`), and the count read
only where that shape and tesseract can be vouched for (`barnum.count_digits`).

No tesseract here: what it reads is handed in.  The digits drawn are the free
fonts' own shapes (`digit_shapes`), enlarged, softened and thresholded again
the way a scan blurs them, and where a test is about telling one font's digit
it leaves that font out of what is known.
"""
import base64

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from sheeets import barnum, digits, rest_counts
from sheeets.digit_shapes import SHAPES


def _drawn(font, digit, height=40):
    """`font`'s `digit` as a grey picture `height` px tall, softened as a
    300 dpi scan softens print."""
    packed = next(p for f, d, p in SHAPES if f == font and d == digit)
    bits = np.unpackbits(np.frombuffer(base64.b64decode(packed), np.uint8))[:digits.SIZE ** 2]
    shape = bits.reshape(digits.SIZE, digits.SIZE).astype(float)
    big = ndimage.gaussian_filter(ndimage.zoom(shape, height / digits.SIZE, order=1), 1.2)
    return np.where(big > 0.5, 0, 255).astype(np.uint8)


def _number(font, text, height=40):
    parts = [_drawn(font, int(c), height) for c in text]
    gap = np.full((height + 0 * 1, 6), 255, np.uint8)
    row = []
    for p in parts:
        row += [p[:height], gap]
    inner = np.hstack(row[:-1])
    out = np.full((inner.shape[0] + 20, inner.shape[1] + 20), 255, np.uint8)
    out[10:10 + inner.shape[0], 10:10 + inner.shape[1]] = inner
    return out


@pytest.fixture
def without(monkeypatch):
    """Leave one font out of the digits known, to see whether its shapes
    are still told from what the other fonts draw."""
    def leave(font):
        digits._known.cache_clear()
        kept = [s for s in SHAPES if s[0] != font]
        monkeypatch.setattr("sheeets.digit_shapes.SHAPES", kept)
    yield leave
    digits._known.cache_clear()


def test_a_music_fonts_seven_is_a_seven_and_its_four_a_four_by_the_other_fonts(without):
    """tesseract read a music font's 7 as 4 on eight works of the owner's
    backup made into pictures (round s2); the shapes of the other fonts
    tell the two apart."""
    without("Bravura")
    seven, four = digits.read(_drawn("Bravura", 7)), digits.read(_drawn("Bravura", 4))
    assert [d.digit for d in seven] == [7] and [d.digit for d in four] == [4]
    assert seven[0].score >= barnum.ALONE and seven[0].margin >= barnum.MARGIN


def test_every_digit_of_each_music_font_is_told_by_the_others(without):
    for font in ("Bravura", "Leland", "Emmentaler"):
        without(font)
        wrong = [d for d in range(10)
                 if [x.digit for x in digits.read(_drawn(font, d))] != [d]]
        assert not wrong, (font, wrong)


def test_a_number_is_read_digit_by_digit_left_to_right():
    assert [d.digit for d in digits.read(_number("Leland", "14"))] == [1, 4]


def test_a_digit_a_scan_broke_in_two_is_one_digit():
    seven = _drawn("Bravura", 7, 48)
    seven[22:24, :] = 255          # a white row through it: two pieces
    assert [d.digit for d in digits.read(seven)] == [7]


def test_two_digits_a_scan_joined_at_their_feet_are_two_digits():
    """A "12" over a rest went unread: the foot of the 1 touched the 2 by one
    pixel, and the piece was too wide to be a digit."""
    picture = _joined("12")
    assert [d.digit for d in digits.read(picture)] == [1, 2]


def _joined(text):
    """`text` in Bravura with a thin line along the digits' feet, joining
    them as a scan's grey does."""
    picture = _number("Bravura", text)
    ys, xs = np.nonzero(picture < 160)
    picture[ys.max() - 2, xs.min():xs.max()] = 0
    return picture


def test_a_joined_pair_is_found_as_a_count_over_the_staff():
    """`barnum._clusters` drops a piece wider than two spaces as no digit; a
    count's search lets a joined pair through for its shapes to judge."""
    page = np.full((200, 300), 255, np.uint8)
    pair = _joined("12")
    page[50:50 + pair.shape[0], 80:80 + pair.shape[1]] = pair
    wide = lambda found: [c for c in found if c[2] > 2 * 20]
    assert not wide(barnum._clusters(page, 50, 250, 125, 20.0, 160))
    assert wide(barnum._clusters(page, 50, 250, 125, 20.0, 160, joined=True))


def _stub(monkeypatch, text, sure=False):
    monkeypatch.setattr(barnum, "_ocr_count", lambda *a, **k: (text, sure))


def _box(picture):
    ys, xs = np.nonzero(picture < 160)
    return int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)


def test_a_count_tesseract_and_the_shapes_agree_on_is_taken(monkeypatch):
    picture = _number("Petaluma", "12")
    _stub(monkeypatch, "12")
    assert barnum.count_digits(picture, _box(picture), 6) == "12"


def test_a_seven_tesseract_reads_as_four_is_the_seven_its_shape_is(monkeypatch):
    picture = _number("Bravura", "7")
    _stub(monkeypatch, "4")
    assert barnum.count_digits(picture, _box(picture), 6) == "7"


def test_a_four_tesseract_reads_as_one_is_the_four_its_shape_is(monkeypatch):
    """A clear 4 over a rest came back from tesseract as 1 (a count of one
    adds nothing, so the rest stayed one bar)."""
    picture = _number("Leipzig", "4")
    _stub(monkeypatch, "1")
    assert barnum.count_digits(picture, _box(picture), 6) == "4"


def test_a_word_read_as_digits_is_no_count_and_the_search_goes_on(monkeypatch):
    """Words over the staff ("piu", "molto") came back from tesseract as
    digits; no shape of them is a font's digit.  They are not the count,
    and the count may stand past them: one was printed under "poco piu"."""
    picture = Image.new("L", (220, 90), 255)
    ImageDraw.Draw(picture).text((10, 5), "piu", font=ImageFont.load_default(size=60), fill=0)
    picture = np.asarray(picture)
    _stub(monkeypatch, "110")
    assert barnum.count_digits(picture, _box(picture), 6) == ""


def test_digit_shaped_ink_tesseract_reads_otherwise_is_not_vouched_for(monkeypatch):
    """Where tesseract reads one digit and the shape, not beyond doubt, says
    another (one publisher's 4 came to 0.95 as a 4 and 0.87 as a 1, a margin
    under MARGIN), neither is taken and nothing past it is looked at."""
    picture = _number("Bravura", "8")
    _stub(monkeypatch, "3")
    monkeypatch.setattr(barnum, "ALONE", 0.999)
    assert barnum.count_digits(picture, _box(picture), 6) is None


def test_nothing_read_where_nothing_looks_like_a_digit_is_nothing(monkeypatch):
    picture = np.full((60, 60), 255, np.uint8)
    picture[20:40, 25:28] = 0      # a short stroke: like a 1 at best, and not beyond doubt
    _stub(monkeypatch, "")
    assert barnum.count_digits(picture, (25, 20, 3, 20), 6) == ""


def test_digits_over_a_sign_that_cannot_be_vouched_for_stop_the_search(monkeypatch):
    """The next piece of ink is not the count: it was the count's neighbour
    that tesseract would have read instead."""
    monkeypatch.setattr(barnum, "_clusters_between",
                        lambda *a, **k: [(95, 20, 12, 20), (110, 20, 12, 20)])
    answers = iter([None, "5"])
    monkeypatch.setattr(barnum, "count_digits", lambda *a, **k: next(answers))
    gray = np.full((200, 300), 255, np.uint8)
    assert rest_counts.count_over(gray, (60, 100, 140, 110), 60.0, 10.0) is None


def test_a_number_in_a_frame_over_a_rest_is_not_its_count(monkeypatch):
    """A bar number printed in an oval over a rest of 4 was written as a
    rest of 140 bars.  A frame close round the digits makes them a mark."""
    page = np.full((140, 200), 255, np.uint8)
    number = _number("Leland", "14")
    page[40:40 + number.shape[0], 60:60 + number.shape[1]] = number
    box = _box(page)
    _stub(monkeypatch, "14")
    assert barnum.count_digits(page, box, 6) == "14"
    x, y, w, h = box
    page[y - 8:y - 6, x - 9:x + w + 9] = 0                  # the frame's top
    page[y - 8:y + h + 8, x - 9:x - 7] = 0                  # and sides
    page[y - 8:y + h + 8, x + w + 7:x + w + 9] = 0
    assert barnum.count_digits(page, box, 6) is None


_READ = digits.read


def _pen(monkeypatch, *pieces):
    """A number in a hand the fonts do not know: the shapes say of each
    piece only what `pieces` says, (digit, score, margin)."""
    picture = _number("Bravura", "2" * len(pieces))
    found = _READ(picture)
    monkeypatch.setattr(digits, "read", lambda *a, **k: [
        digits.Digit(d, s, m, one.box) for (d, s, m), one in zip(pieces, found)])
    return picture


def test_a_pen_digit_tesseract_is_sure_of_stands_where_the_shapes_say_nothing(monkeypatch):
    """A copyist's pen part lost all eight of its counts to the shapes (round
    s7): its plainly printed 2s came to "1" at 0.60-0.67 like a font's, its 6
    to 0.78 and its 10 to 0.83 and 0.70, so nothing was vouched for.
    tesseract read every one the same at both enlargements, at 58-95
    confidence."""
    picture = _pen(monkeypatch, (1, 0.62, 0.04))
    _stub(monkeypatch, "2", sure=True)
    assert barnum.count_digits(picture, _box(picture), 6) == "2"
    picture = _pen(monkeypatch, (1, 0.83, 0.13), (0, 0.70, 0.07))
    _stub(monkeypatch, "10", sure=True)
    assert barnum.count_digits(picture, _box(picture), 6) == "10"


def test_a_pen_digit_tesseract_is_not_sure_of_is_not_taken(monkeypatch):
    """Junk over the staff came back as "373", "4" and "531" at one
    enlargement and as something else at the other."""
    picture = _pen(monkeypatch, (1, 0.62, 0.04))
    _stub(monkeypatch, "2", sure=False)
    assert barnum.count_digits(picture, _box(picture), 6) == ""


def test_a_digit_the_shapes_call_another_overrules_a_sure_tesseract(monkeypatch):
    """Where a piece is like a font's other digit (AGREE or more), the
    shapes are not sure of nothing: tesseract's 4 for a music font's 7 is
    the misreading round s2 was made for."""
    picture = _pen(monkeypatch, (7, 0.84, 0.05))
    _stub(monkeypatch, "4", sure=True)
    assert barnum.count_digits(picture, _box(picture), 6) is None


def test_a_sure_reading_with_more_digits_than_pieces_of_ink_is_not_taken(monkeypatch):
    """tesseract read a clear 5 as 53: one piece of ink cannot be two digits."""
    picture = _pen(monkeypatch, (5, 0.70, 0.05))
    _stub(monkeypatch, "53", sure=True)
    assert barnum.count_digits(picture, _box(picture), 6) == ""


def test_a_sure_reading_that_starts_with_0_is_a_letter_o_not_a_count(monkeypatch):
    """On the drawn pictures the o's of "Poco" came back from tesseract as 00
    and the o of "tempo" as 0, sure at both enlargements, one piece of ink
    each and nothing level beside them; the shapes said 6 at 0.72 and 0 at
    0.89, and 0 at 0.48.  No count starts with 0."""
    picture = _pen(monkeypatch, (6, 0.72, 0.05), (0, 0.89, 0.05))
    _stub(monkeypatch, "00", sure=True)
    assert barnum.count_digits(picture, _box(picture), 6) == ""
    picture = _pen(monkeypatch, (0, 0.48, 0.05))
    _stub(monkeypatch, "0", sure=True)
    assert barnum.count_digits(picture, _box(picture), 6) == ""


def test_a_sure_reading_of_a_letter_in_a_word_is_not_a_count(monkeypatch):
    """The last "e" of "Andante" over a rest of 5 came back from tesseract as
    a 6 at 71 at both enlargements, and the shapes said 6 at 0.61, as they
    say of a pen's digits: the letter beside it is what tells it apart."""
    picture = _pen(monkeypatch, (6, 0.61, 0.05))
    box = _box(picture)
    _stub(monkeypatch, "6", sure=True)
    assert barnum.count_digits(picture, box, 6) == "6"
    x, y, w, h = box
    picture = picture.copy()
    picture[y + h // 3:y + h, max(0, x - 8):x - 3] = 0          # a letter just before it
    assert barnum.count_digits(picture, box, 6) == ""


def test_a_digit_standing_on_the_staff_line_is_still_seen():
    """A sans hand's 4 over a rest touched the staff's top line below it; the
    crop's edge cleaning took the 4 away with the line, and the shapes saw
    nothing at all (round s2, two counts of one part)."""
    page = np.full((120, 200), 255, np.uint8)
    four = _drawn("Leland", 4)
    ys, xs = np.nonzero(four < 160)
    page[30:30 + four.shape[0], 80:80 + four.shape[1]] = four
    line = 30 + ys.max()                       # the line under the digit's foot
    page[line:line + 2, :] = 0
    box = (80 + xs.min(), 30 + ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() - 4)
    assert [d.digit for d in digits.read(barnum._count_crop(page, box, 8, lines=True))] == [4]
    bare = page[box[1] - 8:box[1] + box[3] + 8, box[0] - 8:box[0] + box[2] + 8]
    assert not digits.read(barnum._only_what_is_inside(bare, barnum.THRESHOLD_FOR_EDGES))


def test_a_number_the_staff_line_goes_through_is_not_cut_at_the_line():
    """One publisher prints counts low, the staff's top line through them,
    and the box stops at the band above the staff: with the line taken
    away, the top halves of a 13 and an 11 were read as 12 and 4."""
    page = np.full((120, 200), 255, np.uint8)
    four = _drawn("Leland", 4)
    ys, xs = np.nonzero(four < 160)
    page[30:30 + four.shape[0], 80:80 + four.shape[1]] = four
    line = 30 + (ys.min() + ys.max()) // 2 + 8              # through the digit's lower half
    page[line:line + 2, :] = 0
    box = (80 + xs.min(), 30 + ys.min(), xs.max() - xs.min() + 1, line - 30 - ys.min() - 6)
    plain = barnum._count_crop(page, box, 8)
    assert np.array_equal(barnum._count_crop(page, box, 8, lines=True), plain)


def test_a_tail_the_box_cut_off_is_not_ink_beside_the_number():
    """The box of a pen's 2 stopped short of its foot, which stood beside
    it; joined to the 2, it is the 2."""
    page = np.full((80, 80), 255, np.uint8)
    page[20:50, 20:40] = 0
    page[45:50, 40:52] = 0                                   # the foot, past the box
    assert barnum._alone(page, (20, 20, 20, 30))
    page[25:40, 46:50] = 0                                   # a stroke of its own beside it
    assert not barnum._alone(page, (20, 20, 20, 30))


def test_a_sure_reading_in_a_frame_is_a_mark_not_a_count(monkeypatch):
    page = np.full((140, 200), 255, np.uint8)
    number = _number("Bravura", "22")
    page[40:40 + number.shape[0], 60:60 + number.shape[1]] = number
    box = _box(page)
    found = _READ(page[box[1] - 6:box[1] + box[3] + 6, box[0] - 6:box[0] + box[2] + 6])
    monkeypatch.setattr(digits, "read", lambda *a, **k: [
        digits.Digit(1, 0.62, 0.04, one.box) for one in found])
    _stub(monkeypatch, "22", sure=True)
    assert barnum.count_digits(page, box, 6) == "22"
    x, y, w, h = box
    page[y - 8:y - 6, x - 9:x + w + 9] = 0
    page[y - 8:y + h + 8, x - 9:x - 7] = 0
    page[y - 8:y + h + 8, x + w + 7:x + w + 9] = 0
    assert barnum.count_digits(page, box, 6) is None


def _tsv(words):
    head = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
    return head + "".join(f"5\t1\t1\t1\t1\t{i + 1}\t0\t0\t9\t9\t{c}\t{t}\n"
                          for i, (t, c) in enumerate(words))


@pytest.mark.parametrize("answers, expected", [
    ({2: [("2", 62.8)], 3: [("2", 66.5)]}, ("2", True)),
    ({2: [("373", 24.6)], 3: [("3917", 21.4)]}, ("373", False)),
    ({2: [("213", 10.0)], 3: [("213", 10.5)]}, ("213", False)),
    ({2: [("1", 95.0)], 3: [("0", 95.0)]}, ("1", False)),
])
def test_tesseract_is_sure_of_a_count_read_alike_at_both_sizes_with_confidence(
        monkeypatch, answers, expected):
    """The copyist's 2 read alike at 62.8 and 66.5; junk over the staff
    either differed between the enlargements ("373" and "3917") or was
    read alike at 10 (a tempo's words as "213")."""
    from pathlib import Path
    from types import SimpleNamespace

    def run(command, **_):
        return SimpleNamespace(returncode=0, stdout=_tsv(answers[int(Path(command[1]).stem[1:])]))

    monkeypatch.setattr(barnum.shutil, "which", lambda name: name)
    monkeypatch.setattr(barnum.subprocess, "run", run)
    barnum._count_answers.cache_clear()
    page = np.full((140, 140), 255, np.uint8)
    page[40:100, 40:80] = 0                     # 72 px tall with its margin: enlarged 2 and 3 times
    assert barnum._ocr_count(page, (40, 40, 40, 60), 6) == expected
    barnum._count_answers.cache_clear()


def test_where_the_enlargements_read_two_numbers_the_surer_one_is_taken(monkeypatch):
    # A clear printed 5 standing on the staff's top line came back as 0 at
    # confidence 50 and as 5 at 86; the first was taken and the rest's count
    # lost (2026-12-31).
    monkeypatch.setattr(barnum.shutil, "which", lambda name: "tesseract")
    monkeypatch.setattr(barnum, "_count_answers", lambda pixels, shape: (("0", 49.6), ("5", 85.8)))
    page = np.full((120, 120), 255, np.uint8)
    page[45:95, 45:75] = 0
    assert barnum._ocr_count(page, (40, 40, 40, 60), 6) == ("5", False)
