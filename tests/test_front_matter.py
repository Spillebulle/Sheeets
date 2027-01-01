"""The front matter in the file: which element carries what, a movement's mark
going where its bar goes, and what a reading is allowed to write.

No page and no OCR: a reading is built by hand here, as `front_read` returns
one.  `docs/front-matter.md` is the same contract in prose.
"""

import copy
from types import SimpleNamespace
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, front_matter, notes
from sheeets.front_read import Item, Movement, PageSeen, Reading
from tests.test_edits import FOUR, bar, score


def text(tree):
    return ET.tostring(tree.getroot(), encoding="unicode")


def span(page=1, first=0, measures=4):
    return SimpleNamespace(page=page, first_measure=first, measures=measures)


def item(role, words, sure=True, name="", page=1, system=None, confidence=0.93):
    return Item(role, words, page, (0.1, 0.05, 0.4, 0.07), confidence, "ocr", sure, name,
                "" if sure else "the words were not read cleanly", system)


def lines(tree, *starts):
    """Mark the bars that begin a line, as a reading's file has them."""
    for part in tree.getroot().findall("part"):
        for index in starts:
            part.findall("measure")[index].insert(0, ET.Element("print", {"new-system": "yes"}))
    return tree


# ------------------------------------------------------------------- fields


def test_each_field_is_kept_as_printed_in_a_credit_and_as_what_it_is_in_its_own_element():
    tree = score(FOUR)
    front_matter.set_field(tree, "title", "Nocturne")
    front_matter.set_field(tree, "arranger", "J. P. Whitcombe", "Transcribed by J. P. Whitcombe")
    front_matter.set_field(tree, "subtitle", "for brass band")
    front_matter.set_field(tree, "rights", "(c) 2019 Example Editions")
    root = tree.getroot()
    assert root.findtext("work/work-title") == "Nocturne"
    assert [(c.get("type"), c.text) for c in root.findall("identification/creator")] == [
        ("arranger", "J. P. Whitcombe")]
    assert root.findtext("identification/rights") == "(c) 2019 Example Editions"
    credits = {c.findtext("credit-type"): c.findtext("credit-words")
               for c in root.findall("credit")}
    assert credits == {"title": "Nocturne", "arranger": "Transcribed by J. P. Whitcombe",
                       "subtitle": "for brass band", "rights": "(c) 2019 Example Editions"}
    assert front_matter.fields(tree) == {
        "title": "Nocturne", "arranger": "J. P. Whitcombe", "subtitle": "for brass band",
        "rights": "(c) 2019 Example Editions"}
    assert front_matter.printed(tree)["arranger"] == "Transcribed by J. P. Whitcombe"


def test_the_head_of_the_score_stays_in_the_order_musicxml_wants():
    tree = score(FOUR)
    for role, words in (("rights", "Public Domain"), ("part", "Timpani"), ("composer", "A. B."),
                        ("title", "Intrada"), ("subtitle", "Op. 2")):
        front_matter.set_field(tree, role, words)
    tags = [child.tag for child in tree.getroot()]
    assert tags == ["work", "identification", "credit", "credit", "credit", "credit", "credit",
                    "part-list", "part"]
    assert [c.tag for c in tree.getroot().find("identification")] == ["creator", "rights"]


def test_a_field_set_again_is_replaced_and_set_to_nothing_is_gone():
    tree = score(FOUR)
    front_matter.set_field(tree, "composer", "Mikhail Gum")
    front_matter.set_field(tree, "composer", "Mikhail Glinka")
    assert front_matter.fields(tree)["composer"] == "Mikhail Glinka"
    assert len(tree.getroot().findall("credit")) == 1
    front_matter.set_field(tree, "composer", "")
    assert "composer" not in front_matter.fields(tree)
    assert tree.getroot().find("credit") is None
    assert not tree.getroot().findall("identification/creator")


def test_the_parts_name_of_a_file_of_one_part_is_its_part_name_and_a_score_s_is_a_credit_only():
    one, three = score(FOUR), score(FOUR, parts=3)
    front_matter.set_field(one, "part", "Percussion 1")
    front_matter.set_field(three, "part", "Score")
    assert one.getroot().findtext("part-list/score-part/part-name") == "Percussion 1"
    assert [p.findtext("part-name") for p in three.getroot().findall("part-list/score-part")] \
        == ["Part 1", "Part 2", "Part 3"]
    assert front_matter.fields(three)["part"] == "Score"


def test_a_name_an_engine_wrote_for_want_of_one_is_not_the_instrument():
    assert "part" not in front_matter.fields(score(FOUR))      # "Part 1"
    named = score(FOUR)
    named.getroot().find("part-list/score-part/part-name").text = "Timpani"
    assert front_matter.fields(named)["part"] == "Timpani"


def test_a_file_from_another_program_answers_from_its_own_elements():
    tree = score(FOUR)
    root = tree.getroot()
    ET.SubElement(root, "movement-title").text = "Aubade"
    ident = ET.SubElement(root, "identification")
    ET.SubElement(ident, "creator", {"type": "poet"}).text = "H. Byrne"
    assert front_matter.fields(tree) == {"title": "Aubade", "lyricist": "H. Byrne"}


def test_no_field_changes_a_note():
    tree = score(FOUR, FOUR)
    before = notes.staves(copy.deepcopy(tree))
    for role in front_matter.FIELDS:
        front_matter.set_field(tree, role, f"some {role}")
    front_matter.set_movement(tree, 1, "II", "II. Andante")
    front_matter.set_tempo(tree, 1, "Andante")
    after = notes.staves(tree)
    assert [[b.events for b in s.bars] for s in after] == [[b.events for b in s.bars]
                                                         for s in before]


# ---------------------------------------------------------------- movements


def test_a_movement_is_marked_in_its_first_bar_in_every_part_and_drawn_in_the_first():
    tree = score(FOUR, FOUR, FOUR, parts=2)
    front_matter.set_movement(tree, 2, "II", "II. Andante")
    assert front_matter.movements(tree) == [{"measure": 2, "number": "II", "title": "II. Andante"}]
    for part in (0, 1):
        marks = bar(tree, 2, part).findall("grouping")
        assert [(m.get("type"), m.get("member-of")) for m in marks] == [("start", "movement")]
    drawn = [d for d in bar(tree, 2, 0).findall("direction")]
    assert [(d.get("id"), d.findtext("direction-type/words")) for d in drawn] == [
        ("movement-title-1", "II. Andante")]
    assert not bar(tree, 2, 1).findall("direction")


def test_a_movement_with_no_heading_is_marked_and_nothing_is_drawn():
    tree = score(FOUR, FOUR)
    front_matter.set_movement(tree, 1)
    assert front_matter.movements(tree) == [{"measure": 1, "number": "", "title": ""}]
    assert not bar(tree, 1).findall("direction")


def test_a_movement_s_mark_is_moved_and_taken_away_and_the_headings_are_numbered_in_order():
    tree = score(FOUR, FOUR, FOUR, FOUR)
    front_matter.set_movement(tree, 3, "III", "III. Presto")
    front_matter.set_movement(tree, 1, "II", "II. Andante")
    ids = [d.get("id") for m in (1, 3) for d in bar(tree, m).findall("direction")]
    assert ids == ["movement-title-1", "movement-title-2"]
    front_matter.move_movement(tree, 1, 2)
    assert [m["measure"] for m in front_matter.movements(tree)] == [2, 3]
    assert front_matter.remove_movement(tree, 2) and not front_matter.remove_movement(tree, 2)
    assert front_matter.movements(tree) == [
        {"measure": 3, "number": "III", "title": "III. Presto"}]
    assert not bar(tree, 2).findall("grouping") and not bar(tree, 2).findall("direction")


def test_a_tempo_is_written_once_and_not_beside_the_same_word_the_engine_read():
    tree = score(FOUR, FOUR)
    assert front_matter.set_tempo(tree, 0, "Allegro con brio")
    assert not front_matter.set_tempo(tree, 0, "Allegro  con brio")
    assert [w.text for w in bar(tree, 0).iter("words")] == ["Allegro con brio"]


@pytest.mark.parametrize("words, found", [
    ("II. Andante", ("II", "Andante")), ("No. 3 - March", ("No. 3", "March")),
    ("2. Air", ("2", "Air")), ("III", ("III", "")), ("I", ("I", "")),
    ("I shall be no stranger", None),       # a pronoun is not a numeral
    ("Violin II", None), ("1987 by the composer", None), ("Intrada", None), ("12", None),
])
def test_a_heading_is_numbered_only_where_a_number_opens_it_and_is_set_off(words, found):
    assert front_matter.numbered(words) == found


# ------------------------------------------------- what a reading may write


def reading(*items, movements=(), systems=2, warnings=()):
    return Reading(list(items), list(movements), [PageSeen(1, 2480, 3508, systems)],
                   list(warnings))


def test_what_was_surely_read_is_written_and_listed_as_resolved():
    tree = score(FOUR, FOUR, FOUR, FOUR)
    doubts, block = front_matter.apply(tree, [span()], reading(
        item("title", "Nocturne"), item("composer", "Edvard Solheim"),
        item("arranger", "arr. J. P. Whitcombe", name="J. P. Whitcombe"),
        item("part", "Clarinet in Bb 1")))
    assert front_matter.fields(tree) == {
        "title": "Nocturne", "composer": "Edvard Solheim", "arranger": "J. P. Whitcombe",
        "part": "Clarinet in Bb 1"}
    assert all(d["kind"] == "front-matter" and d["resolved"] for d in doubts)
    assert all(d["measure"] is None and d["part"] is None for d in doubts)
    assert block["fields"]["arranger"] == {
        "text": "arr. J. P. Whitcombe", "name": "J. P. Whitcombe", "page": 1,
        "box": [0.1, 0.05, 0.4, 0.07], "confidence": 0.93, "source": "ocr", "written": True}
    assert block["stated"]["printed"]["arranger"] == "arr. J. P. Whitcombe"


def test_what_was_not_surely_read_is_offered_and_the_file_is_as_it_was():
    tree = score(FOUR)
    before = text(tree)
    doubts, block = front_matter.apply(tree, [span(measures=1)], reading(
        item("title", "Song Wi'tho_ut Words", sure=False, confidence=0.41)))
    assert text(tree) == before
    assert [(d["resolved"], d["suggestions"]) for d in doubts] == [
        ("", ["set the title to \"Song Wi'tho_ut Words\""])]
    assert block["fields"]["title"]["written"] is False


def test_a_title_a_person_gave_is_not_written_over_and_the_page_s_is_offered():
    tree = score(FOUR)
    front_matter.set_field(tree, "title", "Winter, cymbals")
    doubts, block = front_matter.apply(tree, [span(measures=1)],
                                       reading(item("title", "A Winter's Tale")),
                                       given_title="Winter, cymbals")
    assert front_matter.fields(tree)["title"] == "Winter, cymbals"
    assert doubts[0]["resolved"] == "" and doubts[0]["suggestions"] == [
        "set the title to \"A Winter's Tale\""]
    assert block["fields"]["title"]["text"] == "A Winter's Tale"
    assert block["fields"]["title"]["written"] is False


def test_the_same_title_given_and_printed_is_no_doubt():
    tree = score(FOUR)
    doubts, _ = front_matter.apply(tree, [span(measures=1)], reading(item("title", "Nocturne")),
                                   given_title="nocturne")
    assert doubts == []


def test_what_the_engine_had_read_is_said_when_the_page_s_reading_replaces_it():
    tree = score(FOUR)
    front_matter.set_field(tree, "composer", "Mikhail Gum")
    doubts, _ = front_matter.apply(tree, [span(measures=1)],
                                   reading(item("composer", "Mikhail Glinka")))
    assert front_matter.fields(tree)["composer"] == "Mikhail Glinka"
    assert "the engine had read 'Mikhail Gum'" in doubts[0]["detail"]


def test_a_name_the_engine_wrote_that_the_page_was_not_read_as_printing_is_taken_out():
    """A real part: the first of a player's instruments, top left, written
    by the engine as the author of the words."""
    tree = score(FOUR)
    front_matter.set_field(tree, "lyricist", "GIockenspieI")
    front_matter.set_field(tree, "title", "Nocturne")
    doubts, _ = front_matter.apply(tree, [span(measures=1)],
                                   reading(item("part", "Glockenspiel")))
    assert front_matter.fields(tree) == {"title": "Nocturne", "part": "Glockenspiel"}
    said = [d for d in doubts if "the engine wrote the lyricist" in d["detail"]]
    assert len(said) == 1 and not said[0]["resolved"]
    assert said[0]["suggestions"] == ["set the lyricist to 'GIockenspieI'"]


def test_with_no_page_read_what_the_engine_wrote_stays():
    tree = score(FOUR)
    front_matter.set_field(tree, "composer", "Mikhail Gum")
    doubts, _ = front_matter.apply(tree, [], Reading())
    assert front_matter.fields(tree)["composer"] == "Mikhail Gum" and doubts == []


def test_lines_nobody_could_place_are_one_doubt_and_are_not_in_the_file():
    tree = score(FOUR)
    doubts, block = front_matter.apply(tree, [span(measures=1)], reading(
        item("other", "Edition Nordheim", sure=False), item("other", "Nr. 4411", sure=False)))
    assert len(doubts) == 1 and not doubts[0]["resolved"]
    assert "'Edition Nordheim'" in doubts[0]["detail"] and "'Nr. 4411'" in doubts[0]["detail"]
    assert [o["text"] for o in block["others"]] == ["Edition Nordheim", "Nr. 4411"]
    assert tree.getroot().find("credit") is None


def test_a_movement_is_placed_at_the_bar_that_begins_its_system():
    tree = lines(score(FOUR, FOUR, FOUR, FOUR, FOUR, FOUR), 2, 4)
    doubts, block = front_matter.apply(tree, [span(measures=6)], reading(
        movements=[Movement(1, 2, "II", "II. Andante", cues=["a numbered heading"])], systems=3))
    assert front_matter.movements(tree) == [{"measure": 4, "number": "II", "title": "II. Andante"}]
    assert [(d["measure"], d["part"], d["number"], bool(d["resolved"])) for d in doubts] == [
        (4, "P1", "5", True)]
    assert block["movements"][0]["measure"] == 4 and block["movements"][0]["written"]


def test_a_movement_is_not_placed_where_the_file_s_lines_are_not_the_page_s():
    """The page has three systems and the file two lines on it: which bar
    begins the third system is not known, and a heading over the wrong bar
    is worse than none."""
    tree = lines(score(FOUR, FOUR, FOUR, FOUR, FOUR, FOUR), 3)
    before = text(tree)
    doubts, block = front_matter.apply(tree, [span(measures=6)], reading(
        movements=[Movement(1, 2, "II", "II. Andante", cues=["a numbered heading"])], systems=3))
    assert text(tree) == before
    assert doubts[0]["measure"] is None and not doubts[0]["resolved"]
    assert block["movements"][0]["measure"] is None


def test_a_movement_at_the_top_of_a_page_is_placed_whatever_the_lines_are():
    tree = score(FOUR, FOUR, FOUR, FOUR)
    front_matter.apply(tree, [span(1, 0, 2), span(2, 2, 2)], Reading(
        [], [Movement(2, 0, "II", "II. Noon", cues=["a numbered heading", "the top of a page"])],
        [PageSeen(1, 100, 100, 5), PageSeen(2, 100, 100, 7)]))
    assert [m["measure"] for m in front_matter.movements(tree)] == [2]


def test_a_start_seen_only_by_its_layout_is_offered_and_marked_where_a_double_barline_ends_the_bar_before():
    plain = lines(score(FOUR, FOUR, FOUR, FOUR), 2)
    hinted = Movement(1, 1, sure=False, cues=["the system is set in from the margin",
                                              "a wider gap above it"])
    doubts, _ = front_matter.apply(plain, [span()], reading(movements=[hinted]))
    assert front_matter.movements(plain) == [] and doubts[0]["suggestions"] == [
        "start a movement here"]
    ended = lines(score(FOUR, FOUR, FOUR, FOUR), 2)
    close = ET.SubElement(bar(ended, 1), "barline", {"location": "right"})
    ET.SubElement(close, "bar-style").text = "light-heavy"
    doubts, _ = front_matter.apply(ended, [span()], reading(movements=[copy.deepcopy(hinted)]))
    assert [m["measure"] for m in front_matter.movements(ended)] == [2]
    assert doubts[0]["resolved"]


def test_a_tempo_goes_over_the_first_bar_of_its_system_and_an_unsure_one_is_offered():
    tree = lines(score(FOUR, FOUR, FOUR, FOUR), 2)
    doubts, _ = front_matter.apply(tree, [span()], reading(
        item("tempo", "Allegretto", system=0),
        item("tempo", "Alle~gro", sure=False, system=1)))
    assert [w.text for w in bar(tree, 0).iter("words")] == ["Allegretto"]
    assert not list(bar(tree, 2).iter("words"))
    assert [(d["measure"], bool(d["resolved"])) for d in doubts] == [(0, True), (2, False)]


def test_a_file_that_may_hold_several_parts_is_said():
    tree = score(FOUR)
    doubts, _ = front_matter.apply(tree, [span(measures=1)], reading(warnings=[
        "page 3 is headed 'Horn 1' where page 1 is headed 'Solo Cornet': this file may hold "
        "more than one part"]))
    assert len(doubts) == 1 and "more than one part" in doubts[0]["detail"]


# ----------------------------------------------- an edit, and what follows it


def test_a_person_sets_a_detail_and_the_same_again_is_refused():
    tree = edits.begin(score(FOUR))
    done = edits.apply(tree, {"op": "front", "field": "composer", "text": " Edvard  Solheim "})
    assert done.said == "the composer set to “Edvard Solheim”" and done.bars == []
    assert front_matter.fields(tree)["composer"] == "Edvard Solheim"
    with pytest.raises(edits.Refused):
        edits.apply(tree, {"op": "front", "field": "composer", "text": "Edvard Solheim"})
    with pytest.raises(edits.Refused):
        edits.apply(tree, {"op": "front", "field": "publisher", "text": "x"})
    assert edits.apply(tree, {"op": "front", "field": "composer", "text": ""}).said == \
        "the composer taken out"


def test_a_person_starts_moves_and_takes_away_a_movement():
    tree = edits.begin(score(FOUR, FOUR, FOUR))
    done = edits.apply(tree, {"op": "movement", "measure": 1, "title": "II. Andante"})
    assert done.said == "a movement starts at bar 2: “II. Andante”"
    assert done.bars == [("P1", 1)]
    assert front_matter.movements(tree) == [{"measure": 1, "number": "II", "title": "II. Andante"}]
    assert edits.apply(tree, {"op": "movement", "measure": 1, "to": 2}).said == \
        "the movement start at bar 2 moved to bar 3"
    with pytest.raises(edits.Refused):
        edits.apply(tree, {"op": "movement", "measure": 1, "remove": True})
    assert edits.apply(tree, {"op": "movement", "measure": 2, "remove": True}).said == \
        "the movement start at bar 3 taken away"
    assert front_matter.movements(tree) == []


def test_a_movement_follows_its_bar_when_a_bar_goes_in_before_it_or_is_taken_out():
    tree = edits.begin(score(FOUR, FOUR, FOUR))
    front_matter.set_movement(tree, 2, "II", "II. Andante")
    edits.apply(tree, {"op": "insert-bar", "measure": 0, "where": "after"})
    assert [m["measure"] for m in front_matter.movements(tree)] == [3]
    edits.apply(tree, {"op": "delete-bar", "measure": 0})
    assert [m["measure"] for m in front_matter.movements(tree)] == [2]


def test_a_movement_whose_first_bar_is_taken_out_starts_at_the_next_and_a_copied_bar_starts_none():
    tree = edits.begin(score(FOUR, FOUR, FOUR))
    front_matter.set_movement(tree, 1, "II", "II. Andante")
    edits.apply(tree, {"op": "duplicate-bar", "measure": 1})
    assert [m["measure"] for m in front_matter.movements(tree)] == [1]
    edits.apply(tree, {"op": "delete-bar", "measure": 1})
    assert front_matter.movements(tree) == [{"measure": 1, "number": "II", "title": "II. Andante"}]
    assert [d.get("id") for d in bar(tree, 1).findall("direction")] == ["movement-title-1"]


def test_the_record_of_an_edit_says_where_a_movement_was_put():
    parent = score(FOUR, FOUR)
    tree = edits.begin(copy.deepcopy(parent))
    ops = [{"op": "movement", "measure": 1, "title": "Finale"}]
    said = [edits.apply(tree, ops[0]).said]
    made = edits.record(parent, tree, ops, said)
    assert made["bars"][0]["measure"] == 1 and made["bars"][0]["stated"] == ["movement Finale"]
    assert made["bars"][0]["before"] == made["bars"][0]["after"]


def test_a_title_not_surely_read_is_offered_as_the_file_s_name_spells_it_and_not_written():
    """One real page and no engraved one has ever asked this of the name, so
    it is the first suggestion and not a write."""
    tree = score(FOUR)
    unsure = item("title", "Nightfll Dnces", sure=False, confidence=0.0)
    unsure.spelled = "Nightfall Dances"
    doubts, block = front_matter.apply(tree, [span()], Reading(items=[unsure]))
    assert tree.getroot().findtext("work/work-title") in (None, "")
    assert block["fields"]["title"]["written"] is False
    assert block["fields"]["title"]["spelled"] == "Nightfall Dances"
    (doubt,) = [d for d in doubts if "Nightfll" in d["detail"]]
    assert doubt["suggestions"][0] == "set the title to 'Nightfall Dances'"
    assert "set the title to 'Nightfll Dnces'" in doubt["suggestions"]
    assert not doubt.get("resolved")


def test_the_part_is_given_the_instruments_of_its_own_player():
    tree = ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"><part-name>Part 1</part-name></score-part></part-list>'
        '<part id="P1"><measure number="1"/></part></score-partwise>'))
    reading = Reading(items=[Item("part", "Percussion 2", 3, (0, 0, 0, 0), 1.0, "pdf-text")],
                      lists={"Percussion 1": ["Marimba"], "Percussion 2": ["Vibraphone", "Tam-tam"]})
    _doubts, block = front_matter.apply(tree, [], reading)
    assert front_matter.plays(tree.getroot().find("part-list/score-part")) == ["Vibraphone", "Tam-tam"] == block["plays"]


def test_years_under_the_composer_s_name_are_when_it_was_written():
    tree = score(FOUR)
    other = item("other", "2024-25", sure=False)
    other.why = "at the right margin under the composer, with no word saying what it is"
    doubts, block = front_matter.apply(tree, [span(measures=1)], reading(item("composer", "Mikhail Gum"), other))
    assert block["others"] == [] and block["composed"] == "2024-25"
    assert tree.getroot().findtext("identification/miscellaneous/miscellaneous-field[@name='composed']") == "2024-25"
    assert all(d["resolved"] for d in doubts)


def test_a_movement_that_begins_inside_a_line_stands_where_its_tempo_does():
    """Two of a real part's four movements begin after a double bar in the
    middle of their first line, and were marked a bar too early."""
    tree = score(FOUR, FOUR, FOUR)
    doubts, front = front_matter.apply(tree, [span(measures=3)], reading(
        movements=[Movement(1, 0, "", "Scherzo (for Ida)", sure=True, cues=["the top of a page"], tempo="Presto")],
        systems=1))
    bars = tree.getroot().findall("part/measure")
    for words in ("Presto", "Scherzo"):
        node = ET.fromstring(f'<direction id="text-tempo-1"><direction-type><words>{words}</words>'
                             "</direction-type></direction>")
        bars[1].insert(0, node)
    text = {"items": [{"text": words, "page": 1, "measure": 1, "written": True} for words in ("Presto", "Scherzo")]}
    assert front_matter.follow_tempi(tree, front, text) == 1
    assert [(m["measure"], m["title"]) for m in front_matter.movements(tree)] == [(1, "Scherzo (for Ida)")]
    words = ["".join(w.text for w in d.iter("words")) for d in bars[1].findall("direction")]
    assert sorted(words) == ["Presto", "Scherzo (for Ida)"] and not bars[0].findall("direction")


def test_words_written_over_their_bar_since_are_not_asked_about_at_the_head():
    """"Hi-Hat" over the first line stood at the right margin under the
    composer, and was asked about though it stood in the music."""
    doubt = lambda words: SimpleNamespace(detail=front_matter._NOT_PLACED + words, resolved="")  # noqa: E731
    block = {"others": [{"text": "Hi-Hat", "page": 1, "why": "at the right"}, {"text": "Second set", "page": 1}]}
    doubts = [doubt("'Hi-Hat' (at the right); 'Second set'")]
    front_matter.placed_since(doubts, block, [{"text": "Hi-Hat", "page": 1, "written": True}])
    assert [d.detail for d in doubts] == [front_matter._NOT_PLACED + "'Second set'"]
    front_matter.placed_since(doubts, block, [{"text": "Second set", "page": 1, "written": True}])
    assert doubts == [] and block["others"] == []
