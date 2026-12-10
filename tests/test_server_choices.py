"""What a doubt lets a person choose between, drawn, and what each choice
leaves behind in the feedback.

No engine: small scores built here.  The drawing is Verovio's; what is held
down is which bars are offered, that each candidate is the bar the take route
would write, which notes are marked as differing, and that a choice made from
the cards says to the feedback exactly what the old buttons said.
"""

import re
from xml.etree import ElementTree as ET

from sheeets.server import choices
from tests.test_dropped_bars import A, B, C, D, score
from tests.test_server_actions import (a_bar_short, a_rhythm_offered, an_empty_bar,
                                       current, engines_differ, finish, music, pitches,
                                       shown)
from tests.test_server_api import (client, settings, signed_in, upload,  # noqa: F401
                                   worker)


def offered(client, version, index):
    answer = client.get(f"/api/versions/{version}/doubts/{index}/choices")
    assert answer.status_code == 200, answer.text
    return answer.json()


def differing(svg):
    """How many notes of a drawing carry the mark."""
    return len(re.findall(r'class="differs ', svg))


def truth(client, piece):
    return client.get(f"/api/pieces/{piece}/feedback").json()["truth"]


# ----------------------------------------------------------- what is offered


def test_a_bar_the_engines_read_differently_is_shown_both_ways(signed_in, worker):
    upload(signed_in)
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()],
                   second=score([A, C, D]))
    found = offered(signed_in, first, 0)
    assert [(c["id"], c["label"], c["take"], c["answer"], c["doubt"]) for c in found["choices"]] \
        == [("file", "In the reading", False, "right", 0),
            ("second-engine-bar", "Second engine", True, "taken", 0)]
    mine, theirs = found["choices"]
    assert mine["svg"].startswith("<svg") and theirs["svg"].startswith("<svg")
    # B is G A B C and C is E E G G: both have a G, at another beat, so all four differ
    assert mine["differs"] == differing(mine["svg"]) == 4
    assert theirs["differs"] == differing(theirs["svg"]) == 4


def test_where_the_bars_are_on_the_scan_is_empty_where_the_reading_does_not_say(signed_in, worker):
    upload(signed_in)
    first = finish(signed_in, worker, score([A, B]), [])
    assert signed_in.get(f"/api/versions/{first}/bars").json() == {}
    assert signed_in.get("/api/versions/nothing/bars").status_code == 404


def test_the_bar_drawn_is_the_bar_that_taking_it_writes(signed_in, worker):
    """The candidate is made by the function that takes it, so the picture
    cannot be of another bar than the new version holds."""
    upload(signed_in)
    tree, other = score([A, B, D]), score([A, C, D])
    first = finish(signed_in, worker, tree, [engines_differ()], second=other)
    drawn = choices.choices(tree, {"doubts": [engines_differ()], "pages": []}, 0, second=other)
    assert [c["id"] for c in drawn] == ["file", "second-engine-bar"]
    fresh = signed_in.post(f"/api/versions/{first}/doubts/0/take").json()["version"]
    taken = choices.excerpt(music(signed_in, fresh), "P1", 1, 1, "x")
    shown_bar = choices.excerpt(other, "P1", 1, 1, "x")
    assert [what for _id, _m, what in taken[1]] == [what for _id, _m, what in shown_bar[1]]


def test_asking_what_is_offered_changes_nothing(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()],
                   second=score([A, C, D]))
    before = signed_in.get(f"/api/versions/{first}/files/score.musicxml").content
    assert offered(signed_in, first, 0) == offered(signed_in, first, 0)     # and it is kept
    assert signed_in.get(f"/api/versions/{first}/files/score.musicxml").content == before
    assert current(signed_in, piece) == first
    assert shown(signed_in, first)["doubts"][0]["state"] == "open"
    assert len(signed_in.get(f"/api/pieces/{piece}").json()["versions"]) == 1


def test_a_doubt_with_no_alternative_offers_no_choice(signed_in, worker):
    upload(signed_in)
    doubts = [{"kind": "bar-length", "detail": "short", "page": 1, "part": "P1", "staff": None,
               "measure": 0, "number": "1", "suggestions": ["something"], "resolved": ""},
              {"kind": "text", "detail": "words", "page": None, "part": None, "staff": None,
               "measure": None, "number": None, "suggestions": [], "resolved": ""}]
    first = finish(signed_in, worker, score([A, B]), doubts)
    found = offered(signed_in, first, 0)
    assert found["choices"] == [] and found["scan"] == {"page": 1, "box": None}
    # the bar is shown all the same: its page, and what the file has in it
    (place,) = found["places"]
    assert place["label"] == "Bar 1" and place["page"] == 1 and place["svg"].startswith("<svg")
    assert offered(signed_in, first, 1) == {"index": 1, "choices": [], "scan": None, "places": []}
    assert signed_in.get(f"/api/versions/{first}/doubts/2/choices").status_code == 404


def test_without_the_second_reading_there_is_nothing_to_show(signed_in, worker):
    upload(signed_in)
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()])
    assert offered(signed_in, first, 0)["choices"] == []


def test_a_difference_already_settled_offers_no_choice(signed_in, worker):
    upload(signed_in)
    first = finish(signed_in, worker, score([A, C, D]),
                   [engines_differ(resolved="the second engine's bar was taken")],
                   second=score([A, C, D]))
    assert offered(signed_in, first, 0)["choices"] == []


def test_a_note_is_drawn_with_the_sign_it_needs_to_be_read_as_it_sounds():
    """A flat the file has without printing one looked exactly like the
    natural on the page it was doubted against (first real part, bar 19)."""
    tree = score([A, B])
    pitch = tree.getroot().find("part/measure/note/pitch")
    ET.SubElement(pitch, "alter").text = "-1"
    pitch.insert(1, pitch[-1]); del pitch[-1]
    drawn, _named = choices.excerpt(tree, "P1", 0, 0, "x")
    assert "<accidental>flat</accidental>" in drawn
    assert tree.getroot().find("part/measure/note/accidental") is None       # the file is as it was
    plain, _named = choices.excerpt(score([A, B]), "P1", 0, 0, "x")
    assert "<accidental>" not in plain


def test_a_bar_read_under_another_clef_can_be_seen_and_not_taken(signed_in, worker):
    """Its notes cannot be put in on their own, so choosing it is the answer
    "the suggestion is right": the bar is known wrong and stays to fix."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()],
                   second=score([A, C, D], clef=("F", 4)))
    found = offered(signed_in, first, 0)["choices"]
    assert [(c["id"], c["take"], c["answer"]) for c in found] == [
        ("file", False, "right"), ("second-engine-bar", False, "suggestion")]
    assert "clef" in found[1]["note"]
    assert "clef" in found[1]["svg"]
    signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": found[1]["answer"]})
    assert truth(signed_in, piece)["wrong"] == [["P1", 1, "doubt answered suggestion"]]


def test_another_reading_s_bar_is_drawn_under_the_file_s_number():
    """The second engine counts its own bars (a real part: the file's bar 309
    was its bar 270), and a card headed 270 looks like another bar."""
    tree, other = score([A, B, D]), score([A, C, D], clef=("F", 4), start=40)
    found = choices.choices(tree, {"doubts": [engines_differ()], "pages": []}, 0, second=other)
    assert [c["take"] for c in found] == [False, False]
    assert ">2<" in found[1]["svg"] and ">41<" not in found[1]["svg"]
    assert ET.fromstring(choices.excerpt(other, "P1", 1, 1, "c", "2")[0]).find(
        "part/measure").get("number") == "2"


def test_a_bar_to_put_in_is_drawn_between_its_neighbours(signed_in, worker):
    upload(signed_in)
    tree, other, doubts = a_bar_short()
    first = finish(signed_in, worker, tree, doubts, second=other)
    found = offered(signed_in, first, 2)["choices"]
    assert [(c["id"], c["take"]) for c in found] == [("file", False), ("put-bar-in", True)]
    # the file's side shows the bars either side of the gap, nothing marked;
    # the other side the same two with the bar between them, all of it marked
    assert found[0]["differs"] == 0 and found[1]["differs"] == 4
    assert len(re.findall(r'class="measure"', found[0]["svg"])) == 2
    assert len(re.findall(r'class="measure"', found[1]["svg"])) == 3

    put = signed_in.post(f"/api/versions/{first}/doubts/2/take").json()["version"]
    back = offered(signed_in, put, 3)["choices"]
    assert [(c["id"], c["take"]) for c in back] == [("file", False), ("take-bar-out", True)]
    assert back[0]["differs"] == 4 and back[1]["differs"] == 0
    assert len(re.findall(r'class="measure"', back[1]["svg"])) == 2


def test_an_empty_bar_is_shown_as_the_bar_before(signed_in, worker):
    upload(signed_in)
    tree, doubts = an_empty_bar()
    first = finish(signed_in, worker, tree, doubts)
    found = offered(signed_in, first, 0)["choices"]
    assert [(c["id"], c["label"]) for c in found] == [
        ("file", "In the reading"), ("repeat-previous-bar", "The bar before, again")]
    assert found[0]["differs"] == 0 and found[1]["differs"] == 4


def test_the_rhythm_the_page_spells_is_a_choice_and_joins_the_other_engines(signed_in, worker):
    """A bar may carry two doubts with an offer each.  Either doubt shows
    both, and each candidate keeps the number of the doubt that offers it."""
    upload(signed_in)
    tree, readings, doubts = a_rhythm_offered()
    other = ET.ElementTree(ET.fromstring(ET.tostring(tree.getroot())))
    bar = other.getroot().find("part").findall("measure")[1]
    bar.find("note/pitch/step").text = "D"
    doubts.append(engines_differ())
    first = finish(signed_in, worker, tree, doubts, second=other, readings=readings)
    by_rhythm = offered(signed_in, first, 0)["choices"]
    assert [(c["id"], c["doubt"], c["take"]) for c in by_rhythm] == [
        ("file", 0, False), ("rhythm-as-printed", 0, True), ("second-engine-bar", 1, True)]
    by_engines = offered(signed_in, first, 1)["choices"]
    assert [(c["id"], c["doubt"]) for c in by_engines] == [
        ("file", 1), ("second-engine-bar", 1), ("rhythm-as-printed", 0)]
    assert by_rhythm[1]["differs"] > 0 and by_engines[1]["differs"] == 1


# ------------------------------------------------------- the notes that differ


def test_only_the_notes_one_bar_has_and_the_other_lacks_are_marked():
    tree, other = score([A, B]), score([A, B])
    notes = other.getroot().find("part").findall("measure")[1].findall("note")
    notes[2].find("pitch/step").text = "D"          # one pitch changed
    mine = choices.excerpt(tree, "P1", 1, 1, "a")
    theirs = choices.excerpt(other, "P1", 1, 1, "b")
    a, b = choices.differing(mine[1], theirs[1])
    assert a == {"an2"} and b == {"bn2"}
    drawn = choices.marked(choices.draw(theirs[0]), b)
    assert differing(drawn) == 1 and '<g id="bn2" class="differs note"' in drawn


def test_a_notehead_of_another_shape_is_a_note_that_differs():
    tree, other = score([A]), score([A])
    note = other.getroot().find("part").find("measure").findall("note")[1]
    ET.SubElement(note, "notehead").text = "x"
    a, b = choices.differing(choices.excerpt(tree, "P1", 0, 0, "a")[1],
                             choices.excerpt(other, "P1", 0, 0, "b")[1])
    assert a == {"an1"} and b == {"bn1"}


def test_two_readings_in_other_divisions_hold_the_same_notes():
    tree, other = score([A, B]), score([A, B])
    part = other.getroot().find("part")
    for node in part.iter("divisions"):
        node.text = str(int(node.text) * 3)
    for node in part.iter("duration"):
        node.text = str(int(node.text) * 3)
    a, b = choices.differing(choices.excerpt(tree, "P1", 1, 1, "a")[1],
                             choices.excerpt(other, "P1", 1, 1, "b")[1])
    assert a == set() and b == set()


def test_a_bar_on_its_own_opens_with_the_clef_key_and_time_in_force():
    tree = score([A, B, C], key=-2, clef=("F", 4), time=(4, 4))
    text, named = choices.excerpt(tree, "P1", 2, 2, "c")
    opening = ET.fromstring(text).find("part/measure/attributes")
    assert [child.tag for child in opening] == ["divisions", "key", "time", "clef"]
    assert opening.findtext("key/fifths") == "-2" and opening.findtext("clef/sign") == "F"
    assert ET.fromstring(text).find("part/measure").get("number") == "3"
    assert len(named) == 4 and ET.fromstring(text).find("part/measure/print") is None


def test_a_bar_that_changes_the_clef_is_drawn_under_its_own():
    tree = score([A, B])
    second = tree.getroot().find("part").findall("measure")[1]
    change = ET.Element("attributes")
    clef = ET.SubElement(change, "clef")
    ET.SubElement(clef, "sign").text = "F"
    ET.SubElement(clef, "line").text = "4"
    second.insert(0, change)
    opening = ET.fromstring(choices.excerpt(tree, "P1", 1, 1, "c")[0]).find(
        "part/measure").findall("attributes")
    assert len(opening) == 1 and [c.findtext("sign") for c in opening[0].findall("clef")] == ["F"]


# --------------------------------------------------------- the bar on the scan


def _reading(lines):
    """A page's reading as the first engine leaves it: a measure token per
    bar with its box, a note token in each, lines top to bottom."""
    tokens, key = {}, 0
    for row, count in enumerate(lines):
        for bar in range(count):
            left = 100 + bar * 200
            tokens[str(key)] = {"cls": {"v": "measure"}, "clef": {"v": "G2" if bar == 0 else None},
                                "box": [left, 300 + row * 400, left + 200, 360 + row * 400]}
            tokens[str(key + 1)] = {"cls": {"v": "note_quarter"},
                                    "box": [left + 50, 280 + row * 400, left + 70, 300 + row * 400]}
            key += 2
    return {"tokens": tokens, "staves": len(lines), "systems": len(lines)}


def test_each_bar_has_the_box_the_first_engine_saw_it_in():
    tree = score([A, B, C], [D, A])
    pages = [{"page": 1, "first_measure": 0, "measures": 5, "parts": 1}]
    found = choices.bar_boxes(tree, pages, {"1": _reading([3, 2])})
    assert sorted(found) == [("P1", i) for i in range(5)]
    page, x1, y1, x2, y2 = found[("P1", 1)]
    assert page == 1 and x1 < 300 < 500 < x2          # the bar, and a little either side
    assert y1 < 280 and y2 > 360                      # with room above and below the staff
    assert found[("P1", 3)][2] > found[("P1", 0)][4]  # the second line is below the first


def test_a_page_that_does_not_line_up_has_no_boxes():
    tree = score([A, B, C], [D, A])
    pages = [{"page": 1, "first_measure": 0, "measures": 5, "parts": 1}]
    assert choices.bar_boxes(tree, pages, {"1": _reading([3, 3])}) == {}
    assert choices.bar_boxes(tree, pages, {}) == {}


def test_boxes_that_cannot_be_on_a_page_that_size_are_not_placed():
    boxes = [(100, 300, 700, 400), (100, 700, 500, 800)]
    assert choices.fits(boxes, (800, 1100))
    assert not choices.fits(boxes, (600, 1100))       # a box past the right edge
    assert not choices.fits(boxes, (2400, 3300))      # all of them in one corner
    assert choices.on_page((100, 300, 700, 400), (800, 1000)) == [0.125, 0.3, 0.875, 0.4]


def test_the_api_says_where_the_bar_is_on_the_scan(signed_in, worker):
    """The test upload is a PDF page 595 pt wide: 2479 px at 300 dpi."""
    upload(signed_in)
    reading = _reading([3])
    for token in reading["tokens"].values():
        token["box"] = [v * 3 for v in token["box"]]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()],
                   second=score([A, C, D]), readings={"1": reading})
    scan = offered(signed_in, first, 0)["scan"]
    assert scan["page"] == 1
    left, top, right, bottom = scan["box"]
    assert 0.3 < left < 0.37 and 0.6 < right < 0.65 and 0.15 < top < 0.25 < 0.3 < bottom < 0.4


# --------------------------------------- a choice is what the old button was


def test_choosing_the_file_s_bar_vouches_for_it_as_right_did(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]), [engines_differ()],
                   second=score([A, C, D]))
    mine = offered(signed_in, first, 0)["choices"][0]
    assert (mine["take"], mine["answer"]) == (False, "right")
    signed_in.put(f"/api/versions/{first}/doubts/{mine['doubt']}", json={"state": mine["answer"]})
    assert truth(signed_in, piece) == {"right": [["P1", 1, "verdict"]], "wrong": [], "unclear": []}
    assert current(signed_in, piece) == first


def test_choosing_the_other_bar_is_a_take_and_undoing_it_takes_the_statement_back(
        signed_in, worker):
    """Taking makes a version; the choice is undone by making the version
    before it the current one again, where the doubt is open as it was and
    nothing is claimed about the bar."""
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]),
                   [engines_differ(), engines_differ(measure=2, number="3")],
                   second=score([A, C, C]))
    signed_in.put(f"/api/versions/{first}/doubts/1", json={"state": "right"})
    theirs = offered(signed_in, first, 0)["choices"][1]
    assert (theirs["take"], theirs["doubt"]) == (True, 0)
    fresh = signed_in.post(f"/api/versions/{first}/doubts/{theirs['doubt']}/take").json()["version"]
    assert pitches(music(signed_in, fresh))[1] == pitches(score([A, C]))[1]
    assert truth(signed_in, piece)["right"] == [["P1", 1, "taken"], ["P1", 2, "verdict"]]
    assert [d["state"] for d in shown(signed_in, fresh)["doubts"]] == ["taken", "right"]
    assert offered(signed_in, fresh, 0)["choices"] == []      # taken: nothing more to choose

    undone = signed_in.put(f"/api/pieces/{piece}", json={"current_version_id": first})
    assert undone.status_code == 200 and current(signed_in, piece) == first
    assert truth(signed_in, piece) == {"right": [["P1", 2, "verdict"]], "wrong": [], "unclear": []}
    assert [d["state"] for d in shown(signed_in, first)["doubts"]] == ["open", "right"]
    assert pitches(music(signed_in, first))[1] == pitches(score([A, B]))[1]
    assert [c["id"] for c in offered(signed_in, first, 0)["choices"]] == [
        "file", "second-engine-bar"]


def test_neither_is_wrong_and_unclear_is_unclear(signed_in, worker):
    piece = upload(signed_in).json()["piece"]["id"]
    first = finish(signed_in, worker, score([A, B, D]),
                   [engines_differ(), engines_differ(measure=2, number="3")],
                   second=score([A, C, C]))
    signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": "wrong"})
    signed_in.put(f"/api/versions/{first}/doubts/1", json={"state": "unclear"})
    assert truth(signed_in, piece) == {"right": [], "wrong": [["P1", 1, "doubt answered wrong"]],
                                       "unclear": [["P1", 2]]}
    # and taking the answer back leaves nothing said
    signed_in.put(f"/api/versions/{first}/doubts/0", json={"state": "open"})
    signed_in.put(f"/api/versions/{first}/doubts/1", json={"state": "open"})
    assert truth(signed_in, piece) == {"right": [], "wrong": [], "unclear": []}


def test_choices_kept_from_before_a_change_to_the_drawing_are_not_served():
    """The owner, 2026-12-11: after 0.7.2 a doubt still came as a yes or no,
    because its choices were kept under the old key, and the new noteheads would
    have been drawn the old way in them too.  The key carries the drawing's number."""
    from sheeets.server import choices, render

    assert choices.DRAWN.endswith(f".{render.LAYOUT}")
