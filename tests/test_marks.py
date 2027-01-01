"""Rehearsal marks: found by their box, read one character at a time."""

import shutil

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from sheeets.marks import Mark, find_boxes, find_marks, measure_of

SPACE = 11.0


def _serif(size):
    """A real typeface, at a size that fills the box the way an engraving does.

    The default PIL bitmap font draws a letter six pixels wide inside a box of
    sixty, which no engraver has ever done, and a reader written against that
    fixture is not written against rehearsal marks.
    """
    for name in ("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
                 "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def page_with_box(letter="A", side=50, at=(400, 100), extra_noise=True):
    image = Image.new("L", (2000, 400), 255)
    draw = ImageDraw.Draw(image)
    x, y = at
    draw.rectangle([x, y, x + side, y + side], outline=0, width=3)
    if letter.strip():
        font = _serif(int(side * 0.62))
        box = draw.textbbox((0, 0), letter, font=font)
        draw.text((x + (side - (box[2] - box[0])) // 2 - box[0],
                   y + (side - (box[3] - box[1])) // 2 - box[1]),
                  letter, fill=0, font=font)
    if extra_noise:
        # A slur and a dynamic in the same band must not be mistaken for a box.
        draw.arc([700, 110, 900, 170], start=200, end=340, fill=0, width=3)
        draw.text((1200, 120), "ff", fill=0)
    top_row = 200
    for k in range(5):
        draw.line([(100, top_row + k * SPACE), (1900, top_row + k * SPACE)], fill=0, width=2)
    return np.asarray(image), top_row


def test_the_box_is_found_and_nothing_else_is():
    image, top = page_with_box()
    boxes = find_boxes(image, top, SPACE)
    assert len(boxes) == 1
    x, y, w, h = boxes[0]
    assert abs(x - 400) <= 3 and abs(y - 100) <= 3
    assert 45 <= w <= 56 and 45 <= h <= 56


def test_a_box_below_the_staff_is_not_a_rehearsal_mark():
    image, top = page_with_box(at=(400, 300))  # under the staff, not over it
    assert find_boxes(image, top, SPACE) == []


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract not installed")
def test_the_letter_inside_is_read():
    image, top = page_with_box("A", side=60, at=(400, 95))
    assert [m.text for m in find_marks(image, top, SPACE)] == ["A"]


@pytest.mark.skipif(not shutil.which("tesseract"), reason="tesseract not installed")
def test_a_box_whose_letter_cannot_be_read_keeps_its_place():
    """This used to assert the opposite, and the reason it changed is the
    whole design turning over. While the shape test was the generous half and
    OCR the strict one, an unreadable box was a leftover and was dropped. It
    is the other way round now: on a publisher's part the finder gets fifteen
    boxes of fifteen and OCR reads fourteen of them. Dropping the fifteenth
    threw away the *position* of B, and a sequence with a hole in it cannot be
    closed. Kept, the run A–O closes over it."""
    image, top = page_with_box(" ", side=60, at=(400, 95))
    assert find_boxes(image, top, SPACE)             # the shape is there
    marks = find_marks(image, top, SPACE)
    assert [m.text for m in marks] == [""]           # and nothing is read in it


def test_a_missed_box_does_not_overwrite_the_letter_beside_it():
    """The chain reaches outwards from the letters it matched and fills in the
    ones it wants. On a publisher's part the chain ran C to O, the item before
    it read a clean "A", and the sequence wanted "B" there — so it corrected
    the A, the run then began at B, and all fifteen letters were refused. The
    A was right; what was missing was B's box, whose letter had not been read.
    A clean letter *below* the expectation means a box was missed."""
    from sheeets.marks import tidy_sequence

    read = ["A", "", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O"]
    letters, notes, kept = tidy_sequence(read)
    assert letters == list("ABCDEFGHIJKLMNO")
    assert len(kept) == 15
    assert sum(1 for n in notes if n.endswith("corrected")) == 1


def test_a_letter_above_the_expectation_is_still_a_misreading():
    """The mirror case, which the rule above must not break: going backwards,
    a letter that cannot belong further back is a misread and is corrected."""
    from sheeets.marks import tidy_sequence

    assert tidy_sequence(["A", "B", "G", "D", "E", "F", "G", "H"])[0] == list("ABCDEFGH")


def test_a_mark_belongs_to_the_bar_it_sits_over():
    """With the line the system opens with among the barlines: the staff
    begins at 100 and so does the first barline, so it opens bar 0 rather
    than closing one."""
    barlines = [100, 500, 900, 1300]
    assert measure_of(Mark("A", 480, 0, 40, 40), barlines, 100) == 1  # 2nd barline
    assert measure_of(Mark("B", 950, 0, 40, 40), barlines, 100) == 2
    assert measure_of(Mark("C", 50, 0, 40, 40), barlines, 100) == 0
    assert measure_of(Mark("D", 50, 0, 40, 40), [], 100) == 0


def test_a_mark_is_a_bar_later_where_the_system_draws_no_opening_barline():
    """The same four columns, but the staff starts a bar's width to their
    left, so every one of them *ends* a bar and the mark is one bar further on.

    This is what a publisher's timpani part does, and reading it the other way
    put all fifteen of its rehearsal letters a bar early — A engraved at 44
    where the page prints 45, B at 62 for 63, on through O at 384 for 385.
    Measured over that part's two pages and a percussion part's one, thirty-
    four systems: the leftmost column found stands 0.66 to 1.70 median
    bar-widths from the staff's left edge, never on it.
    """
    barlines = [100, 500, 900, 1300]
    assert measure_of(Mark("A", 480, 0, 40, 40), barlines, -300) == 2
    assert measure_of(Mark("B", 950, 0, 40, 40), barlines, -300) == 3
    assert measure_of(Mark("C", 50, 0, 40, 40), barlines, -300) == 0
    assert measure_of(Mark("D", 50, 0, 40, 40), [], -300) == 0


def test_a_double_barline_is_one_barline_and_not_two():
    """A rehearsal letter is printed at a section change and a section change
    is printed as a double barline, so the two strokes are exactly where the
    marks are.  `system_barlines` merges within six pixels; measured at 354
    dpi on a percussion part the strokes are ten apart — 0.02 of a median bar,
    where the narrowest real bar beside one is 0.50 of a median bar.
    """
    from sheeets.marks import bar_ends

    assert bar_ends([400, 800, 1200, 1210, 1420], -300) == [400, 800, 1210, 1420]
    # F on that part sits just past the doubled pair, in the sixth bar.
    assert measure_of(Mark("F", 1200, 0, 40, 40), [400, 800, 1200, 1210, 1420], -300) == 3
    # a genuinely short bar at the end of a line is not a doubled stroke
    assert bar_ends([400, 800, 1200, 1420], -300) == [400, 800, 1200, 1420]


def test_the_sequence_repairs_a_misread_letter():
    from sheeets.marks import tidy_sequence

    # C read as G and O read as zero — both happened on the real score.
    got, notes, kept = tidy_sequence(["A", "B", "G", "D", "E", "F", "G", "H"])
    assert got == list("ABCDEFGH")
    assert len(kept) == 8
    assert any("wants 'C'" in note for note in notes)


def test_strays_anywhere_in_the_run_are_dropped():
    """Exactly what the box detector returned on the real score, junk and all."""
    from sheeets.marks import tidy_sequence

    reads = ["B", "L", "H", "A", "B", "C", "D", "E", "F", "K",
             "G", "H", "I", "J", "K", "L", "I", "M", "N", "O"]
    got, notes, kept = tidy_sequence(reads)
    assert "".join(got) == "ABCDEFGHIJKLMNO"
    assert len(kept) == 15
    assert sum(1 for n in notes if "dropped" in n) == 5


def test_a_chain_that_starts_late_is_extended_backwards():
    """"A B" scores two against a clean "D..N" of eleven, so the exact chain
    starts late and the first marks have to be reached back into."""
    from sheeets.marks import tidy_sequence

    reads = ["Y", "A", "B", "G", "D", "E", "F", "G", "H",
             "I", "J", "K", "L", "M", "N", "0"]
    got, notes, kept = tidy_sequence(reads)
    assert "".join(got) == "ABCDEFGHIJKLMNO"
    assert len(kept) == 15  # the stray "Y" is gone


def test_too_few_to_judge_are_left_alone():
    from sheeets.marks import tidy_sequence

    got, notes, kept = tidy_sequence(["A", "B"])
    assert got == ["A", "B"] and notes == []


def test_what_is_not_a_run_of_letters_is_not_used():
    """Wrong marks are worse than no marks: a player trusts a letter."""
    from sheeets.marks import tidy_sequence

    # Marks numbered rather than lettered.
    got, notes, kept = tidy_sequence(["1", "2", "3", "4"])
    assert got == [] and kept == [] and notes

    # A run that ascends but does not begin at A is a run of misreadings.
    got, notes, kept = tidy_sequence(["O", "H", "F", "G", "H", "I", "J", "K"])
    assert got == [] and kept == [] and notes


def test_a_run_that_is_mostly_invented_is_refused():
    """The chain reaches outwards from the letters it matched and declares
    each unused item the next letter, without looking at it.  That is right
    when one box in a good run was misread; it is catastrophic when the boxes
    are mostly noise.  Measured on a publisher's timpani part with a generous
    box detector: twenty-six candidates, four of them read as the letter they
    show, and a confident A to Z came back."""
    from sheeets.marks import tidy_sequence

    junk = ['1', '7', '7', 'A', 'L', 'B', 'E', 'C', 'C', 'U', 'S', 'O', 'A', 'H',
            'L', 'J', 'L', '1', 'J', 'H', 'C', '7', 'A', 'M', 'L', 'N', 'T', '7',
            'U', '0', 'L', 'SS']
    letters, notes, kept = tidy_sequence(junk)
    assert letters == []
    assert kept == []
    assert "would have been invented" in notes[-1]


def test_one_misread_letter_in_a_good_run_is_still_corrected():
    """The guard must not throw away the case it was written for."""
    from sheeets.marks import tidy_sequence

    assert tidy_sequence(['A', 'B', 'G', 'D', 'E', 'F', 'G', 'H'])[0] == list("ABCDEFGH")


def test_a_marking_is_named_only_when_the_vocabulary_can_vouch_for_it():
    """The reader answers "which of these two dozen known markings is this",
    which is a far easier question than "what does this say" — and the
    closeness of the answer is itself the filter.  These readings are the ones
    tesseract actually returned from a score page, junk included."""
    from sheeets.words import LIKENESS, likeness

    for text, want in (("+C. Cym.", "C. Cym."), ("Tri.", "Tri."), ("solo", "solo")):
        name, score = likeness(text)
        assert score >= LIKENESS and name == want, (text, name, score)
    for junk in ("af", "Ss", "we", "@-", "5 as", "ee", "ll", "rt", "na", "oy"):
        name, score = likeness(junk)
        assert not (name and score >= LIKENESS), (junk, name, score)


def test_a_trill_sign_is_not_a_triangle():
    """Every false naming on the timpani part came in at exactly 0.80 off a
    two-letter read of something that is not a word: "(tr)" — the trill — is
    four fifths of "Tri.", and a stem beside a hairpin reads as "BD" and "cy".
    A part that names the wrong drum is worse than one that names none, and
    for one afternoon this shipped seven of them onto a timpani part."""
    from sheeets.words import LIKENESS, likeness

    for junk in ("(tr)", "BD |", "cy |", "Xl |", "1Vi |", "SD eel", "mm ti,"):
        name, score = likeness(junk)
        assert not (name and score >= LIKENESS), (junk, name, score)


def test_a_tempo_or_a_hairpin_word_names_nothing():
    """A closed vocabulary only works if it is closed on both sides: the
    nearest neighbour to a reading has to be allowed to be nothing."""
    from sheeets.words import LIKENESS, likeness

    for word in ("cresc.", "Presto", "poco", "dim.", "8va"):
        name, score = likeness(word)
        assert name == "", (word, name, score)


def test_a_dynamic_swept_in_beside_a_label_does_not_rename_the_drum():
    """Measured on a real page: a misread "ff" in front of "S.Dr." gave
    "as S.Dr.,", which read whole is closest to "Bass Dr." at 0.91 — the wrong
    drum, printed with confidence.  Matching word by word gets it right."""
    from sheeets.words import likeness

    assert likeness("as S.Dr.,") == ("S. Dr.", 1.0)


def test_the_words_go_into_the_music_where_they_are_named():
    import xml.etree.ElementTree as ET

    from sheeets.score_xml import add_words

    root = ET.Element("score-partwise")
    part = ET.SubElement(root, "part")
    for number in (1, 2):
        ET.SubElement(part, "measure").set("number", str(number))
    assert add_words(ET.ElementTree(root), [(1, "Tri.", True)]) == 1
    words = list(part.findall("measure")[1].iter("words"))
    assert [w.text for w in words] == ["Tri."]
    assert part.findall("measure")[1].find("direction").get("placement") == "above"
    # and not twice, however many times it is offered
    assert add_words(ET.ElementTree(root), [(1, "Tri.", True)]) == 0


def test_a_naming_carried_by_one_reading_alone_is_dropped():
    """Of thirty-three markings named across the fleet, exactly one was
    plainly wrong — a notehead and a slur named "Gong" — and it is the only
    one no second enlargement agreed with: tesseract saw "Gon" once and
    nothing the other two times.  A true naming survives poor readings,
    because the vocabulary pulls them all to the same word."""
    from sheeets.words import _vote

    assert _vote(["Gon", "Oe", "oo Se."]) == ("", 0.0)
    assert _vote(["Gyms.", "Gyms.", "Cyms."])[0] == "Cym."
    assert _vote(["as S.Dr.,", "is S.Dr.", "ie S.Dr.."]) == ("S. Dr.", 1.0)
    assert _vote(["(@)", "(@)", "(tr)"]) == ("", 0.0)


def test_a_long_clean_run_may_begin_somewhere_other_than_A():
    """A run every letter of which was read off the page cannot be shifted
    along the alphabet — each letter is the letter it says it is — so where it
    begins says only that the boxes before it were missed. One page of the
    fleet reads a clean B to K, ten letters, nothing corrected; refusing it for
    not starting at A placed nothing at all."""
    from sheeets.marks import tidy_sequence

    assert tidy_sequence(list("BCDEFGHIJK"))[0] == list("BCDEFGHIJK")


def test_a_short_run_that_does_not_begin_at_A_is_still_refused():
    """The fault this guard was written for is a pile of misreadings that
    happen to ascend, and three of them are no evidence at all."""
    from sheeets.marks import tidy_sequence

    assert tidy_sequence(list("CDE"))[0] == []


def test_rectangles_that_are_not_rehearsal_boxes_name_nothing():
    """Read off the worst photocopy in the fleet, where the detector finds
    eight box-shaped things in one system and none of them is a rehearsal
    mark."""
    from sheeets.marks import tidy_sequence

    assert tidy_sequence(["U1", "O", "0", "O", "", "0", "", "J"])[0] == []


def test_a_frame_that_leans_by_a_pixel_is_found_once():
    """H of eight letters on a real page, lost by one row: each side stood in
    two columns, and neither of its two runs was as tall as the frame."""
    image, top = page_with_box("")
    image = image.copy()
    image[95:160, 395:460] = 255
    for row in range(100, 151):
        for x in (400, 450):
            at = x + (row < 112) * (1 if x == 400 else -1)
            image[row, at:at + 2] = 0
    image[100:102, 400:452] = 0
    image[149:151, 400:452] = 0
    found = find_boxes(image, top, SPACE)
    assert len(found) == 1


def test_empty_boxes_after_a_run_do_not_cost_its_letters():
    from sheeets.marks import tidy_sequence

    read = ["A", "B", "9", "D", "", "E", "F", "", "", "", "", ""]
    assert tidy_sequence(read)[0] == list("ABCDEF")
    # The one misread letter has to be the only one that fits.
    assert tidy_sequence(["A", "B", "9", "E", "F", "G", "", "", "", "", ""])[0] == []


def test_each_movement_s_letters_are_a_run_of_their_own():
    from sheeets.marks import tidy_runs

    read = ["G", "H", "1", "J", "K", "L", *"ABCDEFGH"]
    assert [(letters, kept[0]) for letters, kept in tidy_runs(read)] == [
        (list("GHIJKL"), 0), (list("ABCDEFGH"), 6)]
    assert [letters for letters, _kept in tidy_runs(list("ABCDEFGH"))] == [list("ABCDEFGH")]
